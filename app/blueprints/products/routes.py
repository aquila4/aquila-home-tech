"""
app/blueprints/products/routes.py – Product catalogue, detail, search.
"""
from urllib.parse import quote_plus
from flask import render_template, request, abort, current_app, url_for, redirect, flash
import hashlib
import hmac
from sqlalchemy.exc import IntegrityError
from app import db

from app.blueprints.products import products_bp
from app.models import Product, Category, ProductReview
from app.forms import SearchForm, ProductReviewForm


# ─────────────────────────────────────────────────────────────────────────────
# Catalogue (with search + category filter + pagination)
# ─────────────────────────────────────────────────────────────────────────────
@products_bp.route("/")
def catalogue():
    form = SearchForm(request.args)
    page = request.args.get("page", 1, type=int)
    per_page = current_app.config.get("PRODUCTS_PER_PAGE", 12)

    query = Product.query.filter_by(is_active=True)

    # Category filter
    cat_slug = request.args.get("category", "").strip()
    active_category = None
    if cat_slug:
        active_category = Category.query.filter_by(slug=cat_slug).first()
        if active_category:
            query = query.filter_by(category_id=active_category.id)

    # Full-text search on name / description
    search_q = request.args.get("q", "").strip()
    if search_q:
        like = f"%{search_q}%"
        query = query.filter(
            (Product.name.ilike(like)) | (Product.description.ilike(like))
        )

    products = query.order_by(Product.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )

    categories = Category.query.all()
    return render_template(
        "products/catalogue.html",
        products=products,
        categories=categories,
        active_category=active_category,
        search_q=search_q,
        form=form,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Product detail
# ─────────────────────────────────────────────────────────────────────────────
@products_bp.route("/<slug>")
def detail(slug: str):
    product = Product.query.filter_by(slug=slug, is_active=True).first_or_404()

    # Related: same category, excluding current
    related = (
        Product.query.filter(
            Product.category_id == product.category_id,
            Product.id != product.id,
            Product.is_active == True,
        )
        .order_by(Product.created_at.desc())
        .limit(4)
        .all()
    )

    # Build WhatsApp link
    wa_msg = quote_plus(product.whatsapp_message)
    wa_link = f"https://wa.me/{current_app.config['WHATSAPP_NUMBER']}?text={wa_msg}"

    return render_template(
        "products/detail.html",
        product=product,
        related=related,
        wa_link=wa_link,
        review_form=ProductReviewForm(),
        reviews=product.reviews.filter_by(is_approved=True).order_by(ProductReview.created_at.desc(), ProductReview.id.desc()).paginate(page=max(1, request.args.get("review_page", 1, type=int)), per_page=10, error_out=False),
    )


# ─────────────────────────────────────────────────────────────────────────────
# Category page (shortcut)
# ─────────────────────────────────────────────────────────────────────────────
@products_bp.route("/category/<slug>")
def by_category(slug: str):
    return catalogue()


@products_bp.route("/<slug>/reviews", methods=["POST"])
def submit_review(slug):
    product = Product.query.filter_by(slug=slug, is_active=True).first_or_404()
    target = url_for("products.detail", slug=slug)
    form = ProductReviewForm()
    if request.form.get("website"):
        abort(400)
    if not form.validate_on_submit():
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"{getattr(form, field).label.text}: {error}", "warning")
        return redirect(target)
    key = hmac.new(current_app.secret_key.encode() if isinstance(current_app.secret_key, str) else current_app.secret_key, form.email.data.encode(), hashlib.sha256).hexdigest()
    if ProductReview.query.filter_by(product_id=product.id, reviewer_key=key).first():
        flash("A review has already been submitted for this product using this email.", "warning")
        return redirect(target)
    db.session.add(ProductReview(product_id=product.id, customer_name=form.customer_name.data,
                                reviewer_key=key, rating=form.rating.data, comment=form.comment.data or ""))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash("This review could not be saved. It may already have been submitted.", "warning")
    else:
        flash("Thank you! Your review has been submitted for moderation.", "success")
    return redirect(target)
