import unittest
from app import create_app, db
from app.models import AdminUser, Category, Product, ProductReview


class ProductReviewTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app("testing")
        self.client = self.app.test_client()
        with self.app.app_context():
            product = Product(name="Review test fan", slug="review-fan", category_id=Category.query.first().id, price=100, stock_quantity=1, featured=True)
            db.session.add(product)
            db.session.commit()
            self.pid = product.id
            self.admin_id = str(AdminUser.query.first().id)
        self.data = dict(customer_name="Example reviewer", email="buyer@example.com", rating="4", comment="Excellent test review")

    def login(self):
        with self.client.session_transaction() as session:
            session["_user_id"] = self.admin_id
            session["_fresh"] = True

    def test_submission_moderation_and_delete(self):
        self.assertEqual(self.client.post("/products/review-fan/reviews", data=self.data).status_code, 302)
        with self.app.app_context():
            review = ProductReview.query.one()
            self.assertFalse(review.is_approved)
            self.assertNotEqual(review.reviewer_key, self.data["email"])
            rid = review.id
        self.assertNotIn(b"Excellent test review", self.client.get("/products/review-fan").data)
        self.assertEqual(self.client.post(f"/admin/reviews/{rid}/moderate", data={"action":"approve"}).status_code, 302)
        with self.app.app_context():
            self.assertFalse(ProductReview.query.one().is_approved)
        self.login()
        self.assertEqual(self.client.get("/admin/reviews").status_code, 200)
        self.client.post(f"/admin/reviews/{rid}/moderate", data={"action":"approve"})
        self.client.post(f"/admin/reviews/{rid}/moderate", data={"action":"reply","reply":"Thank you"})
        result = self.client.get("/products/review-fan")
        self.assertEqual(result.status_code, 200)
        self.assertIn(b"Excellent test review", result.data)
        self.assertIn(b"4.0/5", result.data)
        self.assertIn(b"Thank you", result.data)
        self.assertIn(b"4.0/5", self.client.get("/products/").data)
        self.client.post(f"/admin/reviews/{rid}/moderate", data={"action":"hide"})
        self.assertNotIn(b"Excellent test review", self.client.get("/products/review-fan").data)
        self.client.post(f"/admin/reviews/{rid}/moderate", data={"action":"approve"})
        self.client.post(f"/admin/reviews/{rid}/moderate", data={"action":"delete"})
        self.assertNotIn(b"Excellent test review", self.client.get("/products/review-fan").data)
        self.assertIn(b"No reviews yet", self.client.get("/products/review-fan").data)

    def test_validation_and_duplicates(self):
        self.client.post("/products/review-fan/reviews", data={**self.data, "rating":"6"})
        self.client.post("/products/review-fan/reviews", data={**self.data, "website":"spam"})
        with self.app.app_context():
            self.assertEqual(ProductReview.query.count(), 0)
        self.client.post("/products/review-fan/reviews", data=self.data)
        self.client.post("/products/review-fan/reviews", data={**self.data, "email":"BUYER@example.com"})
        with self.app.app_context():
            self.assertEqual(ProductReview.query.count(), 1)

    def test_product_delete_cascades_reviews(self):
        self.client.post("/products/review-fan/reviews", data=self.data)
        with self.app.app_context():
            db.session.delete(db.session.get(Product, self.pid))
            db.session.commit()
            self.assertEqual(ProductReview.query.count(), 0)
