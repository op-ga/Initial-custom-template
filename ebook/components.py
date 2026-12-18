import math
import sys
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase.pdfdoc import PDFArray, PDFName
from reportlab.pdfgen import canvas
from reportlab.platypus import Flowable, PageBreak, SimpleDocTemplate, Table, TableStyle
from reportlab.platypus.tableofcontents import TableOfContents

EBOOK_DIR = Path(__file__).resolve().parent
if str(EBOOK_DIR) not in sys.path:
    sys.path.insert(0, str(EBOOK_DIR))

from assets import (
    BG_COLOR,
    CARD_BG,
    FONT_MAP,
    NEON_CYAN,
    NEON_PINK,
    TEXT_MUTED,
    TEXT_WHITE,
    safe,
)
from config import DEFAULT_DEVICE, get_device_profile

SURFACE_SUBTLE = colors.HexColor("#162033")
BORDER_SUBTLE = colors.HexColor("#334155")


# ==================================================
# NAVIGATION FLOWABLES
# ==================================================
class BookmarkAnchor(Flowable):
    """Zero-height flowable that registers a named PDF destination on the page."""

    def __init__(self, name):
        super().__init__()
        self.name = str(name)
        self.width = 0
        self.height = 0

    def wrap(self, availWidth, availHeight):
        return 0, 0

    def draw(self):
        self.canv.bookmarkPage(self.name)


class InternalLinkFlowable(Flowable):
    """Wraps a Flowable with a native PDF internal GoTo linkRect (never a URI)."""

    def __init__(self, inner, destination):
        super().__init__()
        self.inner = inner
        self.destination = str(destination)
        for attr in ("_bookmark", "_bookmark_title", "_suppress_hud"):
            if hasattr(inner, attr):
                setattr(self, attr, getattr(inner, attr))

    def wrap(self, availWidth, availHeight):
        w, h = self.inner.wrap(availWidth, availHeight)
        self.width = w
        self.height = h
        return w, h

    def draw(self):
        self.inner.drawOn(self.canv, 0, 0)
        self.canv.linkRect(
            "",
            self.destination,
            (0, 0, self.width, self.height),
            relative=1,
            Border="[0 0 0]",
        )


# ==================================================
# VISUAL COMPONENTS
# ==================================================
class RoundedTable(Table):
    def __init__(
        self,
        *args,
        radius: float = 12,
        fill_color=CARD_BG,
        border_color=NEON_CYAN,
        border_width: float = 2,
        glow_color=None,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self.radius = radius
        self.fill_color = fill_color
        self.border_color = border_color
        self.border_width = border_width
        self.glow_color = glow_color or border_color

    def draw(self):
        self.canv.saveState()

        # subtle outer glow
        self.canv.setStrokeColor(self.glow_color)
        self.canv.setLineWidth(self.border_width + 2)
        self.canv.setFillColor(self.fill_color)
        self.canv.roundRect(
            1, 1,
            self._width - 2, self._height - 2,
            self.radius,
            fill=1, stroke=1,
        )

        # inner border
        self.canv.setStrokeColor(self.border_color)
        self.canv.setLineWidth(self.border_width)
        self.canv.roundRect(
            3, 3,
            self._width - 6, self._height - 6,
            self.radius - 2,
            fill=0, stroke=1,
        )

        self.canv.restoreState()
        super().draw()


def build_cover_card(
    card_para, border_color=NEON_PINK, glow_color=None, width=420, profile=None
):
    p = profile or get_device_profile(DEFAULT_DEVICE)
    cover_card = RoundedTable(
        [[card_para]],
        colWidths=[width],
        radius=p.pad(18, minimum=10),
        fill_color=CARD_BG,
        border_color=border_color,
        glow_color=glow_color or border_color,
        border_width=2,
    )
    h_pad = p.pad(26, minimum=12)
    v_pad = p.pad(20, minimum=10)
    cover_card.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.transparent),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("LEFTPADDING", (0, 0), (-1, -1), h_pad),
            ("RIGHTPADDING", (0, 0), (-1, -1), h_pad),
            ("TOPPADDING", (0, 0), (-1, -1), v_pad),
            ("BOTTOMPADDING", (0, 0), (-1, -1), v_pad),
        ])
    )
    return cover_card


