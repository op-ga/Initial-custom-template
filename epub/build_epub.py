import argparse
import html
import json
import re
import sys
import uuid
import zipfile
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

from PIL import Image as PILImage

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from media_core.paths import find_panels, get_perimeter_paths

PATHS = get_perimeter_paths(__file__)
PERIMETER_DIR = PATHS["perimeter"]
MEDIA_DATA = PATHS["media_data"]
OUTPUT_DIR = PATHS["output"]
CONFIGS_DIR = PERIMETER_DIR / "configs"
CONFIGS_DIR.mkdir(parents=True, exist_ok=True)
MASTERS_DIR = MEDIA_DATA / "_Content_Source" / "_Masters"

def _esc(val):
    return html.escape(str(val or ""), quote=True)

def _slugify(text):
    clean = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(text or "item")).strip("_")
    return clean or "item"

def discover_prefixes():
    if not MASTERS_DIR.exists():
        return []
    prefixes = []
    for p in sorted(MASTERS_DIR.glob("*_Abridged-stories.json")):
        prefixes.append(p.name.replace("_Abridged-stories.json", ""))
    return prefixes

def load_master_bundle(prefix):
    stories_path = MASTERS_DIR / f"{prefix}_Abridged-stories.json"
    if not stories_path.is_file():
        raise FileNotFoundError(f"Missing master stories in media_core: {stories_path}")
    tales = json.loads(stories_path.read_text(encoding="utf-8"))

    theme_path = MASTERS_DIR / f"{prefix}_publishing_theme.json"
    theme = json.loads(theme_path.read_text(encoding="utf-8")) if theme_path.is_file() else {}
    return tales, theme

def build_panel_index():
    by_story = {}
    for img_path in find_panels("HD"):
        m = re.match(r"^No(\d+)[-_](\d+)", img_path.name, re.IGNORECASE)
        if m:
            story_num = int(m.group(1))
            by_story.setdefault(story_num, []).append(img_path)
    return by_story

def _story_number(tale, fallback_idx):
    for field in (tale.get("id"), tale.get("badge")):
        m = re.search(r"(?:entry|no)[_-]?(\d+)", str(field or ""), re.IGNORECASE)
        if m:
            return int(m.group(1))
    return fallback_idx + 1

def _pick_hero_panel(candidates, hero_override=None, default_panel_num=None):
    if not candidates:
        return None
    if hero_override:
        target = str(hero_override).strip().lower()
        for c in candidates:
            if target in c.name.lower():
                return c
    if default_panel_num is not None:
        suffix = f"-{int(default_panel_num)}_"
        for c in candidates:
            if suffix in c.name or f"_{int(default_panel_num)}_" in c.name:
                return c
    return candidates[0]

def _optimize_jpeg(img_path, max_width=1200, quality=85):
    with PILImage.open(img_path) as im:
        rgb = im.convert("RGB")
        w, h = rgb.size
        if w > max_width:
            new_h = int(h * (max_width / float(w)))
            rgb = rgb.resize((max_width, new_h), PILImage.Resampling.LANCZOS)
        buf = BytesIO()
        rgb.save(buf, format="JPEG", quality=quality, optimize=True)
        return buf.getvalue()

def _build_cover_collage(panel_paths):
    if not panel_paths:
        return None
    picks = panel_paths[:4]
    w, h = 1200, 1600
    canvas = PILImage.new("RGB", (w, h), (15, 23, 42))
    cols = 2 if len(picks) > 1 else 1
    rows = 2 if len(picks) > 2 else 1
    cell_w, cell_h = w // cols, h // rows
    for idx, p in enumerate(picks):
        r, c = divmod(idx, cols)
        with PILImage.open(p) as im:
            rgb = im.convert("RGB")
            scale = max(cell_w / rgb.width, cell_h / rgb.height)
            resized = rgb.resize((int(rgb.width * scale), int(rgb.height * scale)), PILImage.Resampling.LANCZOS)
            left = (resized.width - cell_w) // 2
            top = (resized.height - cell_h) // 2
            crop = resized.crop((left, top, left + cell_w, top + cell_h))
            canvas.paste(crop, (c * cell_w, r * cell_h))
    buf = BytesIO()
    canvas.save(buf, format="JPEG", quality=88, optimize=True)
    return buf.getvalue()

