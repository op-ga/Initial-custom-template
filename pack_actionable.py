import argparse
import json
import shutil
import sys
import tarfile
import hashlib
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
EBOOK_DIR = REPO_ROOT / "ebook"
if str(EBOOK_DIR) not in sys.path:
    sys.path.insert(0, str(EBOOK_DIR))

from assets import (
    OUTPUT_EBOOK_DIR,
    get_anthology_meta,
)
from config import VALID_DEVICES, get_device_profile
from media_core.paths import (
    ACTIVE_DIR,
    BACKLOG_DIR,
    COMPLETED_DIR,
    get_search_roots,
    resolve_prefix_root,
)

MANIFEST_PATH = REPO_ROOT / "sets_manifest.json"

DEFAULT_TARGETS = (
    "pdf",
    "epub",
    "vbook",
    "video",
    "wall_art",
    "calendar",
)

BUILDER_OUTPUT_DIRS = {
    "pdf": Path(OUTPUT_EBOOK_DIR),
    "epub": REPO_ROOT / "epub" / "output",
    "vbook": REPO_ROOT / "vbook" / "output",
    "video": REPO_ROOT / "video" / "output",
    "wall_art": REPO_ROOT / "wall_art" / "output",
    "calendar": REPO_ROOT / "calendar" / "output",
}

EXCLUDE_NAMES = {"__pycache__", ".temp_banners", ".git"}


def should_skip(path: Path) -> bool:
    return any(part in EXCLUDE_NAMES or part.endswith(".pyc") for part in path.parts)


def discover_all_stages() -> dict[str, str]:
    """Scan Active, Completed, and Backlog roots for all anthology prefixes."""
    stage_map: dict[str, str] = {}
    stage_labels = {
        ACTIVE_DIR: "ACTIVE",
        COMPLETED_DIR: "COMPLETED",
        BACKLOG_DIR: "BACKLOG",
    }
    suffix = "_Abridged-stories.json"
    for root in get_search_roots(include_backlog=True):
        label = stage_labels.get(root, root.name)
        for scan_dir in (root / "_Content_Source" / "_Masters", root):
            if not scan_dir.is_dir():
                continue
            for entry in sorted(scan_dir.iterdir()):
                if entry.is_file() and entry.name.endswith(suffix):
                    prefix = entry.name[: -len(suffix)]
                    if prefix not in stage_map:
                        stage_map[prefix] = label
        for entry in sorted(root.iterdir()):
            if entry.is_dir() and not entry.name.startswith("_") and entry.name not in stage_map:
                stage_map[entry.name] = label
    return stage_map


# --------------------------------------------------
# Manifest Sync, Stage Promotion & Status Table
# --------------------------------------------------
def sync_manifest() -> dict:
    """Auto-discover all sets across Active, Completed, and Backlog and sync manifest."""
    if MANIFEST_PATH.is_file():
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    else:
        manifest = {"targets_schema": list(DEFAULT_TARGETS), "sets": {}}

    schema = manifest.setdefault("targets_schema", list(DEFAULT_TARGETS))
    sets = manifest.setdefault("sets", {})
    discovered_stages = discover_all_stages()
    changed = False

    for prefix, stage in discovered_stages.items():
        if prefix not in sets:
            meta = get_anthology_meta(prefix)
            sets[prefix] = {
                "title": meta.get("title") or prefix,
                "stage": stage,
                "targets": {t: "pending" for t in schema},
            }
            changed = True
        else:
            if sets[prefix].get("stage") != stage:
                sets[prefix]["stage"] = stage
                sets[prefix].pop("present_on_disk", None)
                sets[prefix].pop("source_subdir", None)
                changed = True
            targets = sets[prefix].setdefault("targets", {})
            for t in schema:
                if t not in targets:
                    targets[t] = "pending"
                    changed = True

    for prefix, info in sets.items():
        current_stage = discovered_stages.get(prefix, "NONE")
        if info.get("stage") != current_stage:
            info["stage"] = current_stage
            info.pop("present_on_disk", None)
            info.pop("source_subdir", None)
            changed = True

    if changed or not MANIFEST_PATH.is_file():
        MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    return manifest


