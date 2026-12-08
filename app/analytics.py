"""Opt-in first-party store analytics. Never persist raw IPs, input values or query strings."""
import os
import re
import ipaddress
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from threading import Lock
import click
from flask import Blueprint, request, render_template, jsonify, make_response, current_app
from flask_login import login_required, current_user
from sqlalchemy import func
from app import db

analytics_bp = Blueprint("analytics", __name__)
UUID = re.compile(r"^[a-f0-9]{32}$")
PATH = re.compile(r"^/(?:about/?|contact/?|products/(?:[a-z0-9-]{1,220}/?|category/[a-z0-9-]{1,120}/?)?)?$")
KINDS = {"page_view", "product_click", "whatsapp_click", "phone_click", "email_click", "navigation_click", "scroll", "heartbeat"}
SOURCES = {"WhatsApp", "Instagram", "Facebook", "TikTok", "Google", "X", "Direct / unknown", "Other referral"}
DEVICES = {"Mobile", "Tablet", "Desktop", "Unknown"}

class AnalyticsEvent(db.Model):
    __tablename__ = "analytics_events"
    id = db.Column(db.Integer, primary_key=True)
    visitor = db.Column(db.String(32), nullable=False, index=True)
    session_id = db.Column(db.String(32), nullable=False, index=True)
    kind = db.Column(db.String(24), nullable=False)
    path = db.Column(db.String(240), nullable=False)
    target = db.Column(db.String(240), nullable=False, default="")
    source = db.Column(db.String(32), nullable=False)
    device = db.Column(db.String(12), nullable=False)
    country = db.Column(db.String(100), nullable=False, default="Unknown")
    region = db.Column(db.String(100), nullable=False, default="Unknown")
    city = db.Column(db.String(100), nullable=False, default="Unknown")
    seconds = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, nullable=False, index=True, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    __table_args__ = (db.Index("ix_analytics_session_time", "session_id", "created_at"),)

class AggregateTraffic(db.Model):
    """Daily totals only: no visitor ID, IP, device, referrer or event timestamp."""
    __tablename__ = "aggregate_traffic"
    day = db.Column(db.Date, primary_key=True)
    metric = db.Column(db.String(24), primary_key=True)
    page = db.Column(db.String(240), primary_key=True, default="")
    total = db.Column(db.BigInteger, nullable=False, default=0)

def aggregate_day():
    return (datetime.now(timezone.utc) + timedelta(hours=1)).date()

def increment_aggregate(metric, page=""):
    # Atomic upsert avoids lost increments on concurrent requests.
    table = AggregateTraffic.__table__
    dialect = db.session.get_bind().dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    elif dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    else:
        return False
    try:
        statement = insert(table).values(day=aggregate_day(), metric=metric, page=page, total=1)
        statement = statement.on_conflict_do_update(
            index_elements=["day", "metric", "page"], set_={"total": table.c.total + 1})
        db.session.execute(statement)
        db.session.commit()
        return True
    except Exception:
        db.session.rollback()
        current_app.logger.warning("Aggregate traffic count unavailable")
        return False

@analytics_bp.after_app_request
def count_public_page(response):
    # Count successful public HTML GETs, not admin, API, asset or failed requests.
    # Do not inspect the visitor's consent or associate this count with any ID.
    endpoints = {"main.index", "main.about", "main.contact", "products.catalogue",
                 "products.detail", "products.by_category"}
    if (request.method == "GET" and response.status_code == 200
            and response.mimetype == "text/html" and request.endpoint in endpoints
            and valid_path(request.path)):
        try:
            if not current_user.is_authenticated:
                page = request.path.rstrip("/") or "/"
                increment_aggregate("page_request", page)
        except Exception:
            db.session.rollback()
            current_app.logger.warning("Aggregate request counting unavailable")
    return response

@analytics_bp.post("/analytics/choice")
def count_choice():
    # CSRF protection is supplied by the existing Flask-WTF configuration.
    # No identifiers or page information are accepted or retained.
    if current_user.is_authenticated or request.headers.get("Sec-Fetch-Site") not in (None, "same-origin"):
        return "", 204
    if request.content_length is None or request.content_length > 256:
        return "", 413
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) != {"choice"} or data["choice"] not in ("yes", "no"):
        return "", 400
    return "", 204 if increment_aggregate("allow" if data["choice"] == "yes" else "decline") else 503

