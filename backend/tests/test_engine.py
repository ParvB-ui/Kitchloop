"""Focused checks for the explainable freshness and risk baseline."""
import unittest
from datetime import date, datetime, timedelta

from pydantic import ValidationError

from app.main import FoodEvent, FoodIn, FoodItem, freshness, score_item, utcnow


def sample(**changes):
    values = dict(id=1, household_id=1, name="Spinach", category="Vegetables", quantity=1,
                  unit="bunch", location="Fridge", purchased_on=date(2026, 11, 20),
                  freshness_days=5, use_by=None, best_before=None, price_inr=20,
                  opened=False, status="active", notes="", created_at=datetime(2026, 11, 20))
    values.update(changes)
    return FoodItem(**values)


class FreshnessTests(unittest.TestCase):
    def test_window_is_an_estimate_with_explanation(self):
        result = freshness(sample(), date(2026, 11, 24))
        self.assertEqual(result["days_remaining"], 1)
        self.assertEqual(result["basis"], "estimated")
        self.assertIn("inspect", result["explanation"])

    def test_past_use_by_is_distinct_from_estimate(self):
        item = sample(use_by=date(2026, 11, 22))
        self.assertEqual(freshness(item, date(2026, 11, 24))["status"], "use_by_passed")

    def test_opened_food_gets_shorter_estimated_window(self):
        closed = freshness(sample(), date(2026, 11, 20))["days_remaining"]
        opened = freshness(sample(opened=True), date(2026, 11, 20))["days_remaining"]
        self.assertLess(opened, closed)

    def test_waste_risk_is_explainable_and_bounded(self):
        item = sample(quantity=5, purchased_on=date(2026, 11, 23))
        event = FoodEvent(id=1, household_id=1, item_id=1, event="wasted", quantity=1,
                          value_inr=20, note="", created_at=utcnow())
        result = score_item(item, [event])
        self.assertGreaterEqual(result["risk_score"], 0)
        self.assertLessEqual(result["risk_score"], 100)
        self.assertIn("there is a lot left, and you threw some away recently", result["reason"].lower())

    def test_veg_nonveg_and_egg_types_are_supported(self):
        veg = FoodIn(name="Paneer", category="Dairy & eggs", subcategory="Dairy", dietary_type="veg", quantity=200)
        meat = FoodIn(name="Chicken", category="Meat & seafood", subcategory="Poultry", dietary_type="non_veg", quantity=1)
        eggs = FoodIn(name="Eggs", category="Dairy & eggs", subcategory="Eggs", dietary_type="egg", quantity=6)
        self.assertEqual([veg.dietary_type, meat.dietary_type, eggs.dietary_type], ["veg", "non_veg", "egg"])

    def test_unknown_dietary_type_is_rejected(self):
        with self.assertRaises(ValidationError):
            FoodIn(name="Mystery", dietary_type="maybe", quantity=1)

    def test_subcategory_must_belong_to_selected_food_group(self):
        with self.assertRaises(ValidationError):
            FoodIn(name="Milk", category="Dairy & eggs", subcategory="Spices", quantity=1)


if __name__ == "__main__":
    unittest.main()
