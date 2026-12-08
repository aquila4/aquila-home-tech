import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from app import create_app, db
from app.analytics import AnalyticsEvent, AggregateTraffic
from app.models import AdminUser

class AnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app("testing")
        self.client = self.app.test_client()
        self.data = dict(consent=True, visitor="a"*32, session="b"*32, kind="page_view",
                         path="/products/example", source="WhatsApp", device="Mobile")
    def test_valid_event(self):
        self.assertEqual(self.client.post("/analytics/event", json=self.data).status_code, 204)
        with self.app.app_context():
            event = AnalyticsEvent.query.one()
            self.assertEqual(event.path, "/products/example")
            self.assertEqual(event.source, "WhatsApp")
    def test_reject_without_consent(self):
        self.data["consent"] = False
        self.assertEqual(self.client.post("/analytics/event", json=self.data).status_code, 400)
        with self.app.app_context():
            self.assertEqual(AnalyticsEvent.query.count(), 0)
    def test_reject_private_paths_and_query_strings(self):
        for path in ("/admin/", "/products/?q=email@example.com"):
            self.data["path"] = path
            self.assertEqual(self.client.post("/analytics/event", json=self.data).status_code, 400)
    def test_admin_requires_login(self):
        self.assertEqual(self.client.get("/admin/analytics").status_code, 302)
    def test_admin_dashboard(self):
        self.client.post("/analytics/event", json=self.data)
        with self.app.app_context():
            user_id = str(AdminUser.query.first().id)
        with self.client.session_transaction() as session:
            session["_user_id"] = user_id
            session["_fresh"] = True
        response = self.client.get("/admin/analytics")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Aquila Analytics", response.data)
        self.assertIn("no-store", response.headers["Cache-Control"])
    def test_privacy_notice(self):
        response = self.client.get("/privacy")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Website analytics privacy", response.data)

    def test_retention_cleanup(self):
        with self.app.app_context():
            db.session.add(AnalyticsEvent(visitor="c"*32, session_id="d"*32, kind="page_view",
                path="/", source="Direct / unknown", device="Desktop",
                created_at=datetime.now(timezone.utc).replace(tzinfo=None)-timedelta(days=91)))
            db.session.commit()
        with patch("app.analytics._last_cleanup", None):
            self.client.get("/privacy")
        with self.app.app_context():
            self.assertEqual(AnalyticsEvent.query.count(), 0)

    def test_location_fields(self):
        with patch("app.analytics.location", return_value=("Nigeria", "Kwara", "Ilorin")):
            self.assertEqual(self.client.post("/analytics/event", json=self.data).status_code, 204)
        with self.app.app_context():
            event = AnalyticsEvent.query.one()
            self.assertEqual((event.country, event.region, event.city), ("Nigeria", "Kwara", "Ilorin"))

    def test_aggregate_without_consent(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/?q=private@example.com").status_code, 200)
        self.assertEqual(self.client.post("/analytics/choice", json={"choice":"no"}).status_code, 204)
        self.assertEqual(self.client.get("/about").status_code, 200)
        with self.app.app_context():
            self.assertEqual(AnalyticsEvent.query.count(), 0)
            self.assertEqual(AggregateTraffic.query.filter_by(metric="page_request", page="/").one().total, 2)
            self.assertEqual(AggregateTraffic.query.filter_by(metric="decline", page="").one().total, 1)
            self.assertEqual(AggregateTraffic.query.filter_by(metric="page_request", page="/about").one().total, 1)

    def test_aggregate_rejects_extra_choice_fields(self):
        self.assertEqual(self.client.post("/analytics/choice", json={"choice":"no","visitor":"x"}).status_code, 400)
        with self.app.app_context():
            self.assertEqual(AggregateTraffic.query.count(), 0)

    def test_aggregate_excludes_missing_and_admin_pages(self):
        self.client.get("/products/not-a-real-product")
        self.client.get("/admin/analytics")
        with self.app.app_context():
            self.assertEqual(AggregateTraffic.query.count(), 0)

    def test_ignore_admin_events(self):
        with self.app.app_context():
            user_id = str(AdminUser.query.first().id)
        with self.client.session_transaction() as session:
            session["_user_id"] = user_id
            session["_fresh"] = True
        self.assertEqual(self.client.post("/analytics/event", json=self.data).status_code, 204)
        with self.app.app_context():
            self.assertEqual(AnalyticsEvent.query.count(), 0)

if __name__ == "__main__":
    unittest.main()
