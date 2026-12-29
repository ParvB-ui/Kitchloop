"""API integration checks using an isolated SQLite database."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import main

PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010804000000b51c0c020000000b4944415478da63fcff1f0003030200efa341990000000049454e44ae426082")


class ApiIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="kitchloop-api-test-")
        root = Path(self.temp.name)
        # TEST_DATABASE_URL must point at a disposable database: every table is dropped before each test.
        test_url = os.getenv("TEST_DATABASE_URL")
        self.engine = create_engine(test_url) if test_url else create_engine(f"sqlite:///{root / 'test.sqlite'}", connect_args={"check_same_thread": False})
        if test_url:
            main.Base.metadata.drop_all(self.engine)
        main.Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)
        self.original_sessions = main.SessionLocal
        main.SessionLocal = self.sessions
        self.original_upload_dir = os.environ.get("UPLOAD_DIR")
        os.environ["UPLOAD_DIR"] = str(root / "uploads")
        self.client = TestClient(main.app)

    def tearDown(self):
        self.client.close()
        main.SessionLocal = self.original_sessions
        if self.original_upload_dir is None:
            os.environ.pop("UPLOAD_DIR", None)
        else:
            os.environ["UPLOAD_DIR"] = self.original_upload_dir
        self.engine.dispose()
        self.temp.cleanup()

    def register(self, email: str, household: str = "Home") -> dict:
        response = self.client.post("/api/auth/register", json={"name": email.split("@")[0], "email": email, "password": "A-secure-test-password", "household": household})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def auth(self, token: str) -> dict:
        return {"Authorization": f"Bearer {token}"}

    def add_food(self, headers: dict, **overrides) -> dict:
        body = {"name": "Spinach", "category": "Produce", "subcategory": "Vegetables", "dietary_type": "veg", "quantity": 5, "unit": "bunch", "location": "Fridge", "freshness_days": 1, "price_inr": 100}
        body.update(overrides)
        response = self.client.post("/api/inventory", json=body, headers=headers)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_household_isolation_and_jwt_login(self):
        first = self.register("first@example.test", "First home")
        second = self.register("second@example.test", "Second home")
        first_headers = self.auth(first["access_token"])
        second_headers = self.auth(second["access_token"])
        self.add_food(first_headers)
        own = self.client.get("/api/inventory", headers=first_headers).json()["items"]
        other = self.client.get("/api/inventory", headers=second_headers).json()["items"]
        self.assertEqual(len(own), 1)
        self.assertEqual(other, [])
        self.assertEqual(len(first["access_token"].split(".")), 3)
        login = self.client.post("/api/auth/login", json={"email": "first@example.test", "password": "A-secure-test-password"})
        self.assertEqual(login.status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me", headers=self.auth(login.json()["access_token"])).json()["household"]["name"], "First home")

    def test_partial_outcome_waste_analytics_and_shopping_avoidance(self):
        account = self.register("outcomes@example.test")
        headers = self.auth(account["access_token"])
        food = self.add_food(headers)
        used = self.client.post(f"/api/inventory/{food['id']}/consume", json={"quantity": 2}, headers=headers)
        self.assertEqual(used.json()["remaining"], 3)
        wasted = self.client.post(f"/api/inventory/{food['id']}/waste", json={"quantity": 1}, headers=headers)
        self.assertEqual(wasted.json()["remaining"], 2)
        listed = self.client.post("/api/shopping-list", json={"name": "Spinach", "quantity": 1, "unit": "bunch"}, headers=headers).json()
        self.assertTrue(listed["purchase_warning"]["duplicate"])
        avoidance = self.client.post(f"/api/shopping-list/{listed['item']['id']}/avoid-purchase", headers=headers)
        self.assertEqual(avoidance.status_code, 201)
        analytics = self.client.get("/api/analytics/overview?days=30", headers=headers).json()
        self.assertEqual(analytics["consumed_quantity"], 2)
        self.assertEqual(analytics["wasted_quantity"], 1)
        self.assertEqual(analytics["avoided_purchase_count"], 1)

    def test_household_invites_and_saved_notifications(self):
        owner = self.register("owner@example.test", "Shared kitchen")
        owner_headers = self.auth(owner["access_token"])
        self.add_food(owner_headers)
        invite = self.client.post("/api/household/invites", json={"email": "member@example.test", "role": "member"}, headers=owner_headers)
        self.assertEqual(invite.status_code, 201)
        member = self.register("member@example.test", "Temporary kitchen")
        joined = self.client.post("/api/household/invites/accept", json={"token": invite.json()["token"]}, headers=self.auth(member["access_token"]))
        self.assertEqual(joined.status_code, 200)
        self.assertEqual(joined.json()["household"]["name"], "Shared kitchen")
        reminders = self.client.get("/api/notifications", headers=owner_headers).json()["items"]
        self.assertEqual(len(reminders), 1)
        notification_id = reminders[0]["id"]
        self.client.patch(f"/api/notifications/{notification_id}/read", headers=owner_headers)
        self.assertTrue(self.client.get("/api/notifications", headers=owner_headers).json()["items"][0]["read"])

    def test_receipt_requires_review_and_records_purchase(self):
        account = self.register("receipt@example.test")
        headers = self.auth(account["access_token"])
        upload = self.client.post("/api/receipts/upload", files={"file": ("receipt.png", PNG, "image/png")}, headers=headers)
        self.assertEqual(upload.status_code, 201, upload.text)
        self.assertEqual(upload.json()["status"], "manual_review")
        confirmed = self.client.post(f"/api/receipts/{upload.json()['id']}/confirm", json={"items": [{"name": "Curd", "quantity": 1, "unit": "pack", "price_inr": 45, "category": "Dairy & eggs", "subcategory": "Dairy", "dietary_type": "veg"}]}, headers=headers)
        self.assertEqual(confirmed.status_code, 201, confirmed.text)
        self.assertEqual(self.client.get("/api/purchases", headers=headers).json()["items"][0]["price_inr"], 45)


if __name__ == "__main__":
    unittest.main()
