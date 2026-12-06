import io
from pathlib import Path

import pytest
from PIL import Image, ImageFilter

from billdecoder.config import UnreadableImage
from billdecoder.imaging import MAX_LONG_SIDE, prepare_image

REPO = Path(__file__).resolve().parents[2]
ALL_BILLS = sorted((REPO / "train" / "bills").glob("*")) + sorted((REPO / "test" / "bills").glob("*"))


def png_bytes(img: Image.Image, fmt="PNG") -> bytes:
    out = io.BytesIO()
    img.save(out, format=fmt)
    return out.getvalue()


def test_all_provided_bills_found():
    assert len(ALL_BILLS) == 15


@pytest.mark.parametrize("path", ALL_BILLS, ids=lambda p: p.stem)
def test_provided_bill_passes_gate(path):
    prepared = prepare_image(path.read_bytes())
    assert max(prepared.width, prepared.height) <= MAX_LONG_SIDE
    assert prepared.mime_type == "image/png"
    assert len(prepared.source_sha256) == 64


def test_blank_image_rejected():
    with pytest.raises(UnreadableImage, match="blank"):
        prepare_image(png_bytes(Image.new("RGB", (1200, 1700), "white")))


def test_blurred_scan_rejected():
    scan = Image.open(REPO / "train" / "bills" / "KESC_0008.png").convert("RGB")
    with pytest.raises(UnreadableImage, match="blurry"):
        prepare_image(png_bytes(scan.filter(ImageFilter.GaussianBlur(6))))


def test_garbage_bytes_rejected():
    with pytest.raises(UnreadableImage, match="could not be opened"):
        prepare_image(b"this is not an image")


def test_tiny_image_rejected():
    with pytest.raises(UnreadableImage, match="too small"):
        prepare_image(png_bytes(Image.new("RGB", (120, 80), "gray")))


def test_exif_rotation_applied():
    scan = Image.open(REPO / "train" / "bills" / "KESC_0008.png").convert("RGB")
    landscape = scan.rotate(90, expand=True)  # stored sideways
    exif = Image.Exif()
    exif[0x0112] = 8  # orientation: rotate 90 CW to display
    out = io.BytesIO()
    landscape.save(out, format="JPEG", exif=exif, quality=92)
    prepared = prepare_image(out.getvalue())
    assert prepared.height > prepared.width  # portrait again after transpose


def test_jpeg_copy_passes():
    scan = Image.open(REPO / "train" / "bills" / "LESCO_0005.png").convert("RGB")
    prepare_image(png_bytes(scan, fmt="JPEG"))