@lru_cache(maxsize=1)
def geo_reader(path):
    import geoip2.database
    return geoip2.database.Reader(path)

def location():
    # Enable proxy trust only for a Railway public HTTP service with trusted private peers.
    path = os.getenv("ANALYTICS_GEOIP_DB")
    if not path:
        return ("Unknown",) * 3
    ip = request.remote_addr
    if os.getenv("ANALYTICS_TRUST_RAILWAY_PROXY") == "1" and request.headers.get("X-Railway-Request-Id"):
        ip = request.headers.get("X-Real-IP", ip)
    try:
        address = ipaddress.ip_address(ip)
        if not address.is_global:
            return ("Unknown",) * 3
        result = geo_reader(path).city(str(address))
        return tuple((v or "Unknown")[:100] for v in (
            result.country.name, result.subdivisions.most_specific.name, result.city.name))
    except Exception:
        return ("Unknown",) * 3

def valid_path(value):
    return isinstance(value, str) and bool(PATH.fullmatch(value))

@analytics_bp.post("/analytics/event")
def collect():
    if current_user.is_authenticated or request.headers.get("Sec-Fetch-Site") not in (None, "same-origin"):
        return "", 204
    if request.content_length is None or request.content_length > 4096:
        return "", 413
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or data.get("consent") is not True:
        return "", 400
    visitor, sid = data.get("visitor"), data.get("session")
    if not all(isinstance(v, str) and UUID.fullmatch(v) for v in (visitor, sid)):
        return "", 400
    kind, path = data.get("kind"), data.get("path")
    if not isinstance(kind, str) or kind not in KINDS or not valid_path(path):
        return "", 400
    target = data.get("target", "")
    if kind in ("product_click", "navigation_click"):
        if not valid_path(target):
            return "", 400
    elif kind == "scroll":
        if target not in ("25", "50", "75", "100"):
            return "", 400
    else:
        target = ""
    seconds = data.get("seconds", 0)
    if type(seconds) is not int or not 0 <= seconds <= 30:
        return "", 400
    if kind != "heartbeat":
        seconds = 0
    source, device = data.get("source"), data.get("device")
    source = source if isinstance(source, str) and source in SOURCES else "Direct / unknown"
    device = device if isinstance(device, str) and device in DEVICES else "Unknown"
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    recent = AnalyticsEvent.query.filter(AnalyticsEvent.session_id == sid, AnalyticsEvent.created_at >= now-timedelta(minutes=1))
    if recent.count() >= 90:
        return "", 429
    # Reuse approximate location within the session to minimize IP processing.
    previous = AnalyticsEvent.query.filter_by(session_id=sid, visitor=visitor).order_by(AnalyticsEvent.id.desc()).first()
    country, region, city = (previous.country, previous.region, previous.city) if previous else location()
    try:
        db.session.add(AnalyticsEvent(visitor=visitor, session_id=sid, kind=kind, path=path, target=target,
                                     source=source, device=device, country=country, region=region, city=city,
                                     seconds=seconds, created_at=now))
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.warning("Analytics event could not be saved")
        return "", 503
    return "", 204

