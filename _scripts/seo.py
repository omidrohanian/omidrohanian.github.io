"""Normalise the SEO metadata of this Quarto website after rendering.

Run automatically via _quarto.yml, or manually:
    python3 _scripts/seo.py
    python3 _scripts/seo.py --check

Uses only the Python standard library. The generated sitemap is the source
of truth for public HTML pages. Resource files and article content are untouched.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit, urlunsplit

SITE = "https://omidrohanian.github.io"
NAME = "Omid Rohanian"
NS = "http://www.sitemaps.org/schemas/sitemap/0.9"
ET.register_namespace("", NS)
MARKER = re.compile(r"\n?<!-- seo:begin -->.*?<!-- seo:end -->\n?", re.S)
HEAD = re.compile(r"</head\s*>", re.I)
TITLE = re.compile(r"<title\b[^>]*>(.*?)</title\s*>", re.I | re.S)
HREF = re.compile(r"""(\s+href\s*=\s*)(["'])(.*?)\2""", re.I | re.S)
SUFFIX = re.compile(r"\s+[–—-]\s+(?:OR|Omid Rohanian)$")

PAGE_TITLES = {
    "/": NAME,
    "/bio/": "Bio",
    "/disclaimer/": "Disclaimer",
}
DESCRIPTIONS = {
    "/": "Omid Rohanian is an Assistant Professor at the University of Copenhagen working on natural language processing, machine learning, biomedical AI and social data science.",
    "/bio/": "Biography and CV of Omid Rohanian, Assistant Professor at the University of Copenhagen, researching efficient language models and biomedical and clinical NLP.",
    "/posts/": "The Notebook by Omid Rohanian: articles and practical notes on NLP, transformers, machine learning, biomedical AI and text analysis.",
    "/papers/": "Research publications by Omid Rohanian on natural language processing, compact transformers, biomedical AI and machine learning.",
    "/disclaimer/": "Disclaimer for the personal website of Omid Rohanian.",
    "/posts/small-models-wide-reach/": "A look back at NLPIE Research's 23 biomedical and clinical language models, compact transformers, and 1.67 million Hugging Face model downloads.",
}


class Tags(HTMLParser):
    """Collect actual start tags without reserialising the document."""

    def __init__(self, source: str):
        super().__init__(convert_charrefs=True)
        self.starts = [0]
        self.starts.extend(m.end() for m in re.finditer("\n", source))
        self.tags: list[tuple[int, int, str, dict, str]] = []
        self.feed(source)
        self.close()

    def handle_starttag(self, tag, attrs):
        self._tag(tag, attrs)

    def handle_startendtag(self, tag, attrs):
        self._tag(tag, attrs)

    def _tag(self, tag, attrs):
        line, column = self.getpos()
        start = self.starts[line - 1] + column
        raw = self.get_starttag_text()
        self.tags.append((start, start + len(raw), tag, dict(attrs), raw))


def edit_spans(source, edits):
    for start, end, replacement in sorted(edits, reverse=True):
        source = source[:start] + replacement + source[end:]
    return source


def preferred(url: str) -> str:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc != urlsplit(SITE).netloc:
        raise ValueError(f"Unexpected sitemap URL: {url}")
    if parsed.query or parsed.fragment:
        raise ValueError(f"Sitemap URL must not have a query or fragment: {url}")
    path = parsed.path or "/"
    if path.endswith("/index.html"):
        path = path[:-len("index.html")]
    return SITE + path


def file_for(public: str, root: Path) -> Path:
    path = unquote(urlsplit(public).path).lstrip("/")
    if not path or path.endswith("/"):
        path += "index.html"
    target = (root / path).resolve()
    if not target.is_relative_to(root.resolve()) or target.suffix.lower() != ".html":
        raise ValueError(f"Unexpected sitemap target: {public}")
    return target


def meta_tag(attr: str, name: str, value: str) -> str:
    return f'<meta {attr}="{name}" content="{html.escape(value, quote=True)}">'


def linked_href(href: str, current: str, preferred_urls: set[str]) -> str:
    """Normalise only links to known public pages, preserving original relativity."""
    parsed = urlsplit(href)
    resolved = urlsplit(urljoin(current, href))
    if (resolved.scheme, resolved.netloc) != ("https", urlsplit(SITE).netloc):
        return href
    if not resolved.path.endswith("/index.html"):
        return href
    if SITE + resolved.path[:-len("index.html")] not in preferred_urls:
        return href
    if not parsed.path.endswith("index.html"):
        return href
    path = parsed.path[:-len("index.html")] or "./"
    return urlunsplit((parsed.scheme, parsed.netloc, path, parsed.query, parsed.fragment))


def process_html(source: str, public: str, preferred_urls: set[str]) -> str:
    # Capture metadata from a previous generated block before removing it,
    # so a second pass preserves descriptions and any other existing values.
    initial_head_end = HEAD.search(source)
    if not initial_head_end:
        raise ValueError(f"Missing closing head: {public}")
    metadata = {}
    for _, _, tag, attrs, _ in Tags(source[:initial_head_end.start()]).tags:
        if tag == "meta":
            key = (attrs.get("name") or attrs.get("property") or "").lower()
            if key:
                metadata.setdefault(key, attrs.get("content") or "")
    source = MARKER.sub("\n", source)
    head_end = HEAD.search(source)
    if not head_end:
        raise ValueError(f"Missing closing head: {public}")
    original_head = source[:head_end.start()]
    body = source[head_end.start():]
    tags = Tags(original_head).tags
    edits = []
    replaced_meta_names = {"description", "twitter:title", "twitter:description"}
    replaced_properties = {"og:title", "og:description", "og:site_name", "og:url", "og:type"}
    for start, end, tag, attrs, raw in tags:
        if tag == "meta":
            if (attrs.get("name", "").lower() in replaced_meta_names
                    or attrs.get("property", "").lower() in replaced_properties):
                edits.append((start, end, ""))
        elif tag == "link" and "canonical" in (attrs.get("rel") or "").lower().split():
            edits.append((start, end, ""))
    if "noindex" in re.split(r"[,\s]+", metadata.get("robots", "").lower()):
        raise ValueError(f"Sitemap includes a noindex page: {public}")

    old_title = TITLE.search(original_head)
    if not old_title:
        raise ValueError(f"Missing title: {public}")
    path = urlsplit(public).path
    article = path.startswith("/posts/") and path != "/posts/"
    headline = PAGE_TITLES.get(path) or SUFFIX.sub("", html.unescape(old_title.group(1)).strip())
    title = NAME if headline == NAME else f"{headline} – {NAME}"
    description = DESCRIPTIONS.get(path, metadata.get("description") or metadata.get("og:description") or "")
    original_head = edit_spans(original_head, edits)
    original_head = TITLE.sub(lambda _: f"<title>{html.escape(title)}</title>", original_head, count=1)
    # Removing an old SEO block and replacing metadata must be idempotent.
    # Only normalise the final blank space, not other HTML content.
    original_head = original_head.rstrip() + "\n"

    lines = [
        "<!-- seo:begin -->",
        f'<link rel="canonical" href="{html.escape(public, quote=True)}">',
        meta_tag("property", "og:url", public),
        meta_tag("property", "og:site_name", NAME),
        meta_tag("property", "og:title", title),
        meta_tag("property", "og:type", "article" if article else "website"),
        meta_tag("name", "twitter:title", title),
    ]
    if description:
        lines.extend([
            meta_tag("name", "description", description),
            meta_tag("property", "og:description", description),
            meta_tag("name", "twitter:description", description),
        ])
    if article:
        schema = {
            "@context": "https://schema.org",
            "@type": "BlogPosting",
            "headline": headline,
            "url": public,
            "mainEntityOfPage": {"@type": "WebPage", "@id": public},
        }
        if description:
            schema["description"] = description
        if metadata.get("dcterms.date"):
            schema["datePublished"] = metadata["dcterms.date"]
        if metadata.get("author"):
            schema["author"] = {"@type": "Person", "name": metadata["author"]}
        if metadata.get("og:image"):
            schema["image"] = urljoin(public, metadata["og:image"])
        encoded = json.dumps(schema, ensure_ascii=False, indent=2).replace("<", "\\u003c")
        lines.extend(['<script type="application/ld+json">', encoded, '</script>'])
    lines.extend(["<!-- seo:end -->", ""])
    result = original_head + "\n".join(lines) + body

    # Actual anchors only: scripts, attributes containing code, images and
    # embedded audio/video data are never rewritten.
    edits = []
    for start, end, tag, attrs, raw in Tags(result).tags:
        if tag != "a" or not attrs.get("href"):
            continue
        href = attrs["href"]
        new = linked_href(href, public, preferred_urls)
        if new != href:
            replacement = HREF.sub(
                lambda m: m.group(1) + m.group(2) + html.escape(new, quote=True) + m.group(2),
                raw, count=1,
            )
            if replacement == raw:
                raise ValueError(f"Unable to normalise link {href!r} in {public}")
            edits.append((start, end, replacement))
    return edit_spans(result, edits)


def stage(root: Path) -> dict[Path, str]:
    sitemap = root / "sitemap.xml"
    raw_xml = sitemap.read_text(encoding="utf-8")
    tree = ET.fromstring(raw_xml)
    if tree.tag != f"{{{NS}}}urlset":
        raise ValueError("Expected a sitemap urlset")
    urls = []
    for loc in tree.findall(f".//{{{NS}}}loc"):
        if not loc.text:
            raise ValueError("Empty sitemap URL")
        loc.text = preferred(loc.text.strip())
        urls.append(loc.text)
    if not urls or len(set(urls)) != len(urls):
        raise ValueError("Sitemap is empty or contains duplicate canonical URLs")
    # Keep the existing lastmod values and ordering. Never invent fresh dates.
    ET.indent(tree, space="  ")
    xml = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(tree, encoding="unicode") + "\n"
    outputs = {sitemap: xml}
    for public in urls:
        target = file_for(public, root)
        content = target.read_text(encoding="utf-8")
        new = process_html(content, public, set(urls))
        if process_html(new, public, set(urls)) != new:
            raise ValueError(f"SEO pass is not idempotent: {public}")
        outputs[target] = new
    return outputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail if generated files need SEO normalisation.")
    parser.add_argument("--output-dir", type=Path, default=Path(os.environ.get("QUARTO_PROJECT_OUTPUT_DIR", "docs")))
    args = parser.parse_args()
    root = args.output_dir.resolve()
    # Quarto may preview a single document before a website sitemap exists.
    if not (root / "sitemap.xml").is_file() and not args.check and not os.getenv("QUARTO_PROJECT_RENDER_ALL"):
        print("SEO: no website sitemap yet; skipping partial render")
        return
    planned = stage(root)
    changes = [p for p, content in planned.items() if p.read_text(encoding="utf-8") != content]
    if args.check and changes:
        print("SEO normalisation required:", *[p.relative_to(root) for p in changes], sep="\n", file=sys.stderr)
        raise SystemExit(1)
    for path in changes:
        path.write_text(planned[path], encoding="utf-8")
    print(f"SEO: validated {len(planned) - 1} pages; {len(changes)} files updated.")


if __name__ == "__main__":
    main()
