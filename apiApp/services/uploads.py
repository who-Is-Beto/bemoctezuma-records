"""Photos the store uploads for its products (turntables, accessories, own copies)."""
import io
import uuid

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 60_000_000
MAX_SIDE = 1600
FORMATS = ('JPEG', 'PNG', 'WEBP')


class InvalidImage(Exception):
    """The file can't be used; the message is for the admin."""


def save_record_photo(upload):
    """Store an uploaded photo as a WebP of at most MAX_SIDE px and return its URL.

    Re-encoding drops the metadata (phones write the GPS position) and anything
    that isn't an image; the phone's rotation is applied first.
    """
    if upload.size > MAX_UPLOAD_BYTES:
        raise InvalidImage('La foto pesa demasiado (máximo 15 MB).')
    try:
        image = Image.open(upload, formats=FORMATS)
        if image.width * image.height > MAX_PIXELS:
            raise InvalidImage('La foto es demasiado grande.')
        image = ImageOps.exif_transpose(image)
        # Transparent PNGs go on white instead of black.
        if image.mode in ('RGBA', 'LA', 'P'):
            image = image.convert('RGBA')
            image = Image.alpha_composite(Image.new('RGBA', image.size, 'white'), image)
        image = image.convert('RGB')
        image.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
        buffer = io.BytesIO()
        image.save(buffer, 'WEBP', quality=84, method=4)
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        raise InvalidImage('No pudimos leer la foto. Usa JPG, PNG o WebP.') from exc
    name = default_storage.save(f'records/{uuid.uuid4().hex}.webp', ContentFile(buffer.getvalue()))
    return default_storage.url(name)