@analytics_bp.get("/admin/analytics")
@login_required
def dashboard():
    E = AnalyticsEvent
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    today = (now + timedelta(hours=1)).replace(hour=0, minute=0, second=0, microsecond=0)-timedelta(hours=1)
    days = request.args.get("days", 7, type=int)
    days = days if days in (1, 7, 30) else 7
    start = today-timedelta(days=days-1)
    q = E.query.filter(E.created_at >= start)
    def unique(query, field=E.visitor):
        return query.with_entities(func.count(func.distinct(field))).scalar() or 0
    def counts(kind):
        return q.filter(E.kind == kind).count()
    stats = {
        "Active sessions (90 sec)": unique(E.query.filter(E.created_at >= now-timedelta(seconds=90)), E.session_id),
        "Visitors": unique(q), "Sessions": unique(q, E.session_id), "Page views": counts("page_view"),
        "Product clicks": counts("product_click"), "WhatsApp clicks": counts("whatsapp_click"),
        "Email clicks": counts("email_click"), "Phone clicks": counts("phone_click"),
        "Estimated active minutes": round((q.with_entities(func.sum(E.seconds)).scalar() or 0)/60, 1), "Returning visitors": q.filter(E.visitor.in_(
            db.session.query(E.visitor).filter(E.created_at >= now-timedelta(days=90)).group_by(E.visitor).having(func.count(func.distinct(E.session_id)) > 1)
        )).with_entities(func.count(func.distinct(E.visitor))).scalar() or 0,
    }
    def ranking(field, query=q, distinct=False):
        count = func.count(func.distinct(E.visitor)) if distinct else func.count(E.id)
        return query.with_entities(field, count.label("total")).group_by(field).order_by(count.desc()).limit(12).all()
    locations = q.with_entities(E.country, E.region, E.city, func.count(func.distinct(E.visitor)).label("total")).group_by(
        E.country, E.region, E.city).order_by(db.desc("total")).limit(12).all()
    products = ranking(E.path, q.filter(E.kind == "page_view", E.path.like("/products/%"), E.path != "/products/", ~E.path.like("/products/category/%")))
    traffic = ranking(E.source, q.filter(E.kind == "page_view"), True)
    devices = ranking(E.device, distinct=True)
    scrolls = ranking(E.target, q.filter(E.kind == "scroll"))
    recent = q.filter(E.kind != "heartbeat").order_by(E.created_at.desc()).limit(80).all()
    daily = []
    for offset in range(days):
        day = start+timedelta(days=offset)
        daily.append(((day+timedelta(hours=1)).strftime("%d %b"), unique(q.filter(E.created_at >= day, E.created_at < day+timedelta(days=1)))))
    A = AggregateTraffic
    aq = A.query.filter(A.day >= (start+timedelta(hours=1)).date())
    def aggregate_total(metric):
        return aq.filter(A.metric == metric).with_entities(func.sum(A.total)).scalar() or 0
    all_requests = aggregate_total("page_request")
    allows, declines = aggregate_total("allow"), aggregate_total("decline")
    aggregate_stats = {"All public page requests": all_requests, "Allow selections": allows,
        "Decline selections": declines, "Allow share of reported choices": f"{100*allows/(allows+declines):.1f}%" if allows+declines else "—"}
    aggregate_products = aq.filter(A.metric == "page_request", A.page.like("/products/%"),
        ~A.page.like("/products/category/%")).with_entities(A.page, func.sum(A.total)).group_by(A.page).order_by(func.sum(A.total).desc()).limit(12).all()
    aggregate_daily = aq.filter(A.metric == "page_request").with_entities(A.day, func.sum(A.total)).group_by(A.day).order_by(A.day).all()
    response = make_response(render_template("admin/analytics.html", stats=stats, aggregate_stats=aggregate_stats, aggregate_products=aggregate_products, aggregate_daily=aggregate_daily, days=days, locations=locations,
        products=products, traffic=traffic, devices=devices, scrolls=scrolls, recent=recent, daily=daily,
        max_daily=max([n for _, n in daily] or [1]) or 1, geo_configured=os.path.isfile(os.getenv("ANALYTICS_GEOIP_DB", ""))))
    response.headers["Cache-Control"] = "no-store"
    return response

_cleanup_lock = Lock()
_last_cleanup = None

@analytics_bp.before_app_request
def cleanup_expired():
    global _last_cleanup
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if _last_cleanup and now - _last_cleanup < timedelta(days=1):
        return
    if not _cleanup_lock.acquire(blocking=False):
        return
    try:
        if _last_cleanup and now - _last_cleanup < timedelta(days=1):
            return
        AnalyticsEvent.query.filter(AnalyticsEvent.created_at < now-timedelta(days=90)).delete(synchronize_session=False)
        AggregateTraffic.query.filter(AggregateTraffic.day < (now+timedelta(hours=1)).date()-timedelta(days=90)).delete(synchronize_session=False)
        db.session.commit()
        _last_cleanup = now
    except Exception:
        db.session.rollback()
        current_app.logger.warning("Analytics retention cleanup could not complete")
    finally:
        _cleanup_lock.release()

@analytics_bp.get("/privacy")
def privacy():
    return render_template("privacy.html")

@analytics_bp.cli.command("purge")
def purge():
    """Delete analytics events older than 90 days."""
    cutoff = datetime.now(timezone.utc).replace(tzinfo=None)-timedelta(days=90)
    count = AnalyticsEvent.query.filter(AnalyticsEvent.created_at < cutoff).delete(synchronize_session=False)
    buckets = AggregateTraffic.query.filter(AggregateTraffic.day < aggregate_day()-timedelta(days=90)).delete(synchronize_session=False)
    db.session.commit()
    click.echo(f"Removed {count} expired analytics events and {buckets} aggregate buckets.")
