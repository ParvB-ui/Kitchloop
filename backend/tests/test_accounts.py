"""Password resets and the limits on sign-ups and reset requests."""
from __future__ import annotations

import os
import unittest
from datetime import timedelta
from unittest import mock

from app import main
import test_api

NEW = "a-brand-new-password"
MAIL = {"SMTP_HOST": "mail.example.test", "MAIL_FROM": "kitchen@example.test"}


class AccountTests(unittest.TestCase):
    register = test_api.ApiIntegrationTests.register
    auth = test_api.ApiIntegrationTests.auth
    setUp = test_api.ApiIntegrationTests.setUp
    tearDown = test_api.ApiIntegrationTests.tearDown

    def forgot(self, email: str, status: int = 202) -> str | None:
        """Ask for a reset and return the token from the email, if one was sent."""
        with mock.patch.dict(os.environ, MAIL), mock.patch.object(main, "send_reset_email") as send:
            response = self.client.post("/api/auth/forgot-password", json={"email": email})
        self.assertEqual(response.status_code, status, response.text)
        return send.call_args.args[2].split("#reset=")[1] if send.called else None

    def reset(self, token: str, status: int = 200, password: str = NEW):
        response = self.client.post("/api/auth/reset-password", json={"token": token, "password": password})
        self.assertEqual(response.status_code, status, response.text)

    def login(self, password: str) -> int:
        return self.client.post("/api/auth/login", json={"email": "cook@example.test", "password": password}).status_code

    def test_reset_changes_the_password_once_and_ends_old_sessions(self):
        old = self.auth(self.register("cook@example.test")["access_token"])
        first, second = self.forgot("Cook@Example.test"), self.forgot("cook@example.test")
        self.reset(first, 422, "short")
        self.reset(first)
        self.assertEqual([self.login("A-secure-test-password"), self.login(NEW)], [401, 200])
        self.assertEqual(self.client.get("/api/auth/me", headers=old).status_code, 401)
        self.reset(first, 400)
        self.reset(second, 400)

    def test_changed_or_old_links_do_not_work(self):
        self.register("cook@example.test")
        self.register("other@example.test")
        token = self.forgot("cook@example.test")
        user, expires, signature = token.split(".")
        for wrong in (f"{int(user) + 1}.{expires}.{signature}", f"{user}.{int(expires) + 60}.{signature}", f"{user}.{expires}.{'0' * 64}", "x" * 40, f"{user}.{expires}.é{'0' * 30}"):
            self.reset(wrong, 400)
        with mock.patch.object(main.time, "time", return_value=int(expires) + 1):
            self.reset(token, 400)
        self.assertEqual(self.login("A-secure-test-password"), 200)

    def test_the_reply_does_not_reveal_who_has_an_account(self):
        self.register("cook@example.test")
        replies = []
        for email in ("cook@example.test", "nobody@example.test"):
            with mock.patch.dict(os.environ, MAIL), mock.patch.object(main, "send_reset_email"):
                replies.append(self.client.post("/api/auth/forgot-password", json={"email": email}).json())
        self.assertEqual(*replies)
        self.assertIsNone(self.forgot("nobody@example.test"))

    def test_production_says_so_when_email_is_not_set_up(self):
        with mock.patch.object(main, "APP_ENV", "production"):
            response = self.client.post("/api/auth/forgot-password", json={"email": "cook@example.test"})
        self.assertEqual(response.status_code, 503)

    def test_reset_requests_for_one_email_are_limited(self):
        self.register("cook@example.test")
        for _ in range(main.MAX_RESETS):
            self.forgot("cook@example.test")
        self.forgot("cook@example.test", 429)
        self.assertEqual(self.login("A-secure-test-password"), 200)

    def test_the_email_goes_out_encrypted_and_a_failure_is_not_shown(self):
        with mock.patch.dict(os.environ, {**MAIL, "SMTP_USER": "u", "SMTP_PASSWORD": "p"}), mock.patch.object(main.smtplib, "SMTP") as smtp:
            server = smtp.return_value.__enter__.return_value
            main.send_reset_email("cook@example.test", "Cook", "http://example.test/#reset=1")
            self.assertEqual([call[0] for call in server.method_calls], ["starttls", "login", "send_message"])
            self.assertIn("http://example.test/#reset=1", server.send_message.call_args.args[0].get_content())
            smtp.side_effect = OSError("down")
            main.send_reset_email("cook@example.test", "Cook", "link")

    def sign_up(self, number: int, address: str) -> int:
        body = {"name": "A", "email": f"p{number}@example.test", "password": "A-secure-test-password"}
        return self.client.post("/api/auth/register", json=body, headers={"X-Real-IP": address, "X-Forwarded-For": f"10.0.0.{number}"}).status_code

    def test_sign_ups_are_limited_for_each_visitor(self):
        with mock.patch.object(main, "CLIENT_IP_HEADER", "x-real-ip"), mock.patch.object(main, "MAX_SIGNUPS", 2):
            self.assertEqual([self.sign_up(n, "203.0.113.1") for n in range(3)], [201, 201, 429])
            self.assertEqual(self.sign_up(9, "203.0.113.2"), 201)
            with main.SessionLocal() as db:
                db.execute(main.update(main.LoginAttempt).values(created_at=main.utcnow() - timedelta(minutes=61)))
                db.commit()
            self.assertEqual(self.sign_up(10, "203.0.113.1"), 201)

    def test_a_visitor_cannot_choose_their_own_address(self):
        with mock.patch.object(main, "CLIENT_IP_HEADER", ""), mock.patch.object(main, "MAX_SIGNUPS", 1):
            self.assertEqual([self.sign_up(n, f"203.0.113.{n}") for n in range(2)], [201, 429])


if __name__ == "__main__":
    unittest.main()
