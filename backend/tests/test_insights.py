"""Insights must judge each food by its own record and place events in the right week."""
from __future__ import annotations

import unittest
from datetime import timedelta

from app import main
import test_api


class InsightTests(unittest.TestCase):
    register = test_api.ApiIntegrationTests.register
    auth = test_api.ApiIntegrationTests.auth
    add_food = test_api.ApiIntegrationTests.add_food

    def setUp(self):
        test_api.ApiIntegrationTests.setUp(self)
        self.headers = self.auth(self.register("cook@example.test")["access_token"])

    def tearDown(self):
        test_api.ApiIntegrationTests.tearDown(self)

    def record(self, name: str, quantity: float, action: str, unit: str = "pieces"):
        item = self.add_food(self.headers, name=name, quantity=quantity, unit=unit)
        response = self.client.post(f"/api/inventory/{item['id']}/{action}", json={"quantity": quantity}, headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)

    def get(self, path: str) -> dict:
        response = self.client.get(path, headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_waste_counts_only_against_the_same_food(self):
        for _ in range(3):
            self.record("Tomato", 1, "waste")
        self.add_food(self.headers, name="Tomatoes", quantity=1, unit="pieces")
        self.add_food(self.headers, name="Lemons", quantity=1, unit="pieces")
        rows = {row["item"]["name"]: row for row in self.get("/api/intelligence/waste-risk")["items"]}
        self.assertIn("you threw some away recently", rows["Tomatoes"]["reason"].lower())
        self.assertNotIn("threw", rows["Lemons"]["reason"].lower())
        self.assertGreater(rows["Tomatoes"]["risk_score"], rows["Lemons"]["risk_score"])

    def test_report_shows_the_share_of_each_food_thrown_away(self):
        self.record("Tomatoes", 3, "consume")
        self.record("Tomatoes", 1, "waste")
        self.record("Lemons", 2, "consume")
        foods = self.get("/api/intelligence/household-report")["foods"]
        self.assertEqual([(f["name"], f["times_bought"], f["wasted_percent"]) for f in foods], [("Tomatoes", 2, 25), ("Lemons", 1, 0)])

    def test_weeks_count_back_from_today(self):
        self.record("Lemons", 1, "waste")
        with main.SessionLocal() as db:
            db.query(main.FoodEvent).update({"created_at": main.utcnow() - timedelta(days=7)})
            db.commit()
        self.record("Tomatoes", 1, "consume")
        weeks = self.get("/api/analytics/waste-trends?days=30")["weeks"]
        self.assertEqual(len(weeks), 5)
        self.assertEqual([(w["consumed_events"], w["waste_events"]) for w in weeks], [(0, 0)] * 3 + [(0, 1), (1, 0)])


if __name__ == "__main__":
    unittest.main()
