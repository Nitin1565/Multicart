"""Validators for uploaded product images, review images, and support attachments."""
import os
from django.conf import settings
from django.core.exceptions import ValidationError
from PIL import Image

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_ATTACHMENT_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".pdf"}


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


def validate_support_attachment(uploaded_file):
    """Validate support ticket attachments (JPG, JPEG, PNG, WEBP, or PDF up to 5 MB)."""
    if not uploaded_file:
        return

    ext = os.path.splitext(uploaded_file.name)[1].lower()
    if ext not in ALLOWED_ATTACHMENT_EXTENSIONS:
        raise ValidationError(
            f"Unsupported attachment extension '{ext}'. Allowed formats: JPG, JPEG, PNG, WEBP, PDF."
        )

    max_size_mb = getattr(settings, "MAX_IMAGE_UPLOAD_SIZE_MB", 5)
    max_size_bytes = max_size_mb * 1024 * 1024
    if uploaded_file.size > max_size_bytes:
        raise ValidationError(f"Attachment size exceeds the {max_size_mb} MB limit.")

    if ext in ALLOWED_IMAGE_EXTENSIONS:
        try:
            uploaded_file.seek(0)
            img = Image.open(uploaded_file)
            img.verify()
            uploaded_file.seek(0)
        except Exception as exc:
            raise ValidationError("Uploaded image attachment is invalid or corrupted.") from exc
