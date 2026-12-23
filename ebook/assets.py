import re
import os
import sys
import json
import copy
import random
import uuid
import colorsys
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.platypus import Image
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

# --------------------------------------------------
# Perimeter & Shared Media Core Paths
# --------------------------------------------------
EBOOK_DIR = Path(__file__).resolve().parent
REPO_ROOT = EBOOK_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from media_core.paths import DATA_DIR, get_search_roots, resolve_prefix_root

# Read-only shared image & story master root (media_core/Pending_OCT26)
PANEL_ROOT = str(DATA_DIR)

_DEFAULT_CONTENT_SOURCE = DATA_DIR / "_Content_Source"
_DEFAULT_MASTERS = _DEFAULT_CONTENT_SOURCE / "_Masters"

# Support both structured (_Content_Source/_Masters) and flat Pending_OCT26 layouts
SOURCE_MASTER_DIR = str(_DEFAULT_MASTERS if _DEFAULT_MASTERS.is_dir() else DATA_DIR)
CONTENT_SOURCE_DIR = str(_DEFAULT_CONTENT_SOURCE if _DEFAULT_CONTENT_SOURCE.is_dir() else DATA_DIR)

DEFAULT_THEME_FILE = os.path.join(
    CONTENT_SOURCE_DIR,
    "default_publishing_theme.json",
)

# Write-isolated outputs & caches strictly inside ebook/ perimeter
EBOOK_CONFIG_DIR = str(EBOOK_DIR / "configs")
OUTPUT_EBOOK_DIR = str(EBOOK_DIR / "output")
TEMP_BANNER_DIR = str(EBOOK_DIR / ".temp_banners")

os.makedirs(EBOOK_CONFIG_DIR, exist_ok=True)
os.makedirs(OUTPUT_EBOOK_DIR, exist_ok=True)
os.makedirs(TEMP_BANNER_DIR, exist_ok=True)

STORY_FOLDER_SCOPES = {}
PUBLISHING_THEME_CACHE = {}

VALID_THEME_MODES = ("defaults", "groups", "adaptive", "auto")
VALID_LAYOUT_MODES = ("classic", "spread_a", "spread_b")
VALID_COVER_STYLES = ("showcase", "backdrop")

DEFAULT_THEME_TEMPLATE = {
    "theme_mode": "defaults",
    "layout_mode": "classic",
    "meta": {
        "title": "",
        "subtitle": "",
        "author": "",
        "volume": "VOLUME I",
        "tagline": "",
        "hud_title": "",
        "output_filename": "",
        "cover_image": "",
        "cover_style": "showcase",
    },
    "defaults": {
        "primary": "#06B6D4",
        "accent": "#EC4899",
    },
    "groups": {
        "story-group-1": {
            "about": "act 1",
            "stories": [1, 2, 3, 4, 5, 6, 7],
            "primary": "#D4AF37",
            "accent": "#06B6D4",
        },
        "story-group-2": {
            "about": "act 2",
            "stories": [8, 9, 10, 11, 12, 13, 14, 15],
            "primary": "#3B82F6",
            "accent": "#F8FAFC",
        },
        "story-group-3": {
            "about": "act 3",
            "stories": [16, 17, 18, 19, 20, 21, 22, 23],
            "primary": "#EF4444",
            "accent": "#F59E0B",
        },
        "story-group-4": {
            "about": "act 4",
            "stories": [24, 25, 26, 27, 28, 29, 30],
            "primary": "#06B6D4",
            "accent": "#EC4899",
        },
        "finale": {
            "stories": [31],
            "primary": "#A855F7",
            "accent": "#F43F5E",
        },
    },
}

# Theme Palette
BG_COLOR = colors.HexColor("#0F172A")
BG_RGB = (15, 23, 42)
NEON_CYAN = colors.HexColor("#06B6D4")
NEON_PINK = colors.HexColor("#EC4899")
TEXT_WHITE = colors.HexColor("#F8FAFC")
TEXT_MUTED = colors.HexColor("#94A3B8")
CARD_BG = colors.HexColor("#1E293B")

FONT_MAP = {
    "body": "Helvetica",
    "body_bold": "Helvetica-Bold",
    "body_italic": "Helvetica-Oblique",
    "mono_bold": "Courier-Bold",
}
_FONTS_REGISTERED = False


def safe(value):
    return escape(str(value or ""))


