#!/usr/bin/env python3
"""Check rendered SWUF documentation links, assets and search routes."""

import argparse
from collections import Counter
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import unquote, urljoin, urlsplit


CSS_ESCAPE = r"\\(?:[0-9a-f]{1,6}(?:\r\n|[ \t\r\n\f])?|(?:\r\n|[\s\S]))"
CSS_STRING = rf"""(?:"(?:{CSS_ESCAPE}|[^"\\\r\n\f])*"|'(?:{CSS_ESCAPE}|[^'\\\r\n\f])*')"""
CSS_COMMENT = r"/\*[\s\S]*?(?:\*/|$)"
CSS_GAP = rf"(?:[ \t\r\n\f]|{CSS_COMMENT})*"
CSS_RESOURCE = re.compile(
    rf"{CSS_COMMENT}"
    rf"|@import\b{CSS_GAP}(?P<import>{CSS_STRING})"
    rf"|(?<![\w-])url\({CSS_GAP}(?P<url>{CSS_STRING}|"
    rf"""(?:{CSS_ESCAPE}|[^\\'"()\s])*){CSS_GAP}\)"""
    rf"|{CSS_STRING}",
    re.IGNORECASE,
)


def decode_css_escape(match):
    value = match[0][1:]
    if value in ("\n", "\r", "\r\n", "\f"):
        return ""
    if value[0] not in "0123456789abcdefABCDEF":
        return value
    codepoint = int(value.strip(), 16)
    if codepoint == 0 or 0xD800 <= codepoint <= 0xDFFF or codepoint > 0x10FFFF:
        return "\ufffd"
    return chr(codepoint)


def external_css_resources(css):
    """Find literal URL tokens and quoted imports, skipping comments and strings."""
    for match in CSS_RESOURCE.finditer(css):
        value = match["import"] or match["url"]
        if not value:
            continue
        if value[0] in "\"'":
            value = value[1:-1]
        value = re.sub(CSS_ESCAPE, decode_css_escape, value, flags=re.IGNORECASE)
        # Browsers normalize backslashes in HTTP(S) URLs, including // URLs.
        normalized = value.strip().replace("\\", "/")
        if normalized.startswith("//") or urlsplit(normalized).scheme not in ("", "data"):
            yield value


class Page(HTMLParser):
    """Collect document targets and distinguish navigation from assets."""

    def __init__(self, path):
        super().__init__(convert_charrefs=True)
        self.ids = Counter()
        self.refs = []
        self.inline_css = []
        self.in_style = False
        self.feed(path.read_text(encoding="utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if values.get("id"):
            self.ids[values["id"]] += 1
        if values.get("style"):
            self.inline_css.append(values["style"])
        if tag == "style":
            self.in_style = True
        for attribute in ("href", "src"):
            if not values.get(attribute):
                continue
            asset = (attribute == "src" or tag in ("link", "use")
                     and values.get("rel") != "canonical")
            self.refs.append((values[attribute], asset))

    def handle_endtag(self, tag):
        if tag == "style":
            self.in_style = False

    def handle_data(self, data):
        if self.in_style:
            self.inline_css.append(data)


def local_ref(href, page, base):
    """Resolve a rendered reference under the configured project subpath."""
    ref = urlsplit(href)
    if ref.scheme or ref.netloc:
        return None
    parsed = urlsplit(urljoin(base + page, href))
    path = unquote(parsed.path)
    if not path.startswith(base):
        raise ValueError("reference escapes the project site")
    return path[len(base):], unquote(parsed.fragment)


def target(root, route):
    path = (root / route).resolve()
    if not path.is_relative_to(root):
        raise ValueError("resolved path escapes the static artifact")
    return path / "index.html" if path.is_dir() else path


def verify(root, base):
    docs = {p: Page(p) for p in sorted(root.rglob("*.html"))}
    if root / "index.html" not in docs:
        raise ValueError("static output has no index.html")

    errors = []
    counts = Counter(pages=len(docs))
    for path, page in docs.items():
        relative = path.relative_to(root).as_posix()
        for css in page.inline_css:
            for url in external_css_resources(css):
                errors.append(f"{relative}: external CSS resource {url}")
        for name, count in page.ids.items():
            if count > 1:
                errors.append(f"{relative}: duplicate id {name}")
        for href, asset in page.refs:
            try:
                local = local_ref(href, relative, base)
                if local is None:
                    counts["external_references"] += 1
                    scheme = urlsplit(href).scheme
                    if asset and scheme != "data":
                        errors.append(f"{relative}: external asset {href}")
                    continue
                counts["local_references"] += 1
                route, fragment = local
                destination = target(root, route)
                if not destination.is_file():
                    raise ValueError("missing file")
                if fragment and destination in docs:
                    counts["html_fragments"] += 1
                    if fragment not in docs[destination].ids:
                        raise ValueError("missing fragment")
            except ValueError as error:
                errors.append(f"{relative}: {href}: {error}")

    for path in sorted(root.rglob("*.css")):
        counts["stylesheets"] += 1
        for url in external_css_resources(path.read_text(encoding="utf-8")):
            errors.append(f"{path.relative_to(root)}: external CSS resource {url}")

    index = json.loads((root / "search/search_index.json").read_text("utf-8"))
    indexed = set()
    for entry in index["docs"]:
        counts["search_entries"] += 1
        location = entry["location"]
        local = local_ref(location, "index.html", base)
        if local is None:
            errors.append(f"search index: external result {location}")
            continue
        route, fragment = local
        destination = target(root, route)
        if destination not in docs:
            errors.append(f"search index: missing result page {location}")
        elif fragment and fragment not in docs[destination].ids:
            errors.append(f"search index: missing result fragment {location}")
        elif not fragment:
            indexed.add(destination)
    for page in sorted(docs.keys() - indexed):
        if page.name != "404.html":
            location = page.relative_to(root)
            errors.append(f"search index: missing page {location}")
    return counts, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path, help="MkDocs build output directory")
    parser.add_argument("--base", default="/", help="public project URL path")
    args = parser.parse_args()
    base = args.base
    if not base.startswith("/") or not base.endswith("/") or "//" in base:
        parser.error("--base must be a slash-delimited path, e.g. /swuf/")
    try:
        counts, errors = verify(args.site.resolve(), base)
    except (OSError, KeyError, ValueError) as error:
        parser.exit(1, f"Site check failed: {error}\n")
    for error in errors:
        print(error)
    results = (f"{name}={count}" for name, count in sorted(counts.items()))
    print(", ".join(results))
    print(f"errors={len(errors)}")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
