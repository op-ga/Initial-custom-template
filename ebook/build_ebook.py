"""import sys
from pathlib import Path

# Allow importing shared path resolver from ../media_core
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "media_core"))

from paths import get_perimeter_paths, find_panels"""
import sys
from pathlib import Path

# Ensure repo root is on sys.path even when run from inside a subfolder
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from media_core.paths import get_perimeter_paths, find_panels

PATHS = get_perimeter_paths(__file__)
PERIMETER_DIR = PATHS["perimeter"]          # .../ebook
STORY_DIR = PERIMETER_DIR / "story_text"    # .../ebook/story_text
OUTPUT_DIR = PATHS["output"]                # .../ebook/output


def main() -> None:
    hd_panels = find_panels(resolution="HD")
    output_pdf = OUTPUT_DIR / "story_ebook.pdf"

    print(f"[ebook] Found {len(hd_panels)} HD panels in {PATHS['media_data']}")
    print(f"[ebook] Writing PDF strictly inside: {output_pdf}")
    # Insert ReportLab PDF / PDF/A generation logic here


if __name__ == "__main__":
    main()
