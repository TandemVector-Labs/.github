#!/usr/bin/env python3
"""Read-only, dependency-free GitHub organization branding verification.

Checks image integrity, accessible links, project attribution, and path safety.
Safe for untrusted pull_request code: no network, no secrets, no file changes.
Run: python3 tools/verify_brand_profile.py [--self-test]
"""
from __future__ import annotations

import argparse
import html.parser
import hashlib
import json
import os
import subprocess
from pathlib import Path, PureWindowsPath
import re
import struct
import sys
import tempfile
import zlib
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
SVG_NS = "{http://www.w3.org/2000/svg}"
EXPECTED_PREVIEWS = (
    "AppearanceStudio-Core.png",
    "ChatGPTRemoteCommander.png",
    "DirectInternetMethod.png",
    "FreeNetHub.png",
    "OpenInternetGateway.png",
    "PersianWordAgent.png",
    "TaskbarMonitorEnhanced.png",
    "remote-commander-browser.png",
)
FEATURED_SCREENSHOTS = {
    "OpenInternetGateway": ("../brand/screenshots/OpenInternetGateway-dashboard.png", (1180, 760)),
    "FreeNetHub": ("../brand/screenshots/FreeNetHub-R37-dashboard.png", (1440, 1020)),
}
FEATURED_HERO = {
    "ChatGPTRemoteCommander": ("../brand/hero/ChatGPTRemoteCommander-hero-20261030.png", (1774, 887), "846c64417f06bd47de9ecbbd3cc689ff45d19d1c"),
    "remote-commander-browser": ("../brand/hero/RemoteCommanderBrowser-hero-20261030.png", (1774, 887), "be93df7c2165ad452d76424548e9441b000ba01a"),
}
FEATURED_TARGETS = {
    "remote-commander-browser": "https://github.com/GOD13emad/remote-commander-browser",
    "ChatGPTRemoteCommander": "https://github.com/TandemVector-Labs/ChatGPTRemoteCommander",
    "OpenInternetGateway": "https://github.com/TandemVector-Labs/OpenInternetGateway",
    "FreeNetHub": "https://github.com/TandemVector-Labs/FreeNetHub",
}
OWNER_AVATAR_IDENTITIES = {
    "https://avatars.githubusercontent.com/u/94546844?v=4": "GOD13emad",
    "https://avatars.githubusercontent.com/u/332195122?v=4": "MMZ",
}


def coowner_avatars_valid(images: list[tuple[str, str]]) -> bool:
    # Match both the exact GitHub account image and its descriptive owner label.
    # Counting arbitrary githubusercontent avatar URLs cannot prove co-owner identity.
    external = [(src, alt) for src, alt in images if src.startswith("https://")]
    return len(external) == len(OWNER_AVATAR_IDENTITIES) and all(
        src in OWNER_AVATAR_IDENTITIES
        and alt.strip().startswith(OWNER_AVATAR_IDENTITIES[src] + " ")
        for src, alt in external
    ) and {src for src, _ in external} == set(OWNER_AVATAR_IDENTITIES)


def catalog_provenance_valid(text: str) -> bool:
    """Ensure personal originals never become mislabeled as organization-created."""
    heading = "## Independent personal-source projects with organization collaboration forks"
    if text.count(heading) != 1 or "## Projects originating in this organization" in text:
        return False
    originals = {
        "Remote Commander Browser": "remote-commander-browser",
        "Appearance Studio Core": "AppearanceStudio-Core",
    }
    for title, slug in originals.items():
        rows = [line for line in text.splitlines() if line.startswith(f"| {title} |")]
        if len(rows) != 1:
            return False
        row = rows[0]
        original = f"https://github.com/GOD13emad/{slug}"
        fork = f"https://github.com/TandemVector-Labs/{slug}-fork"
        if not all((
            f"[Code]({original})" in row,
            f"[Issues]({original}/issues)" in row,
            f"]({fork})" in row,
            original + "/releases" in row,
        )):
            return False
    return True


def featured_target_allowed(target: str) -> bool:
    slug = target.rsplit("/", 1)[-1]
    return FEATURED_TARGETS.get(slug) == target


CARD_RE = re.compile(r"\[!\[([^\]]+)\]\(([^)]+)\)\]\((https://github\.com/[^)]+)\)")
MD_LINK_RE = re.compile(r"!?\[[^\]]+\]\(([^)]+)\)")
FENCE = chr(96) * 3


