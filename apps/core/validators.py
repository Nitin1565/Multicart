"""Validators for uploaded product images and marketplace inputs."""
import os
from django.conf import settings
from django.core.exceptions import ValidationError
from PIL import Image

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def validate_product_image(image_file):
    """
    Validate uploaded product image file extension, size, and Pillow image integrity.
    Rejects non-image executables or oversized payloads.
    """
    if not image_file:
        return

    ext = os.path.splitext(image_file.name)[1].lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValidationError(
            f"Unsupported file extension '{ext}'. Allowed formats: JPG, JPEG, PNG, WEBP."
        )

    max_size_mb = getattr(settings, "MAX_IMAGE_UPLOAD_SIZE_MB", 5)
    max_size_bytes = max_size_mb * 1024 * 1024
    if image_file.size > max_size_bytes:
        raise ValidationError(
            f"Image file size exceeds the {max_size_mb} MB limit."
        )

    try:
        image_file.seek(0)
        img = Image.open(image_file)
        img.verify()
        image_file.seek(0)
    except Exception as exc:
        raise ValidationError("Uploaded file is not a valid or uncorrupted image.") from exc
