from datetime import datetime
import os
import re
import shutil
from PIL import Image

# ============================================================
# CONFIGURATION (Codespaces / Linux Paths)
# ============================================================

from pathlib import Path
from paths import MEDIA_CORE_DIR, DATA_DIR

# Always reads and writes inside media_core/Pending_OCT26 regardless of current working directory
INPUT_DIR = DATA_DIR

"""BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPT_DIR = str(DATA_DIR)
ARCHIVE_DIR = os.path.join(SCRIPT_DIR, "_Done_Masters")"""

SCRIPT_DIR = INPUT_DIR
ARCHIVE_DIR = os.path.join(INPUT_DIR, "_Done_Masters")

IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")

TARGET_WIDTH = 1920
TARGET_HEIGHT = 1080


# ============================================================
# HELPER FUNCTIONS
# ============================================================


def parse_filename_and_grid(filename):
    """Extract Story ID (e.g. No5) and Grid size (e.g. 3x4)."""
    stem = os.path.splitext(filename)[0]

    id_match = re.search(r"No_?(\d+)", stem, re.IGNORECASE)
    if id_match:
        base_prefix = f"No{id_match.group(1)}"
    else:
        base_prefix = stem

    grid_match = re.search(r"(?<!\d)(\d+)x(\d+)(?!\d)", stem, re.IGNORECASE)
    if grid_match:
        cols = int(grid_match.group(1))
        rows = int(grid_match.group(2))
        if cols <= 0 or rows <= 0:
            raise ValueError(f"Invalid grid dimensions in filename: {filename}")
    else:
        cols, rows = 3, 3

    return base_prefix, cols, rows


def generate_unique_archive_path(destination_path):
    """Prevent overwriting existing archive files."""
    if not os.path.exists(destination_path):
        return destination_path

    folder = os.path.dirname(destination_path)
    filename = os.path.basename(destination_path)
    stem, ext = os.path.splitext(filename)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    return os.path.join(folder, f"{stem}_{timestamp}{ext}")


# ============================================================
# MAIN PROCESSOR
# ============================================================


def process_and_organize_storyboards():
    os.makedirs(SCRIPT_DIR, exist_ok=True)
    os.makedirs(ARCHIVE_DIR, exist_ok=True)

    files = [
        f
        for f in os.listdir(SCRIPT_DIR)
        if os.path.isfile(os.path.join(SCRIPT_DIR, f))
    ]

    image_files = [f for f in files if f.lower().endswith(IMAGE_EXTENSIONS)]

    master_files = [
        f
        for f in image_files
        if not re.search(r"No\d+-\d+\.(png|jpg|jpeg|webp)$", f, re.IGNORECASE)
    ]

    if not master_files:
        print(f"Queue clear: No new master storyboards found in {SCRIPT_DIR}")
        return

    print(f"Processing {len(master_files)} master file(s)...\n" + "=" * 60)

    for file_name in master_files:
        full_path = os.path.join(SCRIPT_DIR, file_name)

        try:
            base_prefix, cols, rows = parse_filename_and_grid(file_name)

            folder_name = f"{base_prefix}_{cols}x{rows}_Panels"
            target_subfolder = os.path.join(SCRIPT_DIR, folder_name)
            os.makedirs(target_subfolder, exist_ok=True)

            with Image.open(full_path) as img:
                orig_w, orig_h = img.size

                if (orig_w, orig_h) != (TARGET_WIDTH, TARGET_HEIGHT):
                    print(
                        f"Normalizing '{file_name}': {orig_w}x{orig_h} -> {TARGET_WIDTH}x{TARGET_HEIGHT}"
                    )
                    img = img.resize(
                        (TARGET_WIDTH, TARGET_HEIGHT), Image.Resampling.LANCZOS
                    )
                else:
                    print(
                        f"Native 1080p verified: {TARGET_WIDTH}x{TARGET_HEIGHT}"
                    )

                width, height = img.size
                cell_width = width // cols
                cell_height = height // rows

                print(f"Slicing: '{file_name}' ({cols}x{rows} grid)")
                print(f"   -> Target Folder: /{folder_name}/")

                panel_num = 1

                for r in range(rows):
                    for c in range(cols):
                        left = c * cell_width
                        top = r * cell_height

                        right = width if c == cols - 1 else left + cell_width
                        bottom = height if r == rows - 1 else top + cell_height

                        cropped_panel = img.crop((left, top, right, bottom))

                        output_name = f"{base_prefix}-{panel_num}.png"
                        output_path = os.path.join(
                            target_subfolder, output_name
                        )

                        cropped_panel.save(output_path)
                        panel_num += 1

                print(f"   Generated {panel_num - 1} panels.")

            archive_destination = generate_unique_archive_path(
                os.path.join(ARCHIVE_DIR, file_name)
            )
            shutil.move(full_path, archive_destination)

            print(
                f"   Archived master: {os.path.basename(archive_destination)}"
            )
            print("-" * 60)

        except Exception as e:
            print(f"   Failed to process '{file_name}'")
            print(f"      Error: {e}")
            print("-" * 60)

    print("\nProcessing complete.")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Slice storyboard grids into panels.")
    parser.add_argument("--root", default=str(DATA_DIR), help="Target directory containing master storyboards.")
    args = parser.parse_args()

    SCRIPT_DIR = args.root
    ARCHIVE_DIR = os.path.join(SCRIPT_DIR, "_Done_Masters")
    process_and_organize_storyboards()
