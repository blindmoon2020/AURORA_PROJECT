import unittest

from aurora.web import app as web


class SeoRouteTests(unittest.TestCase):
    """The crawl files were written months before anything served them."""

    def test_robots_is_public_and_names_the_sitemap(self):
        res = web.handle("GET", "/robots.txt")
        self.assertEqual(res.status, 200)
        self.assertIn("Sitemap", res.body)

    def test_sitemap_is_public_xml(self):
        res = web.handle("GET", "/sitemap.xml")
        self.assertEqual(res.status, 200)
        self.assertIn("urlset", res.body)
        self.assertIn("application/xml", res.headers.get("Content-Type", ""))

    def test_crawl_files_carry_no_auth_challenge(self):
        for path in ("/robots.txt", "/sitemap.xml"):
            self.assertEqual(web.handle("GET", path).status, 200, path)


if __name__ == "__main__":
    unittest.main()