def register_fonts():
    global _FONTS_REGISTERED
    if _FONTS_REGISTERED:
        return FONT_MAP
    _FONTS_REGISTERED = True

    font_dirs = [
        os.path.join(str(EBOOK_DIR), "_Fonts"),
        os.path.join(CONTENT_SOURCE_DIR, "_Fonts"),
        os.path.join(PANEL_ROOT, "_Fonts"),
    ]
    for font_dir in font_dirs:
        if not os.path.isdir(font_dir):
            continue

        reg = os.path.join(font_dir, "body_regular.ttf")
        bold = os.path.join(font_dir, "body_bold.ttf")
        italic = os.path.join(font_dir, "body_italic.ttf")
        mono = os.path.join(font_dir, "mono_bold.ttf")

        if os.path.isfile(reg) and os.path.isfile(bold):
            try:
                pdfmetrics.registerFont(TTFont("CustomBody", reg))
                pdfmetrics.registerFont(TTFont("CustomBody-Bold", bold))
                italic_path = italic if os.path.isfile(italic) else reg
                pdfmetrics.registerFont(TTFont("CustomBody-Italic", italic_path))
                pdfmetrics.registerFontFamily(
                    "CustomBody",
                    normal="CustomBody",
                    bold="CustomBody-Bold",
                    italic="CustomBody-Italic",
                    boldItalic="CustomBody-Bold",
                )
                FONT_MAP["body"] = "CustomBody"
                FONT_MAP["body_bold"] = "CustomBody-Bold"
                FONT_MAP["body_italic"] = "CustomBody-Italic"
            except Exception as ex:
                print(f"Warning: Could not register body TTF fonts: {ex}")

        if os.path.isfile(mono):
            try:
                pdfmetrics.registerFont(TTFont("CustomMono-Bold", mono))
                FONT_MAP["mono_bold"] = "CustomMono-Bold"
            except Exception as ex:
                print(f"Warning: Could not register mono TTF font: {ex}")
        break

    return FONT_MAP


# --------------------------------------------------
# Utilities
# --------------------------------------------------
def get_story_number(story_id):
    match = re.search(r"(\d+)", str(story_id))
    if not match:
        return None
    return int(match.group(1))


# --------------------------------------------------
# Anthology & Theme Discovery
# --------------------------------------------------
def _find_stories_file(prefix):
    for root in get_search_roots(include_backlog=False):
        for candidate in (
            root / "_Content_Source" / "_Masters" / f"{prefix}_Abridged-stories.json",
            root / f"{prefix}_Abridged-stories.json",
        ):
            if candidate.is_file():
                return str(candidate)
    fallback = os.path.join(str(EBOOK_DIR), "story_text", f"{prefix}_Abridged-stories.json")
    return fallback if os.path.isfile(fallback) else None


def discover_anthology_prefixes():
    suffix = "_Abridged-stories.json"
    search_dirs = []
    for root in get_search_roots(include_backlog=False):
        search_dirs.append(str(root / "_Content_Source" / "_Masters"))
        search_dirs.append(str(root))
    search_dirs.append(os.path.join(str(EBOOK_DIR), "story_text"))

    prefixes = []
    seen = set()
    for directory in search_dirs:
        if not os.path.isdir(directory):
            continue
        for entry in sorted(os.listdir(directory)):
            full_path = os.path.join(directory, entry)
            if os.path.isfile(full_path) and entry.endswith(suffix):
                prefix = entry[: -len(suffix)]
                if prefix not in seen:
                    seen.add(prefix)
                    prefixes.append(prefix)
    return prefixes


def _default_meta_for_prefix(prefix):
    if not prefix or prefix == "Halloween_1x31":
        title = "31 NIGHTS OF COMIC HORROR"
        return {
            "title": "Anon Ymous",
            "subtitle": "A Remarkable Anthology for the Modern Era",
            "author": "",
            "volume": "VOLUME I",
            "closing_note": "",
            "tagline": "31 Bite-Sized Dark Comedy Tales of Blunders, Myths, and Unfortunate Souls.",
            "hud_title": title,
            "output_filename": "31_Nights_of_Comic_Horror.pdf",
            "cover_image": "",
            "cover_style": "showcase",
        }

    clean_name = prefix.strip("[]").replace("_", " ").strip()
    title = clean_name.upper()
    return {
        "title": title,
        "subtitle": "An Illustrated Dark-Mode Anthology",
        "author": "",
        "volume": "VOLUME I",
        "tagline": f"A Curated Collection from {clean_name}.",
        "hud_title": title,
        "output_filename": "",
        "cover_image": "",
        "cover_style": "showcase",
    }


