import argparse
import os
import re
import shutil
import subprocess
import tempfile
import numpy as np
from PIL import Image, ImageFilter

# ==========================================================
# CONFIGURATION & CONSTANTS (Codespaces / Linux Paths)
# ==========================================================

from pathlib import Path
from paths import MEDIA_CORE_DIR, DATA_DIR

# Always reads and writes inside media_core/Pending_OCT26 regardless of current working directory
INPUT_DIR = DATA_DIR

"""SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))"""
DEFAULT_REALESRGAN_DIR = "/opt/realesrgan-linux"
DEFAULT_EXE = os.path.join(DEFAULT_REALESRGAN_DIR, "realesrgan-ncnn-vulkan")
DEFAULT_MODEL_DIR = os.path.join(DEFAULT_REALESRGAN_DIR, "models")

# Pre-upscale canvas is 960x540 -> x4 model produces native 3840x2160 (4K)
PRE_WIDTH = 960
PRE_HEIGHT = 540
UHD_WIDTH = 3840
UHD_HEIGHT = 2160
FINAL_WIDTH = 1920
FINAL_HEIGHT = 1080

JPEG_QUALITY_4K = 95
JPEG_QUALITY_EB = 85
EXPANSION_FACTOR = 1.13
NCNN_MODEL = "realesr-animevideov3-x4"

EXTENSION_GRIDS = {"3x2", "2x2"}
GRID_CONFIGS = {
    "4x4": {"scale": 2.45, "offset_x": -108, "offset_y": -60},
    "4x3": {"scale": 2.30, "offset_x": -72, "offset_y": -144},
    "3x3": {"scale": 1.80, "offset_x": -96, "offset_y": -54},
}
DEFAULT_GRID = "3x3"

_LAMA_INITIALIZED = False
_LAMA_MODEL = None


def get_lama_model():
    """Lazy loader for LaMa Inpainting."""
    global _LAMA_MODEL, _LAMA_INITIALIZED
    if not _LAMA_INITIALIZED:
        _LAMA_INITIALIZED = True
        try:
            from simple_lama_inpainting import SimpleLama  # type: ignore
            print("   Initializing LaMa AI Outpainting Engine...")
            _LAMA_MODEL = SimpleLama()
        except ImportError:
            print("   'simple_lama_inpainting' not installed. Fallback will be used.")
        except Exception as e:
            print(f"   LaMa initialization warning: {e}")
    return _LAMA_MODEL


def detect_grid(panel_folder_name: str) -> str:
    match = re.search(r"(\d+x\d+)", panel_folder_name, re.IGNORECASE)
    if match:
        grid = match.group(1)
        if grid in GRID_CONFIGS or grid in EXTENSION_GRIDS:
            return grid
    return DEFAULT_GRID


def build_ambient_fallback(
    img: Image.Image,
    target_w: int = PRE_WIDTH,
    target_h: int = PRE_HEIGHT,
    zoom: float = EXPANSION_FACTOR,
) -> Image.Image:
    bg = img.resize((target_w, target_h), Image.Resampling.LANCZOS)
    bg = bg.filter(ImageFilter.GaussianBlur(radius=22))
    dimmer = Image.new("RGB", (target_w, target_h), (0, 0, 0))
    bg = Image.blend(bg, dimmer, alpha=0.35)

    base_scale = target_h / img.height
    effective_scale = base_scale * zoom
    fg_w = int(img.width * effective_scale)
    fg_h = int(img.height * effective_scale)

    fg = img.resize((fg_w, fg_h), Image.Resampling.LANCZOS)

    if fg_h > target_h:
        crop_top = (fg_h - target_h) // 2
        fg = fg.crop((0, crop_top, fg_w, crop_top + target_h))
        fg_h = target_h

    offset_x = (target_w - fg_w) // 2
    offset_y = (target_h - fg_h) // 2

    if offset_x < 0:
        crop_left = (fg_w - target_w) // 2
        fg = fg.crop((crop_left, 0, crop_left + target_w, fg_h))
        offset_x = 0

    bg.paste(fg, (offset_x, offset_y))
    return bg


def build_extended_canvas(
    img: Image.Image,
    target_w: int = PRE_WIDTH,
    target_h: int = PRE_HEIGHT,
) -> Image.Image:
    scale = target_h / img.height
    scaled_w = int(img.width * scale)
    scaled_h = target_h

    if scaled_w > target_w:
        scale = target_w / img.width
        scaled_w = target_w
        scaled_h = int(img.height * scale)

    resized_panel = img.resize((scaled_w, scaled_h), Image.Resampling.LANCZOS)
    offset_x = (target_w - scaled_w) // 2
    offset_y = (target_h - scaled_h) // 2

    canvas = Image.new("RGB", (target_w, target_h), (0, 0, 0))
    canvas.paste(resized_panel, (offset_x, offset_y))

    mask = Image.new("L", (target_w, target_h), 255)
    inward_overlap = 3
    keep_box = (
        max(0, offset_x + inward_overlap),
        max(0, offset_y + inward_overlap),
        min(target_w, offset_x + scaled_w - inward_overlap),
        min(target_h, offset_y + scaled_h - inward_overlap),
    )
    mask_draw = Image.new("L", (keep_box[2] - keep_box[0], keep_box[3] - keep_box[1]), 0)
    mask.paste(mask_draw, (keep_box[0], keep_box[1]))

    lama = get_lama_model()
    if lama:
        try:
            print("   Applying LaMa AI Outpainting to extend borders...")
            result = lama(canvas.convert("RGB"), mask.convert("L"))
            return result.convert("RGB")
        except Exception as e:
            print(f"   LaMa execution failed ({e}). Falling back to ambient background.")

    return build_ambient_fallback(img, target_w, target_h)


