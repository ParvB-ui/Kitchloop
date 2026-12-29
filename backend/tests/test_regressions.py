"""One regression check for each bug fixed after the first code review."""
from __future__ import annotations

import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

from fastapi.testclient import TestClient

from app import main
import test_api


class RegressionTests(unittest.TestCase):
    setUp = test_api.ApiIntegrationTests.setUp
    tearDown = test_api.ApiIntegrationTests.tearDown
    register = test_api.ApiIntegrationTests.register
    auth = test_api.ApiIntegrationTests.auth
    add_food = test_api.ApiIntegrationTests.add_food

    def new_household(self, email: str = "cook@example.test") -> dict:
        return self.auth(self.register(email)["access_token"])

    def recipes(self, headers: dict, query: str = "") -> dict:
        response = self.client.post(f"/api/recipes/recommend{query}", headers=headers)
        self.assertEqual(response.status_code, 200, response.text)
        return {recipe["name"]: recipe for recipe in response.json()["recipes"]}

    # Recipes
    def test_skipped_ingredient_removes_recipes_that_use_it(self):
        headers = self.new_household()
        for skipped in ("coriander", "Fresh Coriander"):
            names = self.recipes(headers, f"?exclude={skipped}")
            self.assertEqual(set(names), {"Banana lassi", "Egg and greens toast"})
        self.assertNotIn("Egg and greens toast", self.recipes(headers, "?exclude=egg"))
        self.assertNotIn("Green chutney toast", self.recipes(headers, "?exclude=bread"))

    def test_skipping_an_ingredient_only_named_in_the_steps_also_works(self):
        self.assertNotIn("Spinach & paneer bhurji", self.recipes(self.new_household(), "?exclude=oil"))

    def test_singular_and_plural_names_match_recipes(self):
        headers = self.new_household()
        self.add_food(headers, name="Tomato", freshness_days=6)
        self.assertEqual(self.recipes(headers)["Tomato dal"]["available"], ["Tomatoes"])

    # Freshness
    def test_use_by_date_limits_the_freshness_estimate(self):
        headers = self.new_household()
        today = date.today()
        cases = [(-3, "use_by_passed"), (0, "check_now"), (2, "soon"), (10, "fresh")]
        for offset, status in cases:
            food = self.add_food(headers, freshness_days=60, purchased_on=today.isoformat(), use_by=(today + timedelta(days=offset)).isoformat())
            self.assertEqual((food["freshness"]["days_remaining"], food["freshness"]["status"]), (offset, status))

    def test_late_use_by_date_does_not_extend_the_estimate(self):
        today = date.today()
        food = self.add_food(self.new_household(), freshness_days=4, purchased_on=today.isoformat(), use_by=(today + timedelta(days=30)).isoformat())
        self.assertEqual(food["freshness"]["days_remaining"], 4)

    def test_blank_freshness_on_edit_uses_the_food_group_estimate(self):
        headers = self.new_household()
        food = self.add_food(headers, freshness_days=40)
        body = {"name": "Spinach", "category": "Produce", "subcategory": "Herbs", "quantity": 5, "freshness_days": None}
        response = self.client.patch(f"/api/inventory/{food['id']}", json=body, headers=headers)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["freshness_days"], main.DEFAULT_DAYS["Herbs"])

    # Waste numbers
    def test_recorded_values_never_exceed_the_price_paid(self):
        headers = self.new_household()
        food = self.add_food(headers, quantity=3, price_inr=100)
        values = [self.client.post(f"/api/inventory/{food['id']}/{kind}", json={"quantity": 1}, headers=headers).json()["recorded_value_inr"] for kind in ("consume", "waste", "waste")]
        self.assertAlmostEqual(sum(values), 100, places=2)

    def test_waste_share_does_not_mix_units(self):
        headers = self.new_household()
        paneer = self.add_food(headers, name="Paneer", quantity=200, unit="g")
        eggs = self.add_food(headers, name="Eggs", quantity=6, unit="pieces")
        self.client.post(f"/api/inventory/{paneer['id']}/consume", json={"quantity": 200}, headers=headers)
        self.client.post(f"/api/inventory/{eggs['id']}/waste", json={"quantity": 6}, headers=headers)
        overview = self.client.get("/api/analytics/overview", headers=headers).json()
        self.assertEqual(overview["waste_percentage"], 50)
        self.assertEqual((overview["foods_purchased"], overview["foods_consumed"], overview["foods_wasted"]), (2, 1, 1))

    def test_repeat_waste_is_reported_per_unit(self):
        headers = self.new_household()
        for quantity, unit in ((500, "g"), (1, "kg"), (2, "kg")):
            food = self.add_food(headers, name="Rice", quantity=quantity, unit=unit)
            self.client.post(f"/api/inventory/{food['id']}/waste", json={"quantity": quantity}, headers=headers)
        patterns = self.client.get("/api/intelligence/household-report", headers=headers).json()["patterns"]
        repeat = [pattern["detail"] for pattern in patterns if pattern["kind"] == "Repeat waste"]
        self.assertEqual(len(repeat), 1)
        self.assertIn("3 kg wasted across 2 entries", repeat[0])

    # Reminders
    def test_simultaneous_reminder_requests_do_not_crash_or_duplicate(self):
        headers = self.new_household()
        for number in range(15):
            self.add_food(headers, name=f"Food {number}")
        start = threading.Barrier(4)

        def load(_):
            start.wait()
            with TestClient(main.app, raise_server_exceptions=False) as client:
                return client.get("/api/notifications", headers=headers).status_code

        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(list(pool.map(load, range(4))), [200] * 4)
        self.assertEqual(len(self.client.get("/api/notifications", headers=headers).json()["items"]), 15)

    # Receipts
    def test_receipt_keeps_cashews_and_drops_totals(self):
        text = "Cashews 250\nTomatoes 40\nSubtotal 290\nCGST 9\nIGST 9\nTaxes 18\nCash 300\nCashback 5\nGrand Total 308"
        png = b"\x89PNG\r\n\x1a\n"
        response = self.client.post("/api/receipts/upload", files={"file": ("r.png", png, "image/png")}, data={"extracted_text": text}, headers=self.new_household())
        self.assertEqual([item["name"] for item in response.json()["suggested_items"]], ["Cashews", "Tomatoes"])

    # Accounts
    def test_registration_rejects_an_invalid_email(self):
        response = self.client.post("/api/auth/register", json={"name": "A", "email": "not-an-email", "password": "A-secure-test-password"})
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["detail"], "Enter a valid email address.")

    def login(self, email: str, password: str = "A-secure-test-password"):
        return self.client.post("/api/auth/login", json={"email": email, "password": password})

    def test_repeated_wrong_passwords_pause_sign_in_for_that_account_only(self):
        self.register("target@example.test")
        self.register("other@example.test")
        codes = [self.login("target@example.test", "wrong").status_code for _ in range(12)]
        self.assertEqual(codes, [401] * 10 + [429] * 2)
        paused = self.login(" Target@Example.test ")
        self.assertEqual(paused.status_code, 429)
        self.assertGreater(int(paused.headers["Retry-After"]), 0)
        self.assertEqual(self.login("other@example.test").status_code, 200)
        with self.sessions() as db:
            for attempt in db.scalars(main.select(main.LoginAttempt)).all():
                attempt.created_at = datetime.utcnow() - timedelta(minutes=16)
            db.commit()
        self.assertEqual(self.login("target@example.test").status_code, 200)

    def test_successful_sign_in_resets_the_wrong_password_count(self):
        self.register("cook@example.test")
        for _ in range(2):
            for _ in range(9):
                self.assertEqual(self.login("cook@example.test", "wrong").status_code, 401)
            self.assertEqual(self.login("cook@example.test").status_code, 200)

    # Households
    def test_joining_a_household_warns_before_leaving_food_behind(self):
        owner = self.new_household("owner@example.test")
        joiner = self.new_household("joiner@example.test")
        self.add_food(joiner)
        token = self.client.post("/api/household/invites", json={"email": "joiner@example.test"}, headers=owner).json()["token"]
        warned = self.client.post("/api/household/invites/accept", json={"token": token}, headers=joiner)
        self.assertEqual(warned.status_code, 409)
        self.assertEqual(warned.json()["detail"]["code"], "leaves_food_behind")
        self.assertEqual(len(self.client.get("/api/inventory", headers=joiner).json()["items"]), 1)
        joined = self.client.post("/api/household/invites/accept", json={"token": token, "leave_current_household": True}, headers=joiner)
        self.assertEqual(joined.status_code, 200, joined.text)


if __name__ == "__main__":
    unittest.main()
