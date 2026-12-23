import os
import sys
import json
import argparse
from pathlib import Path

EBOOK_DIR = Path(__file__).resolve().parent
if str(EBOOK_DIR) not in sys.path:
    sys.path.insert(0, str(EBOOK_DIR))

from reportlab.lib.units import inch
from reportlab.lib.pagesizes import A5, letter
from reportlab.lib import colors
from reportlab.platypus import (
    Image,
    KeepTogether,
    Paragraph,
    Spacer,
    PageBreak,
)
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

from assets import (
    FONT_MAP,
    NEON_PINK,
    OUTPUT_EBOOK_DIR,
    PANEL_ROOT,
    SOURCE_MASTER_DIR,
    TEXT_MUTED,
    TEXT_WHITE,
    VALID_COVER_STYLES,
    VALID_LAYOUT_MODES,
    build_cover_visual,
    build_story_banner,
    cleanup_temp_banners,
    discover_anthology_prefixes,
    ensure_publishing_theme,
    get_anthology_meta,
    get_anthology_palette,
    get_story_assets,
    register_fonts,
    safe,
)
from config import DEFAULT_DEVICE, VALID_DEVICES, get_device_profile
from components import (
    BookmarkAnchor,
    DarkModeCanvas,
    EbookDoc,
    InternalLinkFlowable,
    build_archive_node_card,
    build_chat_bubble,
    build_collection_index_row,
    build_cover_card,
    build_divider,
    build_hero_card,
    build_nav_breadcrumb_row,
    build_pull_quote_card,
    build_quote_card,
    build_scene_card,
    build_scene_grid_row,
    build_story_footer_bar,
    build_terminal_header,
    draw_cover_bg,
    draw_page_bg,
)
from media_core.paths import get_search_roots


# ==================================================
# HUB-AND-SPOKE CONSTANTS & DEFAULTS
# ==================================================
ARCHIVE_HOME_BOOKMARK = "archive_home"

COLLECTION_ACCENT_FALLBACKS = {
    "gifts of christmas": "#FACC15",
    "christmas romance": "#EC4899",
    "christmas chaos": "#F97316",
    "comedic christmas chaos": "#F97316",
}


# ==================================================
# DATA VALIDATION & COLLECTION GROUPING
# ==================================================
REQUIRED_FIELDS = (
    "id",
    "badge",
    "title",
    "subtitle",
    "quote",
    "sections",
)


def _resolve_stories_json_path(prefix):
    input_file_name = f"{prefix}_Abridged-stories.json"
    for root in get_search_roots(include_backlog=True):
        for candidate in (
            root / "_Content_Source" / "_Masters" / input_file_name,
            root / input_file_name,
        ):
            if candidate.is_file():
                return str(candidate)
    return os.path.join(str(EBOOK_DIR), "story_text", input_file_name)


def validate_tale(tale):
    if not isinstance(tale, dict):
        raise ValueError("Story entry is not an object")

    for field in REQUIRED_FIELDS:
        if field not in tale:
            raise ValueError(
                f"Story '{tale.get('id', 'UNKNOWN')}' missing field '{field}'"
            )
    return tale