def update_target_status(prefix: str, target: str, status: str) -> None:
    manifest = sync_manifest()
    if prefix in manifest["sets"]:
        manifest["sets"][prefix]["targets"][target] = status
        MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def move_set_stage(prefix: str, to_stage: str) -> int:
    """Move a set's panel folder and master/theme JSONs between Backlog -> Active -> Completed."""
    src_root = resolve_prefix_root(prefix, include_backlog=True)
    if not src_root:
        print(f"[FAIL] Could not find '{prefix}' in Active, Completed, or Backlog.")
        return 1

    dest_root = ACTIVE_DIR if to_stage == "active" else COMPLETED_DIR
    if src_root == dest_root:
        print(f"[OK] '{prefix}' is already in {dest_root.name}.")
        return 0

    (dest_root / "_Content_Source" / "_Masters").mkdir(parents=True, exist_ok=True)

    src_panels = src_root / prefix
    if src_panels.is_dir():
        shutil.move(str(src_panels), str(dest_root / prefix))

    for rel_dir in (Path("_Content_Source/_Masters"), Path(".")):
        for pattern in (f"{prefix}_Abridged-stories.json", f"{prefix}_publishing_theme.json"):
            src_file = src_root / rel_dir / pattern
            if src_file.is_file():
                target_dir = dest_root / "_Content_Source" / "_Masters"
                shutil.move(str(src_file), str(target_dir / pattern))

    print(f"[MOVED] {prefix}: {src_root.name} -> {dest_root.name}")
    return 0


def print_status(manifest: dict) -> None:
    schema = manifest.get("targets_schema", list(DEFAULT_TARGETS))
    sets = manifest.get("sets", {})
    if not sets:
        print("No anthology sets discovered yet.")
        return

    header = f"{'PREFIX':<22} | {'STAGE':<9} | " + " | ".join(f"{t.upper():<8}" for t in schema)
    print(header)
    print("-" * len(header))
    for prefix, info in sets.items():
        stage = info.get("stage", "NONE")
        row = " | ".join(f"{info['targets'].get(t, 'pending'):<8}" for t in schema)
        print(f"{prefix:<22} | {stage:<9} | {row}")


# --------------------------------------------------
# Archive Builder & CLI Entrypoint
# --------------------------------------------------
def _resolve_set_output_stems(prefix: str) -> set[str]:
    stems = {prefix, prefix.strip("[]")}
    meta = get_anthology_meta(prefix)
    out_name = (meta.get("output_filename") or "").strip()
    if out_name:
        base_stem = Path(out_name).stem
        stems.add(base_stem)
        for dev in VALID_DEVICES:
            resolved = get_device_profile(dev).resolve_output_filename(out_name)
            stems.add(Path(resolved).stem)
    return {s.lower() for s in stems if s}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_actionable_archive(
    target_filter: str | None = None,
    prefix_filter: str | None = None,
) -> int:
    manifest = sync_manifest()
    sets = manifest.get("sets", {})

    actionable_sets = {}
    for prefix, info in sets.items():
        if prefix_filter and prefix != prefix_filter:
            continue
        if info.get("stage", "NONE") == "NONE":
            continue
        targets = info.get("targets", {})
        if target_filter:
            pending = [target_filter] if targets.get(target_filter) != "done" else []
        else:
            pending = [t for t, status in targets.items() if status != "done"]

        if pending:
            actionable_sets[prefix] = {**info, "pending_targets": pending}

    if not actionable_sets:
        print("[OK] Nothing actionable on disk! All matching targets are marked 'done'.")
        return 0

    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    tag = prefix_filter or target_filter or "all"
    archive_path = REPO_ROOT / f"actionable_{tag}_{stamp}.tar"

    added_files = 0
    checksums = []
    with tarfile.open(archive_path, "w") as tar:
        def _add(file_path: Path):
            nonlocal added_files
            rel = file_path.relative_to(REPO_ROOT).as_posix()
            checksums.append({"path": rel, "sha256": _sha256(file_path)})
            tar.add(file_path, arcname=rel)
            added_files += 1

        _add(MANIFEST_PATH)

        for cfg_dir in (REPO_ROOT / "ebook" / "configs", REPO_ROOT / "epub" / "configs"):
            if cfg_dir.is_dir():
                for f in cfg_dir.rglob("*"):
                    if f.is_file() and not should_skip(f):
                        _add(f)

        for prefix, info in actionable_sets.items():
            root = resolve_prefix_root(prefix, include_backlog=True)
            if root:
                source_candidates = [
                    root / prefix,
                    root / "_Content_Source" / "_Masters" / f"{prefix}_Abridged-stories.json",
                    root / "_Content_Source" / "_Masters" / f"{prefix}_publishing_theme.json",
                    root / f"{prefix}_Abridged-stories.json",
                    root / f"{prefix}_publishing_theme.json",
                ]
                for cand in source_candidates:
                    if cand.is_dir():
                        for f in cand.rglob("*"):
                            if f.is_file() and not should_skip(f):
                                _add(f)
                    elif cand.is_file() and not should_skip(cand):
                        _add(cand)

            valid_stems = _resolve_set_output_stems(prefix)
            for t in info["pending_targets"]:
                out_dir = BUILDER_OUTPUT_DIRS.get(t)
                if out_dir and out_dir.is_dir():
                    for f in out_dir.rglob("*"):
                        if not f.is_file() or should_skip(f):
                            continue
                        if any(stem in f.name.lower() for stem in valid_stems):
                            _add(f)

        meta_tmp = REPO_ROOT / f".tmp_bundle_meta_{stamp}.json"
        meta_tmp.write_text(
            json.dumps({"sets": actionable_sets, "files": checksums}, indent=2),
            encoding="utf-8",
        )
        tar.add(meta_tmp, arcname="_bundle_manifest.json")
        meta_tmp.unlink(missing_ok=True)

    size_mb = archive_path.stat().st_size / (1024 * 1024)
    print(f"[PACKED] {archive_path.name} ({size_mb:.1f} MB, {added_files} files)")
    for prefix, info in actionable_sets.items():
        print(f"  - {prefix} [{info.get('stage')}]: pending -> {', '.join(info['pending_targets'])}")
    return 0


