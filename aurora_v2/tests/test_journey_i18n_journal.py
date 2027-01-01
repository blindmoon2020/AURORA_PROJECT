import io
import json
import os
import tempfile
import unittest
import zipfile

from aurora.data.db import Database
from aurora.data.journal_store import JournalStore, to_xlsx
from aurora.saas.auth_store import AuthStore
from aurora.web import app as web
from aurora.web import i18n_pack, journey_page

PASSWORD = "Str0ng-pass-2026"


class I18nPackTests(unittest.TestCase):
    def test_eleven_languages_are_present(self):
        self.assertEqual(len(i18n_pack.STRANGS) if hasattr(i18n_pack, "STRANGS")
                         else len(i18n_pack.STRINGS), 11)

    def test_every_language_defines_every_key(self):
        base = set(i18n_pack.STRINGS[i18n_pack.DEFAULT])
        for code, pack in i18n_pack.STRINGS.items():
            self.assertEqual(set(pack), base, f"{code} is missing keys")

    def test_no_translation_is_left_empty_or_equal_to_the_key(self):
        for code, pack in i18n_pack.STRINGS.items():
            for key, value in pack.items():
                self.assertTrue(str(value).strip(), f"{code}.{key} is empty")
                self.assertNotEqual(value, key, f"{code}.{key} was never translated")

    def test_direction_matches_the_language(self):
        self.assertEqual(i18n_pack.LANGS["fa"]["dir"], "rtl")
        self.assertEqual(i18n_pack.LANGS["ar"]["dir"], "rtl")
        self.assertEqual(i18n_pack.LANGS["ja"]["dir"], "ltr")

    def test_the_generated_browser_file_carries_the_translations(self):
        text = (journey_page.__file__.rsplit("/aurora/", 1)[0] + "/site/i18n-11.js")
        content = open(text, encoding="utf-8").read()
        self.assertIn("AURORA_I18N", content)
        self.assertIn("ログイン", content)          # a real Japanese string, not a key
        self.assertIn("data-i18n", content)

    def test_the_page_tags_its_labels_for_translation(self):
        html = journey_page.render()
        self.assertGreater(html.count("data-i18n"), 25)
        self.assertIn("/i18n-11.js", html)
        self.assertIn('id="currency"', html)


class FxTests(unittest.TestCase):
    def test_the_currency_picker_covers_the_languages_and_crypto(self):
        from aurora.data import fx
        codes = {row["code"] for row in fx.table_for_ui()["currencies"]}
        for code in ("IRR", "USD", "EUR", "AED", "SAR", "RUB", "TRY", "CNY", "JPY",
                     "CHF", "KWD", "USDT", "USDC", "BTC"):
            self.assertIn(code, codes)

    def test_an_unknown_currency_is_refused(self):
        from aurora.data import fx
        with self.assertRaises(KeyError):
            fx.to_usd(10, "XYZ")


class JournalTests(unittest.TestCase):
    def setUp(self):
        db = Database(os.path.join(tempfile.mkdtemp(), "jr.db"))
        db.migrate()
        self.store = JournalStore(db)

    def test_a_trade_is_stored_and_valued(self):
        row = self.store.add("u1", {"symbol": "gld", "side": "buy", "units": 10,
                                    "entry_price": 320, "fees": 2})
        self.assertEqual(row["symbol"], "GLD")
        self.assertIsNone(row["pnl"])
        closed = self.store.close("u1", row["id"], 330)
        self.assertAlmostEqual(closed["pnl"], 98.0)

    def test_a_short_trade_profits_when_price_falls(self):
        row = self.store.add("u1", {"symbol": "SPY", "side": "sell", "units": 2,
                                    "entry_price": 700})
        self.assertAlmostEqual(self.store.close("u1", row["id"], 690)["pnl"], 20.0)

    def test_bad_input_is_refused_with_a_reason(self):
        for bad in ({"symbol": "", "side": "buy", "units": 1, "entry_price": 1},
                    {"symbol": "X", "side": "hold", "units": 1, "entry_price": 1},
                    {"symbol": "X", "side": "buy", "units": -1, "entry_price": 1}):
            with self.assertRaises(ValueError):
                self.store.add("u1", bad)

    def test_one_user_cannot_read_another_users_journal(self):
        row = self.store.add("u1", {"symbol": "GLD", "side": "buy", "units": 1,
                                    "entry_price": 300})
        with self.assertRaises(KeyError):
            self.store.get("u2", row["id"])
        self.assertEqual(self.store.list("u2"), [])

    def test_summary_counts_wins_and_losses(self):
        a = self.store.add("u1", {"symbol": "A", "side": "buy", "units": 1, "entry_price": 100})
        b = self.store.add("u1", {"symbol": "B", "side": "buy", "units": 1, "entry_price": 100})
        self.store.close("u1", a["id"], 110)
        self.store.close("u1", b["id"], 95)
        summary = self.store.summary("u1")
        self.assertEqual(summary["closed"], 2)
        self.assertEqual(summary["wins"], 1)
        self.assertAlmostEqual(summary["win_rate"], 0.5)
        self.assertAlmostEqual(summary["net_pnl"], 5.0)

    def test_the_export_is_a_real_xlsx_not_a_renamed_csv(self):
        self.store.add("u1", {"symbol": "GLD", "side": "buy", "units": 1, "entry_price": 300})
        data = to_xlsx(self.store.list("u1"))
        self.assertTrue(data.startswith(b"PK"))
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = zf.namelist()
            self.assertIn("xl/workbook.xml", names)
            sheet = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
        self.assertIn("GLD", sheet)
        self.assertIn("symbol", sheet)


