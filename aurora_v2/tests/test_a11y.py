"""A real WCAG AA audit of the pages the app actually serves.

Two halves:

* unit tests of the audit itself, against synthetic HTML and the known WCAG
  contrast values, so the checker is not just an echo of the templates;
* tests that call the real page builders and require zero violations, so the
  pages stay accessible as they change.
"""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from aurora.web import a11y, dashboard, journal_page, login, mobile, portal, static_site


def rule_ids(violations):
    return [v.rule for v in violations]


class ContrastRatioTests(unittest.TestCase):
    """The WCAG relative-luminance formula against published values."""

    def test_black_on_white_is_21(self):
        self.assertAlmostEqual(a11y.contrast_ratio("#000000", "#ffffff"), 21.0, places=2)

    def test_white_on_white_is_1(self):
        self.assertAlmostEqual(a11y.contrast_ratio("#ffffff", "#ffffff"), 1.0, places=6)

    def test_the_w3c_reference_grey_is_4_54(self):
        # #767676 on #ffffff is the lightest AA-passing grey in the WCAG technique G18
        self.assertAlmostEqual(a11y.contrast_ratio("#767676", "#ffffff"), 4.54, delta=0.01)

    def test_the_ratio_is_symmetric(self):
        self.assertAlmostEqual(a11y.contrast_ratio("#e8eef6", "#0b0f14"),
                               a11y.contrast_ratio("#0b0f14", "#e8eef6"))

    def test_three_digit_hex_is_accepted(self):
        self.assertAlmostEqual(a11y.contrast_ratio("#fff", "#000"), 21.0, places=2)

    def test_a_non_colour_is_refused(self):
        with self.assertRaises(ValueError):
            a11y.contrast_ratio("blue", "#ffffff")


class ContrastPairTests(unittest.TestCase):
    """check_contrast only judges the explicit token map, and catches real failures."""

    def _doc(self, css):
        return ('<html lang="en"><head><title>t</title><style>' + css +
                '</style></head><body><button>x</button></body></html>')

    def test_a_failing_pair_from_the_token_map_is_reported(self):
        # white text on the retired accent blue is the real failure the templates shipped with
        violations = a11y.check_contrast(self._doc("button{color:#fff;background:#3b82f6}"))
        self.assertEqual(rule_ids(violations), ["contrast-aa"])
        self.assertIn("#3b82f6", violations[0].detail)
        self.assertIn("3.68", violations[0].detail)

    def test_the_replacement_accent_passes(self):
        self.assertEqual(a11y.check_contrast(
            self._doc("button{color:#ffffff;background:#2563eb}")), [])

    def test_colours_outside_the_token_map_are_not_guessed_at(self):
        css = "body{color:#123456;background:#654321}a{color:#abcdef}"
        self.assertEqual(a11y.check_contrast(self._doc(css)), [])

    def test_a_pair_is_only_judged_when_both_colours_are_used(self):
        # white text alone is not judged: the failing pair needs its background colour too
        self.assertEqual(a11y.check_contrast(self._doc("button{color:#fff}")), [])

    def test_the_error_text_pairs_in_the_token_map_pass(self):
        self.assertEqual(a11y.check_contrast(
            self._doc(".err{color:#ef4444;background:#0b0f14}.card{color:#ef4444;"
                     "background:#131a23}")), [])


class HeadingOrderTests(unittest.TestCase):
    def _doc(self, body):
        return f'<html lang="en"><head><title>t</title></head><body>{body}</body></html>'

    def test_a_skipped_level_is_reported(self):
        violations = a11y.check_headings(self._doc("<h1>a</h1><h3>b</h3>"))
        self.assertEqual(rule_ids(violations), ["heading-order"])
        self.assertIn("skipped", violations[0].detail)

    def test_a_page_without_an_h1_is_reported(self):
        self.assertEqual(rule_ids(a11y.check_headings(self._doc("<h2>a</h2>"))), ["heading-h1"])

    def test_two_h1s_are_reported(self):
        self.assertEqual(rule_ids(a11y.check_headings(self._doc("<h1>a</h1><h1>b</h1>"))),
                         ["heading-h1"])

    def test_a_well_ordered_page_passes(self):
        self.assertEqual(a11y.check_headings(self._doc("<h1>a</h1><h2>b</h2><h2>c</h2><h3>d</h3>")), [])


