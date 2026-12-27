"""Square previews for the second look, using the web shelf's position and ink rules."""

from __future__ import annotations

from pathlib import Path

# book-hue.ts, bookInk at the eight shelf hues, converted to sRGB.
INKS = (
    (100, 38, 46),
    (99, 41, 20),
    (82, 56, 0),
    (32, 72, 23),
    (0, 75, 76),
    (0, 66, 103),
    (57, 52, 106),
    (84, 42, 87),
)
PAPER = (244, 238, 230)
SIZE = 196
GAP = 10
LABEL = 32
COLUMNS = 4


def _ink(slug: str):
    value = 2166136261
    for character in slug:
        value = ((value ^ ord(character)) * 16777619) & 0xFFFFFFFF
    return INKS[value % len(INKS)]


def positions(width: int, height: int):
    """CSS percentages move the square across the excess width or height."""
    side = min(width, height)
    travel = abs(width - height)
    # Close to square, one percentage step can be less than a single pixel.
    seen = set()
    for percent in range(0, 101, 10):
        offset = round(travel * percent / 100)
        if offset in seen:
            continue
        seen.add(offset)
        left, top = (offset, 0) if width > height else (0, offset)
        focus = (percent if width > height else 50, percent if height > width else 50)
        yield focus, (left, top, left + side, top + side)


def preview(path: Path, slug: str) -> tuple[Path, list[tuple[int, int]]]:
    """Only the numbered crops on this sheet are eligible for approval."""
    from PIL import Image, ImageDraw, ImageFont, ImageOps

    target = path.with_suffix(".crops.png")
    squares = []
    focuses = []
    with Image.open(path) as original:
        source = ImageOps.exif_transpose(original).convert("RGBA")
        # Transparent scan margins show the paper, even if the hidden RGB is black.
        gray = source.convert("L")
        gray.paste(255, mask=ImageOps.invert(source.getchannel("A")), box=(0, 0, *source.size))
        # book-cover.component.less applies grayscale and contrast, multiplies by
        # the paper colour, then screens the ink over that result.
        contrasted = gray.point(lambda level: (level - 127.5) * 1.2 + 127.5)
        ink = _ink(slug)
        light = tuple(
            round(base + paper * (255 - base) / 255) for base, paper in zip(ink, PAPER, strict=True)
        )
        for focus, box in positions(*contrasted.size):
            small = contrasted.resize((SIZE, SIZE), Image.Resampling.LANCZOS, box=box)
            # Ignore nearly empty slices and isolated scanner specks. A judge
            # still checks the legibility and composition of the remaining crops.
            low, high = small.getextrema()
            if high - low < 16 or max(small.histogram()) > SIZE * SIZE * 0.99:
                continue
            squares.append(ImageOps.colorize(small, ink, light))
            focuses.append(focus)
    if not squares:
        return target, []
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 22)
    except OSError:
        font = ImageFont.load_default(22)
    columns = min(COLUMNS, len(squares))
    rows = (len(squares) + columns - 1) // columns
    sheet = Image.new("RGB", (columns * (SIZE + GAP) + GAP, rows * (SIZE + LABEL) + GAP), "white")
    draw = ImageDraw.Draw(sheet)
    for index, square in enumerate(squares):
        left = GAP + (index % columns) * (SIZE + GAP)
        top = (index // columns) * (SIZE + LABEL)
        draw.text(
            (left + SIZE // 2, top + LABEL // 2),
            str(index + 1),
            font=font,
            fill="black",
            anchor="mm",
        )
        sheet.paste(square, (left, top + LABEL))
    sheet.save(target)
    return target, focuses
