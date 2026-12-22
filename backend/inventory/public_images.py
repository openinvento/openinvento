"""Photos for people who aren't signed in.

A stored photo can hold metadata, for example the coordinates of where it was taken. Views without a
login therefore never send the stored file, only the copy made here.
"""

import io

from django.http import Http404, HttpResponse
from PIL import Image, ImageOps

# Longest side in pixels; the web app scales entry photos to the same size.
MAX_PUBLIC_IMAGE_SIZE = 1600


def _apply_orientation(image):
    """Turn the pixels the way the EXIF data says, as the copy no longer has that data."""
    try:
        return ImageOps.exif_transpose(image)
    except Exception:
        # Pillow raises all kinds of errors for damaged EXIF data. The picture itself is fine.
        return image


def public_image_response(image_file):
    """A new JPEG or PNG with only the picture and its color profile, or a 404 if the file can't be read."""
    try:
        with image_file.open("rb") as source, Image.open(source) as original:
            image_format = "PNG" if original.format == "PNG" else "JPEG"
            # Loads large JPEGs at a reduced size, which is faster.
            original.draft(None, (MAX_PUBLIC_IMAGE_SIZE, MAX_PUBLIC_IMAGE_SIZE))
            original.load()
            icc_profile = original.info.get("icc_profile")
            image = _apply_orientation(original)
            image.thumbnail((MAX_PUBLIC_IMAGE_SIZE, MAX_PUBLIC_IMAGE_SIZE))
            # Pillow writes some of these back into the new file.
            transparency = image.info.get("transparency")
            image.info = {} if transparency is None else {"transparency": transparency}
            options = {"icc_profile": icc_profile} if icc_profile else {}
            if image_format == "JPEG":
                options["quality"] = 85
            output = io.BytesIO()
            image.save(output, format=image_format, **options)
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise Http404 from None
    return HttpResponse(output.getvalue(), content_type=f"image/{image_format.lower()}")
