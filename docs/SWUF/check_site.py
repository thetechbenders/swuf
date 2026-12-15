#!/usr/bin/env python3
"""Check rendered SWUF documentation links, assets and search routes."""

import argparse
from collections import Counter
from html.parser import HTMLParser
import json
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit


class Page(HTMLParser):
    """Collect document targets and distinguish navigation from assets."""

    def __init__(self, path):
        super().__init__(convert_charrefs=True)
        self.ids = Counter()
        self.refs = []
        self.feed(path.read_text(encoding="utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if values.get("id"):
            self.ids[values["id"]] += 1
        for attribute in ("href", "src"):
            if not values.get(attribute):
                continue
            asset = (attribute == "src" or tag in ("link", "use")
                     and values.get("rel") != "canonical")
            self.refs.append((values[attribute], asset))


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