def ensure_publishing_theme(prefix):
    if not prefix:
        return None

    stories_file = _find_stories_file(prefix)
    if not stories_file:
        return None

    # Check read-only media_core locations first, then local ebook/configs/
    # Check read-only media_core locations first, then local ebook/configs/
    existing_candidates = []
    for root in get_search_roots(include_backlog=True):
        existing_candidates.extend(
            [
                str(root / "_Content_Source" / "_Masters" / f"{prefix}_publishing_theme.json"),
                str(root / prefix / f"{prefix}_publishing_theme.json"),
                str(root / f"{prefix}_publishing_theme.json"),
            ]
        )
    existing_candidates.append(os.path.join(EBOOK_CONFIG_DIR, f"{prefix}_publishing_theme.json"))
    for candidate in existing_candidates:
        if os.path.exists(candidate):
            return candidate

    # Write newly generated theme file strictly inside ebook/configs/
    theme_file = os.path.join(EBOOK_CONFIG_DIR, f"{prefix}_publishing_theme.json")

    template_data = None
    default_theme_candidates = [
        DEFAULT_THEME_FILE,
        os.path.join(EBOOK_CONFIG_DIR, "default_publishing_theme.json"),
    ]
    for dt_path in default_theme_candidates:
        if os.path.isfile(dt_path):
            try:
                with open(dt_path, "r", encoding="utf-8") as f:
                    template_data = json.load(f)
                break
            except Exception as ex:
                print(f"Warning: Could not read {dt_path}: {ex}")

    if not isinstance(template_data, dict):
        template_data = copy.deepcopy(DEFAULT_THEME_TEMPLATE)
    else:
        template_data = copy.deepcopy(template_data)

    default_meta = _default_meta_for_prefix(prefix)
    meta_block = template_data.setdefault("meta", {})
    for key, val in default_meta.items():
        if not meta_block.get(key):
            meta_block[key] = val

    try:
        os.makedirs(EBOOK_CONFIG_DIR, exist_ok=True)
        with open(theme_file, "w", encoding="utf-8") as f:
            json.dump(template_data, f, indent=2)
        print(f"Created (ebook perimeter): {theme_file}")
        PUBLISHING_THEME_CACHE.pop(prefix, None)
    except Exception as ex:
        print(f"Warning: Could not create {theme_file}: {ex}")
        return None

    return theme_file


def load_publishing_theme(prefix=None):
    if not prefix:
        return {}
    
    if prefix in PUBLISHING_THEME_CACHE:
        return PUBLISHING_THEME_CACHE[prefix]
    
    theme_file = ensure_publishing_theme(prefix)
    if not theme_file or not os.path.exists(theme_file):
        return {}
    
    try:
        with open(theme_file, "r", encoding="utf-8") as f:
            PUBLISHING_THEME_CACHE[prefix] = json.load(f)
    except Exception as ex:
        print(f"Warning: Could not load theme file {theme_file}: {ex}")
        PUBLISHING_THEME_CACHE[prefix] = {}

    return PUBLISHING_THEME_CACHE[prefix]


def get_anthology_meta(prefix=None):
    publishing_theme = load_publishing_theme(prefix)
    meta = publishing_theme.get("meta", {})
    defaults = _default_meta_for_prefix(prefix)

    title = meta.get("title") or defaults["title"]
    return {
        "title": title,
        "subtitle": meta.get("subtitle") or defaults["subtitle"],
        "author": meta.get("author") or defaults["author"],
        "volume": meta.get("volume") or defaults["volume"],
        "closing_note": meta.get("closing_note") or defaults.get("closing_note", ""),
        "tagline": meta.get("tagline") or defaults["tagline"],
        "hud_title": meta.get("hud_title") or title,
        "output_filename": meta.get("output_filename") or defaults["output_filename"],
        "cover_image": meta.get("cover_image") or defaults["cover_image"],
        "cover_style": meta.get("cover_style") or defaults["cover_style"],
        "imprint": meta.get("imprint") or defaults.get("imprint"),
        "cover_seed": meta.get("cover_seed"),
    }


def get_anthology_palette(prefix=None):
    publishing_theme = load_publishing_theme(prefix)
    raw_defaults = publishing_theme.get("defaults", {}) or {}
    return (
        raw_defaults.get("primary") or "#06B6D4",
        raw_defaults.get("accent") or "#EC4899",
    )


def get_theme_mode(prefix=None):
    publishing_theme = load_publishing_theme(prefix)
    raw_mode = publishing_theme.get("theme_mode")
    mode = str(raw_mode or "defaults").strip().lower()
    if mode not in VALID_THEME_MODES:
        print(f"Warning: Unknown theme_mode '{raw_mode}', falling back to 'defaults'")
        return "defaults"
    return mode


