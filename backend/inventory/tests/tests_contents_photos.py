import re
import tempfile
from io import BytesIO

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import TestCase, override_settings
from PIL import Image
from reportlab.lib.units import mm
from rest_framework.test import APIClient

from account_auth.models import CustomUser

from ..contents_list import PAGE_SIZES, contents, entry_image
from ..models import Inventory, InventoryEntry


def picture(size=(480, 360), kind="jpeg", mode="RGB", color="red"):
    output = BytesIO()
    Image.new(mode, size, color).save(output, format=kind)
    return ContentFile(output.getvalue(), name=f"photo.{kind.replace('jpeg', 'jpg')}")


def pictures_in(pdf):
    """Width and height in dots of each picture in a PDF. Pictures that are the same are only in it once."""
    objects = re.findall(rb"<<[^>]*/Subtype /Image[^>]*>>", pdf)
    return [tuple(int(re.search(rb"/%s (\d+)" % key, found)[1]) for key in (b"Width", b"Height")) for found in objects]


class ContentsPhotosTests(TestCase):
    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        settings = override_settings(MEDIA_ROOT=media.name)
        settings.enable()
        self.addCleanup(settings.disable)
        self.user = CustomUser.objects.create_user(username="photos")
        self.inventory = Inventory.objects.create(name="Home")
        self.inventory.users.add(self.user)
        self.area = self.entry("Attic", type="area", parent=None)
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def entry(self, name, image=None, **fields):
        fields = {"type": "article", "parent": None if fields.get("type") == "area" else self.area, **fields}
        return InventoryEntry.objects.create(name=name, inventory=self.inventory, image=image, **fields)

    def pdf(self, **options):
        response = self.client.post(f"/api/entries/{self.area.pk}/contents-pdf/", options, format="json")
        self.assertEqual(response.status_code, 200)
        return b"".join(response.streaming_content)

    def test_photos_only_if_asked_for(self):
        self.entry("Lantern", picture())
        self.entry("Rope")
        self.assertEqual(pictures_in(self.pdf()), [])
        self.assertEqual(pictures_in(self.pdf(images=False)), [])
        # 16 x 12 mm at 300 dpi, however large the photo is.
        self.assertEqual(pictures_in(self.pdf(images=True)), [(189, 142)])

    def test_photos_of_containers_too(self):
        box = self.entry("Box", picture(), type="box")
        self.entry("Tent", picture(color="blue"), parent=box)
        self.assertEqual(len(pictures_in(self.pdf(images=True))), 2)
        self.assertEqual(len(pictures_in(self.pdf(images=True, first_level_only=True))), 1)

    def test_equal_articles_show_the_first_photo_that_works(self):
        lamps = [self.entry("Lamp", image) for image in (None, picture(), picture(color="blue"), picture(color="green"))]
        default_storage.delete(lamps[1].image.name)
        self.assertEqual(len(pictures_in(self.pdf(images=True))), 1)

    def test_a_photo_is_12_mm_high_and_a_wide_one_fits_its_column(self):
        for size, expected in (((480, 360), (16, 12)), ((360, 480), (9, 12)), ((480, 120), (16, 4)), ((4, 4), (12, 12))):
            with self.subTest(size=size):
                drawn = entry_image(self.entry("Photo", picture(size)))
                self.assertAlmostEqual(drawn.drawWidth / mm, expected[0], delta=0.1)
                self.assertAlmostEqual(drawn.drawHeight / mm, expected[1], delta=0.1)

    def test_a_missing_or_damaged_photo_is_left_out(self):
        gone, damaged = self.entry("Gone", picture()), self.entry("Damaged", picture(color="green"))
        for stored in (gone.image, damaged.image):
            default_storage.delete(stored.name)
        default_storage.save(damaged.image.name, ContentFile(b"not a picture"))
        self.entry("Good", picture(color="blue"))
        self.assertEqual([entry_image(entry) for entry in (gone, damaged, self.entry("Without"))], ["", "", ""])
        self.assertEqual(len(pictures_in(self.pdf(images=True))), 1)

    def test_a_photo_that_was_stored_turned(self):
        entry = self.entry("Old", picture())
        # Photos from before the metadata was removed leave turning to the EXIF data.
        exif = Image.Exif()
        exif[0x0112] = 6
        with default_storage.open(entry.image.name, "wb") as stored:
            Image.new("RGB", (400, 200)).save(stored, format="JPEG", exif=exif)
        drawn = entry_image(entry)
        self.assertAlmostEqual(drawn.drawHeight / drawn.drawWidth, 2, delta=0.05)

    def test_transparent_parts_are_white(self):
        entry = self.entry("Logo", picture((100, 100), "png", "RGBA", (0, 0, 0, 0)))
        self.assertEqual(set(entry_image(entry)._img.getRGBData()), {255})

    def test_every_page_size_has_room_for_photos(self):
        self.entry("W" * 250, picture((360, 480)))
        for size in PAGE_SIZES:
            with self.subTest(size=size):
                self.assertEqual(len(pictures_in(self.pdf(images=True, size=size))), 1)

    def test_photos_need_no_queries(self):
        for number in range(3):
            self.entry(f"Photo {number}", picture())
        rows = contents(self.area)
        with self.assertNumQueries(0):
            for _, entry in rows:
                entry_image(entry)

    def test_the_pdf_stays_small(self):
        for number in range(5):
            # Noise compresses worst.
            output = BytesIO()
            Image.effect_noise((480, 360), 60 + number).convert("RGB").save(output, format="JPEG", quality=95)
            self.entry(f"Photo {number}", ContentFile(output.getvalue(), name="noise.jpg"))
        self.assertLess(len(self.pdf(images=True)) - len(self.pdf()), 5 * 40_000)
