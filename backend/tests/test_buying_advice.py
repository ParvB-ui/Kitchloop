"""Buying advice must come only from what a household recorded."""
from __future__ import annotations

import unittest

from app import main
import test_api


class BuyingAdviceTests(unittest.TestCase):
    setUp = test_api.ApiIntegrationTests.setUp
    tearDown = test_api.ApiIntegrationTests.tearDown
    register = test_api.ApiIntegrationTests.register
    auth = test_api.ApiIntegrationTests.auth
    add_food = test_api.ApiIntegrationTests.add_food

    def household(self, email: str = "cook@example.test") -> dict:
        return self.auth(self.register(email)["access_token"])

    def finish(self, headers: dict, bought: float, wasted: float = 0, **food):
        item = self.add_food(headers, quantity=bought, **food)
        for action, amount in (("consume", bought - wasted), ("waste", wasted)):
            if amount:
                response = self.client.post(f"/api/inventory/{item['id']}/{action}", json={"quantity": amount}, headers=headers)
                self.assertEqual(response.status_code, 200, response.text)

    def advice(self, headers: dict) -> dict:
        response = self.client.get("/api/intelligence/buying-advice", headers=headers)
        self.assertEqual(response.status_code, 200, response.text)
        return {row["name"]: row for row in response.json()["items"]}

    def test_needs_two_finished_purchases(self):
        headers = self.household()
        self.finish(headers, 6, wasted=3)
        self.assertEqual(self.advice(headers), {})

    def test_suggests_less_of_food_that_gets_thrown_away(self):
        headers = self.household()
        for _ in range(2):
            self.finish(headers, 8, wasted=4, name="Oranges", unit="pieces")
        row = self.advice(headers)["Oranges"]
        self.assertEqual((row["kind"], row["suggested_quantity"], row["wasted_percent"]), ("less", 4, 50))
        self.assertIn("about half of the last 2", row["reason"])

    def test_one_bunch_suggests_a_smaller_one_not_none(self):
        headers = self.household()
        for _ in range(2):
            self.finish(headers, 1, wasted=0.5)
        row = self.advice(headers)["Spinach"]
        self.assertEqual((row["kind"], row["suggested_quantity"]), ("less", 1))
        self.assertIn("small one", row["reason"])

    def test_keeps_the_usual_amount_when_it_is_finished(self):
        headers = self.household()
        for _ in range(2):
            self.finish(headers, 1, name="Milk", unit="L")
        row = self.advice(headers)["Milk"]
        self.assertEqual((row["kind"], row["suggested_quantity"], row["reason"]), ("usual", 1, "You finish 1 L in about 1 day."))

    def test_skips_food_still_at_home_and_compares_units(self):
        headers = self.household()
        self.finish(headers, 1, name="Rice", unit="kg")
        self.finish(headers, 1000, name="Rice", unit="g")
        self.add_food(headers, name="Rice", unit="kg", quantity=2, freshness_days=60)
        row = self.advice(headers)["Rice"]
        self.assertEqual((row["kind"], row["suggested_quantity"], row["typical_quantity"], row["on_hand"]), ("skip", 0, 1, 2))

    def test_never_uses_another_households_history(self):
        first = self.household()
        for _ in range(2):
            self.finish(first, 2, wasted=1)
        self.assertEqual(self.advice(self.household("other@example.test")), {})

    def test_sample_kitchen_has_history_once(self):
        main.seed_demo()
        main.seed_demo()
        token = self.client.post("/api/auth/login", json={"email": "demo@kitchloop.local", "password": "LoopDemo!2026"}).json()["access_token"]
        rows = self.advice(self.auth(token))
        self.assertEqual({name: row["kind"] for name, row in rows.items()}, {"Baby spinach": "skip", "Cucumbers": "usual", "Whole milk": "skip", "Sourdough bread": "usual", "Tomatoes": "usual", "Oranges": "less", "Oats": "usual"})
        self.assertEqual(rows["Oranges"]["times_finished"], 2)


if __name__ == "__main__":
    unittest.main()
