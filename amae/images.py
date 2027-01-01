import io
import logging
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.utils.translation import gettext_lazy as _
from PIL import Image, ImageOps, UnidentifiedImageError

logger = logging.getLogger(__name__)

MAX_IMAGE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_IMAGE_DIMENSION = 1600
ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}
_FORMAT_EXTENSIONS = {
    "JPEG": ".jpg",
    "PNG": ".png",
    "WEBP": ".webp",
}


def validate_image_file(file_obj):
    """Validate uploaded image size and format (JPEG, PNG, WEBP only)."""
    if not file_obj:
        return

    size = getattr(file_obj, "size", None)
    if size is not None and size > MAX_IMAGE_SIZE_BYTES:
        raise ValidationError(
            _("Image file is too large. Maximum allowed size is 5 MB.")
        )

    pos = file_obj.tell() if hasattr(file_obj, "tell") else None
    try:
        file_obj.seek(0)
        with Image.open(file_obj) as img:
            img_format = (img.format or "").upper()
            img.verify()
    except (UnidentifiedImageError, OSError, ValueError):
        raise ValidationError(_("Upload a valid image file (JPEG, PNG, or WEBP)."))
    finally:
        if pos is not None and hasattr(file_obj, "seek"):
            file_obj.seek(pos)

    if img_format not in ALLOWED_IMAGE_FORMATS:
        raise ValidationError(
            _("Unsupported image format. Please upload a JPEG, PNG, or WEBP image.")
        )


def sanitize_uploaded_image(uploaded_file, max_dimension=MAX_IMAGE_DIMENSION):
    """
    Re-encode an uploaded image to strip all EXIF/GPS metadata and resize oversized
    images before storing them on disk.
    """
    if not uploaded_file:
        return uploaded_file

    validate_image_file(uploaded_file)

    uploaded_file.seek(0)
    with Image.open(uploaded_file) as src:
        img_format = (src.format or "JPEG").upper()
        if img_format not in ALLOWED_IMAGE_FORMATS:
            img_format = "JPEG"

        img = ImageOps.exif_transpose(src)
        if max(img.size) > max_dimension:
            img.thumbnail((max_dimension, max_dimension), Image.Resampling.LANCZOS)

        # Copy pixel data into a fresh Image to strip EXIF, GPS, and ancillary metadata.
        if img_format == "JPEG":
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            clean_img = Image.new(img.mode, img.size)
            clean_img.putdata(list(img.getdata()))
            save_kwargs = {"format": "JPEG", "quality": 85, "optimize": True}
        elif img_format == "PNG":
            if img.mode not in ("RGB", "RGBA", "L", "LA"):
                img = img.convert("RGBA")
            clean_img = Image.new(img.mode, img.size)
            clean_img.putdata(list(img.getdata()))
            save_kwargs = {"format": "PNG", "optimize": True}
        else:
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGBA")
            clean_img = Image.new(img.mode, img.size)
            clean_img.putdata(list(img.getdata()))
            save_kwargs = {"format": "WEBP", "quality": 85}

        output = io.BytesIO()
        clean_img.save(output, **save_kwargs)

    stem = Path(getattr(uploaded_file, "name", "upload")).stem or "upload"
    ext = _FORMAT_EXTENSIONS[img_format]
    return ContentFile(output.getvalue(), name=f"{stem}{ext}")


def delete_file_safely(field_file):
    """Delete a stored FileField/ImageField file from disk without raising."""
    if not field_file or not getattr(field_file, "name", ""):
        return
    try:
        storage = field_file.storage
        if storage.exists(field_file.name):
            storage.delete(field_file.name)
    except Exception:
        logger.warning(
            "Failed to delete old media file '%s'.",
            getattr(field_file, "name", ""),
            exc_info=True,
        )
