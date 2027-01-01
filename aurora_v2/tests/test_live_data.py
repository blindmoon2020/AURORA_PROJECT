import time
import unittest
from unittest import mock

from aurora.data import live
from aurora.web import app as web

FAKE = live.Quote(symbol="SPY", price=500.0, currency="USD", as_of=int(time.time()),
                  fetched_at=int(time.time()), source="fake", previous_close=490.0)


class LiveDataTests(unittest.TestCase):
    def setUp(self):
        live.clear_cache()

    def tearDown(self):
        live.clear_cache()

    def test_a_quote_carries_source_and_timestamp(self):
        with mock.patch.object(live, "PROVIDERS", (("fake", lambda s: FAKE),)):
            q = live.quote("SPY")
        self.assertEqual(q.source, "fake")
        self.assertGreater(q.as_of, 0)
        self.assertAlmostEqual(q.change_pct, 2.0408, places=3)

    def test_the_second_provider_is_used_when_the_first_fails(self):
        def broken(symbol):
            raise live.LiveDataError("down")
        with mock.patch.object(live, "PROVIDERS", (("broken", broken), ("fake", lambda s: FAKE))):
            self.assertEqual(live.quote("SPY").source, "fake")

    def test_every_provider_failing_raises_instead_of_inventing_a_price(self):
        def broken(symbol):
            raise live.LiveDataError("down")
        with mock.patch.object(live, "PROVIDERS", (("broken", broken),)):
            with self.assertRaises(live.LiveDataError):
                live.quote("SPY")

    def test_the_cache_stops_a_page_from_hammering_the_provider(self):
        calls = []

        def counting(symbol):
            calls.append(symbol)
            return FAKE
        with mock.patch.object(live, "PROVIDERS", (("fake", counting),)):
            live.quote("SPY")
            live.quote("SPY")
        self.assertEqual(len(calls), 1)

    def test_a_failed_symbol_is_null_in_a_batch_never_a_zero(self):
        def picky(symbol):
            if symbol == "BAD":
                raise live.LiveDataError("no such symbol")
            return FAKE
        with mock.patch.object(live, "PROVIDERS", (("fake", picky),)):
            out = live.quotes(["SPY", "BAD"])
        self.assertIsNotNone(out["SPY"])
        self.assertIsNone(out["BAD"])

    def test_an_empty_symbol_is_refused(self):
        with self.assertRaises(ValueError):
            live.quote("   ")


class LiveRouteTests(unittest.TestCase):
    def setUp(self):
        live.clear_cache()

    def test_live_quotes_is_public_and_labelled(self):
        with mock.patch.object(live, "PROVIDERS", (("fake", lambda s: FAKE),)):
            res = web.handle("GET", "/api/live/quotes?symbols=SPY")
        self.assertEqual(res.status, 200)
        self.assertIn("quotes", res.body)
        self.assertIn("منبع", res.body)

    def test_a_query_string_does_not_turn_a_public_route_private(self):
        """The auth gate compared the raw path, so ?symbols=… was treated as private."""
        with mock.patch.object(live, "PROVIDERS", (("fake", lambda s: FAKE),)):
            self.assertEqual(web.handle("GET", "/api/live/quotes?symbols=SPY").status, 200)
            self.assertEqual(web.handle("GET", "/api/assessment?lang=fa").status, 200)

    def test_the_live_board_page_renders(self):
        res = web.handle("GET", "/live")
        self.assertEqual(res.status, 200)
        self.assertIn("داده زنده", res.body)

    def test_a_provider_outage_is_a_502_not_an_empty_200(self):
        # series() reads the provider directly, so the outage is simulated at the transport
        with mock.patch.object(live, "_get", side_effect=live.LiveDataError("down")):
            res = web.handle("GET", "/api/live/series?symbol=SPY&days=5")
        self.assertEqual(res.status, 502)


if __name__ == "__main__":
    unittest.main()


class DiagnoseTests(unittest.TestCase):
    def test_diagnose_reports_each_provider_separately(self):
        def good(symbol):
            return FAKE

        def bad(symbol):
            raise live.LiveDataError("blocked")
        with mock.patch.object(live, "PROVIDERS", (("bad", bad), ("good", good))):
            out = live.diagnose("SPY")
        self.assertEqual(out["working"], ["good"])
        self.assertFalse(out["providers"][0]["ok"])
        self.assertIn("blocked", out["providers"][0]["error"])

    def test_diagnose_never_raises_even_when_everything_breaks(self):
        def boom(symbol):
            raise RuntimeError("unexpected")
        with mock.patch.object(live, "PROVIDERS", (("boom", boom),)):
            self.assertEqual(live.diagnose("SPY")["working"], [])

    def test_crypto_and_fx_have_dedicated_providers_in_the_chain(self):
        names = [name for name, _ in live.PROVIDERS]
        self.assertIn("coingecko", names)
        self.assertIn("open.er-api", names)


class FallbackProviderTests(unittest.TestCase):
    """The deployed site returned null for equities because the datacenter IP is refused by the
    first provider. These tests pin the shape of the fallback answer, not the network."""

    def test_cnbc_payload_is_parsed(self):
        payload = ('{"FormattedQuoteResult":{"FormattedQuote":[{"currency":"USD",'
                   '"previous_day_closing":"100.0","ExtendedMktQuote":{"last":"110.5"}}]}}')
        with mock.patch.object(live, "_get", return_value=payload):
            q = live._cnbc("SPY")
        self.assertAlmostEqual(q.price, 110.5)
        self.assertAlmostEqual(q.previous_close, 100.0)
        self.assertEqual(q.source, "cnbc")

    def test_cnbc_without_a_price_is_an_error_not_a_zero(self):
        payload = '{"FormattedQuoteResult":{"FormattedQuote":[{"last":"N/A"}]}}'
        with mock.patch.object(live, "_get", return_value=payload):
            with self.assertRaises(live.LiveDataError):
                live._cnbc("SPY")

    def test_a_dollar_sign_or_comma_does_not_break_the_number(self):
        payload = ('{"FormattedQuoteResult":{"FormattedQuote":[{"ExtendedMktQuote":'
                   '{"last":"1,234.50"}}]}}')
        with mock.patch.object(live, "_get", return_value=payload):
            self.assertAlmostEqual(live._cnbc("SPY").price, 1234.5)


class DiagnoseRouteTests(unittest.TestCase):
    def test_diagnose_is_public_because_the_watch_workflow_has_no_session(self):
        def good(symbol):
            return FAKE
        with mock.patch.object(live, "PROVIDERS", (("good", good),)):
            res = web.handle("GET", "/api/live/diagnose?symbol=SPY")
        self.assertEqual(res.status, 200)
        self.assertIn("providers", res.body)
