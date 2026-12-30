"""Running-low reminders must follow a household's own rhythm and stay quiet without one."""
from __future__ import annotations

import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from app import main
import test_api

# 18:30 in the household's clock (UTC+5:30), after the evening reminder time.
EVENING = datetime(2026, 12, 30, 13, 0)


class RunningLowTests(unittest.TestCase):
    register = test_api.ApiIntegrationTests.register
    auth = test_api.ApiIntegrationTests.auth
    add_food = test_api.ApiIntegrationTests.add_food

    def setUp(self):
        test_api.ApiIntegrationTests.setUp(self)
        self.now = EVENING
        clock = patch.object(main, "utcnow", lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.headers = self.auth(self.register("cook@example.test")["access_token"])

    def tearDown(self):
        test_api.ApiIntegrationTests.tearDown(self)

    def buy(self, days_ago: int, quantity: float = 12, name: str = "Tomatoes", unit: str = "pieces"):
        bought = (main.local_today() - timedelta(days=days_ago)).isoformat()
        return self.add_food(self.headers, name=name, quantity=quantity, unit=unit, purchased_on=bought, freshness_days=10)

    def record(self, item: dict, quantity: float, action: str = "consume"):
        response = self.client.post(f"/api/inventory/{item['id']}/{action}", json={"quantity": quantity}, headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)

    def low(self) -> dict:
        response = self.client.get("/api/intelligence/running-low", headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        return {row["name"]: row for row in response.json()["items"]}

    def reminders(self) -> list:
        rows = self.client.get("/api/notifications", headers=self.headers).json()["items"]
        return [row for row in rows if row["kind"] == "running_low"]

    def test_warns_the_evening_before_even_if_nothing_was_recorded(self):
        # 12 tomatoes every 3 days is 4 a day, so the last 12 are gone after the third day.
        for days_ago in (8, 5, 2):
            self.buy(days_ago)
        row = self.low()["Tomatoes"]
        self.assertEqual((row["every_days"], row["suggested_quantity"], row["certain"]), (3, 12, False))
        self.now -= timedelta(days=1)
        self.assertEqual(self.low(), {})

    def test_uses_recorded_amounts_when_there_are_any(self):
        for days_ago in (7, 4):
            self.buy(days_ago)
        latest = self.buy(1)
        self.record(latest, 10)
        self.assertEqual(self.low()["Tomatoes"]["reason"], "2 pieces left, and you use about 4 a day.")

    def test_stays_quiet_when_recorded_use_is_slower_than_usual(self):
        for days_ago in (8, 5):
            self.buy(days_ago)
        self.record(self.buy(2), 1)
        self.assertEqual(self.low(), {})

    def test_needs_a_steady_rhythm(self):
        self.buy(5)
        self.buy(2)
        self.assertEqual(self.low(), {}, "two shops are not a habit")
        self.buy(40)
        self.assertEqual(self.low(), {}, "uneven gaps are not a habit")

    def test_forgets_food_the_household_stopped_buying(self):
        for days_ago in (16, 13, 10):
            self.buy(days_ago)
        self.assertEqual(self.low(), {})

    def test_says_so_when_the_last_of_it_was_recorded(self):
        for days_ago in (8, 5, 2):
            self.record(self.buy(days_ago), 12)
        self.assertTrue(self.low()["Tomatoes"]["certain"])

    def test_wasted_food_does_not_count_as_needed(self):
        for days_ago in (8, 5):
            item = self.buy(days_ago)
            self.record(item, 6)
            self.record(item, 6, "waste")
        self.buy(2)
        # Only 2 a day are eaten, so the newest 12 still cover tomorrow.
        self.assertEqual(self.low(), {})

    def test_still_having_some_pauses_the_question(self):
        for days_ago in (8, 5, 2):
            self.buy(days_ago)
        response = self.client.post("/api/intelligence/running-low/still-have", json={"name": "tomato"}, headers=self.headers)
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(self.low(), {})
        self.now += timedelta(days=2)
        self.assertIn("Tomatoes", self.low())

    def test_one_evening_reminder_covers_everything_and_skips_listed_food(self):
        for days_ago in (8, 5, 2):
            self.buy(days_ago)
            self.buy(days_ago, 2, "Milk", "L")
        self.now = EVENING - timedelta(hours=3)
        self.assertEqual(self.reminders(), [], "too early in the day")
        self.now = EVENING
        self.assertEqual([row["message"] for row in self.reminders()], ["You may not have enough Milk and Tomatoes for tomorrow."])
        self.client.post("/api/shopping-list", json={"name": "Milk", "quantity": 2, "unit": "L"}, headers=self.headers)
        self.assertEqual([row["message"] for row in self.reminders()], ["You may not have enough Tomatoes for tomorrow."])
        self.assertTrue(self.low()["Milk"]["on_list"])

    def test_households_do_not_share_habits(self):
        for days_ago in (8, 5, 2):
            self.buy(days_ago)
        self.headers = self.auth(self.register("other@example.test")["access_token"])
        self.assertEqual(self.low(), {})


if __name__ == "__main__":
    unittest.main()