def build_canvas(img: Image.Image, grid_type: str) -> Image.Image:
    if grid_type in EXTENSION_GRIDS:
        return build_extended_canvas(img, PRE_WIDTH, PRE_HEIGHT)

    profile = GRID_CONFIGS.get(grid_type, GRID_CONFIGS[DEFAULT_GRID])
    scale = profile["scale"]
    scaled_w = int(img.width * scale)
    scaled_h = int(img.height * scale)

    img_resized = img.resize((scaled_w, scaled_h), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (PRE_WIDTH, PRE_HEIGHT), (0, 0, 0))
    canvas.paste(img_resized, (profile["offset_x"], profile["offset_y"]))
    return canvas


def run_realesrgan(exe_path: str, model_dir: str, input_file: str, output_file: str):
    cmd = [
        exe_path,
        "-i", input_file,
        "-o", output_file,
        "-n", NCNN_MODEL,
        "-m", model_dir,
        "-g", "0",
    ]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"RealESRGAN failed (code {result.returncode}):\n{result.stderr}")


def process_panel(image_path: str, grid_type: str, exe_path: str, model_dir: str):
    folder_path = os.path.dirname(image_path)
    arc_dir = os.path.join(folder_path, "arc")
    uhd_dir = os.path.join(folder_path, "_4K")
    os.makedirs(arc_dir, exist_ok=True)
    os.makedirs(uhd_dir, exist_ok=True)

    filename = os.path.basename(image_path)
    stem = os.path.splitext(filename)[0]

    # Legacy filename in root panel folder for ebook & videobook compatibility
    output_hd = os.path.join(folder_path, f"{stem}_HD_1920x1080.jpg")
    # 4K master stored in _4K subfolder for video production
    output_4k = os.path.join(uhd_dir, f"{stem}_4K_3840x2160.jpg")
    target_arc_path = os.path.join(arc_dir, filename)

    if os.path.exists(output_hd) and os.path.exists(output_4k):
        print(f"Skipping existing: {stem}")
        return

    with Image.open(image_path) as raw_img:
        img_rgb = raw_img.convert("RGB")
        canvas = build_canvas(img_rgb, grid_type)

    with tempfile.TemporaryDirectory() as temp_dir:
        canvas_file = os.path.join(temp_dir, "canvas.png")
        upscaled_file = os.path.join(temp_dir, "upscaled.png")
        canvas.save(canvas_file)

        run_realesrgan(exe_path, model_dir, canvas_file, upscaled_file)

        with Image.open(upscaled_file) as upscaled_img:
            # 1. Save native 4K master (960x540 * 4 = 3840x2160) into _4K subfolder
            img_4k = (
                upscaled_img.resize((UHD_WIDTH, UHD_HEIGHT), Image.Resampling.LANCZOS)
                if upscaled_img.size != (UHD_WIDTH, UHD_HEIGHT)
                else upscaled_img
            )
            img_4k.save(
                output_4k,
                format="JPEG",
                quality=JPEG_QUALITY_4K,
                optimize=True,
                dpi=(300, 300),
            )

            # 2. Save sRGB 1080p derivative in main folder for PDF & PDF/A builders
            img_hd = img_4k.resize((FINAL_WIDTH, FINAL_HEIGHT), Image.Resampling.LANCZOS)
            img_hd.save(
                output_hd,
                format="JPEG",
                quality=JPEG_QUALITY_EB,
                optimize=True,
                dpi=(300, 300),
            )

        print(f"Done: {os.path.basename(output_hd)} + _4K master [CPU]")
        shutil.move(image_path, target_arc_path)


def main():
    parser = argparse.ArgumentParser(description="RealESRGAN Batch Panel Upscaler (4K + HD)")
    parser.add_argument(
        "--root",
        type=str,
        default=DATA_DIR,
        help="Root directory containing *_Panels folders",
    )
    parser.add_argument("--exe", type=str, default=DEFAULT_EXE, help="Path to realesrgan-ncnn-vulkan executable")
    parser.add_argument("--models", type=str, default=DEFAULT_MODEL_DIR, help="Path to models directory")
    args = parser.parse_args()

    if not os.path.isfile(args.exe):
        print(f"Missing executable: {args.exe}")
        return
    if not os.path.isdir(args.models):
        print(f"Missing models folder: {args.models}")
        return
    if not os.path.isdir(args.root):
        print(f"Missing root folder: {args.root}")
        return

    panel_folders = [
        os.path.join(args.root, item)
        for item in sorted(os.listdir(args.root))
        if os.path.isdir(os.path.join(args.root, item)) and item.endswith("_Panels")
    ]

    for folder in panel_folders:
        grid_type = detect_grid(os.path.basename(folder))
        print(f"\nProcessing Folder: {os.path.basename(folder)} (Grid: {grid_type})")

        for file in sorted(os.listdir(folder)):
            if re.match(r"^No\d+-\d+\.(png|jpg|jpeg|webp)$", file, re.IGNORECASE):
                process_panel(os.path.join(folder, file), grid_type, args.exe, args.models)


if __name__ == "__main__":
    main()
