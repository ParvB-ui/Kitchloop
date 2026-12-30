"""Receipt lines must keep the amount bought, and stay untouched when the amount is unclear."""
from __future__ import annotations

import unittest

import test_api


class ReceiptAmountTests(unittest.TestCase):
    register = test_api.ApiIntegrationTests.register
    auth = test_api.ApiIntegrationTests.auth
    tearDown = test_api.ApiIntegrationTests.tearDown

    def setUp(self):
        test_api.ApiIntegrationTests.setUp(self)
        self.headers = self.auth(self.register("cook@example.test")["access_token"])

    def read(self, text: str) -> list[tuple]:
        response = self.client.post("/api/receipts/upload", data={"extracted_text": text}, headers=self.headers)
        self.assertEqual(response.status_code, 201, response.text)
        return [(i["name"], i["quantity"], i["unit"], i["price_inr"]) for i in response.json()["suggested_items"]]

    def check(self, cases: dict):
        for line, expected in cases.items():
            with self.subTest(line):
                self.assertEqual(self.read(line), [expected])

    def test_reads_sizes(self):
        self.check({
            "Tomatoes 1 kg 60.00": ("Tomatoes", 1, "kg", 60),
            "Milk 1L 72.00": ("Milk", 1, "L", 72),
            "Eggs 6 pieces ₹54": ("Eggs", 6, "pieces", 54),
            "Eggs 1 dozen 96": ("Eggs", 12, "pieces", 96),
            "PANEER 200GM 90.00": ("PANEER", 200, "g", 90),
            "500g Paneer 180": ("Paneer", 500, "g", 180),
            "Toned Milk 500ml Pouch 28": ("Toned Milk Pouch", 500, "ml", 28),
            "Onions 1,5 kg 45": ("Onions", 1.5, "kg", 45),
            "Bread 1 pkt 45": ("Bread", 1, "pack", 45),
        })

    def test_leaves_out_addresses_dates_and_payments(self):
        text = "12 Lake Road, Pune 411001\nDate 30/12/2026 Till 3\nBill No 4471 30/12/26 18:42\nDates 200g 90.00\nCardamom 50g 120.00\nTOMATO LOCAL ©.500KG 18.00\nTotal 228.00\nCard 228.00"
        self.assertEqual(self.read(text), [("Dates", 200, "g", 90), ("Cardamom", 50, "g", 120), ("TOMATO LOCAL", .5, "kg", 18)])

    def test_multiplies_repeated_packs(self):
        self.check({
            "Milk 500ml x 2 56.00": ("Milk", 1000, "ml", 56),
            "2 x Milk 500ml 56.00": ("Milk", 1000, "ml", 56),
            "Juice 4 x 200ml 80": ("Juice", 800, "ml", 80),
            "Bread x2 90": ("Bread", 2, "pieces", 90),
            "Coconut 3 120": ("Coconut", 3, "pieces", 120),
        })

    def test_tells_the_rate_from_the_amount(self):
        self.check({
            "Tomatoes 1.5 kg @ 40.00 60.00": ("Tomatoes", 1.5, "kg", 60),
            "Tomatoes 1.250 kg x 48.00 60.00": ("Tomatoes", 1.25, "kg", 60),
            "Tomatoes 1.250 48.00 60.00": ("Tomatoes", 1.25, "kg", 60),
            "Milk 500ml 2 28.00 56.00": ("Milk", 1000, "ml", 56),
            "Milk 1 L 72.00 72.00": ("Milk", 1, "L", 72),
            "Coconut 2 Rs.30 60": ("Coconut", 2, "pieces", 60),
        })

    def test_joins_a_name_to_the_weight_printed_under_it(self):
        self.assertEqual(self.read("GREEN GROCER\nBananas\n0.850 kg x 60.00 51.00\nMilk 72\nTotal 123.00"),
                         [("Bananas", .85, "kg", 51), ("Milk", 1, "pieces", 72)])

    def test_leaves_unclear_lines_alone(self):
        self.check({
            "Cashews 250": ("Cashews", 1, "pieces", 250),
            "Trail mix 45 45": ("Trail mix", 1, "pieces", 45),
            "Vitamin B12 90": ("Vitamin B12", 1, "pieces", 90),
            "7UP 40": ("7UP", 1, "pieces", 40),
            "Ginger 0 kg 20": ("Ginger 0 kg", 1, "pieces", 20),
            "Egg box 6 60": ("Egg box", 6, "pieces", 60),
            "Mix 99 45": ("Mix 99", 1, "pieces", 45),
        })
        self.assertEqual(self.read("1.250 kg x 48.00 60.00"), [], "an amount without a name is not a food")


if __name__ == "__main__":
    unittest.main()