def _hex_to_rgb(hex_str, fallback=(6, 182, 212)):
    h = str(hex_str or "").strip().lstrip("#")
    if len(h) == 6:
        try:
            return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))
        except ValueError:
            pass
    return fallback

def _build_css(primary_hex, accent_hex):
    pr, pg, pb = _hex_to_rgb(primary_hex, (6, 182, 212))
    ar, ag, ab = _hex_to_rgb(accent_hex, (212, 175, 55))
    return f"""@charset "UTF-8";
body {{
    font-family: "Palatino Linotype", Palatino, "Book Antiqua", Georgia, serif;
    line-height: 1.72;
    margin: 0 auto;
    padding: 3.5% 5.5%;
    max-width: 40em;
    font-size: 100%;
}}
a {{ color: {primary_hex}; text-decoration: none; }}
.mono {{
    font-family: "SFMono-Regular", Consolas, "Liberation Mono", Menlo, Courier, monospace;
    letter-spacing: 0.11em;
    text-transform: uppercase;
}}
.divider {{
    text-align: center;
    margin: 1.2em auto;
    font-size: 0.85em;
    letter-spacing: 0.35em;
    color: {accent_hex};
    opacity: 0.85;
}}
/* Cover Page */
.cover-frame {{
    border: 1.5px solid rgba({ar}, {ag}, {ab}, 0.45);
    border-radius: 14px;
    padding: 1.4em 1.3em 1.6em 1.3em;
    text-align: center;
    background-color: rgba({pr}, {pg}, {pb}, 0.04);
}}
.cover-img {{
    width: 100%;
    max-width: 520px;
    height: auto;
    border-radius: 10px;
    border: 1px solid rgba({ar}, {ag}, {ab}, 0.35);
    margin: 0 auto 1.3em auto;
    display: block;
}}
.kicker {{
    font-size: 0.72em;
    font-weight: bold;
    color: {accent_hex};
    margin-bottom: 0.45em;
}}
h1.book-title {{
    font-size: 2.15em;
    font-weight: bold;
    line-height: 1.15;
    margin: 0.15em 0 0.25em 0;
    letter-spacing: -0.01em;
}}
.book-sub {{
    font-size: 1.1em;
    font-style: italic;
    color: {primary_hex};
    margin-bottom: 0.9em;
}}
.volume-box {{
    border-top: 1px solid rgba({ar}, {ag}, {ab}, 0.45);
    border-bottom: 1px solid rgba({ar}, {ag}, {ab}, 0.45);
    background-color: rgba({ar}, {ag}, {ab}, 0.06);
    padding: 0.85em 1.1em;
    margin: 1em auto;
    max-width: 32em;
}}
.volume-label {{
    font-size: 0.76em;
    font-weight: bold;
    color: {primary_hex};
    display: block;
    margin-bottom: 0.3em;
}}
.tagline-text {{
    font-size: 0.95em;
    line-height: 1.5;
}}
.author-line {{
    margin-top: 1.3em;
    font-size: 0.8em;
    font-weight: bold;
    letter-spacing: 0.18em;
    opacity: 0.85;
}}
/* Table of Contents */
.toc-header {{
    text-align: center;
    padding-bottom: 0.8em;
    margin-bottom: 1.2em;
    border-bottom: 1.5px solid rgba({pr}, {pg}, {pb}, 0.3);
}}
.toc-group {{
    margin-top: 1.6em;
    margin-bottom: 0.5em;
    padding: 0.5em 0.85em;
    border-left: 4px solid {primary_hex};
    background-color: rgba({pr}, {pg}, {pb}, 0.07);
    border-radius: 0 6px 6px 0;
    font-size: 0.82em;
    font-weight: bold;
}}
ol.toc-list {{
    list-style-type: none;
    padding-left: 0;
    margin: 0.2em 0 1.2em 0;
}}
ol.toc-list li {{
    padding: 0.55em 0.65em;
    border-bottom: 1px solid rgba(148, 163, 184, 0.22);
}}
.toc-num {{
    font-size: 0.8em;
    font-weight: bold;
    display: inline-block;
    min-width: 2.1em;
}}
.toc-loc {{
    display: block;
    font-size: 0.7em;
    opacity: 0.68;
    margin-left: 2.6em;
    margin-top: 0.15em;
}}
/* Story Chapter Layout */
.hero-frame {{
    margin: 0 0 1.25em 0;
    padding: 4px;
    border-radius: 12px;
    border: 1px solid rgba({ar}, {ag}, {ab}, 0.38);
    background-color: rgba({pr}, {pg}, {pb}, 0.04);
}}
.story-hero {{
    width: 100%;
    height: auto;
    border-radius: 9px;
    display: block;
}}
.story-header {{
    border-left: 4px solid {primary_hex};
    padding: 0.45em 0 0.45em 1em;
    margin-bottom: 1.1em;
}}
.story-badge {{
    font-size: 0.72em;
    font-weight: bold;
    display: block;
    margin-bottom: 0.35em;
}}
h2.story-title {{
    font-size: 1.7em;
    line-height: 1.18;
    margin: 0 0 0.25em 0;
    letter-spacing: -0.01em;
}}
.story-subtitle {{
    font-size: 0.98em;
    font-style: italic;
    opacity: 0.82;
    margin: 0;
}}
blockquote.pull-quote {{
    border-left: 3.5px solid {accent_hex};
    background-color: rgba({ar}, {ag}, {ab}, 0.07);
    border-radius: 0 8px 8px 0;
    padding: 0.75em 1.1em;
    margin: 1.2em 0 1.35em 0;
    font-style: italic;
    font-size: 1.02em;
}}
.scene-card {{
    border: 1px solid rgba(148, 163, 184, 0.26);
    border-left: 3px solid rgba({pr}, {pg}, {pb}, 0.55);
    background-color: rgba(148, 163, 184, 0.04);
    border-radius: 8px;
    padding: 0.95em 1.1em;
    margin-bottom: 0.95em;
}}
.scene-heading {{
    font-size: 0.78em;
    font-weight: bold;
    display: block;
    margin-bottom: 0.45em;
}}
.scene-card p {{
    margin: 0;
    text-align: left;
}}
.drop-cap {{
    float: left;
    font-size: 3.1em;
    line-height: 0.82;
    padding-right: 0.14em;
    padding-top: 0.04em;
    font-weight: bold;
}}
/* Terminal / Dialogue Log */
.terminal-wrap {{
    margin-top: 1.5em;
    padding: 1em 1.05em 0.5em 1.05em;
    border: 1px solid rgba({pr}, {pg}, {pb}, 0.35);
    border-top: 3px solid {primary_hex};
    border-radius: 8px;
    background-color: rgba({pr}, {pg}, {pb}, 0.04);
}}
.terminal-title {{
    font-size: 0.75em;
    font-weight: bold;
    margin-bottom: 0.85em;
    padding-bottom: 0.45em;
    border-bottom: 1px dashed rgba(148, 163, 184, 0.35);
}}
.chat-bubble {{
    border-left: 3px solid {accent_hex};
    background-color: rgba(148, 163, 184, 0.06);
    border-radius: 0 6px 6px 0;
    padding: 0.55em 0.9em;
    margin-bottom: 0.7em;
}}
.chat-speaker {{
    font-weight: bold;
    font-size: 0.74em;
    display: block;
    margin-bottom: 0.2em;
}}
/* Bottom Navigation */
.story-nav {{
    margin-top: 1.75em;
    padding: 0.75em 0.5em;
    border-top: 1px solid rgba(148, 163, 184, 0.3);
    font-size: 0.76em;
    font-weight: bold;
    text-align: center;
}}
.nav-pill {{
    display: inline-block;
    padding: 0.32em 0.75em;
    border: 1px solid rgba({pr}, {pg}, {pb}, 0.4);
    border-radius: 999px;
    background-color: rgba({pr}, {pg}, {pb}, 0.06);
}}
"""