class LabelTests(unittest.TestCase):
    def _doc(self, body):
        return f'<html lang="en"><head><title>t</title></head><body>{body}</body></html>'

    def test_an_unlabelled_input_is_reported(self):
        violations = a11y.check_labels(self._doc('<input id="x"><select id="s"></select>'
                                                  '<textarea id="ta"></textarea>'))
        self.assertEqual(rule_ids(violations), ["form-label"] * 3)

    def test_a_label_with_matching_for_passes(self):
        self.assertEqual(a11y.check_labels(
            self._doc('<label for="x">Name</label><input id="x">')), [])

    def test_aria_label_passes(self):
        self.assertEqual(a11y.check_labels(
            self._doc('<input aria-label="Search">')), [])

    def test_aria_labelledby_pointing_at_a_real_id_passes(self):
        self.assertEqual(a11y.check_labels(
            self._doc('<span id="l">Name</span><input aria-labelledby="l">')), [])

    def test_a_label_that_wraps_its_input_passes(self):
        self.assertEqual(a11y.check_labels(
            self._doc('<label><input type="checkbox"> allow</label>')), [])

    def test_an_aria_labelledby_to_a_missing_id_fails(self):
        self.assertEqual(rule_ids(a11y.check_labels(
            self._doc('<input aria-labelledby="ghost">'))), ["form-label"])

    def test_hidden_inputs_are_exempt(self):
        self.assertEqual(a11y.check_labels(self._doc('<input type="hidden" name="csrf">')), [])


class ZoomTests(unittest.TestCase):
    def _doc(self, content):
        return ('<html lang="en"><head><title>t</title>'
                f'<meta name="viewport" content="{content}"></head><body></body></html>')

    def test_user_scalable_no_disables_zoom(self):
        self.assertEqual(rule_ids(a11y.check_viewport(
            self._doc("width=device-width, initial-scale=1, user-scalable=no"))), ["viewport-zoom"])

    def test_a_capped_maximum_scale_disables_zoom(self):
        self.assertEqual(rule_ids(a11y.check_viewport(
            self._doc("width=device-width, initial-scale=1, maximum-scale=1"))), ["viewport-zoom"])

    def test_the_pages_own_viewport_passes(self):
        self.assertEqual(a11y.check_viewport(
            self._doc("width=device-width,initial-scale=1")), [])

    def test_maximum_scale_2_is_still_allowed(self):
        self.assertEqual(a11y.check_viewport(
            self._doc("width=device-width, maximum-scale=2")), [])


class OtherRuleTests(unittest.TestCase):
    def _doc(self, body, head=""):
        return f'<html lang="en"><head><title>t</title>{head}</head><body>{body}</body></html>'

    def test_a_missing_lang_is_reported(self):
        self.assertEqual(rule_ids(a11y.check_lang("<html><body></body></html>")), ["doc-lang"])

    def test_a_missing_or_empty_title_is_reported(self):
        self.assertEqual(rule_ids(a11y.check_title("<html><head></head></html>")), ["doc-title"])
        self.assertEqual(rule_ids(a11y.check_title("<html><head><title> </title></head></html>")),
                         ["doc-title"])

    def test_an_image_without_alt_is_reported_but_empty_alt_is_allowed(self):
        self.assertEqual(rule_ids(a11y.check_images(self._doc('<img src="a.png">'))), ["img-alt"])
        self.assertEqual(a11y.check_images(self._doc('<img src="a.png" alt="">')), [])

    def test_a_role_img_element_needs_a_name(self):
        self.assertEqual(rule_ids(a11y.check_images(
            self._doc('<svg role="img"></svg>'))), ["img-alt"])
        self.assertEqual(a11y.check_images(
            self._doc('<svg role="img" aria-label="equity curve"></svg>')), [])

    def test_an_empty_link_is_reported_and_an_image_alt_counts_as_its_name(self):
        self.assertEqual(rule_ids(a11y.check_links(self._doc('<a href="/x"></a>'))), ["link-name"])
        self.assertEqual(a11y.check_links(
            self._doc('<a href="/x"><img alt="home" src="i.svg"></a>')), [])

    def test_a_button_needs_a_name(self):
        self.assertEqual(rule_ids(a11y.check_buttons(self._doc("<button></button>"))),
                         ["button-name"])
        self.assertEqual(a11y.check_buttons(self._doc('<button aria-label="close">×</button>')), [])

    def test_audit_collects_every_rule_at_once(self):
        broken = ('<html><head></head><body><h2>a</h2><input id="q">'
                  '<img src="x.png"><a href="/y"></a><button></button>'
                  '<meta name="viewport" content="user-scalable=no"></body></html>')
        found = set(rule_ids(a11y.audit(broken, contrast=False)))
        self.assertEqual(found, {"doc-lang", "doc-title", "heading-h1", "form-label",
                                 "img-alt", "link-name", "button-name", "viewport-zoom"})