def build_hero_card(
    hero_content, doc, border_color=NEON_CYAN, glow_color=None, profile=None
):
    p = profile or get_device_profile(DEFAULT_DEVICE)
    rows = [[item] for item in hero_content] if isinstance(hero_content, (list, tuple)) else [[hero_content]]
    hero_card = RoundedTable(
        rows,
        colWidths=[doc.width * (0.96 if p.name == "mobile" else 0.92)],
        radius=p.pad(18, minimum=10),
        fill_color=CARD_BG,
        border_color=border_color,
        glow_color=glow_color or border_color,
        border_width=2,
    )
    h_pad = p.pad(28, minimum=14)
    v_pad = p.pad(24, minimum=12)
    style_cmds = [
        ("BACKGROUND", (0, 0), (-1, -1), colors.transparent),
        ("LEFTPADDING", (0, 0), (-1, -1), h_pad),
        ("RIGHTPADDING", (0, 0), (-1, -1), h_pad),
        ("TOPPADDING", (0, 0), (-1, 0), v_pad),
        ("BOTTOMPADDING", (0, -1), (-1, -1), v_pad),
    ]
    if len(rows) > 1:
        style_cmds.extend([
            ("TOPPADDING", (0, 1), (-1, -1), p.sp(4, minimum=2)),
            ("BOTTOMPADDING", (0, 0), (-1, -2), p.sp(4, minimum=2)),
        ])
    hero_card.setStyle(TableStyle(style_cmds))
    return hero_card


def build_archive_node_card(
    left_para, right_para, doc, accent_color, v_pad: float = 20, profile=None
):
    """Archive Home card featuring a colored left node bar and section outline."""
    p = profile or get_device_profile(DEFAULT_DEVICE)
    bar_w = p.pad(8, minimum=5)
    action_w = p.pad(110, minimum=72)
    left_pad = p.pad(18, minimum=10)
    right_pad = p.pad(18, minimum=10)
    card_table = Table(
        [["", left_para, right_para]],
        colWidths=[bar_w, doc.width - bar_w - action_w, action_w],
    )
    card_table.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (0, 0), accent_color),
            ("BACKGROUND", (1, 0), (2, 0), CARD_BG),
            ("BOX", (0, 0), (-1, -1), 1.0, accent_color),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (0, 0), 0),
            ("RIGHTPADDING", (0, 0), (0, 0), 0),
            ("LEFTPADDING", (1, 0), (1, 0), left_pad),
            ("RIGHTPADDING", (1, 0), (1, 0), p.pad(10, minimum=6)),
            ("LEFTPADDING", (2, 0), (2, 0), p.pad(8, minimum=4)),
            ("RIGHTPADDING", (2, 0), (2, 0), right_pad),
            ("TOPPADDING", (1, 0), (2, 0), v_pad),
            ("BOTTOMPADDING", (1, 0), (2, 0), v_pad),
        ])
    )
    return card_table


