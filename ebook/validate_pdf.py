import argparse
import re
import sys
from pathlib import Path
from pypdf import PdfReader

EBOOK_DIR = Path(__file__).resolve().parent
if str(EBOOK_DIR) not in sys.path:
    sys.path.insert(0, str(EBOOK_DIR))

from assets import (
    OUTPUT_EBOOK_DIR,
    discover_anthology_prefixes,
    get_anthology_meta,
    get_anthology_palette,
    get_layout_mode,
    get_story_assets,
)
from config import DEFAULT_DEVICE, VALID_DEVICES, get_device_profile

# Import story loader & collection grouper from build-abridged.py
import importlib.util

_spec = importlib.util.spec_from_file_location(
    "build_abridged", str(EBOOK_DIR / "build-abridged.py")
)
_builder = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_builder)


def compute_expected_pages(prefix: str, layout_override: str | None = None) -> int:
    """Dynamically calculate exact expected page count from anthology JSON & layout."""
    stories_path = _builder._resolve_stories_json_path(prefix)
    tales = _builder.load_and_validate_tales(stories_path)
    meta = get_anthology_meta(prefix)
    primary_hex, accent_hex = get_anthology_palette(prefix)

    collections = _builder.group_tales_by_collection(
        tales,
        prefix=prefix,
        layout_override=layout_override,
        meta=meta,
        anthology_primary_hex=primary_hex,
        anthology_accent_hex=accent_hex,
    )

    # 1 Cover + 1 Archive Home + 1 Collection Index page per collection
    total_pages = 2 + len(collections)

    for tale in tales:
        assets = get_story_assets(
            tale["id"], prefix=prefix, layout_override=layout_override
        )
        mode = get_layout_mode(
            prefix=prefix,
            story_config=assets.get("config"),
            cli_override=layout_override,
        )
        # Spread modes use 2 pages per story (Splash + Content); Classic uses 1 page
        total_pages += 1 if mode == "classic" else 2

    return total_pages


def validate_pdf(pdf_path: str, expected_pages: int | None = None) -> int:
    path = Path(pdf_path)
    if not path.is_file():
        print(f"[FAIL] PDF not found: {path}")
        return 1

    reader = PdfReader(str(path))
    actual_pages = len(reader.pages)
    errors = []

    if expected_pages is not None and actual_pages != expected_pages:
        errors.append(
            f"Page count mismatch: expected {expected_pages}, got {actual_pages}"
        )

    blank_pages = []
    wrapped_footers = []
    broken_links = 0

    for idx, page in enumerate(reader.pages, start=1):
        raw_text = page.extract_text() or ""
        lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]

        # Filter out standard HUD header/footer lines to detect empty overflow pages
        body_lines = [
            ln
            for ln in lines
            if not ln.startswith("SYS.HUD //")
            and not ln.startswith("ARCHIVE //")
            and not re.match(r"^PAGE \d+ OF \d+$", ln)
            and not ln.startswith("©")
        ]
        if idx > 1 and len(body_lines) == 0:
            blank_pages.append(idx)

        # Detect wrapped story counters like "STORY 01 /\n12"
        if re.search(r"STORY\s+\d{2}\s*/\s*\n\s*\d{2}", raw_text):
            wrapped_footers.append(idx)

        # Verify internal link annotations have a destination
        annots = page.get("/Annots") or []
        for annot_ref in annots:
            annot = annot_ref.get_object()
            if annot.get("/Subtype") == "/Link" and "/Dest" not in annot and "/A" not in annot:
                broken_links += 1

    if blank_pages:
        errors.append(f"Empty HUD-only pages detected: {blank_pages}")
    if wrapped_footers:
        errors.append(f"Wrapped footer numbers detected on pages: {wrapped_footers}")
    if broken_links:
        errors.append(f"Broken internal link annotations detected: {broken_links}")

    if errors:
        print(f"[FAIL] Validation failed for {path.name}:")
        for err in errors:
            print(f"  - {err}")
        return 1

    print(
        f"[PASS] {path.name}: {actual_pages} pages, 0 blank pages, "
        "0 footer wraps, all internal links valid."
    )
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Validate generated anthology PDFs.")
    parser.add_argument(
        "pdf_path", nargs="?", help="Optional explicit path to a PDF file."
    )
    parser.add_argument(
        "--prefix", help="Anthology prefix (e.g. Xmas_1x36, Halloween_1x31)."
    )
    parser.add_argument(
        "--device",
        choices=(*VALID_DEVICES, "all"),
        default=DEFAULT_DEVICE,
        help="Device profile (desktop, tablet, mobile, or all).",
    )
    parser.add_argument(
        "--layout",
        help="Optional layout override (classic, spread_a, spread_b) used during build.",
    )
    parser.add_argument(
        "--pages",
        type=int,
        default=None,
        help="Optional manual page count override (auto-calculated from JSON if omitted).",
    )
    args = parser.parse_args()

    if args.pdf_path:
        sys.exit(validate_pdf(args.pdf_path, expected_pages=args.pages))

    prefixes = [args.prefix] if args.prefix else discover_anthology_prefixes()
    if not prefixes:
        print("[FAIL] No anthology prefixes found and no PDF path supplied.")
        sys.exit(1)

    target_devices = VALID_DEVICES if args.device == "all" else (args.device,)
    exit_code = 0

    for pref in prefixes:
        expected = (
            args.pages
            if args.pages is not None
            else compute_expected_pages(pref, layout_override=args.layout)
        )
        meta = get_anthology_meta(pref)
        base_name = meta.get("output_filename") or f"{pref.strip('[]')}.pdf"

        for dev in target_devices:
            profile = get_device_profile(dev)
            resolved_name = profile.resolve_output_filename(base_name)
            target = str(Path(OUTPUT_EBOOK_DIR) / resolved_name)
            if validate_pdf(target, expected_pages=expected) != 0:
                exit_code = 1

    sys.exit(exit_code)
