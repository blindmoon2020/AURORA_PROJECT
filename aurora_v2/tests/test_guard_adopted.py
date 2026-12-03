import unittest

from aurora.execution import guard


class GuardTests(unittest.TestCase):
    def test_a_target_over_the_per_name_cap_is_refused_not_shrunk(self):
        r = guard.tickets({"SPY": 0.30}, {"SPY": 600.0}, 1e9, "d1", 1000)
        self.assertEqual(r.tickets, [])
        self.assertTrue(any("سقف تک‌نام" in why for _, why in r.refused))

    def test_a_target_without_a_price_never_becomes_a_ticket(self):
        r = guard.tickets({"GLD": 0.10}, {}, 1e9, "d1", 1000)
        self.assertEqual(r.tickets, [])
        self.assertIn("قیمت", r.refused[0][1])

    def test_units_follow_the_weight_and_the_price(self):
        r = guard.tickets({"GLD": 0.10}, {"GLD": 250.0}, 1_000_000.0, "d1", 1000)
        self.assertAlmostEqual(r.tickets[0].units, 400.0)
        self.assertEqual(r.tickets[0].side, "buy")

    def test_a_short_target_is_a_sell_with_a_buffer_below_price(self):
        r = guard.tickets({"GLD": -0.10}, {"GLD": 250.0}, 1_000_000.0, "d1", 1000,
                          limit_buffer_bps=20)
        self.assertEqual(r.tickets[0].side, "sell")
        self.assertLess(r.tickets[0].limit_price, 250.0)

    def test_gross_above_the_book_ceiling_stops_every_ticket(self):
        # twelve names at 10% each is 120% gross, above the 100% ceiling
        names = ("GLD", "AGG", "VT", "EEM", "DBC", "TLT",
                 "IEF", "SHY", "VNQ", "UUP", "EWJ", "EWU")
        r = guard.tickets({s: 0.10 for s in names}, {s: 100.0 for s in names},
                          1e6, "d1", 1000)
        self.assertEqual(r.tickets, [])
        self.assertTrue(any("__book__" == s for s, _ in r.refused))

    def test_tickets_expire(self):
        r = guard.tickets({"GLD": 0.05}, {"GLD": 250.0}, 1e6, "d1", 1000, ttl_seconds=60)
        self.assertEqual(r.tickets[0].expires_ts, 1060)
        self.assertEqual(r.tickets[0].decision_id, "d1")


if __name__ == "__main__":
    unittest.main()