def build_collection_index_row(
    num_para,
    title_para,
    action_para,
    doc,
    row_index,
    total_rows,
    v_pad: float = 8,
    profile=None,
):
    """Localized Collection Index story row with alternating dark-mode shading."""
    p = profile or get_device_profile(DEFAULT_DEVICE)
    num_w = p.pad(42, minimum=28)
    act_w = p.pad(72, minimum=50)
    row_bg = SURFACE_SUBTLE if row_index % 2 == 1 else CARD_BG
    row_table = Table(
        [[num_para, title_para, action_para]],
        colWidths=[num_w, doc.width - num_w - act_w, act_w],
    )
    row_styles = [
        ("BACKGROUND", (0, 0), (-1, -1), row_bg),
        ("LINEBEFORE", (0, 0), (0, 0), 1.0, BORDER_SUBTLE),
        ("LINEAFTER", (-1, 0), (-1, 0), 1.0, BORDER_SUBTLE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), v_pad),
        ("BOTTOMPADDING", (0, 0), (-1, -1), v_pad),
        ("LEFTPADDING", (0, 0), (0, -1), p.pad(10, minimum=6)),
        ("RIGHTPADDING", (0, 0), (0, -1), p.pad(6, minimum=3)),
        ("LEFTPADDING", (1, 0), (1, -1), p.pad(8, minimum=4)),
        ("RIGHTPADDING", (1, 0), (1, -1), p.pad(8, minimum=4)),
        ("RIGHTPADDING", (2, 0), (2, -1), p.pad(14, minimum=8)),
    ]
    if row_index == 0:
        row_styles.append(("LINEABOVE", (0, 0), (-1, 0), 1.0, BORDER_SUBTLE))
    if row_index == total_rows - 1:
        row_styles.append(("LINEBELOW", (0, 0), (-1, 0), 1.0, BORDER_SUBTLE))
    else:
        row_styles.append(("LINEBELOW", (0, 0), (-1, 0), 0.5, BORDER_SUBTLE))

    row_table.setStyle(TableStyle(row_styles))
    return row_table


def build_nav_breadcrumb_row(left_flowable, right_flowable, doc):
    tbl = Table(
        [[left_flowable, right_flowable]],
        colWidths=[doc.width * 0.68, doc.width * 0.32],
    )
    tbl.setStyle(
        TableStyle([
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ])
    )
    return tbl


def build_story_footer_bar(cells, col_widths):
    tbl = Table([cells], colWidths=col_widths, hAlign="CENTER")
    tbl.setStyle(
        TableStyle([
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ])
    )
    return tbl


def build_quote_card(quote_para, doc, border_color=NEON_PINK, glow_color=None, profile=None):
    p = profile or get_device_profile(DEFAULT_DEVICE)
    quote_card = RoundedTable(
        [[quote_para]],
        colWidths=[doc.width],
        radius=p.pad(16, minimum=10),
        fill_color=CARD_BG,
        border_color=border_color,
        glow_color=glow_color or border_color,
        border_width=2,
    )
    h_pad = p.pad(24, minimum=12)
    v_pad = p.pad(20, minimum=10)
    quote_card.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.transparent),
            ("LEFTPADDING", (0, 0), (-1, -1), h_pad),
            ("RIGHTPADDING", (0, 0), (-1, -1), h_pad),
            ("TOPPADDING", (0, 0), (-1, -1), v_pad),
            ("BOTTOMPADDING", (0, 0), (-1, -1), v_pad),
        ])
    )
    return quote_card


def build_pull_quote_card(
    quote_para, doc, border_color=NEON_PINK, glow_color=None, profile=None
):
    p = profile or get_device_profile(DEFAULT_DEVICE)
    quote_card = RoundedTable(
        [[quote_para]],
        colWidths=[doc.width],
        radius=p.pad(18, minimum=10),
        fill_color=CARD_BG,
        border_color=border_color,
        glow_color=glow_color or border_color,
        border_width=2,
    )
    h_pad = p.pad(28, minimum=14)
    v_pad = p.pad(24, minimum=12)
    quote_card.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.transparent),
            ("LEFTPADDING", (0, 0), (-1, -1), h_pad),
            ("RIGHTPADDING", (0, 0), (-1, -1), h_pad),
            ("TOPPADDING", (0, 0), (-1, -1), v_pad),
            ("BOTTOMPADDING", (0, 0), (-1, -1), v_pad),
        ])
    )
    return quote_card