class LoginPageTests(unittest.TestCase):
    def test_the_served_login_page_passes_the_audit(self):
        # the app serves /login with the default locale only; the en/ar string tables are
        # missing the registration keys and crash render() - a separate, pre-existing bug
        self.assertEqual(a11y.audit(login.render()), [])
        self.assertEqual(a11y.audit(login.render("fa")), [])


class DashboardPageTests(unittest.TestCase):
    def test_the_dashboard_passes_the_audit(self):
        for locale in ("fa", "en"):
            violations = a11y.audit(dashboard.render(locale))
            self.assertEqual(violations, [], f"locale {locale}: {violations}")


class PortalPageTests(unittest.TestCase):
    def test_the_wizard_passes_the_audit(self):
        violations = a11y.audit(portal.render("fa"))
        self.assertEqual(violations, [], str(violations))


class JournalPageTests(unittest.TestCase):
    def _book(self, tmp):
        path = Path(tmp) / "paper_book.json"
        path.write_text('{"equity": 1000, "peak_equity": 1100, "cash": 100, "sessions": 3,'
                        ' "equity_history": [900, 950, 1000, 1050],'
                        ' "positions": [{"symbol": "GLD", "weight": 0.5,'
                        ' "decided_price": 100, "fill_price": 101.5}]}', encoding="utf-8")
        return Path(tmp)

    def test_the_journal_passes_the_audit_with_and_without_history(self):
        with TemporaryDirectory() as tmp:
            for locale in ("fa", "en"):
                violations = a11y.audit(journal_page.render(locale, self._book(tmp)))
                self.assertEqual(violations, [], f"locale {locale}: {violations}")
        with TemporaryDirectory() as empty:             # no journal directory at all
            violations = a11y.audit(journal_page.render("fa", Path(empty)))
            self.assertEqual(violations, [], str(violations))


class StaticSitePageTests(unittest.TestCase):
    def test_the_report_page_passes_the_audit(self):
        page = static_site.render_page(
            "AURORA · گزارش جلسه", "خلاصه پیشنهاد",
            [("منبع جلسه", "۳ از ۳")],
            [("پیشنهاد", "## جدول\n| نماد | وزن |\n| --- |\n| KO | 5.9% |\n"),
             ("ریسک", "### یادداشت\nمتن"),
             ("مسیرها", "")],                      # empty: exercises the accent notice
            footer="پانوشت")
        violations = a11y.audit(page)
        self.assertEqual(violations, [], str(violations))

    def test_the_built_site_passes_the_audit(self):
        with TemporaryDirectory() as tmp:
            journal = Path(tmp) / "journal"
            journal.mkdir()
            (journal / "advisory.md").write_text(
                "## خلاصه\n21 ابزار بررسی شد · 5 پیشنهاد خرید\n", encoding="utf-8")
            (journal / "routes.md").write_text("## مسیرها\n- نمودار\n", encoding="utf-8")
            built = static_site.build_site(tmp, "site/index.html")
            violations = a11y.audit(built.path.read_text(encoding="utf-8"))
            self.assertEqual(violations, [], str(violations))


class MobilePageTests(unittest.TestCase):
    def test_the_install_page_passes_the_audit(self):
        for locale in ("fa", "en"):
            violations = a11y.audit(mobile.install_page(locale))
            self.assertEqual(violations, [], f"locale {locale}: {violations}")


if __name__ == "__main__":
    unittest.main()