class AuditError(Exception):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AuditError(message)

def tracked_markdown_docs(root: Path) -> list[Path]:
    """Audit only versioned Markdown, not local ignored worktrees or QA evidence."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0"})
    try:
        result = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "ls-files", "--cached", "-z",
             "--", "*.md"], cwd=root, env=env, capture_output=True,
            check=False, timeout=15)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AuditError("TRACKED_MARKDOWN_QUERY_FAILED") from exc
    require(result.returncode == 0 and len(result.stdout) <= 131072 and
            result.stdout.endswith(b"\x00"), "TRACKED_MARKDOWN_QUERY_FAILED")
    paths = [root / os.fsdecode(name) for name in result.stdout.split(b"\x00") if name]
    require(len(paths) == len(set(paths)), "DUPLICATE_TRACKED_MARKDOWN")
    canonical = root.resolve()
    for doc in paths:
        require(doc.is_file() and not doc.is_symlink() and
                doc.resolve().is_relative_to(canonical), "TRACKED_MARKDOWN_NOT_REGULAR")
    return paths


PROFILE_DOC_PREFIX = "https://github.com/TandemVector-Labs/.github/blob/main/"
PROFILE_NAV_FILES = (
    "PROJECT_CATALOG.md", "CONTRIBUTING.md", "GOVERNANCE.md",
    "LOCAL_CI_POLICY.md", "SECURITY.md", "SUPPORT.md",
)


class HTMLImages(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.images: list[dict[str, str]] = []
        self.anchors: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "img":
            self.images.append({k: v or "" for k, v in attrs})
        elif tag == "a":
            self.anchors.append(dict(attrs).get("href") or "")


def relative_file(from_doc: Path, path: str, root: Path) -> Path:
    require(path != "", "EMPTY_LOCAL_PATH")
    require(not path.startswith(("/", "\\", "//")), "ABSOLUTE_PATH")
    require(not re.search(r"(?i)%2f|%5c", path), "ENCODED_SEPARATOR")
    from urllib.parse import unquote
    path = unquote(path)
    require(not re.match(r"^[A-Za-z][\w+.-]*:", path), "UNEXPECTED_SCHEME")
    require("\\" not in path and "\x00" not in path, "UNSAFE_PATH_CHARACTER")
    full = (from_doc.parent / path.split("#", 1)[0].split("?", 1)[0]).resolve()
    require(full.is_relative_to(root.resolve()), "LINK_ESCAPES_REPOSITORY")
    require(full.exists(), "MISSING_LOCAL_TARGET:" + path)
    return full


def profile_navigation_valid(anchors: list[str], root: Path) -> bool:
    expected = [PROFILE_DOC_PREFIX + name for name in PROFILE_NAV_FILES]
    return anchors == expected and all(
        (root / name).is_file() for name in PROFILE_NAV_FILES
    )


def png_size(data: bytes, max_bytes: int = 1_000_000) -> tuple[int, int]:
    require(len(data) <= max_bytes, "PNG_TOO_LARGE")
    require(data.startswith(b"\x89PNG\r\n\x1a\n"), "PNG_SIGNATURE")
    offset = 8
    dimensions = None
    first = True
    ended = False
    chunks = 0
    idat_bytes = 0
    idat_seen = False
    idat_closed = False
    while offset < len(data):
        require(offset + 12 <= len(data), "PNG_TRUNCATED_CHUNK")
        size = struct.unpack(">I", data[offset : offset + 4])[0]
        kind = data[offset + 4 : offset + 8]
        require(size <= len(data) - offset - 12, "PNG_INVALID_LENGTH")
        payload = data[offset + 8 : offset + 8 + size]
        expected = struct.unpack(">I", data[offset + 8 + size : offset + 12 + size])[0]
        actual = zlib.crc32(kind + payload) & 0xFFFFFFFF
        require(expected == actual, "PNG_CRC")
        if first:
            require(kind == b"IHDR" and size == 13, "PNG_MISSING_IHDR")
            width, height = struct.unpack(">II", payload[:8])
            require(width > 0 and height > 0, "PNG_BAD_DIMENSIONS")
            dimensions = (width, height)
            first = False
        else:
            require(kind != b"IHDR", "PNG_DUPLICATE_IHDR")
        if kind == b"IDAT":
            require(not idat_closed, "PNG_NONCONSECUTIVE_IDAT")
            idat_seen = True
            idat_bytes += size
        elif idat_seen:
            idat_closed = True
        if kind == b"IEND":
            require(size == 0, "PNG_BAD_IEND")
            ended = True
            require(offset + 12 == len(data), "PNG_TRAILING_DATA")
        offset += 12 + size
        chunks += 1
        require(chunks < 5000, "PNG_CHUNK_LIMIT")
    require(ended and dimensions is not None, "PNG_NO_IEND")
    require(idat_bytes > 0, "PNG_NO_IMAGE_DATA")
    return dimensions


def svg_check(source: bytes) -> None:
    require(len(source) < 50_000, "SVG_TOO_LARGE")
    lowered = source.lower()
    require(b"<!doctype" not in lowered and b"<!entity" not in lowered, "SVG_DOCTYPE")
    try:
        root = ET.fromstring(source)
    except ET.ParseError as exc:
        raise AuditError("SVG_PARSE_ERROR") from exc
    require(root.tag == SVG_NS + "svg", "SVG_ROOT")
    require(root.find(SVG_NS + "title") is not None, "SVG_TITLE")
    allowed = {
        "svg", "defs", "title", "desc", "g", "linearGradient",
        "radialGradient", "stop", "pattern", "clipPath",
        "rect", "path", "ellipse", "circle", "text",
    }
    for item in root.iter():
        tag = item.tag.rsplit("}", 1)[-1]
        require(tag in allowed, "SVG_DISALLOWED_ELEMENT:" + tag)
        for key, value in item.attrib.items():
            attr = key.rsplit("}", 1)[-1].lower()
            require(not attr.startswith("on"), "SVG_EVENT_ATTRIBUTE")
            require(attr not in ("href", "style"), "SVG_LINK_OR_STYLE")
            require(not re.search(r"(?i)javascript:|data:|https?://", value), "SVG_REMOTE_CONTENT")
            require(not re.search(r"(?i)url\(\s*(?!#)", value), "SVG_EXTERNAL_URL_REFERENCE")


def iter_links(text: str) -> list[str]:
    urls: list[str] = []
    fenced = False
    for line in text.splitlines():
        if line.lstrip().startswith(("~~~", FENCE)):
            fenced = not fenced
            continue
        if fenced:
            continue
        for m in MD_LINK_RE.finditer(line):
            urls.append(m.group(1).strip().strip("<>"))
    return urls


def audit(root: Path = ROOT) -> dict[str, object]:
    guide = (root / "README.md").read_text(encoding="utf-8")
    require("[Current approved profile banner](brand/banner-approved-20261030.webp)" in guide,
            "CURRENT_BANNER_GUIDE_MISMATCH")
    require("[Source vector banner](brand/banner.svg)" in guide,
            "VECTOR_BANNER_GUIDE_MISMATCH")
    brand = root / "brand"
    profile = root / "profile/README.md"
    require(profile.is_file(), "ORG_PROFILE_MISSING")
    profile_text = profile.read_text(encoding="utf-8")
    catalog_text = (root / "PROJECT_CATALOG.md").read_text(encoding="utf-8")
    require(catalog_provenance_valid(catalog_text), "CATALOG_PERSONAL_PROVENANCE")
    require("TandemVector Labs" in profile_text, "BRAND_IDENTITY_MISSING")
    require("TandemVector-Labs" in profile_text, "CURRENT_NAMESPACE_MISSING")
    require("not a claim of registered company status" in profile_text, "BRAND_STATUS_CAVEAT_MISSING")
    for owner in ("GOD13emad", "mohammadmohammadzadeh19960-code"):
        require("https://github.com/" + owner in profile_text, "OWNER_LINK_MISSING:" + owner)

    previews = sorted((brand / "social").glob("*.png"), key=lambda p: p.name)
    require([p.name for p in previews] == sorted(EXPECTED_PREVIEWS), "SOCIAL_PREVIEW_SET")
    pngs = [(brand / "avatar.png", (512, 512))]
    avatar_file = brand / "avatar.png"
    require(avatar_file.is_file(), "PNG_FILE_MISSING")
    avatar = avatar_file.read_bytes()
    approved_avatar_blob = hashlib.sha1(f"blob {len(avatar)}\0".encode("ascii") + avatar).hexdigest()
    require(approved_avatar_blob == "296408af322c2c22d9265749b113946db5f17c6a", "AVATAR_NOT_APPROVED_BLOB")
    pngs.extend((x, (1280, 640)) for x in previews)
    for file, dims in pngs:
        require(file.is_file(), "PNG_FILE_MISSING")
        require(png_size(file.read_bytes()) == dims, "PNG_DIMENSIONS:" + file.name)
    # Verify the already-approved raster banner independently of the display markup.
    banner_payload = (brand / "banner-approved-20261030.webp").read_bytes()
    require(10_000 < len(banner_payload) < 200_000, "BANNER_WEBP_SIZE")
    require(banner_payload[:4] == b"RIFF" and banner_payload[8:12] == b"WEBP", "BANNER_WEBP_SIGNATURE")
    require(int.from_bytes(banner_payload[4:8], "little") + 8 == len(banner_payload),
            "BANNER_WEBP_RIFF_LENGTH")
    require(banner_payload[12:16] in (b"VP8 ", b"VP8L", b"VP8X"), "BANNER_WEBP_PAYLOAD")
    banner_blob = hashlib.sha1(
        f"blob {len(banner_payload)}\0".encode("ascii") + banner_payload
    ).hexdigest()
    require(banner_blob == "0b55a3f7bc49163e16f065e3240a0fe241dbb5ee",
            "BANNER_NOT_APPROVED_BLOB")
    for filename in ("banner.svg", "monogram.svg"):
        file = brand / filename
        require(file.is_file(), "SVG_FILE_MISSING:" + filename)
        svg_check(file.read_bytes())

    parser = HTMLImages()
    parser.feed(profile_text)
    require(profile_navigation_valid(parser.anchors, root), "PROFILE_NAVIGATION_TARGETS")
    require(len(parser.images) >= 3, "PROFILE_HTML_IMAGES_MISSING")
    sources: list[str] = []
    for img in parser.images:
        src, alt = img.get("src", ""), img.get("alt", "")
        require(alt.strip(), "PROFILE_IMG_ALT_MISSING")
        if src.startswith("https://"):
            require(src.startswith("https://avatars.githubusercontent.com/u/"), "NON_OWNER_EXTERNAL_IMAGE")
        else:
            require(relative_file(profile, src, root).is_file(), "PROFILE_IMAGE_NOT_FILE")
        sources.append(src)
    require(sources.count("../brand/banner-approved-20261030.webp") == 1, "APPROVED_BANNER_NOT_EMBEDDED")
    require(sum(x.startswith("https://avatars.githubusercontent.com/u/") for x in sources) == 2,
            "COOWNER_AVATAR_COUNT")
    require(coowner_avatars_valid([
        (img.get("src", ""), img.get("alt", "")) for img in parser.images
    ]), "COOWNER_AVATAR_IDENTITY")

    featured = CARD_RE.findall(profile_text)
    require(len(featured) == 4, "FEATURED_CARD_COUNT")
    feature_images = set()
    for alt, path, target in featured:
        require(alt.strip(), "FEATURED_IMG_ALT_EMPTY")
        slug = target.rsplit("/", 1)[-1]
        require(featured_target_allowed(target), "FEATURED_TARGET_NOT_APPROVED")
        require(slug in {"OpenInternetGateway", "FreeNetHub", "remote-commander-browser", "ChatGPTRemoteCommander"},
                "FEATURED_UNKNOWN_TARGET")
        approved_blob = None
        if slug in FEATURED_HERO:
            expected_path, dimensions, approved_blob = FEATURED_HERO[slug]
        elif slug in FEATURED_SCREENSHOTS:
            expected_path, dimensions = FEATURED_SCREENSHOTS[slug]
        else:
            expected_path, dimensions = f"../brand/social/{slug}.png", (1280, 640)
            require(f"{slug}.png" in EXPECTED_PREVIEWS, "FEATURED_SOCIAL_UNKNOWN")
        require(path == expected_path, "FEATURED_IMG_NOT_CANONICAL")
        img = relative_file(profile, path, root)
        require(img.is_file(), "FEATURED_IMG_NOT_LOCAL")
        payload = img.read_bytes()
        require(png_size(payload, max_bytes=2_100_000 if approved_blob else 1_000_000) == dimensions,
                "FEATURED_IMG_DIMENSIONS")
        if approved_blob:
            actual_blob = hashlib.sha1(f"blob {len(payload)}\0".encode("ascii") + payload).hexdigest()
            require(actual_blob == approved_blob, "FEATURED_HERO_BYTES_CHANGED")
        feature_images.add(path)
    require(len(feature_images) == 4, "FEATURED_IMAGE_REPEATED")

    checked, excluded, markdown_count = 0, 0, 0
    for doc in tracked_markdown_docs(root):
        markdown_count += 1
        for link in iter_links(doc.read_text(encoding="utf-8")):
            if link.startswith(("https://", "http://", "#", "mailto:")):
                excluded += 1
                continue
            if link:
                relative_file(doc, link, root)
                checked += 1
    require(markdown_count > 3, "NO_MARKDOWN_SCOPE")
    return {
        "status": "PASS",
        "markdown_files": markdown_count,
        "relative_markdown_links": checked,
        "external_and_anchor_links_excluded": excluded,
        "preview_pngs": len(previews),
        "avatar_pngs": 1,
        "svg_files": 2,
        "featured_cards": len(featured),
        "verified_primary_navigation_links": len(parser.anchors),
        "owner_avatar_links": 2,
        "only_local_artwork_and_public_owner_avatars": True,
    }


def self_test() -> None:
    def chunk(kind: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(kind + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(
        b"IDAT", zlib.compress(b"\x00\x00\x00\x00\xff")
    ) + chunk(b"IEND", b"")
    require(png_size(png) == (1, 1), "TEST_VALID_PNG")
    # CRC and dimensions alone cannot establish that the image contains pixels.
    sig = b"\x89PNG\r\n\x1a\n"
    header = chunk(b"IHDR", ihdr)
    image = chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00\xff"))
    end = chunk(b"IEND", b"")
    for candidate, code in (
        (sig + header + end, "PNG_NO_IMAGE_DATA"),
        (sig + header + chunk(b"IDAT", b"") + end, "PNG_NO_IMAGE_DATA"),
        (sig + header + header + image + end, "PNG_DUPLICATE_IHDR"),
        (sig + header + image + chunk(b"tEXt", b"note\x00ok") + image + end,
         "PNG_NONCONSECUTIVE_IDAT"),
    ):
        try:
            png_size(candidate)
        except AuditError as exc:
            require(str(exc) == code, "TEST_UNEXPECTED_PNG_ERROR")
        else:
            raise AssertionError("MALFORMED_PNG_NOT_REJECTED:" + code)
    bad = bytearray(png)
    bad[-6] ^= 1
    try:
        png_size(bytes(bad))
        raise AssertionError("CRC_MUTATION_NOT_REJECTED")
    except AuditError:
        pass

    svg_check(b'<svg xmlns="http://www.w3.org/2000/svg"><title>Test</title></svg>')
    try:
        svg_check(b'<svg xmlns="http://www.w3.org/2000/svg"><title>Test</title><script/></svg>')
        raise AssertionError("SVG_SCRIPT_NOT_REJECTED")
    except AuditError:
        pass

    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp)
        (base / "a").mkdir()
        (base / "a" / "exists.md").write_text("ok", encoding="utf-8")
        require(relative_file(base / "a" / "profile.md", "exists.md", base).is_file(),
                "TEST_RELATIVE_LINK")
        for candidate in ("../../outside", "/etc/passwd", "https://bad.example"):
            try:
                relative_file(base / "a" / "profile.md", candidate, base)
                raise AssertionError("UNSAFE_LINK_NOT_REJECTED")
            except AuditError:
                pass
    # A machine-local ignored Markdown file must not poison accepted Git source QA.
    with tempfile.TemporaryDirectory() as temp:
        from unittest.mock import patch
        base = Path(temp)
        (base / "tracked.md").write_text("ok", encoding="utf-8")
        (base / "ignored.md").write_text("[broken](missing.md)", encoding="utf-8")
        fixture = subprocess.CompletedProcess(
            args=["git"], returncode=0, stdout=b"tracked.md\x00", stderr=b"")
        with patch("subprocess.run", return_value=fixture):
            require(tracked_markdown_docs(base) == [base / "tracked.md"],
                    "TEST_IGNORED_MARKDOWN_EXCLUDED")
        (base / "tracked.md").unlink()
        with patch("subprocess.run", return_value=fixture):
            try:
                tracked_markdown_docs(base)
            except AuditError as exc:
                require(str(exc) == "TRACKED_MARKDOWN_NOT_REGULAR",
                        "TEST_MISSING_TRACKED_MARKDOWN_REASON")
            else:
                raise AssertionError("TEST_MISSING_TRACKED_MARKDOWN_NOT_REJECTED")

    mixed_case = [
        PureWindowsPath("remote-commander-browser.png"),
        PureWindowsPath("TaskbarMonitorEnhanced.png"),
    ]
    require([p.name for p in sorted(mixed_case, key=lambda p: p.name)] ==
            sorted(p.name for p in mixed_case), "TEST_PORTABLE_PREVIEW_ORDER")
    require(featured_target_allowed(
            "https://github.com/GOD13emad/remote-commander-browser"),
            "TEST_PERSONAL_BROWSER_TARGET")
    require(not featured_target_allowed(
            "https://github.com/GOD13emad/FreeNetHub"),
            "TEST_BROWSER_TARGET_MISMATCH")
    require(not featured_target_allowed(
            "https://github.com/TandemVector-Labs/remote-commander-browser"),
            "TEST_STALE_BROWSER_TARGET")
    owners = [
        ("https://avatars.githubusercontent.com/u/94546844?v=4", "GOD13emad GitHub avatar"),
        ("https://avatars.githubusercontent.com/u/332195122?v=4", "MMZ GitHub avatar"),
    ]
    require(coowner_avatars_valid(owners), "TEST_APPROVED_COOWNER_IDENTITIES")
    require(not coowner_avatars_valid([owners[0], owners[0]]),
            "TEST_REPEATED_COOWNER_AVATAR_NOT_REJECTED")
    require(not coowner_avatars_valid([
        owners[0], ("https://avatars.githubusercontent.com/u/111111?v=4", "MMZ GitHub avatar")
    ]), "TEST_UNAPPROVED_AVATAR_ID_NOT_REJECTED")
    require(not coowner_avatars_valid([
        owners[0], (owners[1][0], "GOD13emad GitHub avatar")
    ]), "TEST_MISMATCHED_AVATAR_ALT_NOT_REJECTED")
    catalog = (ROOT / "PROJECT_CATALOG.md").read_text(encoding="utf-8")
    require(catalog_provenance_valid(catalog), "TEST_VALID_PERSONAL_ORIGINAL_CATALOG")
    require(not catalog_provenance_valid(catalog.replace(
        "## Independent personal-source projects with organization collaboration forks",
        "## Projects originating in this organization", 1)),
        "TEST_FALSE_ORGANIZATION_ORIGIN_NOT_REJECTED")
    require(not catalog_provenance_valid(catalog.replace(
        "https://github.com/TandemVector-Labs/remote-commander-browser-fork",
        "https://github.com/TandemVector-Labs/remote-commander-browser", 1)),
        "TEST_STALE_BROWSER_ORGANIZATION_FORK_NOT_REJECTED")
    require(not catalog_provenance_valid(catalog.replace(
        "[Code](https://github.com/GOD13emad/AppearanceStudio-Core)",
        "[Code](https://github.com/TandemVector-Labs/AppearanceStudio-Core)", 1)),
        "TEST_PERSONAL_APPEARANCE_SOURCE_MISMATCH_NOT_REJECTED")
    nav = HTMLImages()
    nav.feed((ROOT / "profile/README.md").read_text(encoding="utf-8"))
    require(profile_navigation_valid(nav.anchors, ROOT), "TEST_VALID_PROFILE_NAVIGATION")
    require(not profile_navigation_valid(nav.anchors[:-1], ROOT), "TEST_MISSING_NAVIGATION")
    require(not profile_navigation_valid([nav.anchors[0]] + nav.anchors[:-1], ROOT), "TEST_DUPLICATE_NAVIGATION")
    altered = list(nav.anchors)
    altered[0] = PROFILE_DOC_PREFIX + "MISSING.md"
    require(not profile_navigation_valid(altered, ROOT), "TEST_STALE_NAVIGATION_TARGET")
    altered[0] = "https://example.invalid/PROJECT_CATALOG.md"
    require(not profile_navigation_valid(altered, ROOT), "TEST_EXTERNAL_NAVIGATION_TARGET")
    with tempfile.TemporaryDirectory() as temp:
        require(not profile_navigation_valid(nav.anchors, Path(temp)), "TEST_MISSING_NAVIGATION_FILE")
    print(json.dumps({"selftest": "PASS", "cases": 32}, sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    try:
        if args.self_test:
            self_test()
        else:
            print(json.dumps(audit(), sort_keys=True))
    except (AuditError, OSError, UnicodeError) as exc:
        print(json.dumps({"status": "FAIL", "reason": str(exc)}))
        sys.exit(1)
