"""Profile validation and privacy rules."""
from datetime import date
from io import BytesIO
from urllib.parse import urlsplit
from PIL import Image, ImageOps, UnidentifiedImageError
from app.models import Assignment, Event

MAX_PHOTO_BYTES = 5 * 1024 * 1024
MAX_PHOTO_PIXELS = 32_000_000
AVATAR_SIZE = 384


def parse_birthday(value):
    if not value:
        return None
    try:
        birthday = date.fromisoformat(value)
    except ValueError:
        raise ValueError("Enter a valid date of birth.")
    today = date.today()
    if birthday > today or birthday.year < 1900:
        raise ValueError("Enter a valid date of birth from 1900 to today.")
    # WIMIA is not intended for children under 13; this optional field isn't age verification.
    age = today.year - birthday.year - ((today.month, today.day) < (birthday.month, birthday.day))
    if age < 13:
        raise ValueError("WIMIA is not intended for children under 13. Check the date you entered.")
    return birthday


def prepare_avatar(upload):
    """Accept common raster images only; resize and re-encode without EXIF/GPS."""
    data = upload.stream.read(MAX_PHOTO_BYTES + 1)
    if not data or len(data) > MAX_PHOTO_BYTES:
        raise ValueError("Choose an image no larger than 5 MB.")
    try:
        with Image.open(BytesIO(data)) as image:
            if image.format not in {"JPEG", "PNG", "WEBP"}:
                raise ValueError("Choose a JPG, PNG or WebP image.")
            if image.width * image.height > MAX_PHOTO_PIXELS or getattr(image, "is_animated", False):
                raise ValueError("Choose a still image under 32 megapixels.")
            image.load()
            portrait = ImageOps.fit(ImageOps.exif_transpose(image).convert("RGBA"),
                                    (AVATAR_SIZE, AVATAR_SIZE), method=Image.Resampling.LANCZOS)
            clean = Image.new("RGB", portrait.size, "white")
            clean.paste(portrait, mask=portrait.getchannel("A"))
            output = BytesIO()
            clean.save(output, format="JPEG", quality=85, optimize=True)
            return output.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError):
        raise ValueError("We couldn't read that photo. Choose a valid JPG, PNG or WebP image.")


def can_view_avatar(viewer, owner):
    if viewer.id == owner.id:
        return True
    if owner.role != "employee":
        return False
    if viewer.role == "admin":
        return True
    if viewer.role != "manager":
        return False
    return (Assignment.query.join(Event).filter(Assignment.user_id == owner.id, Event.created_by == viewer.id).first()
            is not None)


def safe_return_path(value):
    """Permit only local relative paths, never an external redirect."""
    if not value or not value.startswith("/") or value.startswith("//") or "\\" in value or any(ord(c) < 32 for c in value):
        return None
    try:
        parts = urlsplit(value)
        if parts.scheme or parts.netloc or parts.query or parts.fragment or "%" in parts.path:
            return None
        return parts.path
    except ValueError:
        return None
