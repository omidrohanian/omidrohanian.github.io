"""Regression tests for the post-render SEO pass (standard library only)."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from seo import SITE, Tags, file_for, linked_href, preferred, process_html


class SeoTests(unittest.TestCase):
    def setUp(self):
        self.home = SITE + "/"
        self.post = SITE + "/posts/example/"
        self.urls = {self.home, self.post, SITE + "/posts/"}
        self.html = """<!DOCTYPE html>
<html><head><title>Example – OR</title>
<meta name="description" content="Some description">
<meta name="dcterms.date" content="2026-01-02">
<meta name="author" content="Omid Rohanian">
<meta property="og:image" content="figure.png">
<link rel="canonical" href="https://old.invalid/">
<link rel="canonical" href="https://duplicate.invalid/">
</head><body>
<a href="../../index.html#test">Home</a>
<a href="../index.html">Blog</a>
<a href="https://other.invalid/index.html">External</a>
<a href="index.html?x=1">Self</a>
<script>const content = '<a href="../../index.html">not a real link</a>';</script>
<audio><source src="data:audio/wav;base64,FAKE_TEST_DATA"></audio>
</body></html>"""

    def test_metadata_and_links(self):
        result = process_html(self.html, self.post, self.urls)
        self.assertIn(f'<link rel="canonical" href="{self.post}">', result)
        self.assertEqual(result.count('rel="canonical"'), 1)
        self.assertIn("<title>Example – Omid Rohanian</title>", result)
        self.assertIn('href="../../#test"', result)
        self.assertIn('href="../"', result)
        self.assertIn('href="./?x=1"', result)
        self.assertIn('href="https://other.invalid/index.html"', result)
        self.assertIn('const content = \'<a href="../../index.html">not a real link</a>\'', result)
        self.assertIn("data:audio/wav;base64,FAKE_TEST_DATA", result)
        schema = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', result, re.S).group(1))
        self.assertEqual(schema["@type"], "BlogPosting")
        self.assertEqual(schema["headline"], "Example")
        self.assertEqual(schema["author"]["name"], "Omid Rohanian")
        self.assertEqual(schema["datePublished"], "2026-01-02")
        self.assertEqual(schema["image"], self.post + "figure.png")
        self.assertEqual(result, process_html(result, self.post, self.urls))

    def test_canonical_paths(self):
        self.assertEqual(preferred(SITE + "/index.html"), self.home)
        self.assertEqual(preferred(self.post + "index.html"), self.post)
        self.assertEqual(preferred(self.post), self.post)
        self.assertEqual(preferred(SITE + "/other.html"), SITE + "/other.html")
        with self.assertRaises(ValueError):
            preferred("https://elsewhere.invalid/index.html")
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(file_for(self.post, Path(root)), Path(root).resolve() / "posts/example/index.html")

    def test_bad_noindex(self):
        source = self.html.replace("</head>", '<meta name="robots" content="follow, noindex"></head>')
        with self.assertRaisesRegex(ValueError, "noindex"):
            process_html(source, self.post, self.urls)

    def test_unknown_links_remain_intact(self):
        self.assertEqual(linked_href("../unknown/index.html", self.post, self.urls), "../unknown/index.html")
        self.assertEqual(linked_href("#section", self.post, self.urls), "#section")

    def test_source_navbar_stays_untouched(self):
        source = self.html.replace("<body>", '<body><span class="navbar-title">OR</span>')
        self.assertIn('<span class="navbar-title">OR</span>', process_html(source, self.post, self.urls))


if __name__ == "__main__":
    unittest.main()
