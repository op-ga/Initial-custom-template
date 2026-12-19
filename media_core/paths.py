from pathlib import Path
import re

MEDIA_CORE_DIR = Path(__file__).resolve().parent
REPO_ROOT = MEDIA_CORE_DIR.parent

# Stage directories (created on demand; backward-compatible with Pending_OCT26)
ACTIVE_DIR = MEDIA_CORE_DIR / "01_Active"
COMPLETED_DIR = MEDIA_CORE_DIR / "02_Completed_Sources"
BACKLOG_DIR = MEDIA_CORE_DIR / "03_Backlog"
LEGACY_DATA_DIR = MEDIA_CORE_DIR / "Pending_OCT26"

# Default DATA_DIR prefers 01_Active if populated, otherwise falls back to Pending_OCT26
DATA_DIR = ACTIVE_DIR if ACTIVE_DIR.is_dir() else LEGACY_DATA_DIR


def get_search_roots(include_backlog: bool = False) -> list[Path]:
    """Return existing media roots in priority order without hardcoding set names."""
    candidates = [ACTIVE_DIR, COMPLETED_DIR, LEGACY_DATA_DIR]
    if include_backlog:
        candidates.append(BACKLOG_DIR)
    return [p for p in candidates if p.is_dir()]


def resolve_prefix_root(prefix: str, include_backlog: bool = True) -> Path | None:
    """Locate which stage directory holds a given anthology prefix."""
    suffix = f"{prefix}_Abridged-stories.json"
    for root in get_search_roots(include_backlog=include_backlog):
        if (root / "_Content_Source" / "_Masters" / suffix).is_file():
            return root
        if (root / suffix).is_file():
            return root
        if (root / prefix).is_dir():
            return root
    return None


def get_perimeter_paths(script_file: str, prefix: str | None = None) -> dict[str, Path]:
    """Return isolated paths for any downstream builder (ebook, epub, vbook, video)."""
    perimeter_dir = Path(script_file).resolve().parent
    output_dir = perimeter_dir / "output"
    output_dir.mkdir(parents=True, exist_ok=True)

    media_root = (resolve_prefix_root(prefix) if prefix else None) or DATA_DIR
    return {
        "perimeter": perimeter_dir,
        "media_data": media_root,
        "output": output_dir,
    }


def _natural_sort_key(path: Path) -> list:
    """Sort No3-1, No3-2, ..., No3-10 numerically rather than alphabetically."""
    return [int(text) if text.isdigit() else text.lower() for text in re.split(r"(\d+)", path.name)]


def find_panels(resolution: str = "HD", prefix: str | None = None) -> list[Path]:
    """Find upscaled panel JPEGs across active/completed roots (or one prefix)."""
    roots = [resolve_prefix_root(prefix)] if prefix else get_search_roots(include_backlog=False)
    roots = [r for r in roots if r is not None and r.exists()]

    pattern = "*_Panels/_4K/*_4K_3840x2160.jpg" if resolution.upper() == "4K" else "*_Panels/*_HD_1920x1080.jpg"
    files: list[Path] = []
    for root in roots:
        search_base = (root / prefix) if (prefix and (root / prefix).is_dir()) else root
        files.extend(search_base.rglob(pattern))

    return sorted(files, key=_natural_sort_key)