def get_layout_mode(prefix=None, story_config=None, cli_override=None):
    if cli_override:
        mode = str(cli_override).strip().lower()
    elif story_config and story_config.get("layout_mode"):
        mode = str(story_config.get("layout_mode")).strip().lower()
    else:
        publishing_theme = load_publishing_theme(prefix)
        mode = str(publishing_theme.get("layout_mode") or "classic").strip().lower()

    if mode not in VALID_LAYOUT_MODES:
        print(f"Warning: Unknown layout_mode '{mode}', falling back to 'classic'")
        return "classic"
    return mode


def get_group_theme(story_number, prefix=None):
    if story_number is None:
        return None
    
    publishing_theme = load_publishing_theme(prefix)
    groups = publishing_theme.get("groups", {})

    for _group_name, group in groups.items():
        stories = group.get("stories", [])
        if story_number in stories:
            is_adaptive = bool(group.get("adaptive", False))
            primary = group.get("primary")
            accent = group.get("accent")
            if is_adaptive or (primary and accent):
                return {
                    "adaptive": is_adaptive,
                    "primary": primary,
                    "accent": accent,
                    "about": group.get("about") or "",
                }
            
    return None


def _get_story_theme_parts(story_config):
    story_theme = story_config.get("theme", {}) or {}
    has_colors = bool(story_theme.get("primary") and story_theme.get("accent"))
    if not has_colors:
        return None, None
    
    colors_dict = {
        "primary": story_theme["primary"],
        "accent": story_theme["accent"],
    }
    source = story_config.get("theme_source") or story_theme.get("source")
    if source == "adaptive":
        return None, colors_dict
    return colors_dict, None


def should_extract_adaptive_theme(story_id, story_config, prefix=None):
    mode = get_theme_mode(prefix)
    if mode == "defaults":
        return False
    
    manual_theme, adaptive_theme = _get_story_theme_parts(story_config)
    if manual_theme or adaptive_theme:
        return False
    
    story_number = get_story_number(story_id)
    group_theme = get_group_theme(story_number, prefix=prefix)

    if mode == "groups":
        return bool(group_theme and group_theme.get("adaptive"))
    
    if mode == "adaptive":
        return True
    
    # mode == "auto"
    if group_theme and not group_theme.get("adaptive"):
        return False
    
    return True


def resolve_story_theme(story_id, story_config, prefix=None):
    default_primary, default_accent = get_anthology_palette(prefix)
    defaults = {"primary": default_primary, "accent": default_accent}

    mode = get_theme_mode(prefix)
    if mode == "defaults":
        return defaults
    
    manual_theme, adaptive_theme = _get_story_theme_parts(story_config)
    if manual_theme:
        return manual_theme
    
    story_number = get_story_number(story_id)
    group_theme = get_group_theme(story_number, prefix=prefix)

    if mode == "groups":
        if group_theme:
            if group_theme.get("adaptive"):
                if adaptive_theme:
                    return adaptive_theme
                if group_theme.get("primary") and group_theme.get("accent"):
                    return {
                        "primary": group_theme["primary"],
                        "accent": group_theme["accent"],
                    }
                return defaults
            return {
                "primary": group_theme["primary"],
                "accent": group_theme["accent"],
            }
        return defaults
    
    if mode == "adaptive":
        return adaptive_theme or defaults
    
    # mode == "auto"
    if group_theme:
        if group_theme.get("adaptive"):
            if adaptive_theme:
                return adaptive_theme
            if group_theme.get("primary") and group_theme.get("accent"):
                return {
                    "primary": group_theme["primary"],
                    "accent": group_theme["accent"],
                }
            return defaults
        return {
            "primary": group_theme["primary"],
            "accent": group_theme["accent"],
        }
    
    return adaptive_theme or defaults


# --------------------------------------------------
# Folder Discovery (Scoped & Cached)
# --------------------------------------------------
def _index_folder_scope(scope_dir):
    if scope_dir in STORY_FOLDER_SCOPES:
        return STORY_FOLDER_SCOPES[scope_dir]
    
    mapping = {}
    if os.path.isdir(scope_dir):
        try:
            for entry in os.listdir(scope_dir):
                full_path = os.path.join(scope_dir, entry)
                if not os.path.isdir(full_path):
                    continue
                match = re.match(r"^No(\d+)_.*_Panels$", entry)
                if match:
                    mapping[int(match.group(1))] = full_path
        except Exception as ex:
            print(f"Asset discovery error in {scope_dir}: {ex}")

    STORY_FOLDER_SCOPES[scope_dir] = mapping
    return mapping