W3_XHTML = "http://" + "www.w3.org/1999/xhtml"
IDPF_OPS = "http://" + "www.idpf.org/2007/ops"
IDPF_OPF = "http://" + "www.idpf.org/2007/opf"
DAISY_NCX = "http://" + "www.daisy.org/z3986/2005/ncx/"
PURL_DC = "http://" + "purl.org/dc/elements/1.1/"

def _xhtml_doc(title, body_html):
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE html>\n'
        f'<html xmlns="{W3_XHTML}" xmlns:epub="{IDPF_OPS}" xml:lang="en" lang="en">\n'
        "<head>\n"
        '  <meta charset="UTF-8"/>\n'
        f"  <title>{_esc(title)}</title>\n"
        '  <link rel="stylesheet" type="text/css" href="style.css"/>\n'
        "</head>\n"
        "<body>\n"
        f"{body_html}\n"
        "</body>\n"
        "</html>\n"
    )

def _group_tales(tales, theme, default_primary, default_accent):
    theme_groups = theme.get("groups") or {}
    story_themes = theme.get("stories") or {}
    idx_to_grp = {}
    for g_key, g_val in theme_groups.items():
        if not isinstance(g_val, dict):
            continue
        for s_num in g_val.get("stories") or []:
            idx_to_grp[int(s_num)] = g_val

    groups = []
    seen = {}
    for idx, tale in enumerate(tales):
        s_num = idx + 1
        g_cfg = idx_to_grp.get(s_num) or {}
        s_meta = story_themes.get(tale.get("id")) or {}
        if g_cfg:
            s_meta = {
                "theme_primary": s_meta.get("theme_primary") or g_cfg.get("primary"),
                "theme_accent": s_meta.get("theme_accent") or g_cfg.get("accent"),
                "group_about": g_cfg.get("about"),
            }
        badge = str(tale.get("badge") or "")
        badge_prefix = badge.split("//")[0].strip() if "//" in badge else ""
        col_name = (
            g_cfg.get("about")
            or tale.get("collection")
            or tale.get("group")
            or s_meta.get("group_about")
            or badge_prefix
            or f"Volume {(idx // 12) + 1}"
        ).strip()
        key = col_name.lower()
        if key not in seen:
            seen[key] = len(groups)
            groups.append({
                "name": col_name,
                "primary": g_cfg.get("primary") or s_meta.get("theme_primary") or default_primary,
                "accent": g_cfg.get("accent") or s_meta.get("theme_accent") or default_accent,
                "tales": [],
            })
        groups[seen[key]]["tales"].append((tale, s_meta))
    return groups

