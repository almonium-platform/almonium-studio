"""Shelf rendering and which squares the cover judge may select."""

import pytest

from almonium_studio.extras import cover_crops as crops


@pytest.mark.parametrize(
    "size, first, middle, last",
    [
        (
            (300, 500),
            ((50, 0), (0, 0, 300, 300)),
            ((50, 50), (0, 100, 300, 400)),
            ((50, 100), (0, 200, 300, 500)),
        ),
        (
            (500, 300),
            ((0, 50), (0, 0, 300, 300)),
            ((50, 50), (100, 0, 400, 300)),
            ((100, 50), (200, 0, 500, 300)),
        ),
    ],
)
def test_css_positions_move_the_square_across_the_excess_only(size, first, middle, last):
    options = list(crops.positions(*size))
    assert len(options) == 11
    assert (options[0], options[5], options[-1]) == (first, middle, last)


def test_a_square_has_one_preview_and_near_square_pixels_are_not_repeated():
    assert list(crops.positions(300, 300)) == [((50, 50), (0, 0, 300, 300))]
    assert len(list(crops.positions(300, 302))) == 3


def test_only_nonblank_slices_are_numbered_and_transparency_shows_paper(tmp_path):
    image = pytest.importorskip("PIL.Image")
    path = tmp_path / "drawing.png"
    original = image.new("RGBA", (200, 400), (0, 0, 0, 0))
    original.paste((0, 0, 0, 255), (10, 220, 100, 390))
    original.save(path)
    sheet, focuses = crops.preview(path, "pride-and-prejudice")
    assert (50, 0) not in focuses and focuses[-1] == (50, 100)
    with image.open(sheet) as result:
        index = len(focuses) - 1
        left = crops.GAP + index % crops.COLUMNS * (crops.SIZE + crops.GAP)
        top = crops.LABEL + index // crops.COLUMNS * (crops.SIZE + crops.LABEL)
        assert result.getpixel((left + 50, top + 100)) == crops._ink("pride-and-prejudice")
        assert min(result.getpixel((left + 150, top + 100))) > 220


def test_flat_or_faint_image_has_no_numbered_crop(tmp_path):
    image = pytest.importorskip("PIL.Image")
    path = tmp_path / "blank.png"
    original = image.new("L", (200, 200), 128)
    original.paste(131, (30, 30, 160, 160))
    original.save(path)
    sheet, focuses = crops.preview(path, "book")
    assert not focuses and not sheet.exists()
