"""Image loading, EXIF orientation, resizing and the local readability gate."""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from .config import UnreadableImage

MAX_LONG_SIDE = 2000
MIN_SHORT_SIDE = 300
# Calibrated on the 15 provided bills (lowest sharpness: LESCO_0005 phone photo, Laplacian variance ~133;
# lowest contrast: std ~39). A light Gaussian blur (radius 4) on a scan drops the variance to ~4.
MIN_CONTRAST_STD = 8.0
MIN_SHARPNESS = 25.0
_MEASURE_LONG_SIDE = 1600


@dataclass(frozen=True)
class PreparedImage:
    data: bytes  # PNG bytes sent to the model
    mime_type: str
    width: int
    height: int
    source_sha256: str  # hash of the uploaded bytes, used as the cache key


def load_image(data: bytes) -> Image.Image:
    """Decode PNG/JPEG bytes and apply EXIF orientation."""
    try:
        img = Image.open(io.BytesIO(data))
        if img.format not in {"PNG", "JPEG", "MPO"}:
            raise UnreadableImage(
                f"Unsupported image type ({img.format or 'unknown'}).", "Upload a PNG or JPEG photo, scan or screenshot of the bill."
            )
        img.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, ValueError):
        raise UnreadableImage("The file could not be opened as an image.", "Upload a PNG or JPEG photo, scan or screenshot of the bill.")
    img = ImageOps.exif_transpose(img)
    if img.mode != "RGB":
        img = img.convert("RGB")
    return img


def measure(img: Image.Image) -> tuple[float, float]:
    """Return (contrast std, Laplacian variance) on a grayscale copy, downscaled only."""
    gray = np.asarray(img.convert("L"))
    h, w = gray.shape
    scale = _MEASURE_LONG_SIDE / max(h, w)
    if scale < 1:
        gray = cv2.resize(gray, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    return float(gray.std()), float(cv2.Laplacian(gray, cv2.CV_64F).var())


def check_readable(img: Image.Image) -> None:
    if min(img.size) < MIN_SHORT_SIDE:
        raise UnreadableImage(
            f"The image is too small to read ({img.width}x{img.height} px).", "Upload a larger photo or a full-page scan."
        )
    contrast, sharpness = measure(img)
    if contrast < MIN_CONTRAST_STD:
        raise UnreadableImage("The image looks blank.", "Upload a photo where the whole bill is visible.")
    if sharpness < MIN_SHARPNESS:
        raise UnreadableImage("The image is too blurry to read.", "Retake the photo in good light, holding the camera steady.")


def prepare_image(data: bytes) -> PreparedImage:
    """Decode, orient, check readability and resize to at most MAX_LONG_SIDE; returns PNG bytes."""
    img = load_image(data)
    check_readable(img)
    if max(img.size) > MAX_LONG_SIDE:
        img.thumbnail((MAX_LONG_SIDE, MAX_LONG_SIDE), Image.LANCZOS)
    out = io.BytesIO()
    img.save(out, format="PNG")
    return PreparedImage(
        data=out.getvalue(),
        mime_type="image/png",
        width=img.width,
        height=img.height,
        source_sha256=hashlib.sha256(data).hexdigest(),
    )