def _render_story_page(grp, tale, s_meta, hero_rel, prev_href, next_href):
    s_primary = s_meta.get("theme_primary") or grp["primary"]
    s_accent = s_meta.get("theme_accent") or grp["accent"]

    hero_html = ""
    if hero_rel:
        hero_html = (
            f'<div class="hero-frame" style="border-color: {s_accent};">'
            f'<img class="story-hero" src="{hero_rel}" alt="{_esc(tale.get("title"))}"/>'
            "</div>"
        )

    quote_html = ""
    if tale.get("quote"):
        quote_html = (
            f'<blockquote class="pull-quote" style="border-left-color: {s_accent};">'
            f'&#8220;{_esc(tale["quote"])}&#8221;</blockquote>'
        )

    sections_html = []
    for sec_idx, sec in enumerate(tale.get("sections", [])):
        raw_text = str(sec.get("text") or "").strip()
        if sec_idx == 0 and len(raw_text) > 1 and raw_text[0].isalpha():
            p_html = (
                f'<p><span class="drop-cap" style="color: {s_primary};">{_esc(raw_text[0])}</span>'
                f'{_esc(raw_text[1:])}</p>'
            )
        else:
            p_html = f"<p>{_esc(raw_text)}</p>"
        sections_html.append(
            f'<div class="scene-card" style="border-left-color: {s_primary};">'
            f'<span class="scene-heading mono" style="color: {s_primary};">{_esc(sec.get("heading"))}</span>'
            f"{p_html}"
            "</div>"
        )

    dialogue = tale.get("character_dialogue") or []
    terminal_html = ""
    if dialogue:
        bubbles = []
        for d_idx, line in enumerate(dialogue):
            b_col = s_accent if d_idx % 2 == 0 else s_primary
            bubbles.append(
                f'<div class="chat-bubble" style="border-left-color: {b_col};">'
                f'<span class="chat-speaker mono" style="color: {b_col};">{_esc(line.get("speaker"))}</span>'
                f'<span>{_esc(line.get("text"))}</span>'
                "</div>"
            )
        terminal_html = (
            f'<div class="terminal-wrap" style="border-top-color: {s_primary};">'
            f'<div class="terminal-title mono" style="color: {s_primary};">TERMINAL LOG //</div>'
            f'{"".join(bubbles)}'
            "</div>"
        )

    nav_parts = []
    if prev_href:
        nav_parts.append(f'<a class="nav-pill" href="{prev_href}">&lt; Previous</a>')
    nav_parts.append('<a class="nav-pill" href="nav.xhtml">Contents</a>')
    if next_href:
        nav_parts.append(f'<a class="nav-pill" href="{next_href}">Next &gt;</a>')
    nav_links = " &#160; ".join(nav_parts)

    body = (
        f"{hero_html}\n"
        f'<div class="story-header" style="border-left-color: {s_primary};">\n'
        f'  <span class="story-badge mono" style="color: {s_primary};">'
        f'{_esc(grp["name"].upper())} // {_esc(tale.get("badge"))}</span>\n'
        f'  <h2 class="story-title">{_esc(tale.get("title"))}</h2>\n'
        f'  <p class="story-subtitle">{_esc(tale.get("subtitle"))}</p>\n'
        "</div>\n"
        f"{quote_html}\n"
        f'{"".join(sections_html)}\n'
        f"{terminal_html}\n"
        f'<div class="story-nav mono">{nav_links}</div>'
    )
    return _xhtml_doc(tale.get("title"), body)