def load_and_validate_tales(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    if not isinstance(data, list):
        raise ValueError("JSON root must be a list")

    return [validate_tale(x) for x in data]


def _resolve_collection_name(tale, assets, meta=None):
    explicit = (
        tale.get("collection")
        or tale.get("group")
        or tale.get("category")
        or ""
    ).strip()
    if explicit:
        return explicit

    group_about = (assets.get("group_about") or "").strip()
    if group_about:
        return group_about

    badge = str(tale.get("badge") or "")
    if "//" in badge:
        prefix_part = badge.split("//", 1)[0].strip()
        if prefix_part:
            return prefix_part

    return ((meta or {}).get("title") or "Collection").strip()


def _resolve_collection_palette(
    collection_name,
    assets,
    anthology_primary_hex,
    anthology_accent_hex,
):
    primary_hex = assets.get("theme_primary") or anthology_primary_hex
    accent_hex = assets.get("theme_accent") or ""

    fallback_hex = COLLECTION_ACCENT_FALLBACKS.get(collection_name.lower())
    if not accent_hex or (
        fallback_hex and accent_hex.upper() == anthology_accent_hex.upper()
    ):
        accent_hex = fallback_hex or anthology_accent_hex

    if primary_hex.upper() != anthology_primary_hex.upper():
        section_hex = primary_hex
    else:
        section_hex = accent_hex

    return primary_hex, accent_hex, section_hex


def group_tales_by_collection(
    tales,
    prefix=None,
    layout_override=None,
    meta=None,
    anthology_primary_hex="#06B6D4",
    anthology_accent_hex="#EC4899",
):
    """Group tales in order of first appearance while preserving section colors."""
    grouped = []
    index_by_key = {}

    for tale in tales:
        assets = get_story_assets(
            tale["id"], prefix=prefix, layout_override=layout_override
        )
        collection_name = _resolve_collection_name(tale, assets, meta=meta)
        key = collection_name.lower()

        if key not in index_by_key:
            node_num = len(grouped) + 1
            primary_hex, accent_hex, section_hex = _resolve_collection_palette(
                collection_name,
                assets,
                anthology_primary_hex,
                anthology_accent_hex,
            )
            index_by_key[key] = len(grouped)
            grouped.append(
                {
                    "node_num": node_num,
                    "bookmark": f"archive_node_{node_num:02d}",
                    "name": collection_name,
                    "primary_hex": primary_hex,
                    "accent_hex": accent_hex,
                    "section_hex": section_hex,
                    "tales": [],
                }
            )

        grouped[index_by_key[key]]["tales"].append(tale)

    return grouped


# ==================================================
# STORY & NAVIGATION RENDERERS
# ==================================================
def build_story_styles(base_styles, profile=None):
    p = profile or get_device_profile(DEFAULT_DEVICE)
    return {
        "body": ParagraphStyle(
            "Body",
            parent=base_styles["Normal"],
            fontName=FONT_MAP["body"],
            fontSize=p.fs(9.5),
            leading=p.fs(13.5, minimum=8.5),
            textColor=TEXT_WHITE,
        ),
        "body_compact": ParagraphStyle(
            "BodyCompact",
            parent=base_styles["Normal"],
            fontName=FONT_MAP["body"],
            fontSize=p.fs(8.5),
            leading=p.fs(11.5, minimum=8.0),
            textColor=TEXT_WHITE,
        ),
        "quote": ParagraphStyle(
            "Quote",
            parent=base_styles["Normal"],
            fontName=FONT_MAP["body_italic"],
            fontSize=p.fs(10),
            leading=p.fs(14, minimum=9.0),
            textColor=TEXT_WHITE,
        ),
        "splash_quote": ParagraphStyle(
            "SplashQuote",
            parent=base_styles["Normal"],
            fontName=FONT_MAP["body_italic"],
            fontSize=p.fs(11),
            leading=p.fs(16, minimum=9.5),
            textColor=TEXT_WHITE,
        ),
        "splash_footer": ParagraphStyle(
            "SplashFooter",
            parent=base_styles["Normal"],
            fontName=FONT_MAP["mono_bold"],
            fontSize=p.fs(8.5),
            leading=p.fs(11, minimum=8.0),
            textColor=TEXT_MUTED,
            alignment=1,
        ),
        "terminal_badge": ParagraphStyle(
            "TerminalBadge",
            parent=base_styles["Normal"],
            fontName=FONT_MAP["mono_bold"],
            fontSize=p.fs(10),
            textColor=NEON_PINK,
        ),
        "chat": ParagraphStyle(
            "Chat",
            parent=base_styles["Normal"],
            fontName=FONT_MAP["body"],
            fontSize=p.fs(9),
            leading=p.fs(12, minimum=8.0),
            textColor=TEXT_WHITE,
        ),
        "chat_compact": ParagraphStyle(
            "ChatCompact",
            parent=base_styles["Normal"],
            fontName=FONT_MAP["body"],
            fontSize=p.fs(8.5),
            leading=p.fs(11, minimum=8.0),
            textColor=TEXT_WHITE,
        ),
        "nav_kicker": ParagraphStyle(
            "NavKicker",
            parent=base_styles["Normal"],
            fontName=FONT_MAP["mono_bold"],
            fontSize=p.fs(9),
            leading=p.fs(12, minimum=8.0),
            textColor=TEXT_MUTED,
        ),
        "nav_title": ParagraphStyle(
            "NavTitle",
            parent=base_styles["Heading1"],
            fontName=FONT_MAP["body_bold"],
            fontSize=p.fs(24, minimum=14.0),
            leading=p.fs(28, minimum=16.0),
            textColor=TEXT_WHITE,
        ),
        "nav_subtitle": ParagraphStyle(
            "NavSubtitle",
            parent=base_styles["Normal"],
            fontName=FONT_MAP["mono_bold"],
            fontSize=p.fs(10),
            leading=p.fs(14, minimum=9.0),
            textColor=TEXT_MUTED,
        ),
        "nav_card_body": ParagraphStyle(
            "NavCardBody",
            parent=base_styles["Normal"],
            fontName=FONT_MAP["body"],
            fontSize=p.fs(10.5),
            leading=p.fs(15, minimum=9.5),
            textColor=TEXT_WHITE,
        ),
        "nav_row": ParagraphStyle(
            "NavRow",
            parent=base_styles["Normal"],
            fontName=FONT_MAP["body"],
            fontSize=p.fs(10),
            leading=p.fs(13.5, minimum=8.5),
            textColor=TEXT_WHITE,
        ),
        "nav_row_compact": ParagraphStyle(
            "NavRowCompact",
            parent=base_styles["Normal"],
            fontName=FONT_MAP["body"],
            fontSize=p.fs(9),
            leading=p.fs(12, minimum=8.0),
            textColor=TEXT_WHITE,
        ),
    }


def render_cover_page(
    story_list,
    doc,
    title_style,
    subtitle_style,
    body_style,
    meta,
    primary_hex="#06B6D4",
    accent_hex="#EC4899",
    accent_color=NEON_PINK,
    showcase_path=None,
    profile=None,
):
    p = profile or get_device_profile(DEFAULT_DEVICE)
    if showcase_path:
        story_list.append(Spacer(1, p.sp(8)))
        story_list.append(Image(showcase_path, width=doc.width, height=p.cover_showcase_height))
        story_list.append(Spacer(1, p.sp(18)))
        active_title_style = ParagraphStyle(
            "CoverTitleShowcase",
            parent=title_style,
            fontSize=p.fs(28, minimum=16.0),
            leading=p.fs(34, minimum=19.0),
        )
    else:
        kicker_style = ParagraphStyle(
            "CoverKicker",
            parent=body_style,
            fontName=FONT_MAP["mono_bold"],
            fontSize=p.fs(9.5),
            leading=p.fs(12, minimum=8.0),
            textColor=colors.HexColor(accent_hex),
            alignment=1,
        )
        story_list.append(Spacer(1, p.cover_no_banner_spacer))
        story_list.append(Paragraph("ANTHOLOGY EDITION", kicker_style))
        story_list.append(Spacer(1, p.sp(12)))
        active_title_style = title_style

    story_list.append(Paragraph(safe(meta["title"]), active_title_style))
    story_list.append(Spacer(1, p.sp(12)))
    story_list.append(Paragraph(safe(meta["subtitle"]), subtitle_style))
    story_list.append(Spacer(1, p.sp(26 if showcase_path else 34)))
    card_para = Paragraph(
        f'<font name="{FONT_MAP["mono_bold"]}" color="{primary_hex}">'
        f"<b>{safe(meta['volume'])}</b></font><br/><br/>"
        f"{safe(meta['tagline'])}",
        ParagraphStyle("CoverCard", parent=body_style, alignment=1),
    )
    story_list.append(
        build_cover_card(
            card_para,
            border_color=accent_color,
            glow_color=accent_color,
            width=round(doc.width * p.cover_card_ratio, 2),
            profile=p,
        )
    )
    author = (meta.get("author") or "").strip()
    if author:
        author_style = ParagraphStyle(
            "CoverAuthor",
            parent=body_style,
            fontName=FONT_MAP["mono_bold"],
            fontSize=p.fs(10),
            leading=p.fs(14, minimum=9.0),
            textColor=TEXT_WHITE,
            alignment=1,
        )
        story_list.append(Spacer(1, p.sp(24 if showcase_path else 30)))
        story_list.append(
            Paragraph(
                f"BY {safe(author.upper())}",
                author_style,
            )
        )
    story_list.append(PageBreak())


def _format_attribution(meta):
    explicit = (meta.get("copyright") or "").strip()
    if explicit:
        return explicit
    author = (meta.get("author") or "").strip()
    if author:
        return f"© {author}"
    return ""


def _build_archive_closing_flowables(
    total_tales,
    meta,
    primary_hex,
    story_styles,
    profile=None,
    compact=False,
):
    """Build bare monospace closing telemetry for the final story page."""
    p = profile or get_device_profile(DEFAULT_DEVICE)
    closing_label = (meta.get("closing_note") or "").strip()
    if not closing_label:
        vol = (meta.get("volume") or "").strip()
        closing_label = f"END OF {vol}" if vol else "END OF ARCHIVE"

    sub_parts = [
        item
        for item in (
            closing_label,
            _format_attribution(meta),
        )
        if item
    ]

    sub_style = ParagraphStyle(
        "ArchiveClosingSub",
        parent=story_styles["splash_footer"],
        fontSize=p.fs(7.5, minimum=6.0),
        leading=p.fs(10, minimum=7.5),
        textColor=TEXT_MUTED,
    )

    return [
        Spacer(1, p.sp(6 if compact else 10)),
        Paragraph(
            f'<font color="{primary_hex}">ARCHIVE COMPLETE</font> // {total_tales} OF {total_tales} STORIES INDEXED',
            story_styles["splash_footer"],
        ),
        Spacer(1, p.sp(3 if compact else 4)),
        Paragraph(safe(" · ".join(sub_parts).upper()), sub_style),
    ]


def render_archive_home_page(
    story_list,
    doc,
    collections,
    story_styles,
    meta,
    primary_hex="#06B6D4",
    license_note="",
    profile=None,
):
    """Level 1 Hub Page: Master navigation across all archive collections."""
    p = profile or get_device_profile(DEFAULT_DEVICE)
    primary_color = colors.HexColor(primary_hex)
    collection_count = len(collections)
    count_label = (
        f"{collection_count} COLLECTION AVAILABLE"
        if collection_count == 1
        else f"{collection_count} COLLECTIONS AVAILABLE"
    )

    header_para = Paragraph(
        f'<a name="{safe(ARCHIVE_HOME_BOOKMARK)}"/>'
        f'<font color="{primary_hex}"><b>ARCHIVE HOME</b></font>',
        story_styles["nav_title"],
    )
    header_para._bookmark = ARCHIVE_HOME_BOOKMARK
    header_para._bookmark_title = "Archive Home"

    story_list.append(BookmarkAnchor(ARCHIVE_HOME_BOOKMARK))
    story_list.append(
        Paragraph(
            f'LEVEL 01 // <font color="{primary_hex}">{safe((meta.get("hud_title") or meta.get("title") or "ARCHIVE").upper())}</font>',
            story_styles["nav_kicker"],
        )
    )
    story_list.append(Spacer(1, p.sp(6)))
    story_list.append(header_para)
    story_list.append(Spacer(1, p.sp(6)))
    story_list.append(
        Paragraph(
            f"{safe(count_label)}",
            story_styles["nav_subtitle"],
        )
    )
    story_list.append(Spacer(1, p.sp(14)))
    story_list.append(build_divider(doc, primary_color, height=p.sp(4, minimum=2)))
    story_list.append(Spacer(1, p.sp(22)))
    card_gap = p.sp(18 if collection_count <= 3 else 12)
    v_pad = p.pad(20 if collection_count <= 3 else 14, minimum=8)
    for col in collections:
        col_section_hex = col.get("section_hex") or col["accent_hex"]
        col_action_hex = col["accent_hex"]
        col_accent = colors.HexColor(col_section_hex)
        node_anchor = col["bookmark"]
        tale_count = len(col["tales"])
        tale_word = "Story" if tale_count == 1 else "Stories"
        left_html = (
            f'<font name="{FONT_MAP["mono_bold"]}" size="{p.fs(8.5)}" color="{col_section_hex}">'
            f'ARCHIVE NODE {col["node_num"]:02d}</font><br/>'
            f'<font size="{p.fs(14, minimum=10.5)}"><b>{safe(col["name"].upper())}</b></font><br/>'
            f'<font size="{p.fs(9.5)}" color="#94A3B8">{tale_count} {tale_word}</font>'
        )
        right_html = f'<font color="{col_action_hex}">OPEN NODE &gt;</font>'
        left_para = Paragraph(left_html, story_styles["nav_card_body"])
        right_para = Paragraph(
            right_html,
            ParagraphStyle(
                "NodeActionRight",
                parent=story_styles["nav_kicker"],
                alignment=2,
            ),
        )
        card_table = build_archive_node_card(
            left_para,
            right_para,
            doc,
            accent_color=col_accent,
            v_pad=v_pad,
            profile=p,
        )
        story_list.append(InternalLinkFlowable(card_table, node_anchor))
        story_list.append(Spacer(1, card_gap))
    total_stories = sum(len(c["tales"]) for c in collections)
    story_list.append(Spacer(1, p.sp(10)))
    story_list.append(build_divider(doc, primary_color, height=2))
    story_list.append(Spacer(1, p.sp(8)))
    story_list.append(
        Paragraph(
            f'<font color="{primary_hex}">SYSTEM ARCHIVE</font> // {collection_count} NODES · {total_stories} STORIES INDEXED',
            story_styles["splash_footer"],
        )
    )
    colophon_parts = [
        item
        for item in (
            _format_attribution(meta),
            (meta.get("volume") or "").strip(),
            (meta.get("imprint") or "").strip(),
            (license_note or "").strip(),
        )
        if item
    ]
    if colophon_parts:
        colophon_style = ParagraphStyle(
            "ArchiveColophon",
            parent=story_styles["splash_footer"],
            fontSize=p.fs(7.5, minimum=6.0),
            leading=p.fs(10, minimum=7.5),
            textColor=TEXT_MUTED,
        )
        story_list.append(Spacer(1, p.sp(4)))
        story_list.append(
            Paragraph(safe(" · ".join(colophon_parts).upper()), colophon_style)
        )
    story_list.append(PageBreak())


def render_collection_index_page(
    story_list,
    doc,
    collection,
    total_collections,
    story_styles,
    profile=None,
):
    """Level 2 Child Navigation: Localized index before each collection."""
    p = profile or get_device_profile(DEFAULT_DEVICE)
    node_num = collection["node_num"]
    node_anchor = collection["bookmark"]
    col_name = collection["name"]
    col_tales = collection["tales"]
    col_section_hex = collection.get("section_hex") or collection["accent_hex"]
    col_accent_hex = collection["accent_hex"]
    col_primary_hex = collection["primary_hex"]
    col_section = colors.HexColor(col_section_hex)
    col_primary = colors.HexColor(col_primary_hex)
    tale_count = len(col_tales)
    detected_label = (
        f"{tale_count} STORY DETECTED"
        if tale_count == 1
        else f"{tale_count} STORIES DETECTED"
    )

    story_list.append(BookmarkAnchor(node_anchor))
    nav_left = Paragraph(
        f'LEVEL 02 // <font color="{col_section_hex}">ARCHIVE NODE {node_num:02d} OF {total_collections:02d}</font>',
        story_styles["nav_kicker"],
    )
    nav_right = InternalLinkFlowable(
        Paragraph(
            f'<font color="{col_accent_hex}"><b>&lt; ARCHIVE HOME</b></font>',
            ParagraphStyle("BackHomeLink", parent=story_styles["nav_kicker"], alignment=2),
        ),
        ARCHIVE_HOME_BOOKMARK,
    )
    story_list.append(build_nav_breadcrumb_row(nav_left, nav_right, doc))
    story_list.append(Spacer(1, p.sp(10)))

    hero_html = (
        f'<font name="{FONT_MAP["mono_bold"]}" size="{p.fs(8.5)}" color="{col_section_hex}">'
        f"ARCHIVE NODE {node_num:02d}</font><br/>"
        f'<font size="{p.fs(18, minimum=12.0)}"><b>{safe(col_name.upper())}</b></font><br/>'
        f'<font name="{FONT_MAP["mono_bold"]}" size="{p.fs(9)}" color="#94A3B8">{safe(detected_label)}</font>'
    )
    hero_para = Paragraph(hero_html, story_styles["nav_card_body"])
    hero_card = build_hero_card(hero_para, doc, border_color=col_section, profile=p)
    hero_card._bookmark = node_anchor
    hero_card._bookmark_title = f"Node {node_num:02d} — {col_name}"
    
    story_list.append(hero_card)
    story_list.append(Spacer(1, p.sp(16)))
    compact_rows = tale_count > 12
    row_style = (
        story_styles["nav_row_compact"] if compact_rows else story_styles["nav_row"]
    )
    v_pad = p.pad(6 if compact_rows else 8, minimum=4)
    for local_idx, tale in enumerate(col_tales):
        story_anchor = tale["id"]
        num_para = Paragraph(
            f'<font color="{col_section_hex}">{local_idx + 1:02d}</font>',
            ParagraphStyle(
                "IndexNum",
                parent=row_style,
                fontName=FONT_MAP["mono_bold"],
                alignment=1,
            ),
        )
        title_para = Paragraph(
            f'<b>{safe(tale["title"])}</b>',
            row_style,
        )
        action_para = Paragraph(
            f'<font color="{col_accent_hex}">READ &gt;</font>',
            ParagraphStyle("IndexRead", parent=story_styles["nav_kicker"], alignment=2),
        )
        row_table = build_collection_index_row(
            num_para,
            title_para,
            action_para,
            doc,
            row_index=local_idx,
            total_rows=tale_count,
            v_pad=v_pad,
            profile=p,
        )
        story_list.append(InternalLinkFlowable(row_table, story_anchor))
    story_list.append(Spacer(1, p.sp(14)))
    story_list.append(build_divider(doc, col_primary, height=2))
    story_list.append(Spacer(1, p.sp(6)))
    footer_para = Paragraph(
        f'<font color="{col_section_hex}">ARCHIVE NODE {node_num:02d}</font> // RETURN TO ARCHIVE HOME',
        story_styles["splash_footer"],
    )
    story_list.append(InternalLinkFlowable(footer_para, ARCHIVE_HOME_BOOKMARK))
    story_list.append(PageBreak())


def _resolve_badge_text(tale, assets):
    group_about = assets.get("group_about") or ""
    if group_about and group_about.lower() not in tale["badge"].lower():
        return f"{group_about.upper()} // {tale['badge']}"
    return tale["badge"]


def _build_hero_block(
    tale,
    doc,
    banner,
    assets,
    story_styles,
    primary_color,
    accent_hex,
    title_size=20,
    profile=None,
):
    p = profile or get_device_profile(DEFAULT_DEVICE)
    bookmark = tale["id"]
    raw_title = str(tale["title"])
    badge_text = _resolve_badge_text(tale, assets)
    primary_hex = assets.get("theme_primary") or "#06B6D4"

    badge_style = ParagraphStyle(
        "HeroBadge",
        parent=story_styles["body"],
        fontName=FONT_MAP["mono_bold"],
        fontSize=p.fs(8.5),
        leading=p.fs(11.0, minimum=8.0),
        textColor=colors.HexColor(primary_hex),
    )
    scaled_title_size = p.fs(title_size, minimum=13.0)
    title_style = ParagraphStyle(
        "HeroTitle",
        parent=story_styles["body"],
        fontName=FONT_MAP["body_bold"],
        fontSize=scaled_title_size,
        leading=round(scaled_title_size * 1.22, 2),
        textColor=TEXT_WHITE,
    )
    subtitle_style = ParagraphStyle(
        "HeroSubtitle",
        parent=story_styles["body"],
        fontName=FONT_MAP["body"],
        fontSize=p.fs(9.5),
        leading=p.fs(13.0, minimum=8.5),
        textColor=TEXT_MUTED,
    )

    hero_items = [
        Paragraph(safe(badge_text), badge_style),
        Paragraph(safe(raw_title), title_style),
        Paragraph(safe(tale["subtitle"]), subtitle_style),
    ]
    hero_card = build_hero_card(hero_items, doc, border_color=primary_color, profile=p)
    hero_card._bookmark = bookmark
    hero_card._bookmark_title = raw_title

    if banner:
        if assets.get("overlay_style") == "floating":
            hero_block = KeepTogether([banner, Spacer(1, p.hero_overlay_overlap), hero_card])
        else:
            hero_block = KeepTogether([banner, hero_card])
        hero_block._bookmark = bookmark
        hero_block._bookmark_title = raw_title
        return hero_block, False
    return hero_card, True


def _build_terminal_flowables(
    tale,
    doc,
    story_styles,
    primary_color,
    accent_color,
    primary_hex,
    accent_hex,
    tight=False,
    ultra_compact=False,
    micro=False,
    profile=None,
):
    p = profile or get_device_profile(DEFAULT_DEVICE)
    dialogue = tale.get("character_dialogue") or []
    if not dialogue:
        return []

    chat_style = (
        story_styles["chat_compact"] if (ultra_compact or micro) else story_styles["chat"]
    )
    v_pad = p.pad(5 if micro else (7 if ultra_compact else (10 if tight else 14)), minimum=3.5)
    gap_after_div = p.sp(5 if micro else (8 if tight else 12))
    gap_after_hdr = p.sp(4 if micro else (6 if tight else 10))
    gap_between = p.sp(3 if micro else (4 if ultra_compact else (5 if tight else 6)))

    divider = build_divider(doc, primary_color, height=(3 if micro else 4))
    terminal_para = Paragraph(
        f'<font color="{accent_hex}"><b>TERMINAL LOG //</b></font>',
        story_styles["terminal_badge"],
    )
    terminal_header = build_terminal_header(
        terminal_para, doc, border_color=primary_color, profile=p
    )

    bubbles = []
    for n, line in enumerate(dialogue):
        bubble_color = accent_color if n % 2 == 0 else primary_color
        bubble_color_hex = accent_hex if n % 2 == 0 else primary_hex
        sep = "<br/>" if micro else "<br/><br/>"
        bubble_html = (
            f'<font name="{FONT_MAP["mono_bold"]}" color="{bubble_color_hex}">'
            f'<b>{safe(line["speaker"])}</b></font>{sep}'
            f'{safe(line["text"])}'
        )
        bubble_para = Paragraph(bubble_html, chat_style)
        bubbles.append(
            build_chat_bubble(
                bubble_para,
                bubble_color,
                doc,
                align=("left" if n % 2 == 0 else "right"),
                v_pad=v_pad,
                profile=p,
            )
        )
    out = [
        Spacer(1, p.sp(2 if micro else (4 if tight else 6))),
        KeepTogether(
            [
                divider,
                Spacer(1, gap_after_div),
                terminal_header,
                Spacer(1, gap_after_hdr),
                bubbles[0],
            ]
        ),
    ]
    for bubble in bubbles[1:]:
        out.append(Spacer(1, gap_between))
        out.append(bubble)
    return out


def _measure_flowables_height(flowables, doc):
    total = 0.0
    for f in flowables:
        if isinstance(f, KeepTogether):
            total += _measure_flowables_height(f._content, doc)
        else:
            _w, h = f.wrap(doc.width, doc.height)
            total += h
    return total


def _build_story_footer_flowable(
    idx,
    total_tales,
    primary_hex,
    story_styles,
    node_context=None,
    profile=None,
    doc_width=None,
):
    p = profile or get_device_profile(DEFAULT_DEVICE)
    total_w = doc_width or p.content_width
    if not node_context:
        return Paragraph(
            f"STORY {idx + 1:02d} // {total_tales:02d}",
            story_styles["splash_footer"],
        )
    local_idx = node_context["local_idx"]
    col_total = node_context["collection_total"]
    node_num = node_context["node_num"]
    node_anchor = node_context["bookmark"]
    base = story_styles["splash_footer"]

    left_style = ParagraphStyle("FooterLeft", parent=base, alignment=0)
    center_style = ParagraphStyle("FooterCenter", parent=base, alignment=1)
    right_style = ParagraphStyle("FooterRight", parent=base, alignment=2)

    home_cell = InternalLinkFlowable(
        Paragraph("ARCHIVE HOME //", left_style),
        ARCHIVE_HOME_BOOKMARK,
    )
    node_cell = InternalLinkFlowable(
        Paragraph(f'<font color="{primary_hex}">NODE {node_num:02d}</font> //', center_style),
        node_anchor,
    )
    count_cell = Paragraph(
        f'<font color="{primary_hex}">STORY {local_idx + 1:02d}</font> / {col_total:02d}',
        right_style,
    )
    return build_story_footer_bar(
        [home_cell, node_cell, count_cell],
        col_widths=[total_w * 0.38, total_w * 0.28, total_w * 0.34],
    )


# --------------------------------------------------
# Classic Mode (v3.4 Default)
# --------------------------------------------------
def _render_classic_story(
    story_list,
    doc,
    tale,
    idx,
    total_tales,
    banner,
    assets,
    story_styles,
    primary_color,
    accent_color,
    primary_hex,
    accent_hex,
    node_context=None,
    profile=None,
    meta=None, 
    anthology_primary_hex=None,
):
    p = profile or get_device_profile(DEFAULT_DEVICE)
    hero_flowable, _ = _build_hero_block(
        tale, doc, banner, assets, story_styles, primary_color, accent_hex, title_size=20, profile=p
    )
    story_list.append(hero_flowable)
    story_list.append(Spacer(1, p.sp(14)))
    if tale.get("quote"):
        quote_para = Paragraph(f'"{safe(tale["quote"])}"', story_styles["quote"])
        story_list.append(build_quote_card(quote_para, doc, border_color=accent_color, profile=p))
        story_list.append(Spacer(1, p.sp(14)))
    for sec in tale["sections"]:
        scene_html = (
            f'<font color="{primary_hex}"><b>{safe(sec["heading"])}</b></font>'
            f"<br/><br/>"
            f'{safe(sec["text"])}'
        )
        scene_para = Paragraph(scene_html, story_styles["body"])
        story_list.append(build_scene_card(scene_para, doc, v_pad=p.pad(16), h_pad=p.pad(20), profile=p))
        story_list.append(Spacer(1, p.sp(10)))
    story_list.extend(
        _build_terminal_flowables(
            tale, doc, story_styles, primary_color, accent_color, primary_hex, accent_hex, profile=p
        )
    )
    if idx < total_tales - 1:
        story_list.append(Spacer(1, p.sp(12)))
        story_list.append(build_divider(doc, accent_color, height=p.sp(6, minimum=3)))
    if node_context:
        story_list.append(Spacer(1, p.sp(6)))
        story_list.append(
            _build_story_footer_flowable(
                idx, total_tales, primary_hex, story_styles, node_context, profile=p, doc_width=doc.width
            )
        )
    if idx == total_tales - 1:
        story_list.append(Spacer(1, p.sp(10)))
        story_list.append(build_divider(doc, accent_color, height=p.sp(4, minimum=2)))
        story_list.extend(
            _build_archive_closing_flowables(
                total_tales,
                meta or {},
                anthology_primary_hex or primary_hex,
                story_styles,
                profile=p,
            )
        )
    story_list.append(PageBreak())


# --------------------------------------------------
# Spread Mode: Refreshed Page A + Option A / Option B
# --------------------------------------------------
def _render_page_a_splash(
    story_list,
    doc,
    tale,
    idx,
    total_tales,
    banner,
    assets,
    story_styles,
    primary_color,
    accent_color,
    primary_hex,
    accent_hex,
    node_context=None,
    profile=None,
):
    p = profile or get_device_profile(DEFAULT_DEVICE)
    hero_flowable, no_banner = _build_hero_block(
        tale, doc, banner, assets, story_styles, primary_color, accent_hex, title_size=22, profile=p
    )
    hero_flowable._suppress_hud = True
    if hasattr(hero_flowable, "_content"):
        for child in hero_flowable._content:
            child._suppress_hud = True
    if no_banner:
        story_list.append(Spacer(1, p.splash_no_banner_spacer))
    story_list.append(hero_flowable)
    story_list.append(Spacer(1, p.sp(22)))
    if tale.get("quote"):
        quote_para = Paragraph(f'"{safe(tale["quote"])}"', story_styles["splash_quote"])
        story_list.append(build_pull_quote_card(quote_para, doc, border_color=accent_color, profile=p))
        story_list.append(Spacer(1, p.sp(24)))
    story_list.append(build_divider(doc, accent_color, height=2))
    story_list.append(Spacer(1, p.sp(8)))
    story_list.append(
        _build_story_footer_flowable(
            idx, total_tales, primary_hex, story_styles, node_context, profile=p, doc_width=doc.width
        )
    )
    story_list.append(PageBreak())


def _build_page_b_stack(
    tale,
    idx,
    total_tales,
    doc,
    story_styles,
    primary_color,
    accent_color,
    primary_hex,
    accent_hex,
    ultra_compact=False,
    micro=False,
    profile=None,
):
    p = profile or get_device_profile(DEFAULT_DEVICE)
    body_style = story_styles["body_compact"] if (ultra_compact or micro) else story_styles["body"]
    v_pad = p.pad(5 if micro else (8 if ultra_compact else 11), minimum=4)
    h_pad = p.pad(14 if micro else 20, minimum=8)
    scene_gap = p.sp(3 if micro else (5 if ultra_compact else 7))
    sep = "<br/>" if micro else "<br/><br/>"
    items = []
    for sec in tale["sections"]:
        scene_html = (
            f'<font color="{primary_hex}"><b>{safe(sec["heading"])}</b></font>'
            f"{sep}"
            f'{safe(sec["text"])}'
        )
        scene_para = Paragraph(scene_html, body_style)
        items.append(build_scene_card(scene_para, doc, v_pad=v_pad, h_pad=h_pad, profile=p))
        items.append(Spacer(1, scene_gap))
    if not (ultra_compact or micro):
        items.append(Spacer(1, p.sp(3)))
    items.extend(
        _build_terminal_flowables(
            tale,
            doc,
            story_styles,
            primary_color,
            accent_color,
            primary_hex,
            accent_hex,
            tight=True,
            ultra_compact=ultra_compact,
            micro=micro,
            profile=p,
        )
    )
    items.append(Spacer(1, p.sp(4 if micro else (6 if ultra_compact else 10))))
    items.append(build_divider(doc, accent_color, height=p.sp(4 if micro else 6, minimum=2)))
    return items


def _build_page_b_grid(
    tale,
    idx,
    total_tales,
    doc,
    story_styles,
    primary_color,
    accent_color,
    primary_hex,
    accent_hex,
    ultra_compact=False,
    micro=False,
    profile=None,
):
    p = profile or get_device_profile(DEFAULT_DEVICE)
    body_style = story_styles["body_compact"] if (ultra_compact or micro) else story_styles["body"]
    v_pad = p.pad(5 if micro else (9 if ultra_compact else 12), minimum=4)
    row_gap = p.sp(3 if micro else (7 if ultra_compact else 10))
    gutter = p.pad(10, minimum=6)
    cols = p.grid_columns
    col_w = (doc.width - gutter) / 2.0
    sep = "<br/>" if micro else "<br/><br/>"

    def make_card(sec, width=col_w, h_pad=14):
        scene_html = (
            f'<font color="{primary_hex}"><b>{safe(sec["heading"])}</b></font>'
            f"{sep}"
            f'{safe(sec["text"])}'
        )
        return build_scene_card(
            Paragraph(scene_html, body_style),
            doc,
            col_width=width,
            v_pad=v_pad,
            h_pad=p.pad(14 if micro else h_pad, minimum=8),
            profile=p,
        )

    items = []
    sections = tale["sections"]
    if cols <= 1:
        for sec in sections:
            items.append(make_card(sec, width=doc.width, h_pad=20))
            items.append(Spacer(1, row_gap))
    else:
        for i in range(0, len(sections), 2):
            if i + 1 < len(sections):
                left_card = make_card(sections[i])
                right_card = make_card(sections[i + 1])
                items.append(build_scene_grid_row(left_card, right_card, doc, gutter=gutter))
            else:
                items.append(make_card(sections[i], width=doc.width, h_pad=20))
            items.append(Spacer(1, row_gap))
    items.extend(
        _build_terminal_flowables(
            tale,
            doc,
            story_styles,
            primary_color,
            accent_color,
            primary_hex,
            accent_hex,
            tight=True,
            ultra_compact=ultra_compact,
            micro=micro,
            profile=p,
        )
    )
    items.append(Spacer(1, p.sp(4 if micro else (8 if ultra_compact else 12))))
    items.append(build_divider(doc, accent_color, height=p.sp(4 if micro else 6, minimum=2)))
    return items


def render_story_tale(
    story_list,
    doc,
    tale,
    idx,
    total_tales,
    styles,
    prefix=None,
    story_styles=None,
    layout_override=None,
    node_context=None,
    profile=None,
    meta=None, 
    anthology_primary_hex=None,
):
    p = profile or get_device_profile(DEFAULT_DEVICE)
    if story_styles is None:
        story_styles = build_story_styles(styles, p)
    banner = build_story_banner(
        tale["id"], doc, prefix=prefix, layout_override=layout_override, profile=p
    )
    assets = get_story_assets(
        tale["id"], prefix=prefix, layout_override=layout_override
    )
    primary_hex = assets.get("theme_primary") or "#06B6D4"
    accent_hex = assets.get("theme_accent") or "#EC4899"
    primary_color = colors.HexColor(primary_hex)
    accent_color = colors.HexColor(accent_hex)
    layout_mode = assets["layout_mode"]
    if layout_mode == "classic":
        _render_classic_story(
            story_list,
            doc,
            tale,
            idx,
            total_tales,
            banner,
            assets,
            story_styles,
            primary_color,
            accent_color,
            primary_hex,
            accent_hex,
            node_context=node_context,
            profile=p,
            meta=meta,
            anthology_primary_hex=anthology_primary_hex,
        )
        return

    _render_page_a_splash(
        story_list,
        doc,
        tale,
        idx,
        total_tales,
        banner,
        assets,
        story_styles,
        primary_color,
        accent_color,
        primary_hex,
        accent_hex,
        node_context=node_context,
        profile=p,
    )

    builder = _build_page_b_grid if layout_mode == "spread_b" else _build_page_b_stack
    usable_frame_h = doc.height - 14.0

    page_b_items = builder(
        tale,
        idx,
        total_tales,
        doc,
        story_styles,
        primary_color,
        accent_color,
        primary_hex,
        accent_hex,
        ultra_compact=False,
        micro=False,
        profile=p,
    )
    if _measure_flowables_height(page_b_items, doc) > usable_frame_h:
        page_b_items = builder(
            tale,
            idx,
            total_tales,
            doc,
            story_styles,
            primary_color,
            accent_color,
            primary_hex,
            accent_hex,
            ultra_compact=True,
            micro=False,
            profile=p,
        )
    if _measure_flowables_height(page_b_items, doc) > usable_frame_h:
        page_b_items = builder(
            tale,
            idx,
            total_tales,
            doc,
            story_styles,
            primary_color,
            accent_color,
            primary_hex,
            accent_hex,
            ultra_compact=True,
            micro=True,
            profile=p,
        )

    is_last_story = idx == total_tales - 1
    if is_last_story:
        closing_normal = _build_archive_closing_flowables(
            total_tales,
            meta or {},
            anthology_primary_hex or primary_hex,
            story_styles,
            profile=p,
            compact=False,
        )
        closing_compact = _build_archive_closing_flowables(
            total_tales,
            meta or {},
            anthology_primary_hex or primary_hex,
            story_styles,
            profile=p,
            compact=True,
        )
        if _measure_flowables_height(page_b_items + closing_normal, doc) <= usable_frame_h:
            page_b_items.extend(closing_normal)
        elif _measure_flowables_height(page_b_items + closing_compact, doc) <= usable_frame_h:
            page_b_items.extend(closing_compact)
        else:
            page_b_items.append(PageBreak())
            page_b_items.extend(closing_normal)

    story_list.extend(page_b_items)
    if not is_last_story:
        story_list.append(PageBreak())


# ==================================================
# MAIN
# ==================================================
def create_ebook(
    prefix=None,
    output_filename=None,
    layout_override=None,
    cover_override=None,
    cover_style_override=None,
    cover_seed=None,
    cover_refresh=False,
    license_note=None,
    device=DEFAULT_DEVICE,
):
    register_fonts()
    if not prefix:
        prefixes = discover_anthology_prefixes()
        if not prefixes:
            print(f"No '*_Abridged-stories.json' files found in:\n{SOURCE_MASTER_DIR}")
            return
        prefix = prefixes[0]
    stories_path = _resolve_stories_json_path(prefix)
    if not os.path.exists(stories_path):
        print(f"Missing content file:\n{stories_path}")
        return
    ensure_publishing_theme(prefix)
    tales = load_and_validate_tales(stories_path)
    meta = get_anthology_meta(prefix)
    primary_hex, accent_hex = get_anthology_palette(prefix)
    anthology_primary = colors.HexColor(primary_hex)
    anthology_accent = colors.HexColor(accent_hex)
    author_name = (meta.get("author") or "").strip()
    attribution_label = _format_attribution(meta)
    effective_license = (
        license_note if license_note is not None else meta.get("license_note") or ""
    ).strip()
    subject_parts = [
        p
        for p in (
            meta.get("subtitle"),
            meta.get("volume"),
            meta.get("tagline"),
            effective_license,
        )
        if p
    ]
    pdf_subject = " — ".join(subject_parts)
    pdf_creator = (
        f"{author_name} ({meta.get('hud_title') or meta['title']})"
        if author_name
        else (meta.get("hud_title") or meta["title"])
    )
    profile = get_device_profile(device)
    if not output_filename:
        base_name = meta.get("output_filename") or f"{prefix.strip('[]')}.pdf"
    else:
        base_name = output_filename
    output_filename = profile.resolve_output_filename(base_name)
    os.makedirs(OUTPUT_EBOOK_DIR, exist_ok=True)
    output_pdf_path = os.path.join(OUTPUT_EBOOK_DIR, output_filename)
    doc = EbookDoc(
        output_pdf_path,
        pagesize=profile.pagesize,
        leftMargin=profile.left_margin,
        rightMargin=profile.right_margin,
        topMargin=profile.top_margin,
        bottomMargin=profile.bottom_margin,
        title=meta.get("title") or "",
        author=author_name or None,
        subject=pdf_subject or None,
        creator=pdf_creator or None,
    )
    styles = getSampleStyleSheet()
    story_styles = build_story_styles(styles, profile)
    title_style = ParagraphStyle(
        "CoverTitle",
        parent=styles["Heading1"],
        fontName=FONT_MAP["body_bold"],
        fontSize=profile.fs(34, minimum=18.0),
        leading=profile.fs(40, minimum=22.0),
        textColor=TEXT_WHITE,
        alignment=1,
    )
    subtitle_style = ParagraphStyle(
        "CoverSub",
        parent=styles["Normal"],
        fontName=FONT_MAP["body"],
        fontSize=profile.fs(14, minimum=9.5),
        leading=profile.fs(18, minimum=12.0),
        textColor=anthology_primary,
        alignment=1,
    )
    showcase_path, backdrop_path = build_cover_visual(
        tales,
        prefix=prefix,
        cover_override=cover_override,
        style_override=cover_style_override,
        cover_seed=cover_seed,
        cover_refresh=cover_refresh,
        profile=profile,
    )
    collections = group_tales_by_collection(
        tales,
        prefix=prefix,
        layout_override=layout_override,
        meta=meta,
        anthology_primary_hex=primary_hex,
        anthology_accent_hex=accent_hex,
    )
    story = []
    # 1. Render Cover
    render_cover_page(
        story,
        doc,
        title_style,
        subtitle_style,
        story_styles["body"],
        meta,
        primary_hex=primary_hex,
        accent_hex=accent_hex,
        accent_color=anthology_accent,
        showcase_path=showcase_path,
        profile=profile,
    )
    # 2. Render Archive Home (Level 1 Hub)
    render_archive_home_page(
        story,
        doc,
        collections,
        story_styles,
        meta,
        primary_hex=primary_hex,
        license_note=effective_license,
        profile=profile,
    )
    # 3. Render Collection Index (Level 2) + Stories (Level 3)
    total_tales = len(tales)
    total_collections = len(collections)
    global_idx = 0
    for col in collections:
        render_collection_index_page(
            story,
            doc,
            col,
            total_collections=total_collections,
            story_styles=story_styles,
            profile=profile,
        )
        col_total = len(col["tales"])
        for local_idx, tale in enumerate(col["tales"]):
            node_context = {
                "node_num": col["node_num"],
                "bookmark": col["bookmark"],
                "name": col["name"],
                "local_idx": local_idx,
                "collection_total": col_total,
            }
            render_story_tale(
                story,
                doc,
                tale,
                global_idx,
                total_tales,
                styles,
                prefix=prefix,
                story_styles=story_styles,
                layout_override=layout_override,
                node_context=node_context,
                profile=profile,
                meta=meta,
                anthology_primary_hex=primary_hex,
            )
            global_idx += 1
    hud_title = meta["hud_title"]
    cover_volume = meta["volume"]
    try:
        doc.multiBuild(
            story,
            canvasmaker=lambda *args, **kwargs: DarkModeCanvas(
                *args,
                book_title=hud_title,
                hud_color=anthology_primary,
                cover_accent=anthology_accent,
                cover_volume=cover_volume,
                total_tales=total_tales,
                author=author_name,
                attribution=attribution_label.upper(),
                license_note=effective_license,
                device_profile=profile,
                **kwargs,
            ),
            onFirstPage=lambda canv, d: draw_cover_bg(
                canv, d, backdrop_path=backdrop_path
            ),
            onLaterPages=draw_page_bg,
        )
    finally:
        cleanup_temp_banners()
    print(f"Successfully generated:\n{output_pdf_path}")


def process_all_anthologies(
    layout_override=None,
    cover_override=None,
    cover_style_override=None,
    cover_seed=None,
    cover_refresh=False,
    license_note=None,
    device=DEFAULT_DEVICE,
):
    prefixes = discover_anthology_prefixes()
    if not prefixes:
        print(f"No '*_Abridged-stories.json' files found in:\n{SOURCE_MASTER_DIR}")
        return
    for prefix in prefixes:
        print(f"\n--- Processing anthology: {prefix} ---")
        create_ebook(
            prefix=prefix,
            layout_override=layout_override,
            cover_override=cover_override,
            cover_style_override=cover_style_override,
            cover_seed=cover_seed,
            cover_refresh=cover_refresh,
            license_note=license_note,
            device=device,
        )


def parse_args():
    parser = argparse.ArgumentParser(
        description="Build dark-mode anthology PDFs from _Masters JSON files."
    )
    parser.add_argument(
        "--prefix",
        help="Process only one anthology prefix (e.g. Christmas_1x12).",
    )
    parser.add_argument(
        "--output",
        help="Optional output PDF filename (used with --prefix).",
    )
    parser.add_argument(
        "--layout",
        choices=VALID_LAYOUT_MODES,
        help="Override layout_mode for this run (classic, spread_a, spread_b).",
    )
    parser.add_argument(
        "--cover",
        help="Override cover_image for this run (e.g. mosaic, filename, or path).",
    )
    parser.add_argument(
        "--cover-style",
        choices=VALID_COVER_STYLES,
        help="Override cover_style for this run (showcase or backdrop).",
    )
    parser.add_argument(
        "--cover-seed",
        type=int,
        help="Integer seed to sample a different panel combination for mosaic covers.",
    )
    parser.add_argument(
        "--cover-refresh",
        action="store_true",
        help="Randomly reshuffle cover mosaic sampling for this run.",
    )
    parser.add_argument(
        "--license-note",
        help="Optional edition or buyer license attribution stamped in PDF metadata, Archive Home, and page HUD.",
    )
    parser.add_argument(
        "--device",
        choices=(*VALID_DEVICES, "all"),
        default=DEFAULT_DEVICE,
        help=f"Target device layout profile ({', '.join(VALID_DEVICES)}, or all).",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List discovered anthology prefixes and exit.",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    if args.list:
        for p in discover_anthology_prefixes():
            print(p)
    else:
        target_devices = VALID_DEVICES if args.device == "all" else (args.device,)
        for dev in target_devices:
            if args.prefix:
                create_ebook(
                    prefix=args.prefix,
                    output_filename=args.output,
                    layout_override=args.layout,
                    cover_override=args.cover,
                    cover_style_override=args.cover_style,
                    cover_seed=args.cover_seed,
                    cover_refresh=args.cover_refresh,
                    license_note=args.license_note,
                    device=dev,
                )
            else:
                process_all_anthologies(
                    layout_override=args.layout,
                    cover_override=args.cover,
                    cover_style_override=args.cover_style,
                    cover_seed=args.cover_seed,
                    cover_refresh=args.cover_refresh,
                    license_note=args.license_note,
                    device=dev,
                )
