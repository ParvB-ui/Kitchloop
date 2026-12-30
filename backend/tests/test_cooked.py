"""Cooking a dish must take the right food, all at once or not at all."""
from __future__ import annotations

import unittest

from app import main
import test_api

BHURJI = "Spinach & paneer bhurji"


class CookedTests(unittest.TestCase):
    register = test_api.ApiIntegrationTests.register
    auth = test_api.ApiIntegrationTests.auth
    add_food = test_api.ApiIntegrationTests.add_food
    tearDown = test_api.ApiIntegrationTests.tearDown

    def setUp(self):
        test_api.ApiIntegrationTests.setUp(self)
        self.headers = self.auth(self.register("cook@example.test")["access_token"])

    def have(self, name: str, quantity: float, unit: str, **more) -> dict:
        return self.add_food(self.headers, name=name, quantity=quantity, unit=unit, **more)

    def kitchen(self) -> dict:
        items = self.client.get("/api/inventory", headers=self.headers).json()["items"]
        return {item["id"]: item for item in items}

    def cook(self, used: list[tuple], status: int = 201, recipe: str = BHURJI, headers: dict | None = None, **more) -> dict:
        body = {"recipe": recipe, "used": [dict(zip(("name", "quantity", "unit"), line)) for line in used], **more}
        response = self.client.post("/api/recipes/cooked", json=body, headers=headers or self.headers)
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    def amounts(self, recipe: str = BHURJI) -> dict:
        response = self.client.get("/api/recipes/amounts", params={"name": recipe}, headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_every_recipe_has_an_amount_for_every_ingredient(self):
        self.assertEqual({r["name"]: set(r["ingredients"]) for r in main.RECIPES}, {name: set(foods) for name, foods in main.PER_PERSON.items()})

    def test_recipes_are_complete_and_fit_the_filters(self):
        self.assertEqual(len({r["name"] for r in main.RECIPES}), len(main.RECIPES))
        for recipe in main.RECIPES:
            with self.subTest(recipe["name"]):
                self.assertIn(recipe["meal"], {"Breakfast", "Lunch", "Dinner"})
                self.assertLessEqual(recipe["time_minutes"], 45)
                keys = {main.cooking_key(n) for n in recipe["ingredients"]}
                self.assertEqual(len(keys), len(recipe["ingredients"]))
                expected = "non_veg" if keys & {"chicken breast", "fish"} else "egg" if "egg" in keys else "veg"
                self.assertEqual(recipe["dietary_type"], expected)
                self.assertTrue(all(amounts and min(amounts.values()) > 0 for amounts in main.PER_PERSON[recipe["name"]].values()))

    def test_everyday_names_count_for_a_recipe(self):
        for name, unit in (("Milk", "L"), ("Rolled oats", "g"), ("Apple", "pieces")):
            self.have(name, 1, unit)
        found = self.client.post("/api/recipes/recommend", headers=self.headers).json()["recipes"]
        self.assertEqual(next(r for r in found if r["name"] == "Apple porridge")["missing"], [])
        self.assertEqual({f["name"]: f["per_person"] for f in self.amounts("Apple porridge")["foods"]}, {"Whole milk": .25, "Oats": 50, "Apples": .5})
        self.cook([("Whole milk", .5, "L")], recipe="Apple porridge")
        self.assertIn(.5, [i["quantity"] for i in self.kitchen().values()])

    def test_leaving_out_a_food_covers_its_other_names(self):
        found = self.client.post("/api/recipes/recommend?exclude=yogurt&exclude=salmon", headers=self.headers).json()["recipes"]
        self.assertFalse([r["name"] for r in found if {"Curd", "Fish"} & set(r["ingredients"])])

    def test_amounts_use_the_units_in_the_kitchen(self):
        self.have("Paneer", 0.5, "kg")
        self.have("tomato", 5, "pieces")
        self.have("Baby spinach", 1, "pack")
        found = self.amounts()
        self.assertEqual({f["name"]: (f["unit"], f["on_hand"], f["per_person"]) for f in found["foods"]},
                         {"Paneer": ("kg", .5, .1), "Tomatoes": ("pieces", 5, 1), "Baby spinach": ("pack", 1, None)})
        self.assertEqual(found["missing"], ["Coriander"])

    def test_takes_the_food_that_goes_first_and_converts_units(self):
        later = self.have("Paneer", 1, "kg", freshness_days=9, price_inr=400)
        sooner = self.have("Paneer", 200, "g", freshness_days=2, price_inr=90)
        self.cook([("Paneer", 300, "g")])
        left = self.kitchen()
        self.assertNotIn(sooner["id"], left)
        self.assertEqual((left[later["id"]]["quantity"], left[later["id"]]["price_inr"]), (.9, 360))
        history = self.client.get(f"/api/inventory/{later['id']}/history", headers=self.headers).json()["events"]
        self.assertEqual([(e["event"], e["quantity"], e["note"]) for e in history], [("consumed", .1, f"Cooked {BHURJI}")])

    def test_one_wrong_amount_changes_nothing(self):
        self.have("Tomatoes", 4, "pieces")
        self.have("Paneer", 100, "g")
        before = self.kitchen()
        error = self.cook([("Tomatoes", 2, "pieces"), ("Paneer", 200, "g")], status=422, leftover_portions=2)
        self.assertIn("Only 100 g of Paneer", error["detail"])
        self.assertEqual(self.kitchen(), before)

    def test_leftovers_are_saved_without_counting_as_shopping(self):
        self.have("Tomatoes", 4, "pieces")
        saved = self.cook([("Tomatoes", 2, "pieces")], leftover_portions=2)["leftovers"]
        self.assertEqual((saved["name"], saved["quantity"], saved["unit"], saved["subcategory"], saved["price_inr"]), (BHURJI, 2, "portions", "Leftovers", 0))
        self.assertIn(saved["id"], self.kitchen())
        bought = self.client.get("/api/purchases", headers=self.headers).json()["items"]
        self.assertEqual([row["name"] for row in bought], ["Tomatoes"])

    def test_refuses_what_does_not_belong(self):
        self.have("Tomatoes", 4, "pieces")
        self.have("Rice", 1, "kg")
        self.cook([("Rice", 1, "kg")], status=422)
        self.cook([("Tomatoes", 1, "pieces"), ("tomato", 1, "pieces")], status=422)
        self.cook([("Tomatoes", 1, "kg")], status=422)
        self.cook([], status=422)
        self.cook([("Tomatoes", 1, "pieces")], status=404, recipe="Mystery stew")
        self.assertEqual(sorted(i["quantity"] for i in self.kitchen().values()), [1, 4])

    def test_never_touches_unsafe_food_or_another_household(self):
        self.have("Tomatoes", 4, "pieces", use_by="2020-01-01")
        self.assertIn("Tomatoes", self.amounts()["missing"])
        self.cook([("Tomatoes", 1, "pieces")], status=422)
        stranger = self.auth(self.register("other@example.test")["access_token"])
        self.have("Paneer", 200, "g")
        self.cook([("Paneer", 50, "g")], status=422, headers=stranger)

    def undo(self, undo: dict, status: int = 200, headers: dict | None = None):
        response = self.client.post("/api/recipes/cooked/undo", json=undo, headers=headers or self.headers)
        self.assertEqual(response.status_code, status, response.text)

    def test_undo_puts_everything_back_once(self):
        self.have("Paneer", 200, "g", price_inr=90)
        self.have("Tomatoes", 3, "pieces", price_inr=30)
        before = self.kitchen()
        undo = self.cook([("Paneer", 200, "g"), ("Tomatoes", 1, "pieces")], leftover_portions=2)["undo"]
        self.assertNotEqual(self.kitchen().keys(), before.keys())
        stranger = self.auth(self.register("stranger@example.test")["access_token"])
        self.undo(undo, 409, stranger)
        self.undo(undo)
        self.assertEqual(self.kitchen(), before)
        self.undo(undo, 409)
        self.assertEqual(self.kitchen(), before)

    def test_undo_changes_nothing_once_the_food_has_moved_on(self):
        self.have("Paneer", 200, "g")
        first = self.cook([("Paneer", 50, "g")], leftover_portions=2)
        eaten = self.client.post(f"/api/inventory/{first['leftovers']['id']}/consume", json={"quantity": 1}, headers=self.headers)
        self.assertEqual(eaten.status_code, 200)
        self.undo(first["undo"], 409)
        second = self.cook([("Paneer", 50, "g")])
        with main.SessionLocal() as db:
            db.execute(main.update(main.FoodEvent).values(created_at=main.utcnow() - main.UNDO_WITHIN))
            db.commit()
        self.undo(second["undo"], 409)
        self.assertEqual([i["quantity"] for i in self.kitchen().values() if i["name"] == "Paneer"], [100])


if __name__ == "__main__":
    unittest.main()