def build_epub(prefix, output_filename=None):
    tales, theme = load_master_bundle(prefix)
    meta = theme.get("meta") or theme.get("anthology") or {}
    defaults = theme.get("defaults") or {}
    primary_hex = defaults.get("primary") or meta.get("theme_primary") or "#06B6D4"
    accent_hex = defaults.get("accent") or meta.get("theme_accent") or "#D4AF37"
    title = meta.get("title") or prefix
    subtitle = meta.get("subtitle") or ""
    author = meta.get("author") or "Orion Voss"
    volume = meta.get("volume") or "VOLUME I"
    tagline = meta.get("tagline") or ""
    book_uuid = f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_DNS, f'{prefix}:{title}')}"

    if not output_filename:
        base_name = meta.get("output_filename") or f"{prefix.strip('[]')}.epub"
        output_filename = str(Path(base_name).with_suffix(".epub"))
    out_path = OUTPUT_DIR / output_filename

    panel_index = build_panel_index()
    all_hd_panels = find_panels("HD")

    manifest_items = [
        '<item id="css" href="style.css" media-type="text/css"/>',
        '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
        '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>',
        '<item id="cover_page" href="cover.xhtml" media-type="application/xhtml+xml"/>',
    ]
    spine_items = [
        '<itemref idref="cover_page"/>',
        '<itemref idref="nav"/>',
    ]
    binary_files = {}

    cover_bytes = _build_cover_collage(all_hd_panels)
    cover_img_tag = ""
    if cover_bytes:
        binary_files["OEBPS/images/cover.jpg"] = cover_bytes
        manifest_items.append(
            '<item id="cover_img" href="images/cover.jpg" media-type="image/jpeg" properties="cover-image"/>'
        )
        cover_img_tag = '<img class="cover-img" src="images/cover.jpg" alt="Cover Artwork"/>'

    cover_body = (
        '<div class="cover-wrap">\n'
        f"  {cover_img_tag}\n"
        '  <div class="kicker mono">ANTHOLOGY EDITION</div>\n'
        f'  <h1 class="book-title">{_esc(title)}</h1>\n'
        f'  <div class="book-sub">{_esc(subtitle)}</div>\n'
        '  <div class="volume-box">\n'
        f'    <span class="volume-label mono">{_esc(volume)}</span>\n'
        f'    <span>{_esc(tagline)}</span>\n'
        "  </div>\n"
        f'  <div class="author-line mono">BY {_esc(author.upper())}</div>\n'
        "</div>"
    )

    groups = _group_tales(tales, theme, primary_hex, accent_hex)
    flat_stories = []
    for g_idx, grp in enumerate(groups, start=1):
        for s_idx, (tale, s_meta) in enumerate(grp["tales"], start=1):
            slug = f"story_{len(flat_stories)+1:02d}_{_slugify(tale.get('id'))}"
            flat_stories.append((g_idx, grp, s_idx, tale, s_meta, f"{slug}.xhtml", slug))

    story_pages = {}
    local_hero_path = CONFIGS_DIR / f"{prefix}_hero_panels.json"
    default_panel_num = meta.get("default_hero_panel")
    seeded_defaults = {}
    for flat_idx, (_, _, _, tale, _, _, _) in enumerate(flat_stories):
        s_num = _story_number(tale, flat_idx)
        tid = str(tale.get("id") or f"entry_{s_num:02d}")
        cands = panel_index.get(s_num) or []
        pick = _pick_hero_panel(cands, default_panel_num=default_panel_num)
        if pick:
            m_stem = re.match(r"^(No\d+[-_]\d+)", pick.name, re.IGNORECASE)
            seeded_defaults[tid] = m_stem.group(1) if m_stem else pick.stem
    if local_hero_path.is_file():
        local_heroes = json.loads(local_hero_path.read_text(encoding="utf-8"))
        merged_local = {**seeded_defaults, **local_heroes}
        if merged_local != local_heroes:
            local_hero_path.write_text(json.dumps(merged_local, indent=2) + "\n", encoding="utf-8")
    else:
        merged_local = dict(seeded_defaults)
        local_hero_path.write_text(json.dumps(merged_local, indent=2) + "\n", encoding="utf-8")
        print(f"Seeded default hero panel config at {local_hero_path}")
    hero_overrides = {**(theme.get("hero_panels") or {}), **merged_local}

    for flat_idx, (g_idx, grp, s_idx, tale, s_meta, xhtml_name, item_id) in enumerate(flat_stories):
        s_num = _story_number(tale, flat_idx)
        candidates = panel_index.get(s_num) or []
        override = hero_overrides.get(tale.get("id")) or hero_overrides.get(f"entry_{s_num:02d}")
        chosen_panel = _pick_hero_panel(candidates, hero_override=override, default_panel_num=default_panel_num)

        hero_rel = ""
        if chosen_panel:
            hero_rel = f"images/{item_id}.jpg"
            binary_files[f"OEBPS/{hero_rel}"] = _optimize_jpeg(chosen_panel, max_width=1200, quality=85)
            manifest_items.append(f'<item id="img_{item_id}" href="{hero_rel}" media-type="image/jpeg"/>')

        prev_href = flat_stories[flat_idx - 1][5] if flat_idx > 0 else ""
        next_href = flat_stories[flat_idx + 1][5] if flat_idx < len(flat_stories) - 1 else ""
        story_pages[f"OEBPS/{xhtml_name}"] = _render_story_page(
            grp, tale, s_meta, hero_rel, prev_href, next_href
        )
        manifest_items.append(f'<item id="{item_id}" href="{xhtml_name}" media-type="application/xhtml+xml"/>')
        spine_items.append(f'<itemref idref="{item_id}"/>')

    nav_sections_html = []
    ncx_navpoints = [
        '<navPoint id="navPoint-1" playOrder="1">'
        "<navLabel><text>Table of Contents</text></navLabel>"
        '<content src="nav.xhtml"/></navPoint>'
    ]
    play_order = 2
    cursor = 0
    for g_idx, grp in enumerate(groups, start=1):
        g_color = grp["primary"]
        li_items = []
        for s_idx in range(len(grp["tales"])):
            _, _, _, tale, _, xhtml_name, _ = flat_stories[cursor]
            cursor += 1
            li_items.append(
                f'<li><span class="mono" style="color: {g_color};">{s_idx+1:02d}</span> &#160; '
                f'<a href="{xhtml_name}"><b>{_esc(tale.get("title"))}</b></a></li>'
            )
            ncx_navpoints.append(
                f'<navPoint id="navPoint-{play_order}" playOrder="{play_order}">'
                f'<navLabel><text>{_esc(grp["name"])}: {_esc(tale.get("title"))}</text></navLabel>'
                f'<content src="{xhtml_name}"/></navPoint>'
            )
            play_order += 1
        nav_sections_html.append(
            f'<div class="toc-group mono" style="color: {g_color}; border-left-color: {g_color};">'
            f'COLLECTION {g_idx:02d} // {_esc(grp["name"].upper())} ({len(grp["tales"])})</div>\n'
            f'<ol class="toc-list">{"".join(li_items)}</ol>'
        )

    nav_xhtml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE html>\n'
        f'<html xmlns="{W3_XHTML}" xmlns:epub="{IDPF_OPS}" xml:lang="en" lang="en">\n'
        f'<head><meta charset="UTF-8"/><title>Contents — {_esc(title)}</title>'
        '<link rel="stylesheet" type="text/css" href="style.css"/></head>\n'
        '<body><nav epub:type="toc" id="toc">\n'
        '  <div class="kicker mono">TABLE OF CONTENTS</div>\n'
        f'  <h1 class="book-title">{_esc(title)}</h1>\n'
        f'  {"".join(nav_sections_html)}\n'
        "</nav></body></html>\n"
    )

    toc_ncx = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<ncx xmlns="{DAISY_NCX}" version="2005-1">\n'
        f'<head><meta name="dtb:uid" content="{_esc(book_uuid)}"/></head>\n'
        f'<docTitle><text>{_esc(title)}</text></docTitle>\n'
        f'<navMap>{"".join(ncx_navpoints)}</navMap>\n'
        "</ncx>\n"
    )

    modified_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    content_opf = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<package xmlns="{IDPF_OPF}" version="3.0" unique-identifier="BookId">\n'
        f'  <metadata xmlns:dc="{PURL_DC}">\n'
        f'    <dc:identifier id="BookId">{_esc(book_uuid)}</dc:identifier>\n'
        f'    <dc:title>{_esc(title)}</dc:title>\n'
        f'    <dc:creator>{_esc(author)}</dc:creator>\n'
        '    <dc:language>en</dc:language>\n'
        f'    <dc:description>{_esc(subtitle)} — {_esc(tagline)}</dc:description>\n'
        f'    <meta property="dcterms:modified">{modified_iso}</meta>\n'
        "  </metadata>\n"
        f'  <manifest>\n{chr(10).join("    " + m for m in manifest_items)}\n  </manifest>\n'
        f'  <spine toc="ncx">\n{chr(10).join("    " + s for s in spine_items)}\n  </spine>\n'
        "</package>\n"
    )

    container_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
        '  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oai-package+xml"/></rootfiles>\n'
        "</container>\n"
    )

    with zipfile.ZipFile(out_path, "w") as zf:
        zf.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        zf.writestr("META-INF/container.xml", container_xml.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/content.opf", content_opf.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/nav.xhtml", nav_xhtml.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/toc.ncx", toc_ncx.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/style.css", _build_css(primary_hex, accent_hex).encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/cover.xhtml", _xhtml_doc(title, cover_body).encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        for rel_path, xhtml_str in story_pages.items():
            zf.writestr(rel_path, xhtml_str.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        for rel_path, img_bytes in binary_files.items():
            zf.writestr(rel_path, img_bytes, compress_type=zipfile.ZIP_DEFLATED)

    print(f"Successfully generated native EPUB 3 from media_core:\n{out_path}")
    return out_path

def _update_hero_config(prefix, set_items=None, reset_items=None):
    hero_path = CONFIGS_DIR / f"{prefix}_hero_panels.json"
    heroes = json.loads(hero_path.read_text(encoding="utf-8")) if hero_path.is_file() else {}

    for item in reset_items or []:
        key = item.strip()
        if key.lower() == "all":
            heroes.clear()
            print(f"Reset all hero panel overrides in {hero_path}.")
        elif key in heroes:
            del heroes[key]
            print(f"Reset hero panel override for {key} in {hero_path}.")

    for item in set_items or []:
        if "=" not in item:
            raise ValueError(f"Expected STORY_ID=PANEL_NAME, got: {item}")
        k, v = item.split("=", 1)
        heroes[k.strip()] = v.strip()
        print(f"Saved hero panel override to {hero_path}: {k.strip()} -> {v.strip()}")

    hero_path.write_text(json.dumps(heroes, indent=2) + "\n", encoding="utf-8")

def main():
    parser = argparse.ArgumentParser(description="Build native EPUB 3 directly from media_core.")
    parser.add_argument("--prefix", help="Anthology prefix (e.g. Xmas_1x36).")
    parser.add_argument("--output", help="Optional .epub output filename.")
    parser.add_argument("--set-hero", action="append", help="Set hero panel override, e.g. entry_25=No25-7")
    parser.add_argument("--reset-hero", action="append", help="Reset hero panel override (e.g. entry_25 or all)")
    args = parser.parse_args()

    if args.prefix:
        if args.set_hero or args.reset_hero:
            _update_hero_config(args.prefix, set_items=args.set_hero, reset_items=args.reset_hero)
        build_epub(args.prefix, output_filename=args.output)
    else:
        prefixes = discover_prefixes()
        if not prefixes:
            print(f"No '*_Abridged-stories.json' files found in {MASTERS_DIR}")
            return
        for p in prefixes:
            build_epub(p)

if __name__ == "__main__":
    main()
