"""import sys
from pathlib import Path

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
PERIMETER_DIR = PATHS["perimeter"]          # .../video
TIMELINE_DIR = PERIMETER_DIR / "timelines"  # .../video/timelines
OUTPUT_DIR = PATHS["output"]                # .../video/output


def main() -> None:
    uhd_panels = find_panels(resolution="4K")
    output_mp4 = OUTPUT_DIR / "story_master_4k.mp4"

    print(f"[video] Found {len(uhd_panels)} 4K panels in {PATHS['media_data']}")
    print(f"[video] Reading timelines from: {TIMELINE_DIR}")
    print(f"[video] Writing 4K MP4 strictly inside: {output_mp4}")
    # Insert FFmpeg 4K rendering logic here


if __name__ == "__main__":
    main()