def build_scene_card(
    scene_para, doc, col_width=None, v_pad: float = 16, h_pad: float = 20, profile=None
):
    p = profile or get_device_profile(DEFAULT_DEVICE)
    scene_card = RoundedTable(
        [[scene_para]],
        colWidths=[col_width or doc.width],
        radius=p.pad(14, minimum=8),
        fill_color=CARD_BG,
        border_color=colors.HexColor("#475569"),
        glow_color=colors.HexColor("#334155"),
        border_width=1,
    )
    scene_card._v_pad = v_pad
    scene_card._h_pad = h_pad
    scene_card.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.transparent),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), h_pad),
            ("RIGHTPADDING", (0, 0), (-1, -1), h_pad),
            ("TOPPADDING", (0, 0), (-1, -1), v_pad),
            ("BOTTOMPADDING", (0, 0), (-1, -1), v_pad),
        ])
    )
    return scene_card


def _pad_scene_card_to_height(card, col_w, natural_h, target_h):
    filler = target_h - natural_h
    if filler <= 0.5:
        return card

    para = card._cellvalues[0][0]
    v_pad = getattr(card, "_v_pad", 12)
    h_pad = getattr(card, "_h_pad", 14)

    padded = RoundedTable(
        [[para], [""]],
        colWidths=[col_w],
        rowHeights=[natural_h, filler],
        radius=card.radius,
        fill_color=card.fill_color,
        border_color=card.border_color,
        glow_color=card.glow_color,
        border_width=card.border_width,
    )
    padded.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.transparent),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), h_pad),
            ("RIGHTPADDING", (0, 0), (-1, -1), h_pad),
            ("TOPPADDING", (0, 0), (0, 0), v_pad),
            ("BOTTOMPADDING", (0, 0), (0, 0), v_pad),
            ("TOPPADDING", (0, 1), (0, 1), 0),
            ("BOTTOMPADDING", (0, 1), (0, 1), 0),
        ])
    )
    return padded


def build_scene_grid_row(left_card, right_card, doc, gutter: float = 10):
    col_w = (doc.width - gutter) / 2.0
    _, h_left = left_card.wrap(col_w, doc.height)
    _, h_right = right_card.wrap(col_w, doc.height)
    row_h = max(h_left, h_right)

    left_card = _pad_scene_card_to_height(left_card, col_w, h_left, row_h)
    right_card = _pad_scene_card_to_height(right_card, col_w, h_right, row_h)

    row_tbl = Table(
        [[left_card, "", right_card]],
        colWidths=[col_w, gutter, col_w],
    )
    row_tbl.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.transparent),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ])
    )
    return row_tbl


def build_terminal_header(
    header_para, doc, border_color=NEON_CYAN, glow_color=None, profile=None
):
    p = profile or get_device_profile(DEFAULT_DEVICE)
    terminal_card = RoundedTable(
        [[header_para]],
        colWidths=[doc.width],
        radius=p.pad(14, minimum=8),
        fill_color=CARD_BG,
        border_color=border_color,
        glow_color=glow_color or border_color,
        border_width=2,
    )
    h_pad = p.pad(16, minimum=10)
    v_pad = p.pad(10, minimum=6)
    terminal_card.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.transparent),
            ("LEFTPADDING", (0, 0), (-1, -1), h_pad),
            ("RIGHTPADDING", (0, 0), (-1, -1), h_pad),
            ("TOPPADDING", (0, 0), (-1, -1), v_pad),
            ("BOTTOMPADDING", (0, 0), (-1, -1), v_pad),
        ])
    )
    return terminal_card


def build_chat_bubble(
    bubble_para, bubble_color, doc, align="left", v_pad: float = 14, profile=None
):
    p = profile or get_device_profile(DEFAULT_DEVICE)
    bubble_width = doc.width * p.bubble_width_ratio
    bubble = RoundedTable(
        [[bubble_para]],
        colWidths=[bubble_width],
        radius=p.pad(16, minimum=10),
        fill_color=CARD_BG,
        border_color=bubble_color,
        glow_color=bubble_color,
        border_width=2,
    )
    h_pad = p.pad(18, minimum=10)
    bubble.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.transparent),
            ("LEFTPADDING", (0, 0), (-1, -1), h_pad),
            ("RIGHTPADDING", (0, 0), (-1, -1), h_pad),
            ("TOPPADDING", (0, 0), (-1, -1), v_pad),
            ("BOTTOMPADDING", (0, 0), (-1, -1), v_pad),
        ])
    )

    gap_width = doc.width * (1.0 - p.bubble_width_ratio)
    if align == "right":
        wrapper = Table([["", bubble]], colWidths=[gap_width, bubble_width])
    else:
        wrapper = Table([[bubble, ""]], colWidths=[bubble_width, gap_width])

    wrapper.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.transparent),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ])
    )
    return wrapper