def discover_story_folder(story_id, prefix=None):
    story_number = get_story_number(story_id)
    if story_number is None:
        return None

    for root in get_search_roots(include_backlog=False):
        if prefix:
            scoped_map = _index_folder_scope(str(root / prefix))
            if story_number in scoped_map:
                return scoped_map[story_number]
        root_map = _index_folder_scope(str(root))
        if story_number in root_map:
            return root_map[story_number]
    return None


# --------------------------------------------------
# Image Discovery & story.json (Write-Isolated to ebook/configs)
# --------------------------------------------------
def discover_story_images(folder):
    if not folder:
        return []
    
    images = []
    try:
        for file in os.listdir(folder):
            full_path = os.path.join(folder, file)
            if os.path.isfile(full_path) and file.lower().endswith(
                (".png", ".jpg", ".jpeg", ".webp")
            ):
                images.append(file)
    except Exception as ex:
        print(f"Warning: Could not list images in {folder}: {ex}")

    images.sort()
    return images


def _local_story_config_path(folder):
    folder_name = os.path.basename(folder.rstrip(os.sep))
    return os.path.join(EBOOK_CONFIG_DIR, "stories", folder_name, "story.json")


def create_default_story_config(folder):
    images = discover_story_images(folder)
    if not images:
        return {
            "featured_image": None,
            "banner_crop": "center",
            "hero_height": 180,
            "overlay_style": "floating",
            "theme": {},
        }
    
    config = {
        "featured_image": random.choice(images),
        "banner_crop": "center",
        "hero_height": 180,
        "overlay_style": "floating",
        "theme": {},
    }

    # Save generated story.json strictly inside ebook/configs/stories//
    config_file = _local_story_config_path(folder)
    os.makedirs(os.path.dirname(config_file), exist_ok=True)

    try:
        with open(config_file, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=2)
        print(f"Created (ebook perimeter): {config_file}")
    except Exception as ex:
        print(f"Could not write story.json\n{ex}")

    return config


