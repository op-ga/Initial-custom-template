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
PERIMETER_DIR = PATHS["perimeter"]      # .../vbook
AUDIO_DIR = PERIMETER_DIR / "audio"     # .../vbook/audio
OUTPUT_DIR = PATHS["output"]            # .../vbook/output


def main() -> None:
    hd_panels = find_panels(resolution="HD")
    output_mp4 = OUTPUT_DIR / "story_vbook_1080p.mp4"

    print(f"[vbook] Found {len(hd_panels)} HD panels in {PATHS['media_data']}")
    print(f"[vbook] Reading audio from: {AUDIO_DIR}")
    print(f"[vbook] Writing MP4 strictly inside: {output_mp4}")
    # Insert MoviePy / FFmpeg narrated slideshow logic here


if __name__ == "__main__":
    main()
