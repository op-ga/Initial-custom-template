from dataclasses import dataclass
from pathlib import Path
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch


@dataclass(frozen=True)
class DeviceProfile:
    name: str
    label: str
    pagesize: tuple[float, float]
    left_margin: float
    right_margin: float
    top_margin: float
    bottom_margin: float
    font_scale: float
    pad_scale: float
    spacing_scale: float
    cover_card_ratio: float
    cover_showcase_height: float
    cover_no_banner_spacer: float
    splash_no_banner_spacer: float
    hero_overlay_overlap: float
    bubble_width_ratio: float
    grid_columns: int
    filename_suffix: str

    @property
    def page_width(self) -> float:
        return float(self.pagesize[0])

    @property
    def page_height(self) -> float:
        return float(self.pagesize[1])

    @property
    def content_width(self) -> float:
        return self.page_width - self.left_margin - self.right_margin

    @property
    def content_height(self) -> float:
        return self.page_height - self.top_margin - self.bottom_margin

    def sp(self, points: float, minimum: float = 1.0) -> float:
        return max(minimum, round(points * self.spacing_scale, 2))

    def pad(self, points: float, minimum: float = 2.0) -> float:
        return max(minimum, round(points * self.pad_scale, 2))

    def fs(self, points: float, minimum: float = 6.5) -> float:
        return max(minimum, round(points * self.font_scale, 2))

    def resolve_output_filename(self, base_filename: str) -> str:
        if not self.filename_suffix:
            return base_filename
        p = Path(base_filename)
        stem = p.stem
        for known in ("_desktop", "_tablet", "_mobile"):
            if stem.endswith(known):
                stem = stem[: -len(known)]
        return f"{stem}{self.filename_suffix}{p.suffix or '.pdf'}"


DEVICE_PROFILES: dict[str, DeviceProfile] = {
    "desktop": DeviceProfile(
        name="desktop",
        label="DESKTOP // LETTER",
        pagesize=letter,  # 612 x 792 pt (8.5 x 11 in)
        left_margin=36.0,
        right_margin=36.0,
        top_margin=54.0,
        bottom_margin=54.0,
        font_scale=1.00,
        pad_scale=1.00,
        spacing_scale=1.00,
        cover_card_ratio=0.78,
        cover_showcase_height=245.0,
        cover_no_banner_spacer=96.0,
        splash_no_banner_spacer=110.0,
        hero_overlay_overlap=-35.0,
        bubble_width_ratio=0.72,
        grid_columns=2,
        filename_suffix="",
    ),
    "tablet": DeviceProfile(
        name="tablet",
        label="TABLET // 6x9",
        pagesize=(6.0 * inch, 9.0 * inch),  # 432 x 648 pt
        left_margin=28.0,
        right_margin=28.0,
        top_margin=46.0,
        bottom_margin=46.0,
        font_scale=0.94,
        pad_scale=0.80,
        spacing_scale=0.82,
        cover_card_ratio=0.86,
        cover_showcase_height=195.0,
        cover_no_banner_spacer=64.0,
        splash_no_banner_spacer=74.0,
        hero_overlay_overlap=-26.0,
        bubble_width_ratio=0.78,
        grid_columns=2,
        filename_suffix="_tablet",
    ),
    "mobile": DeviceProfile(
        name="mobile",
        label="MOBILE // 4.25x7.5",
        pagesize=(4.25 * inch, 7.5 * inch),  # 306 x 540 pt
        left_margin=18.0,
        right_margin=18.0,
        top_margin=40.0,
        bottom_margin=40.0,
        font_scale=0.86,
        pad_scale=0.62,
        spacing_scale=0.65,
        cover_card_ratio=0.94,
        cover_showcase_height=145.0,
        cover_no_banner_spacer=38.0,
        splash_no_banner_spacer=44.0,
        hero_overlay_overlap=-18.0,
        bubble_width_ratio=0.84,
        grid_columns=1,
        filename_suffix="_mobile",
    ),
}

VALID_DEVICES = tuple(DEVICE_PROFILES.keys())
DEFAULT_DEVICE = "desktop"


def get_device_profile(device_name: str | None = None) -> DeviceProfile:
    key = str(device_name or DEFAULT_DEVICE).strip().lower()
    if key not in DEVICE_PROFILES:
        raise ValueError(
            f"Unknown device profile '{device_name}'. Valid choices: {', '.join(VALID_DEVICES)}"
        )
    return DEVICE_PROFILES[key]