class JournalRouteTests(unittest.TestCase):
    def setUp(self):
        db = Database(os.path.join(tempfile.mkdtemp(), "jroute.db"))
        db.migrate()
        self.auth = AuthStore(db)
        self.auth.register("trader", PASSWORD)
        self.token = self.auth.login("trader", PASSWORD)
        self.headers = {"authorization": f"Bearer {self.token}"}

    def test_journal_needs_a_session(self):
        self.assertEqual(web.handle("GET", "/api/journal", auth=self.auth).status, 401)

    def test_add_then_list_over_the_router(self):
        res = web.handle("POST", "/api/journal",
                         json.dumps({"symbol": "GLD", "side": "buy", "units": 3,
                                     "entry_price": 300}), auth=self.auth, headers=self.headers)
        self.assertEqual(res.status, 201)
        listing = web.handle("GET", "/api/journal", auth=self.auth, headers=self.headers)
        self.assertEqual(json.loads(listing.body)["summary"]["trades"], 1)

    def test_export_returns_binary_xlsx_bytes(self):
        web.handle("POST", "/api/journal",
                   json.dumps({"symbol": "SPY", "side": "buy", "units": 1,
                               "entry_price": 700}), auth=self.auth, headers=self.headers)
        res = web.handle("GET", "/api/journal/export.xlsx", auth=self.auth, headers=self.headers)
        self.assertEqual(res.status, 200)
        self.assertTrue((res.raw or b"").startswith(b"PK"))
        self.assertIn("spreadsheetml", res.headers.get("Content-Type", ""))

    def test_delete_removes_only_the_owners_trade(self):
        created = json.loads(web.handle("POST", "/api/journal",
                                        json.dumps({"symbol": "A", "side": "buy", "units": 1,
                                                    "entry_price": 10}),
                                        auth=self.auth, headers=self.headers).body)
        res = web.handle("DELETE", f"/api/journal/{created['id']}", auth=self.auth,
                         headers=self.headers)
        self.assertEqual(res.status, 200)
        listing = json.loads(web.handle("GET", "/api/journal", auth=self.auth,
                                        headers=self.headers).body)
        self.assertEqual(listing["trades"], [])


class JourneyRouteTests(unittest.TestCase):
    def test_the_journey_page_is_public(self):
        res = web.handle("GET", "/journey")
        self.assertEqual(res.status, 200)
        self.assertIn("data-i18n", res.body)

    def test_the_browser_translation_file_is_served(self):
        res = web.handle("GET", "/i18n-11.js")
        self.assertEqual(res.status, 200)
        self.assertIn("AURORA_I18N", res.body)
        self.assertIn("javascript", res.headers.get("Content-Type", ""))

    def test_fx_table_is_public(self):
        res = web.handle("GET", "/api/fx")
        self.assertEqual(res.status, 200)
        self.assertIn("currencies", res.body)


if __name__ == "__main__":
    unittest.main()
