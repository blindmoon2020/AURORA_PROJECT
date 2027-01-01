import os
import tempfile
import unittest

from aurora.core.outbox import MAX_ATTEMPTS, Outbox
from aurora.data import entitlements as en
from aurora.data.db import Database
from aurora.data.point_in_time import (LookaheadError, Observation, as_of, guard, series,
                                       value_at)


def outbox():
    db = Database(os.path.join(tempfile.mkdtemp(), "ob.db"))
    db.migrate()
    return Outbox(db)


class OutboxTests(unittest.TestCase):
    def test_a_message_is_claimed_by_exactly_one_worker(self):
        ob = outbox()
        ob.enqueue("order.submitted", {"symbol": "GLD"})
        first = ob.claim("w1")
        second = ob.claim("w2")
        self.assertEqual(len(first), 1)
        self.assertEqual(second, [])

    def test_delivery_clears_the_queue(self):
        ob = outbox()
        mid = ob.enqueue("t", {"a": 1})
        ob.claim("w1")
        ob.delivered(mid)
        self.assertEqual(ob.pending(), 0)

    def test_retries_are_bounded_and_end_in_quarantine(self):
        ob = outbox()
        mid = ob.enqueue("t", {"a": 1})
        states = [ob.failed(mid, "timeout", backoff_seconds=0) for _ in range(MAX_ATTEMPTS)]
        self.assertEqual(states[-1], "quarantined")
        self.assertEqual(len(ob.quarantined()), 1)
        self.assertEqual(ob.pending(), 0)

    def test_a_delayed_message_is_not_visible_yet(self):
        ob = outbox()
        ob.enqueue("t", {"a": 1}, delay_seconds=3600)
        self.assertEqual(ob.claim("w1"), [])
        self.assertEqual(ob.pending(), 1)

    def test_an_expired_lease_returns_the_message_to_the_pool(self):
        ob = outbox()
        ob.enqueue("t", {"a": 1})
        ob.claim("w1", lease_seconds=0)
        self.assertEqual(len(ob.claim("w2")), 1)

    def test_unknown_message_fails_loudly(self):
        with self.assertRaises(KeyError):
            outbox().failed(999, "x")


class PointInTimeTests(unittest.TestCase):
    OBS = [Observation("gdp", 100, 120, 2.0, 1), Observation("gdp", 100, 200, 2.4, 2),
           Observation("gdp", 160, 260, 1.8, 1)]

    def test_a_revision_published_later_is_invisible_earlier(self):
        self.assertEqual(value_at(self.OBS, "gdp", 150), 2.0)
        self.assertEqual(value_at(self.OBS, "gdp", 210), 2.4)

    def test_the_guard_refuses_a_leaking_dataset(self):
        with self.assertRaises(LookaheadError):
            guard(self.OBS, 150)

    def test_unknown_is_none_not_zero(self):
        self.assertIsNone(value_at(self.OBS, "cpi", 500))

    def test_series_grows_with_availability(self):
        self.assertEqual(len(series(self.OBS, "gdp", 150)), 1)
        self.assertEqual(len(series(self.OBS, "gdp", 300)), 3)


class EntitlementTests(unittest.TestCase):
    def test_a_territory_restricted_source_is_refused_elsewhere(self):
        self.assertTrue(en.require("tsetmc", "IR").source)
        with self.assertRaises(en.EntitlementError):
            en.require("tsetmc", "US")

    def test_redistribution_needs_its_own_permission(self):
        with self.assertRaises(en.EntitlementError):
            en.require("yahoo", "IR", for_redistribution=True)
        self.assertTrue(en.require("fred", "DE", for_redistribution=True).source)

    def test_an_unknown_source_is_not_silently_allowed(self):
        with self.assertRaises(en.EntitlementError):
            en.require("mystery-feed", "IR")

    def test_retention_cutoff_follows_the_licence(self):
        now = 1_800_000_000
        self.assertEqual(now - en.retention_cutoff("fred", now), 3650 * 86400)
        self.assertEqual(now - en.retention_cutoff("tsetmc", now), 1825 * 86400)

    def test_every_registered_source_publishes_its_terms(self):
        rows = en.purge_list()
        self.assertEqual(len(rows), len(en.REGISTRY))
        self.assertTrue(all(r["retention_days"] > 0 for r in rows))


if __name__ == "__main__":
    unittest.main()
