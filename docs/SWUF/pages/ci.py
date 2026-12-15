"""Build and qualify SWUF documentation without contacting GitHub Pages."""

import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import re
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory


SWUF = Path("docs/SWUF")
TOOLING = SWUF / "pages"
LOCKS = (SWUF / "requirements-docs.txt", TOOLING / "requirements-browser.txt")
SITE_URL = "https://thetechbenders.github.io/swuf/"
STABLE_REF = "refs/remotes/origin/shockwave/stable"
DOC_PATHS = ("docs/", "site-docs/", "site-theme/", ".github/")
DOC_FILES = {".gitignore", "mkdocs.yml", "README.md", "CONTRIBUTING.md", "CHANGELOG.md"}
TEXT_ASSETS = {".html", ".css", ".js", ".json", ".xml", ".svg", ".map", ".txt"}
MEDIA_ASSETS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".ico", ".woff", ".woff2"}
PRIVATE = {
    "private project reference": r"drive\.google\.com|docs\.google\.com|mem\.ai/|"
    r"shockwave-autopsy|swuf-coordination|/\.codex/|black[ -]hole",
    "private filesystem path": r"/(?:home|Users)/[a-z0-9_.-]+/|[a-z]:\\Users\\",
    "private address": r"\b(?:192\.168|172\.(?:1[6-9]|2\d|3[01])|10\.\d{1,3})"
    r"\.\d{1,3}\.\d{1,3}\b",
    "credential pattern": r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----|"
    r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|"
    r"AKIA[A-Z0-9]{16}|AIza[A-Za-z0-9_-]{34})\b",
    "private contact address": r"\b[\w.+-]+@(?:thetechbenders\.com|innlabserv\.com)\b",
}
UPSTREAM = re.compile(
    r"googletagmanager\.com|google-analytics\.com|fonts\.googleapis\.com|"
    r'<link[^>]+rel="canonical"[^>]+www\.klipper3d\.org',
    re.IGNORECASE,
)


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def require_hex(value, length, name):
    if not re.fullmatch(rf"[0-9a-f]{{{length}}}", value):
        raise ValueError(f"{name} must be {length} lowercase hexadecimal characters")


def select_source(source, expected_manifest):
    """Check dispatch inputs before the workflow switches its trusted checkout."""
    require_hex(source, 40, "source SHA")
    if expected_manifest:
        require_hex(expected_manifest, 64, "expected manifest SHA-256")
    kind = subprocess.run(
        ["git", "cat-file", "-t", source], capture_output=True, text=True, check=False
    )
    if kind.returncode or kind.stdout.strip() != "commit":
        raise ValueError("source SHA does not identify a known commit")
    if subprocess.run(["git", "merge-base", "--is-ancestor", source, STABLE_REF],
                      check=False).returncode:
        raise ValueError("source commit is outside the fetched shockwave/stable history")


def check_checkout(source):
    require_hex(source, 40, "source SHA")
    if git("rev-parse", "HEAD") != source:
        raise ValueError("checkout does not match the exact requested SHA")
    if git("status", "--porcelain", "--untracked-files=all", "--ignored=matching"):
        raise ValueError("source checkout must be clean")


def documentation_changed(base, source):
    require_hex(base, 40, "PR base SHA")
    require_hex(source, 40, "PR head SHA")
    if git("rev-parse", "HEAD") != source:
        raise ValueError("checkout does not match the exact requested PR head")
    paths = git("diff", "--name-only", "--no-renames", "-z", base + "..." + source)
    return any(path.startswith(DOC_PATHS) or path in DOC_FILES for path in paths.split("\0"))


def check_publication_url(environment):
    if environment.get("SWUF_DOCS_SITE_URL") != SITE_URL:
        raise ValueError(f"SWUF_DOCS_SITE_URL must equal {SITE_URL}")


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def inspect_artifact(site, routes):
    expected = {route + "index.html" for route in routes} | {"404.html"}
    found = set()
    files = {}
    for item in sorted(site.rglob("*")):
        relative = item.relative_to(site)
        name = relative.as_posix()
        mode = item.lstat()
        if item.is_symlink() or any(part.startswith(".") for part in relative.parts):
            raise ValueError(f"unsupported artifact path: {name}")
        if relative.parts[0] in {"docs", "_klipper3d"} or item.name in {"CNAME", "mkdocs.yml"}:
            raise ValueError(f"inherited publication file: {name}")
        if stat.S_ISDIR(mode.st_mode):
            continue
        if not stat.S_ISREG(mode.st_mode) or mode.st_nlink != 1:
            raise ValueError(f"non-regular or multiply linked artifact file: {name}")
        ext = item.suffix.lower()
        if ext not in TEXT_ASSETS | MEDIA_ASSETS and name != "sitemap.xml.gz":
            raise ValueError(f"unsupported artifact file type: {name}")
        data = item.read_bytes()
        if ext == ".html":
            found.add(name)
        if ext in TEXT_ASSETS:
            content = data.decode("utf-8")
            for category, pattern in PRIVATE.items():
                if re.search(pattern, content, re.IGNORECASE):
                    raise ValueError(f"{name}: {category}")
            # Bundled scripts may contain optional analytics adapters and source maps.
            # Inspect active HTML/CSS here and observe actual runtime requests in Chromium.
            if ext in {".html", ".css"} and UPSTREAM.search(content):
                raise ValueError(f"{name}: inherited branding, analytics or remote font")
        files[name] = {"bytes": len(data), "sha256": digest(data)}
    if found != expected:
        raise ValueError(f"unexpected HTML routes: {sorted(found ^ expected)}")
    return files