def load_story_asset_config(story_id, prefix=None):
    folder = discover_story_folder(story_id, prefix=prefix)
    if not folder:
        return {}
    
    # Prefer local ebook/configs override if present, otherwise read from media_core/_data/story.json
    local_config_path = _local_story_config_path(folder)
    shared_config_path = os.path.join(folder, "_data", "story.json")
    for config_path in (local_config_path, shared_config_path):
        if os.path.exists(config_path):
            try:
                with open(config_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as ex:
                print(f"Could not read {config_path}\n{ex}")
    return create_default_story_config(folder)


def get_story_assets(story_id, prefix=None, layout_override=None):
    folder = discover_story_folder(story_id, prefix=prefix)
    config = load_story_asset_config(story_id, prefix=prefix)
    theme = resolve_story_theme(story_id, config, prefix=prefix)
    layout_mode = get_layout_mode(
        prefix=prefix,
        story_config=config,
        cli_override=layout_override,
    )

    group_about = ""
    if get_theme_mode(prefix) in ("groups", "auto"):
        group_theme = get_group_theme(get_story_number(story_id), prefix=prefix)
        if group_theme:
            group_about = group_theme.get("about") or ""

    return {
        "folder": folder,
        "featured_image": config.get("featured_image"),
        "banner_crop": config.get("banner_crop", "center"),
        "hero_height": config.get("hero_height", 180),
        "splash_height": config.get("splash_height"),
        "overlay_style": config.get("overlay_style", "floating"),
        "layout_mode": layout_mode,
        "theme_primary": theme["primary"],
        "theme_accent": theme["accent"],
        "theme": theme,
        "group_about": group_about,
        "config": config,
    }


def select_hero_image(story_id, prefix=None, rng=None):
    assets = get_story_assets(story_id, prefix=prefix)
    folder = assets.get("folder")
    if not folder:
        return None
    
    images = discover_story_images(folder)
    featured_image = assets.get("featured_image")

    if rng is not None and len(images) > 1:
        alt_images = [img for img in images if img != featured_image]
        chosen = rng.choice(alt_images or images)
        return os.path.join(folder, chosen)

    if featured_image:
        candidate = os.path.join(folder, featured_image)
        if os.path.exists(candidate):
            return candidate

    if not images:
        return None
    
    return os.path.join(folder, images[0])


# --------------------------------------------------
# Adaptive Theme Extraction & Banner/Cover Cropping
# --------------------------------------------------
def _rgb_to_hex(r, g, b):
    return f"#{int(r):02X}{int(g):02X}{int(b):02X}"


def extract_adaptive_theme(hero_image):
    img = PILImage.open(hero_image).convert("RGB")
    img.thumbnail((120, 120))
    quantized = img.quantize(colors=24).convert("RGB")
    colors_found = quantized.getcolors(24)
    if not colors_found:
        return None
    
    strict = []
    relaxed = []

    for count, rgb in colors_found:
        if not isinstance(rgb, tuple):
            continue
        r, g, b = rgb[:3]
        h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        score = count * (0.5 + s) * (0.5 + v)
        entry = (score, h, s, v, (r, g, b))
        if v >= 0.45 and s >= 0.35:
            strict.append(entry)
        elif v >= 0.35 and s >= 0.15:
            relaxed.append(entry)

    candidates = strict or relaxed
    if not candidates:
        return None
    
    candidates.sort(key=lambda x: x[0], reverse=True)
    _, p_h, p_s, p_v, p_rgb = candidates[0]
    primary_hex = _rgb_to_hex(*p_rgb)

    accent_hex = None
    for _, c_h, _c_s, _c_v, c_rgb in candidates[1:]:
        hue_dist = min(abs(c_h - p_h), 1.0 - abs(c_h - p_h))
        if hue_dist >= 0.15:
            accent_hex = _rgb_to_hex(*c_rgb)
            break

    if not accent_hex:
        shifted_h = (p_h + 0.45) % 1.0
        a_r, a_g, a_b = colorsys.hsv_to_rgb(shifted_h, max(p_s, 0.72), max(p_v, 0.85))
        accent_hex = _rgb_to_hex(a_r * 255, a_g * 255, a_b * 255)

    return {"primary": primary_hex, "accent": accent_hex}


def _crop_and_resize_rgb(image_path, width, height, crop_mode="center"):
    img = PILImage.open(image_path).convert("RGB")
    src_w, src_h = img.size
    src_ratio = src_w / src_h
    target_ratio = width / height

    if src_ratio > target_ratio:
        new_w = int(src_h * target_ratio)
        if crop_mode == "left":
            left = 0
        elif crop_mode == "right":
            left = src_w - new_w
        else:
            left = (src_w - new_w) // 2
        img = img.crop((left, 0, left + new_w, src_h))
    else:
        new_h = int(src_w / target_ratio)
        if crop_mode == "top":
            top = 0
        elif crop_mode == "upper":
            top = int((src_h - new_h) * 0.18)
        elif crop_mode == "bottom":
            top = src_h - new_h
        else:
            top = (src_h - new_h) // 2
        img = img.crop((0, top, src_w, top + new_h))

    return img.resize((width, height), PILImage.Resampling.LANCZOS)


def _apply_vertical_fade(img, top_frac=0.0, bottom_frac=0.30):
    width, height = img.size
    mask_col = PILImage.new("L", (1, height), 0)

    if top_frac > 0:
        top_end = max(1, int(height * top_frac))
        for y in range(top_end):
            alpha = int(255 * (1.0 - (y / top_end)))
            mask_col.putpixel((0, y), alpha)
            
    if bottom_frac > 0:
        fade_start = int(height * (1.0 - bottom_frac))
        span = max(1, height - 1 - fade_start)
        for y in range(fade_start, height):
            alpha = int(255 * ((y - fade_start) / span))
            raw_px = mask_col.getpixel((0, y))
            existing = int(raw_px) if isinstance(raw_px, (int, float)) else 0
            mask_col.putpixel((0, y), max(existing, alpha))

    fade_mask = mask_col.resize((width, height))
    bg_solid = PILImage.new("RGB", (width, height), BG_RGB)
    return PILImage.composite(bg_solid, img, fade_mask)


def _apply_horizontal_fade(img, side_frac=0.06):
    if side_frac <= 0:
        return img
    width, height = img.size
    side_px = max(1, int(width * side_frac))
    mask_row = PILImage.new("L", (width, 1), 0)
    for x in range(side_px):
        alpha = int(255 * (1.0 - (x / side_px)))
        mask_row.putpixel((x, 0), alpha)
        mask_row.putpixel((width - 1 - x, 0), alpha)
    fade_mask = mask_row.resize((width, height))
    bg_solid = PILImage.new("RGB", (width, height), BG_RGB)
    return PILImage.composite(bg_solid, img, fade_mask)


def create_banner_crop(
    image_path,
    crop_mode="center",
    width=1600,
    height=500,
    fade_bottom=True,
):
    img = _crop_and_resize_rgb(image_path, width, height, crop_mode=crop_mode)
    if fade_bottom:
        img = _apply_vertical_fade(img, top_frac=0.0, bottom_frac=0.30)

    os.makedirs(TEMP_BANNER_DIR, exist_ok=True)
    banner_file = os.path.join(TEMP_BANNER_DIR, f"{uuid.uuid4().hex}.jpg")
    img.save(banner_file, quality=95)
    return banner_file


def build_story_banner(story_id, doc, prefix=None, layout_override=None, profile=None):
    assets = get_story_assets(
        story_id, prefix=prefix, layout_override=layout_override
    )
    hero_image = select_hero_image(story_id, prefix=prefix)
    scale = profile.spacing_scale if profile is not None else 1.0

    if not hero_image:
        return None
    
    if (
        should_extract_adaptive_theme(story_id, assets["config"], prefix=prefix)
        and assets.get("folder")
    ):
        try:
            adaptive = extract_adaptive_theme(hero_image)
            if adaptive:
                # Persist adaptive theme strictly inside ebook/configs/stories//story.json
                config_path = _local_story_config_path(assets["folder"])
                os.makedirs(os.path.dirname(config_path), exist_ok=True)
                config = assets["config"]
                config["theme"] = {
                    "primary": adaptive["primary"],
                    "accent": adaptive["accent"],
                }
                config["theme_source"] = "adaptive"

                with open(config_path, "w", encoding="utf-8") as f:
                    json.dump(config, f, indent=2)
        except Exception as ex:
            print(f"Warning: Adaptive theme extraction failed for '{story_id}': {ex}")

    if assets["layout_mode"] == "classic":
        banner_height = round(assets["hero_height"] * scale, 2)
    else:
        base_splash = assets.get("splash_height") or max(assets["hero_height"], 270)
        banner_height = round(base_splash * scale, 2)

    # Match crop aspect ratio directly to the rendered doc.width / banner_height
    crop_height = max(240, int(1600 * (banner_height / max(1.0, doc.width))))

    banner_path = create_banner_crop(
        hero_image,
        crop_mode=assets["banner_crop"],
        width=1600,
        height=crop_height,
    )

    return Image(
        banner_path,
        width=doc.width,
        height=banner_height,
    )


# --------------------------------------------------
# Cover Artwork & Mosaic Pipeline (v3.9)
# --------------------------------------------------
def resolve_cover_image_path(cover_spec, prefix=None):
    if not cover_spec:
        return None
    
    candidates = [
        cover_spec,
        os.path.join(str(EBOOK_DIR), "_Covers", cover_spec),
        os.path.join(CONTENT_SOURCE_DIR, "_Covers", cover_spec),
        os.path.join(CONTENT_SOURCE_DIR, cover_spec),
    ]
    if prefix:
        candidates.append(os.path.join(PANEL_ROOT, prefix, cover_spec))
    candidates.append(os.path.join(PANEL_ROOT, cover_spec))

    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def _resolve_cover_seed(meta, cover_seed=None, cover_refresh=False):
    if cover_seed is not None:
        return cover_seed
    if cover_refresh:
        return random.SystemRandom().randint(1, 1_000_000)
    if isinstance(meta, dict) and meta.get("cover_seed") is not None:
        return meta.get("cover_seed")
    return None


def _select_mosaic_panels(
    tales,
    prefix=None,
    max_panels=4,
    cover_seed=None,
    cover_refresh=False,
):
    if not tales:
        return []
    
    tale_by_num = {}
    ordered_ids = []
    for tale in tales:
        tid = tale.get("id")
        ordered_ids.append(tid)
        num = get_story_number(tid)
        if num is not None and num not in tale_by_num:
            tale_by_num[num] = tid

    publishing_theme = load_publishing_theme(prefix)
    meta = publishing_theme.get("meta", {})
    groups = publishing_theme.get("groups", {})

    effective_seed = _resolve_cover_seed(
        meta, cover_seed=cover_seed, cover_refresh=cover_refresh
    )
    rng = random.Random(effective_seed) if effective_seed is not None else None

    chosen_ids = []
    chosen_paths = []

    def _try_add_story(tid):
        if tid in chosen_ids:
            return False
        hero = select_hero_image(tid, prefix=prefix, rng=rng)
        if hero and os.path.isfile(hero) and hero not in chosen_paths:
            chosen_ids.append(tid)
            chosen_paths.append(hero)
            return True
        return False

    group_entries = list(groups.items())
    if rng is not None and len(group_entries) > max_panels:
        rng.shuffle(group_entries)

    for _name, group in group_entries:
        group_stories = list(group.get("stories", []))
        if rng is not None:
            rng.shuffle(group_stories)

        for num in group_stories:
            if num in tale_by_num and _try_add_story(tale_by_num[num]):
                break

        if len(chosen_paths) >= max_panels:
            break

    if len(chosen_paths) < max_panels:
        if rng is not None:
            fallback_ids = [tid for tid in ordered_ids if tid not in chosen_ids]
            rng.shuffle(fallback_ids)
        else:
            step = max(1, len(ordered_ids) // max_panels)
            fallback_ids = [ordered_ids[i] for i in range(0, len(ordered_ids), step)]

        for tid in fallback_ids:
            _try_add_story(tid)
            if len(chosen_paths) >= max_panels:
                break

    return chosen_paths[:max_panels]


def _compose_mosaic_image(panel_paths, width, height, grid_2x2=False):
    canvas_img = PILImage.new("RGB", (width, height), BG_RGB)
    k = len(panel_paths)
    if k == 0:
        return canvas_img
    
    gutter = 14
    if grid_2x2 and k >= 4:
        cell_w = (width - gutter) // 2
        cell_h = (height - gutter) // 2
        positions = [
            (0, 0),
            (cell_w + gutter, 0),
            (0, cell_h + gutter),
            (cell_w + gutter, cell_h + gutter),
        ]
        for path, (x, y) in zip(panel_paths[:4], positions):
            tile = _crop_and_resize_rgb(path, cell_w, cell_h, crop_mode="upper")
            canvas_img.paste(tile, (x, y))
        return canvas_img
    
    tile_w = (width - gutter * (k - 1)) // k
    for i, path in enumerate(panel_paths):
        tile = _crop_and_resize_rgb(path, tile_w, height, crop_mode="upper")
        canvas_img.paste(tile, (i * (tile_w + gutter), 0))
    return canvas_img


def build_cover_visual(
    tales,
    prefix=None,
    cover_override=None,
    style_override=None,
    cover_seed=None,
    cover_refresh=False,
    profile=None,
):
    """
    Returns (showcase_image_path, backdrop_image_path).
    At most one is non-None; both are None for pure-vector HUD cover.
    """
    meta = get_anthology_meta(prefix)
    cover_spec = (
        cover_override if cover_override is not None else meta.get("cover_image") or ""
    ).strip()
    raw_style = (
        style_override if style_override is not None else meta.get("cover_style") or "showcase"
    ).strip().lower()

    if raw_style not in VALID_COVER_STYLES:
        print(f"Warning: Unknown cover_style '{raw_style}', falling back to 'showcase'")
        cover_style = "showcase"
    else:
        cover_style = raw_style

    if not cover_spec:
        return None, None
    
    is_mosaic = cover_spec.lower() == "mosaic"
    panel_paths = []
    single_path = None

    if is_mosaic:
        panel_paths = _select_mosaic_panels(
            tales,
            prefix=prefix,
            max_panels=4,
            cover_seed=cover_seed,
            cover_refresh=cover_refresh,
        )
        if not panel_paths:
            print("Warning: Cover mosaic requested, but no story panel images were found.")
            return None, None
    else:
        single_path = resolve_cover_image_path(cover_spec, prefix=prefix)
        if not single_path:
            print(f"Warning: Cover image not found: '{cover_spec}'")
            return None, None
        
    os.makedirs(TEMP_BANNER_DIR, exist_ok=True)
    out_file = os.path.join(TEMP_BANNER_DIR, f"cover_{uuid.uuid4().hex}.jpg")

    if cover_style == "backdrop":
        if profile is not None:
            width = 1224
            height = max(1224, int(round(width * (profile.page_height / profile.page_width))))
        else:
            width, height = 1224, 1584

        if is_mosaic:
            img = _compose_mosaic_image(panel_paths, width, height, grid_2x2=True)
        else:
            img = _crop_and_resize_rgb(single_path, width, height, crop_mode="upper")

        bg_solid = PILImage.new("RGB", (width, height), BG_RGB)
        img = PILImage.blend(img, bg_solid, 0.64)
        img = _apply_vertical_fade(img, top_frac=0.14, bottom_frac=0.18)
        img = _apply_horizontal_fade(img, side_frac=0.08)
        img.save(out_file, quality=92)
        return None, out_file
    
    # cover_style == "showcase"
    width, height = 1600, 720
    if is_mosaic:
        img = _compose_mosaic_image(panel_paths, width, height, grid_2x2=False)
    else:
        img = _crop_and_resize_rgb(single_path, width, height, crop_mode="upper")
    img = _apply_vertical_fade(img, top_frac=0.10, bottom_frac=0.30)
    img = _apply_horizontal_fade(img, side_frac=0.05)
    img.save(out_file, quality=95)
    return out_file, None


def cleanup_temp_banners():
    if os.path.exists(TEMP_BANNER_DIR):
        for fname in os.listdir(TEMP_BANNER_DIR):
            fpath = os.path.join(TEMP_BANNER_DIR, fname)
            if os.path.isfile(fpath):
                try:
                    os.remove(fpath)
                except OSError:
                    pass
