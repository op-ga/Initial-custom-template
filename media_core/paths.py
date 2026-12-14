from pathlib import Path
import re

# Canonical locations derived from this file's position in media_core/
MEDIA_CORE_DIR = Path(__file__).resolve().parent
REPO_ROOT = MEDIA_CORE_DIR.parent
DATA_DIR = MEDIA_CORE_DIR / "Pending_OCT26"


def get_perimeter_paths(script_file: str) -> dict[str, Path]:
    """
    Returns strictly isolated paths for a downstream builder (ebook, vbook, or video).
    - 'perimeter': The builder's root folder (e.g., .../ebook)
    - 'media_data': Read-only path to media_core/Pending_OCT26
    - 'output': Write-only output folder inside the caller's perimeter
    """
    perimeter_dir = Path(script_file).resolve().parent
    output_dir = perimeter_dir / "output"
    output_dir.mkdir(parents=True, exist_ok=True)

    return {
        "perimeter": perimeter_dir,
        "media_data": DATA_DIR,
        "output": output_dir,
    }


def _natural_sort_key(path: Path) -> list:
    """Sorts No3-1, No3-2, ..., No3-10 numerically rather than alphabetically."""
    return [int(text) if text.isdigit() else text.lower() for text in re.split(r"(\d+)", path.name)]


def find_panels(resolution: str = "HD") -> list[Path]:
    """
    Finds all upscaled panel JPEGs in media_core/Pending_OCT26 in natural order.
    resolution: 'HD' (1920x1080) or '4K' (3840x2160)
    """
    if not DATA_DIR.exists():
        raise FileNotFoundError(f"Missing media data directory: {DATA_DIR}")

    if resolution.upper() == "4K":
        files = list(DATA_DIR.glob("*_Panels/_4K/*_4K_3840x2160.jpg"))
    else:
        files = list(DATA_DIR.glob("*_Panels/*_HD_1920x1080.jpg"))

    return sorted(files, key=_natural_sort_key)
