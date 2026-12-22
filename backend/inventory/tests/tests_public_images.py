"""The copies of photos that people get without signing in."""

import io
import struct
from unittest.mock import patch

from django.core.files.base import ContentFile
from django.http import Http404
from django.test import SimpleTestCase
from PIL import Image, ImageCms
from PIL.PngImagePlugin import PngInfo

from inventory.public_images import MAX_PUBLIC_IMAGE_SIZE, public_image_response

ORIENTATION = 0x0112
GPS_IFD = 0x8825


def exif_data(orientation=None):
    """EXIF data with made-up coordinates."""
    exif = Image.Exif()
    exif[0x010E] = "SECRET garage"
    exif[0x010F] = "SECRET camera"
    if orientation:
        exif[ORIENTATION] = orientation
    exif.get_ifd(GPS_IFD).update({1: "N", 2: (12.0, 34.0, 56.0), 3: "E", 4: (65.0, 43.0, 21.0)})
    return exif


def encode(image, image_format, **options):
    output = io.BytesIO()
    image.save(output, format=image_format, **options)
    return output.getvalue()


def red_and_blue(mode="RGB"):
    """40 x 20 pixels, the left half red, the right half blue."""
    image = Image.new(mode, (40, 20), "blue")
    image.paste("red", (0, 0, 20, 20))
    return image


class PublicImageTests(SimpleTestCase):
    def public_copy(self, content):
        response = public_image_response(ContentFile(content, name="photo"))
        image = Image.open(io.BytesIO(response.content))
        self.assertEqual(response["Content-Type"], f"image/{image.format.lower()}")
        self.assertNotIn(b"SECRET", response.content)
        self.assertEqual(dict(image.getexif()), {})
        return image

    def test_jpeg_metadata_is_removed(self):
        content = encode(red_and_blue(), "JPEG", exif=exif_data(), comment=b"SECRET comment", xmp=b"<x>SECRET xmp</x>")
        self.assertEqual(content.count(b"SECRET"), 4)

        image = self.public_copy(content)

        self.assertEqual((image.format, image.size), ("JPEG", (40, 20)))
        self.assertNotIn("comment", image.info)
        self.assertNotIn("xmp", image.info)

    def test_png_metadata_is_removed(self):
        text = PngInfo()
        text.add_text("Comment", "SECRET text")
        text.add_itxt("XML:com.adobe.xmp", "<x>SECRET xmp</x>")
        content = encode(red_and_blue(), "PNG", exif=exif_data(), pnginfo=text)
        self.assertEqual(content.count(b"SECRET"), 4)

        image = self.public_copy(content)

        self.assertEqual((image.format, image.size, image.info), ("PNG", (40, 20), {}))

    def test_orientation_is_applied(self):
        for image_format in ("JPEG", "PNG"):
            with self.subTest(format=image_format):
                # 6: the camera was turned, so the left side of the stored pixels belongs at the top.
                content = encode(red_and_blue(), image_format, exif=exif_data(orientation=6))

                image = self.public_copy(content).convert("RGB")

                self.assertEqual(image.size, (20, 40))
                self.assertGreater(image.getpixel((10, 5))[0], 200)
                self.assertGreater(image.getpixel((10, 35))[2], 200)

    def test_transparency_is_kept(self):
        rgba = Image.new("RGBA", (40, 20), (0, 0, 255, 0))
        rgba.paste((255, 0, 0, 255), (0, 0, 20, 20))
        palette = Image.new("P", (40, 20), 1)
        palette.putpalette([255, 0, 0, 0, 0, 255])
        palette.paste(0, (0, 0, 20, 20))

        for name, content in (
            ("alpha channel", encode(rgba, "PNG", exif=exif_data())),
            ("palette", encode(palette, "PNG", exif=exif_data(), transparency=1)),
        ):
            with self.subTest(name):
                image = self.public_copy(content).convert("RGBA")
                self.assertEqual(image.getpixel((5, 10)), (255, 0, 0, 255))
                self.assertEqual(image.getpixel((35, 10))[3], 0)

    def test_color_profile_is_kept(self):
        profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()

        image = self.public_copy(encode(red_and_blue(), "JPEG", exif=exif_data(), icc_profile=profile))

        self.assertEqual(image.info["icc_profile"], profile)

    def test_large_photos_are_scaled_down(self):
        content = encode(Image.new("RGB", (MAX_PUBLIC_IMAGE_SIZE * 2, 100)), "JPEG", exif=exif_data())

        self.assertEqual(self.public_copy(content).size, (MAX_PUBLIC_IMAGE_SIZE, 50))

    def test_damaged_exif_data_is_ignored(self):
        content = encode(red_and_blue(), "JPEG", exif=exif_data())
        for error in (struct.error, TypeError, AttributeError):
            with (
                self.subTest(error=error.__name__),
                patch("inventory.public_images.ImageOps.exif_transpose", side_effect=error),
            ):
                self.assertEqual(self.public_copy(content).size, (40, 20))

    def test_unreadable_files_are_not_found(self):
        photo = encode(Image.effect_noise((200, 200), 50), "JPEG", exif=exif_data())
        for name, content in (
            ("not an image", b"SECRET text"),
            ("empty", b""),
            ("cut off", photo[: len(photo) // 2]),
        ):
            with self.subTest(name), self.assertRaises(Http404):
                public_image_response(ContentFile(content, name="photo.jpg"))

    def test_images_with_too_many_pixels_are_not_found(self):
        content = encode(red_and_blue(), "PNG")

        with patch("PIL.Image.MAX_IMAGE_PIXELS", 100), self.assertRaises(Http404):
            public_image_response(ContentFile(content, name="photo.png"))