def run_python(*args, **kwargs):
    subprocess.run([sys.executable, *map(str, args)], check=True, **kwargs)


def strict_build(destination, environment):
    run_python("-m", "mkdocs", "build", "--strict", "--site-dir", destination, env=environment)


def validate_render(site, base, routes):
    run_python(SWUF / "check_site.py", site, "--base", base)
    return inspect_artifact(site, routes)


def verify_manifest(expected, actual):
    if expected and expected != actual:
        raise ValueError("rebuilt static manifest SHA-256 differs from the approved digest")


def build(args):
    from browser_check import ROUTES, check_browser

    check_checkout(args.source)
    if args.publication:
        check_publication_url(os.environ)
        select_source(args.source, args.expected_manifest)
    if args.expected_manifest:
        require_hex(args.expected_manifest, 64, "expected manifest SHA-256")
        if not args.publication:
            raise ValueError("an expected rollback manifest requires publication validation")

    timestamp = git("show", "-s", "--format=%ct", args.source)
    env = dict(os.environ, SOURCE_DATE_EPOCH=timestamp, PYTHONDONTWRITEBYTECODE="1")
    output = args.output.resolve()
    output.mkdir(parents=True)
    receipts = output / "evidence"
    receipts.mkdir()
    run_python("-m", "unittest", "discover", "-s", SWUF, "-p", "test_check_site.py", "-v", env=env)
    run_python("-m", "unittest", "discover", "-s", TOOLING, "-p", "test_ci.py", "-v", env=env)

    root_site = None
    validation = {"regression_tests": "passed"}
    if not args.publication:
        root_site = output / "root"
        env.pop("SWUF_DOCS_SITE_URL", None)
        strict_build(root_site, env)
        validate_render(root_site, "/", ROUTES)
        validation["root_build_links_and_boundary"] = "passed"

    env["SWUF_DOCS_SITE_URL"] = SITE_URL
    project = output / "swuf"
    strict_build(project, env)
    manifest = validate_render(project, "/swuf/", ROUTES)
    validation["project_build_links_and_boundary"] = "passed"
    browser = check_browser(project, root_site, SITE_URL)
    validation["browser"] = browser

    if args.publication:
        with TemporaryDirectory(prefix="rebuild-", dir=output) as scratch:
            rebuild = Path(scratch) / "swuf"
            strict_build(rebuild, env)
            if inspect_artifact(rebuild, ROUTES) != manifest:
                raise ValueError("second strict build differs from the first static artifact")
        validation["reproducible_project_rebuild"] = "passed"

    manifest_path = receipts / "static-manifest.json"
    write_json(manifest_path, manifest)
    manifest_sha = digest(manifest_path.read_bytes())
    verify_manifest(args.expected_manifest, manifest_sha)
    if args.expected_manifest:
        validation["expected_rollback_manifest"] = "matched"

    write_json(receipts / "build-receipt.json", {
        "schema": 1,
        "source_sha": args.source,
        "source_commit_timestamp": int(timestamp),
        "runner": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "runner_os": os.getenv("RUNNER_OS"),
            "runner_arch": os.getenv("RUNNER_ARCH"),
            "image_os": os.getenv("ImageOS"),
            "image_version": os.getenv("ImageVersion"),
        },
        "python": platform.python_version(),
        "tools": {name: importlib.metadata.version(name)
                  for name in ("mkdocs", "mkdocs-material", "playwright", "pip")},
        "git": git("--version"),
        "dependency_locks_sha256": {path.as_posix(): digest(path.read_bytes()) for path in LOCKS},
        "site_url": SITE_URL,
        "static_manifest": {"path": manifest_path.name, "sha256": manifest_sha, "files": len(manifest)},
        "validation": validation,
    })
    print(f"Validated {args.source}, {len(manifest)} project files, manifest {manifest_sha}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    select = modes.add_parser("select")
    select.add_argument("source")
    select.add_argument("expected_manifest")
    scope = modes.add_parser("scope")
    scope.add_argument("base")
    scope.add_argument("source")
    job = modes.add_parser("build")
    job.add_argument("--source", required=True)
    job.add_argument("--output", type=Path, required=True)
    job.add_argument("--publication", action="store_true")
    job.add_argument("--expected-manifest", default="")
    args = parser.parse_args()

    try:
        if args.mode == "select":
            select_source(args.source, args.expected_manifest)
            print(f"Verified stable source {args.source}")
        elif args.mode == "scope":
            changed = documentation_changed(args.base, args.source)
            print("Documentation validation required" if changed else "No documentation inputs changed")
            if output := os.getenv("GITHUB_OUTPUT"):
                with open(output, "a", encoding="utf-8") as file:
                    file.write(f"docs={str(changed).lower()}\n")
        else:
            build(args)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Documentation qualification failed: {error}\n")


if __name__ == "__main__":
    main()
