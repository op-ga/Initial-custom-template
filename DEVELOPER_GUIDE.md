# Developer guide: media builders and current status -- FRI (18th DEC 2026)

This guide describes what this repository currently builds, how its builders
consume shared media, and where implementation is still incomplete. It reflects
the current source code, not a release or device-certification claim.

## Current status at a glance

| Target | Current implementation | Status |
| --- | --- | --- |
| EPUB | `epub/build_epub.py` writes a native EPUB 3 package with XHTML chapters, CSS, navigation, a table of contents, and embedded panel images. | Implemented builder |
| Ebook for desktop | `ebook/build-abridged.py` creates a styled, navigable PDF using the desktop page profile. | Implemented builder; default profile |
| Ebook for tablet | The same PDF builder supports a dedicated tablet page profile. | Implemented builder |
| Ebook for mobile | The same PDF builder supports a narrow, single-column mobile page profile. | Implemented builder; see details below |
| Ebook for web | There is no separate website, browser reader, or web export target in this repository. EPUB and PDF files can be opened by compatible applications, but are not a web application. | Not implemented as a distinct target |
| Videobook | `vbook/build_vbook.py` locates HD panels and an audio folder and declares an output MP4 path. The rendering code is a placeholder. | Scaffold only |
| Video | `video/build_video.py` locates 4K panels and a timelines folder and declares an output MP4 path. The rendering code is a placeholder. | Scaffold only |

The repo also contains upstream storyboard slicing and image-upscaling utilities
under `media_core/`. These are preparation tools, not downstream ebook, EPUB,
videobook, or video renderers.

## Shared media and write boundaries

`media_core/Pending_OCT26/` is the shared source-data area. The downstream
builders read story masters and panel images from there. Keep builder-generated
files and per-builder configuration in that builder's own folder:

- PDFs and temporary ebook assets: `ebook/output/` and `ebook/.temp_banners/`
- EPUBs and EPUB hero-panel overrides: `epub/output/` and `epub/configs/`
- Videobook output: `vbook/output/`
- Video output: `video/output/`

The EPUB builder uses `media_core.paths.get_perimeter_paths()` to resolve the
shared data path and create a local output directory. The PDF builder similarly
keeps its output and temporary banners under `ebook/`. Do not add downstream
builder writes to `media_core/`; treat its inputs as read-only when generating
media.

There is an important distinction: `media_core/slice_storyboards.py` and
`media_core/upscale_panels.py` are upstream preparation utilities that do write
under `media_core/Pending_OCT26/` (and the slicer moves processed storyboards
into `_Done_Masters/`). Run those only as deliberate source-preparation steps,
not as part of a read-only downstream build.

The shared inputs are ignored by Git in this repository. A fresh checkout needs
the appropriate story masters and panel assets supplied in the expected
`media_core/Pending_OCT26/` structure before a full build can run.

## Mobile ebook (PDF)

“Mobile ebook” currently means a **fixed-page PDF**, not a responsive web book,
native mobile app, or reflowable EPUB. The output has a page size of 4.25 ×
7.5 inches (306 × 540 pt). In `ebook/config.py`, its profile uses 18 pt left
and right margins, 40 pt top and bottom margins, reduced font/padding/spacing
scales, and one grid column. The PDF builder passes this profile through the
document, typography, cards, covers, and story layout.

The book structure and content are shared with the desktop and tablet PDF
builds: cover, archive home, collection indexes, and stories. The PDF uses
internal destinations for navigation. For spread layouts, the story renderer
also retries a page with a more compact layout when its measured flowables
would exceed the available page height.

These are layout adaptations in a PDF generator; they do not prove usability on
every phone, PDF reader, screen size, or accessibility configuration. The
repository does not establish a mobile-device QA matrix or automated visual
regression suite. Verify generated PDFs in representative mobile readers before
publishing.

### Build a mobile PDF

Run commands from the repository root. Install the Python requirements first
if they are not already available:

```bash
python -m pip install -r requirements.txt
```

Discover the anthology prefixes available in the local media directory:

```bash
python ebook/build-abridged.py --list
```

Build one anthology for mobile (replace the example prefix with a discovered
one):

```bash
python ebook/build-abridged.py --prefix Xmas_1x36 --device mobile
```

The PDF is written to `ebook/output/`. Its filename is derived from the
anthology theme's `meta.output_filename` when provided, otherwise from the
prefix, and receives the `_mobile` suffix before the extension. A supplied
`--output` filename is also given the selected profile suffix. The desktop
profile is the default.

Build all three PDF profiles for one anthology:

```bash
python ebook/build-abridged.py --prefix Xmas_1x36 --device all
```

Supported layout overrides are `classic`, `spread_a`, and `spread_b`:

```bash
python ebook/build-abridged.py --prefix Xmas_1x36 --device mobile --layout spread_b
```

Use `--help` for cover and licensing options. Without `--prefix`, the builder
processes every anthology it discovers.

### Mobile review checklist

For each representative anthology and layout:

1. Confirm the PDF opens and has the expected narrow portrait page size.
2. Check cover, archive/collection navigation, story text, dialogue, and page
   headers/footers for clipping or unreadably small type.
3. Check long stories and image-heavy stories across page breaks.
4. Test internal links/bookmarks in target mobile PDF readers.
5. Record reader/device coverage and review results; the builder itself does
   not certify these.

## Inputs and local configuration

The PDF builder discovers `*_Abridged-stories.json` masters in this order:
`media_core/Pending_OCT26/_Content_Source/_Masters/`, the root of
`media_core/Pending_OCT26/`, then `ebook/story_text/`. It validates each story
has `id`, `badge`, `title`, `subtitle`, `quote`, and `sections`.

The ebook theme contains publication metadata, colors, layout and cover
settings, and optional collection/story theme data. The builder reads an
existing theme from the shared media area first, then `ebook/configs/`; if it
finds none, it creates a local theme in `ebook/configs/`. Because a shared theme
takes precedence over a local theme, do not assume a local same-name file
overrides a theme already present in the shared source.

The EPUB builder reads masters from
`media_core/Pending_OCT26/_Content_Source/_Masters/` and theme data beside the
masters. It stores editable hero-panel choices in `epub/configs/` and EPUB
artifacts in `epub/output/`.

## Other builder commands

Build EPUBs for all discovered masters, or one selected anthology:

```bash
python epub/build_epub.py
python epub/build_epub.py --prefix Xmas_1x36
```

EPUB hero overrides are local to `epub/configs/`:

```bash
python epub/build_epub.py --prefix Xmas_1x36 --set-hero entry_25=No25-7
python epub/build_epub.py --prefix Xmas_1x36 --reset-hero entry_25
```

The videobook and video scripts currently print discovered inputs and intended
output locations; they do not render media yet:

```bash
python vbook/build_vbook.py
python video/build_video.py
```

The videobook scaffold expects HD panel images and `vbook/audio/`; the video
scaffold expects 4K panel images and `video/timelines/`. Their MP4 filenames in
the scripts are output-path placeholders, not evidence of generated videos.