def unpack_archive(
    archive_path: Path, 
    verify: bool = True
) -> int:
    if not archive_path.is_file():
        print(f"[FAIL] Archive not found: {archive_path}")
        return 1

    with tarfile.open(archive_path, "r") as tar:
        meta_member = tar.extractfile("_bundle_manifest.json")
        bundle_meta = json.loads(meta_member.read().decode("utf-8")) if meta_member else {}

        for member in tar.getmembers():
            if member.name == "_bundle_manifest.json":
                continue
            target = (REPO_ROOT / member.name).resolve()
            if not str(target).startswith(str(REPO_ROOT)):
                raise ValueError(f"Unsafe path in archive: {member.name}")
            tar.extract(member, path=REPO_ROOT, filter="data")

    if verify and bundle_meta.get("files"):
        for entry in bundle_meta["files"]:
            fpath = REPO_ROOT / entry["path"]
            if not fpath.is_file() or _sha256(fpath) != entry["sha256"]:
                raise RuntimeError(f"Checksum mismatch on {entry['path']}")

    print(f"[RESTORED] Unpacked and verified {archive_path.name} into {REPO_ROOT}")
    print_status(sync_manifest())
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Dynamically track, promote, and package actionable media sets."
    )
    parser.add_argument(
        "target",
        nargs="?",
        help="'unpack', or an optional single target filter (e.g. pdf, epub, vbook, video).",
    )
    parser.add_argument(
        "archive",
        nargs="?",
        type=Path,
        help="Path to .tar archive when using 'unpack'.",
    )
    parser.add_argument(
        "--prefix",
        metavar="PREFIX",
        help="Package only one specific anthology prefix (e.g. Xmas2_1x36).",
    )
    parser.add_argument(
        "--no-verify",
        action="store_true",
        help="Skip SHA-256 verification during unpack.",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Sync with disk and display status table across all stages.",
    )
    parser.add_argument(
        "--promote",
        metavar="PREFIX",
        help="Move a pre-staged set from 03_Backlog into 01_Active.",
    )
    parser.add_argument(
        "--complete",
        metavar="PREFIX",
        help="Move a finished set from 01_Active into 02_Completed_Sources.",
    )
    parser.add_argument(
        "--mark",
        nargs=3,
        metavar=("PREFIX", "TARGET", "STATUS"),
        help="Manually update status (e.g. --mark Xmas2_1x36 pdf done).",
    )
    args = parser.parse_args()

    if args.promote:
        rc = move_set_stage(args.promote, to_stage="active")
        print_status(sync_manifest())
        sys.exit(rc)

    if args.complete:
        rc = move_set_stage(args.complete, to_stage="completed")
        print_status(sync_manifest())
        sys.exit(rc)

    if args.mark:
        update_target_status(args.mark[0], args.mark[1], args.mark[2])
        print_status(sync_manifest())
        sys.exit(0)

    if args.status:
        print_status(sync_manifest())
        sys.exit(0)

    if args.target == "unpack":
        if not args.archive:
            parser.error("Specify the .tar archive path to unpack.")
        sys.exit(unpack_archive(args.archive, verify=not args.no_verify))

    sys.exit(build_actionable_archive(target_filter=args.target, prefix_filter=args.prefix))