def build_divider(doc, color, height: float = 4):
    divider = Table([[""]], colWidths=[doc.width], rowHeights=[height])
    divider.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), color)]))
    return divider


# ==================================================
# PDF ENGINE
# ==================================================
class EbookDoc(SimpleDocTemplate):
    def handle_documentBegin(self):
        super().handle_documentBegin()
        if getattr(self, "title", None):
            self.canv.setTitle(str(self.title))
        if getattr(self, "author", None):
            self.canv.setAuthor(str(self.author))
        if getattr(self, "subject", None):
            self.canv.setSubject(str(self.subject))
        if getattr(self, "creator", None):
            self.canv.setCreator(str(self.creator))

    def afterFlowable(self, flowable):
        if getattr(flowable, "_suppress_hud", False):
            suppressed = getattr(self.canv, "_suppressed_pages", None)
            if suppressed is not None:
                suppressed.add(self.canv._pageNumber)

        if hasattr(flowable, "_bookmark"):
            key = flowable._bookmark
            raw_title = getattr(flowable, "_bookmark_title", key)

            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(
                raw_title,
                key,
                level=0,
                closed=False,
            )
            self.notify("TOCEntry", (0, safe(raw_title), self.page, key))


class DarkModeCanvas(canvas.Canvas):
    book_title = ""

    def __init__(
        self,
        *args,
        book_title="",
        hud_color=NEON_CYAN,
        cover_accent=NEON_PINK,
        cover_volume="VOLUME I",
        total_tales=0,
        author="",
        attribution="",
        license_note="",
        device_profile=None,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self.profile = device_profile or get_device_profile(DEFAULT_DEVICE)
        self.book_title = book_title or self.__class__.book_title
        self.hud_color = hud_color
        self.cover_accent = cover_accent
        self.cover_volume = cover_volume
        self.total_tales = total_tales
        self.author = str(author or "").strip()
        self.attribution = str(attribution or "").strip() or (
            f"© {self.author.upper()}" if self.author else ""
        )
        self.license_note = str(license_note or "").strip()
        self._suppressed_pages = set()
        self.pages = []
        self._deferred_page_idx = 0
        self._in_save_replay = False
        self._recorded_bookmarks = {}
        self._recorded_link_targets = []

    def showPage(self):
        self.pages.append(dict(self.__dict__))
        if not self._in_save_replay:
            self._deferred_page_idx += 1
        self._startPage()

    def bookmarkPage(
        self,
        key,
        fit="Fit",
        left=None,
        top=None,
        bottom=None,
        right=None,
        zoom=None,
    ):
        if not self._in_save_replay:
            self._recorded_bookmarks[str(key)] = (
                self._deferred_page_idx,
                fit,
                left,
                top,
                bottom,
                right,
                zoom,
            )
        return super().bookmarkPage(
            key,
            fit=fit,
            left=left,
            top=top,
            bottom=bottom,
            right=right,
            zoom=zoom,
        )

    def linkRect(
        self,
        contents,
        destinationname,
        Rect,
        addtopage: bool = True,
        name=None,
        relative: bool = False,
        **kw,
    ):
        before_count = len(getattr(self, "_annotationrefs", []))
        res = super().linkRect(
            contents,
            destinationname,
            Rect,
            addtopage=addtopage,
            name=name,
            relative=relative,
            **kw,
        )
        ann_refs = getattr(self, "_annotationrefs", None)
        if (
            not self._in_save_replay
            and isinstance(ann_refs, list)
            and len(ann_refs) > before_count
        ):
            self._recorded_link_targets.append((ann_refs[-1], str(destinationname)))
        return res

    def _repair_deferred_destinations(self):
        """Rebind bookmark Destinations and internal linkRect annotations to
        their actual emitted page references instead of deferred page 1.
        """
        doc = getattr(self, "_doc", None)
        if doc is None:
            return
        pages = getattr(getattr(doc, "Pages", None), "pages", None)
        if not pages:
            return

        id_to_obj = getattr(doc, "idToObject", {}) or {}

        # 1. Update Destination objects for bookmarks and outlines
        seen_objs = set()
        candidates = list(id_to_obj.values())
        dest_map = getattr(self, "_destinations", None)
        if isinstance(dest_map, dict):
            candidates.extend(dest_map.values())

        for obj in candidates:
            if id(obj) in seen_objs:
                continue
            seen_objs.add(id(obj))
            dest_name = getattr(obj, "name", None)
            if (
                dest_name is not None
                and str(dest_name) in self._recorded_bookmarks
                and hasattr(obj, "setPage")
                and hasattr(obj, "fit")
            ):
                page_idx, fit, left, top, _bottom, _right, zoom = (
                    self._recorded_bookmarks[str(dest_name)]
                )
                if 0 <= page_idx < len(pages):
                    obj.setPage(pages[page_idx])
                    if fit == "FitH" and top is not None and hasattr(obj, "fith"):
                        obj.fith(top)
                    elif fit == "XYZ" and hasattr(obj, "xyz"):
                        obj.xyz(left, top, zoom)
                    else:
                        obj.fit()

        # 2. Bind each internal linkRect annotation directly to [page_ref /Fit]
        for ann_ref, dest_key in self._recorded_link_targets:
            if dest_key not in self._recorded_bookmarks:
                continue
            page_idx = self._recorded_bookmarks[dest_key][0]
            if not (0 <= page_idx < len(pages)):
                continue

            target_page_ref = pages[page_idx]
            ann_obj = id_to_obj.get(getattr(ann_ref, "name", None), ann_ref)
            direct_dest = PDFArray([target_page_ref, PDFName("Fit")])

            if hasattr(ann_obj, "dict") and isinstance(ann_obj.dict, dict):
                ann_obj.dict["Dest"] = direct_dest
                ann_obj.dict.pop("A", None)
            elif isinstance(ann_obj, dict):
                ann_obj["Dest"] = direct_dest
                ann_obj.pop("A", None)

    def save(self):
        self._in_save_replay = True
        total_pages = len(self.pages)
        doc = getattr(self, "_doc", None)
        orig_save_to_file = getattr(doc, "SaveToFile", None)

        if doc is not None and callable(orig_save_to_file):
            def _patched_save_to_file(*s_args, **s_kwargs):
                self._repair_deferred_destinations()
                return orig_save_to_file(*s_args, **s_kwargs)

            doc.SaveToFile = _patched_save_to_file

        try:
            for page in self.pages:
                self.__dict__.update(page)
                self._in_save_replay = True
                self.draw_background_and_hud(total_pages)
                super().showPage()
            super().save()
        finally:
            if callable(orig_save_to_file) and doc is not None:
                doc.SaveToFile = orig_save_to_file
            self._in_save_replay = False

    def draw_cover_frame(self, width, height):
        p = self.profile
        m = p.pad(24, minimum=12)
        bracket = p.pad(18, minimum=10)

        # Subtle inset border
        self.setStrokeColor(CARD_BG)
        self.setLineWidth(1)
        self.rect(m, m, width - 2 * m, height - 2 * m, stroke=1, fill=0)

        # Corner reticles
        self.setLineWidth(2.2)
        self.setStrokeColor(self.hud_color)
        # Top-left
        self.line(m, height - m, m + bracket, height - m)
        self.line(m, height - m, m, height - m - bracket)
        # Bottom-right
        self.line(width - m, m, width - m - bracket, m)
        self.line(width - m, m, width - m, m + bracket)

        self.setStrokeColor(self.cover_accent)
        # Top-right
        self.line(width - m, height - m, width - m - bracket, height - m)
        self.line(width - m, height - m, width - m, height - m - bracket)
        # Bottom-left
        self.line(m, m, m + bracket, m)
        self.line(m, m, m, m + bracket)

        # Top cover metadata
        self.setFont(FONT_MAP["mono_bold"], p.fs(8, minimum=6.0))
        self.setFillColor(self.hud_color)
        inset = p.pad(12, minimum=6)
        self.drawString(m + inset, height - m - p.sp(14, minimum=9), f"ARCHIVE // {self.cover_volume}")
        if self.total_tales > 0:
            self.setFillColor(TEXT_MUTED)
            self.drawRightString(
                width - m - inset, height - m - p.sp(14, minimum=9), f"{self.total_tales:02d} TALES"
            )

        # Bottom cover metadata
        self.setFont(FONT_MAP["mono_bold"], p.fs(7.5, minimum=5.8))
        self.setFillColor(TEXT_MUTED)
        self.drawString(m + inset, m + p.sp(10, minimum=6), f"SYS.EDITION // {self.book_title}")
        self.setFillColor(self.cover_accent)
        self.drawRightString(width - m - inset, m + p.sp(10, minimum=6), "DARK-MODE ANTHOLOGY")

    def draw_background_and_hud(self, total_pages):
        width, height = self._pagesize
        p = self.profile
        lm = p.left_margin
        rm = p.right_margin
        top_line_y = height - p.top_margin + p.sp(14, minimum=8)
        top_text_y = top_line_y + p.sp(8, minimum=4)
        bot_line_y = p.bottom_margin - p.sp(6, minimum=4)
        bot_text_y = bot_line_y - p.sp(16, minimum=10)
        self.saveState()

        if self._pageNumber == 1:
            self.draw_cover_frame(width, height)
        elif self._pageNumber not in getattr(self, "_suppressed_pages", ()):
            self.setFont(FONT_MAP["mono_bold"], p.fs(8, minimum=6.0))
            self.setFillColor(self.hud_color)
            self.drawString(lm, top_text_y, f"SYS.HUD // {self.book_title}")

            if self.attribution:
                self.setFont(FONT_MAP["mono_bold"], p.fs(7.5, minimum=5.8))
                self.setFillColor(TEXT_MUTED)
                self.drawRightString(width - rm, top_text_y, self.attribution)

            bottom_left = self.license_note or (
                f"ARCHIVE // {self.cover_volume}" if self.cover_volume else ""
            )
            if bottom_left:
                max_chars = 30 if p.name == "mobile" else (44 if p.name == "tablet" else 58)
                if len(bottom_left) > max_chars:
                    bottom_left = f"{bottom_left[:max_chars - 3].rstrip()}..."
                self.setFont(FONT_MAP["mono_bold"], p.fs(7.5, minimum=5.8))
                self.setFillColor(TEXT_MUTED)
                self.drawString(lm, bot_text_y, bottom_left.upper())

            self.setFont(FONT_MAP["mono_bold"], p.fs(8, minimum=6.0))
            self.setFillColor(TEXT_MUTED)
            self.drawRightString(
                width - rm, bot_text_y, f"PAGE {self._pageNumber} OF {total_pages}"
            )

            self.setStrokeColor(CARD_BG)
            self.setLineWidth(1)
            self.line(lm, top_line_y, width - rm, top_line_y)
            self.line(lm, bot_line_y, width - rm, bot_line_y)

        self.restoreState()


def _count_fitting_rows(row_heights, max_height):
    total = 0.0
    count = 0
    for rh in row_heights:
        if total + rh <= max_height + 0.01:
            total += rh
            count += 1
        else:
            break
    return count


def _count_pages_needed(row_heights, first_height, full_height):
    n = len(row_heights)
    idx = _count_fitting_rows(row_heights, first_height)
    if idx <= 0:
        return 1

    pages = 1
    while idx < n:
        fit = _count_fitting_rows(row_heights[idx:], full_height)
        if fit <= 0:
            fit = 1
        idx += fit
        pages += 1
    return pages


def _balance_table_split(parts, availWidth, availHeight, full_height, table_style):
    if len(parts) < 2:
        return parts

    all_rows = []
    all_heights = []
    for p in parts:
        rows = getattr(p, "_cellvalues", None)
        if not rows:
            return parts
        p.wrap(availWidth, 10**6)
        heights = getattr(p, "_rowHeights", None)
        if not heights or len(heights) != len(rows):
            return parts
        all_rows.extend(rows)
        all_heights.extend(heights)

    n_rows = len(all_rows)
    max_fit = len(parts[0]._cellvalues)
    if n_rows <= 1 or max_fit <= 0 or n_rows <= max_fit:
        return parts

    pages_needed = _count_pages_needed(all_heights, availHeight, full_height)
    target = min(max_fit, math.ceil(n_rows / pages_needed))
    if target <= 0 or target >= n_rows:
        return parts

    col_widths = getattr(parts[0], "_colWidths", None)
    top_tbl = Table(all_rows[:target], colWidths=col_widths, style=table_style)
    rest_tbl = Table(all_rows[target:], colWidths=col_widths, style=table_style)
    return [top_tbl, PageBreak(), BalancedTOCSlice(rest_tbl, full_height, table_style)]


class BalancedTOCSlice(Flowable):
    def __init__(self, tbl, full_height, table_style=None):
        super().__init__()
        self.tbl = tbl
        self.full_height = full_height
        self.table_style = table_style

    def wrapOn(self, canv, aW, aH):
        self.canv = canv
        return self.wrap(aW, aH)

    def wrap(self, availWidth, availHeight):
        self.tbl.canv = getattr(self, "canv", None)
        w, h = self.tbl.wrap(availWidth, availHeight)
        self.width = w
        self.height = h
        return w, h

    def draw(self):
        self.tbl.drawOn(self.canv, 0, 0)

    def splitOn(self, canv, aW, aH):
        self.canv = canv
        return self.split(aW, aH)

    def split(self, availWidth, availHeight):
        parts = self.tbl.split(availWidth, availHeight)
        return _balance_table_split(
            parts, availWidth, availHeight, self.full_height, self.table_style
        )


class BalancedTableOfContents(TableOfContents):
    def __init__(self, full_height=684, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.full_height = full_height

    def splitOn(self, canv, aW, aH):
        self.canv = canv
        return self.split(aW, aH)

    def split(self, availWidth, availHeight):
        parts = super().split(availWidth, availHeight)
        return _balance_table_split(
            parts, availWidth, availHeight, self.full_height, self.tableStyle
        )


def build_toc(full_height=684):
    toc = BalancedTableOfContents(full_height=full_height)
    toc.dotsMinLevel = 0
    toc.levelStyles = [
        ParagraphStyle(
            "TOCLevel1",
            fontName=FONT_MAP["body"],
            fontSize=11,
            leading=16,
            textColor=TEXT_WHITE,
            leftIndent=12,
            spaceAfter=3,
        )
    ]
    toc.tableStyle = TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ])
    return toc


def draw_cover_bg(canv, doc, backdrop_path=None):
    width, height = doc.pagesize
    canv.saveState()
    canv.setFillColor(BG_COLOR)
    canv.rect(0, 0, width, height, fill=1, stroke=0)

    if backdrop_path:
        canv.drawImage(backdrop_path, 0, 0, width=width, height=height)
    else:
        # Subtle blueprint dot matrix for vector baseline cover
        canv.setFillColor(colors.HexColor("#1B2840"))
        step = 24
        margin = 36
        y = margin
        while y <= height - margin:
            x = margin
            while x <= width - margin:
                canv.circle(x, y, 0.75, stroke=0, fill=1)
                x += step
            y += step

    canv.restoreState()


def draw_page_bg(canv, doc):
    width, height = doc.pagesize
    canv.saveState()
    canvas_rect_color = BG_COLOR
    canv.setFillColor(canvas_rect_color)
    canv.rect(0, 0, width, height, fill=1, stroke=0)
    canv.restoreState()
