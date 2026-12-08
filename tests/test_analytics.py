import unittest
from app import create_app, db
from app.analytics import AnalyticsEvent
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
