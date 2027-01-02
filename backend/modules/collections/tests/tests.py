import io
import os
import shutil
import tempfile
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models.signals import post_save, pre_save
from django.test import TestCase, override_settings
from PIL import Image
from rest_framework.test import APIClient

from account_auth.models import CustomUser, InstanceSettings
from inventory.models import Inventory, InventoryEntry
from test_support import CREDENTIAL

from ..models import Collection, CollectionEntry, EditMode
from ..views import CollectionViewSet


def png_file(name="cover.png"):
    buffer = io.BytesIO()
    Image.new("RGB", (4, 4), "red").save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


class CollectionTestCase(TestCase):
    def setUp(self):
        settings = InstanceSettings.get_solo()
        settings.enabled_modules = ["collections"]
        settings.save()

        self.owner = CustomUser.objects.create_user(username="owner", name="Owner", password=CREDENTIAL)
        self.member = CustomUser.objects.create_user(username="member", password=CREDENTIAL)
        self.stranger = CustomUser.objects.create_user(username="stranger", password=CREDENTIAL)
        self.inventory = Inventory.objects.create(name="Workshop")
        self.inventory.users.add(self.owner, self.member)
        self.other_inventory = Inventory.objects.create(name="Elsewhere")
        self.other_inventory.users.add(self.owner, self.stranger)

        self.area = InventoryEntry.objects.create(name="Garage", inventory=self.inventory, type="area")
        self.shelf = InventoryEntry.objects.create(name="Rack", inventory=self.inventory, type="shelf", parent=self.area)
        self.drill = InventoryEntry.objects.create(name="Drill", inventory=self.inventory, type="article", parent=self.shelf)
        self.box = InventoryEntry.objects.create(name="Bits", inventory=self.inventory, type="box", parent=self.shelf)
        self.foreign = InventoryEntry.objects.create(name="Saw", inventory=self.other_inventory, type="article")

        self.client = APIClient()

    def as_user(self, user):
        self.client.force_authenticate(user=user)
        return self.client

    def make_collection(self, **kwargs):
        values = {"inventory": self.inventory, "name": "Power tools", "owner": self.owner}
        values.update(kwargs)
        return Collection.objects.create(**values)

    def url(self, collection, suffix=""):
        return f"/api/collections/{collection.uuid}/{suffix}"

    def after_loading(self, change):
        """Runs change() in every request right after it loaded the collection, like another request would."""
        original = CollectionViewSet.get_object

        def get_object_then_change(viewset):
            collection = original(viewset)
            change()
            return collection

        return mock.patch.object(CollectionViewSet, "get_object", get_object_then_change)

    def deleted_after_loading(self, collection):
        return self.after_loading(lambda: Collection.objects.filter(pk=collection.pk).delete())

    def assert_code(self, response, status, code):
        self.assertEqual(response.status_code, status, response.data)
        self.assertEqual(response.data["code"], code)


class CollectionCrudTests(CollectionTestCase):
    def test_create_makes_the_creator_owner_in_shared_mode(self):
        response = self.as_user(self.member).post(
            "/api/collections/", {"inventory": str(self.inventory.uuid), "name": "Camping"}, format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["owner"]["username"], "member")
        self.assertEqual(response.data["edit_mode"], "shared")
        self.assertEqual(response.data["entries"], [])
        self.assertTrue(response.data["permissions"]["is_owner"])

    def test_create_in_foreign_inventory_fails(self):
        response = self.as_user(self.member).post(
            "/api/collections/", {"inventory": str(self.other_inventory.uuid), "name": "Nope"}, format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Collection.objects.exists())

    def test_list_only_shows_inventories_of_the_user(self):
        self.make_collection()
        self.make_collection(inventory=self.other_inventory, name="Other")
        names = [c["name"] for c in self.as_user(self.member).get("/api/collections/").data]
        self.assertEqual(names, ["Power tools"])
        names = [c["name"] for c in self.as_user(self.owner).get(
            f"/api/collections/?inventory={self.other_inventory.uuid}").data]
        self.assertEqual(names, ["Other"])

    def test_stranger_gets_404(self):
        collection = self.make_collection()
        client = self.as_user(self.stranger)
        self.assertEqual(client.get(self.url(collection)).status_code, 404)
        self.assertEqual(client.patch(self.url(collection), {"name": "x"}, format="json").status_code, 404)

    def test_bad_inventory_param_is_400(self):
        self.assertEqual(self.as_user(self.owner).get("/api/collections/?inventory=nope").status_code, 400)

    def test_inventory_cannot_be_changed(self):
        collection = self.make_collection()
        self.as_user(self.owner).patch(
            self.url(collection), {"inventory": str(self.other_inventory.uuid)}, format="json",
        )
        collection.refresh_from_db()
        self.assertEqual(collection.inventory, self.inventory)

    def test_detail_lists_entries_with_location(self):
        collection = self.make_collection()
        CollectionEntry.objects.create(collection=collection, entry=self.drill)
        data = self.as_user(self.member).get(self.url(collection)).data
        self.assertEqual(data["entry_count"], 1)
        self.assertEqual(data["entries"][0]["name"], "Drill")
        self.assertEqual(data["entries"][0]["location"], ["Garage", "Rack"])

    def test_location_of_an_article_inside_an_article(self):
        bit = InventoryEntry.objects.create(name="Bit", inventory=self.inventory, type="article", parent=self.drill)
        loose = InventoryEntry.objects.create(name="Toolbelt", inventory=self.inventory, type="article")
        hammer = InventoryEntry.objects.create(name="Hammer", inventory=self.inventory, type="article", parent=loose)
        collection = self.make_collection()
        collection.entries.set([bit, hammer])
        entries = self.as_user(self.member).get(self.url(collection)).data["entries"]
        self.assertEqual({entry["name"]: entry["location"] for entry in entries}, {"Bit": ["Garage", "Rack"], "Hammer": []})

    def test_entry_moved_to_another_inventory_drops_out(self):
        collection = self.make_collection()
        CollectionEntry.objects.create(collection=collection, entry=self.drill)
        self.drill.inventory = self.other_inventory
        self.drill.parent = None
        self.drill.save()
        data = self.as_user(self.member).get(self.url(collection)).data
        self.assertEqual(data["entry_count"], 0)
        self.assertEqual(data["entries"], [])

    def test_entry_moved_away_and_back_stays_out(self):
        collection = self.make_collection()
        CollectionEntry.objects.create(collection=collection, entry=self.drill)
        client = self.as_user(self.owner)
        entry_url = f"/api/entries/{self.drill.uuid}/"
        moved = client.patch(entry_url, {"inventory": str(self.other_inventory.uuid), "parent": None}, format="json")
        self.assertEqual(moved.status_code, 200, moved.data)
        self.assertFalse(CollectionEntry.objects.filter(entry=self.drill).exists())
        back = client.patch(entry_url, {"inventory": str(self.inventory.uuid)}, format="json")
        self.assertEqual(back.status_code, 200, back.data)
        self.assertEqual(client.get(self.url(collection)).data["entries"], [])

    def test_saving_an_entry_keeps_its_collections(self):
        collection = self.make_collection()
        CollectionEntry.objects.create(collection=collection, entry=self.drill)
        self.drill.name = "Cordless drill"
        self.drill.save()
        self.drill.save(update_fields=("name",))
        self.assertEqual(self.as_user(self.member).get(self.url(collection)).data["entry_count"], 1)

    def test_entry_filter_marks_collections_with_the_entry(self):
        with_drill = self.make_collection(name="A")
        self.make_collection(name="B")
        self.make_collection(inventory=self.other_inventory, name="Other")
        CollectionEntry.objects.create(collection=with_drill, entry=self.drill)
        data = self.as_user(self.owner).get(f"/api/collections/?entry={self.drill.uuid}").data
        self.assertEqual([(c["name"], c["has_entry"]) for c in data], [("A", True), ("B", False)])
        self.assertEqual(self.as_user(self.stranger).get(f"/api/collections/?entry={self.drill.uuid}").data, [])


class CollectionPermissionTests(CollectionTestCase):
    def test_shared_mode_lets_members_edit(self):
        collection = self.make_collection()
        client = self.as_user(self.member)
        response = client.patch(self.url(collection), {"name": "Tools", "description": "All of them"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(client.post(self.url(collection, "entries/"), {"entries": [str(self.drill.uuid)]},
                                     format="json").status_code, 200)
        self.assertEqual(client.delete(self.url(collection, f"entries/{self.drill.uuid}/")).status_code, 204)

    def test_owner_mode_blocks_members(self):
        collection = self.make_collection(edit_mode=EditMode.OWNER)
        client = self.as_user(self.member)
        self.assert_code(client.patch(self.url(collection), {"name": "x"}, format="json"), 403, "collection_read_only")
        self.assert_code(client.post(self.url(collection, "entries/"), {"entries": [str(self.drill.uuid)]},
                                     format="json"), 403, "collection_read_only")
        self.assertFalse(client.get(self.url(collection)).data["permissions"]["can_edit"])
        self.assertEqual(self.as_user(self.owner).patch(self.url(collection), {"name": "y"}, format="json").status_code, 200)

    def test_only_owner_changes_mode_deletes_and_transfers(self):
        collection = self.make_collection()
        client = self.as_user(self.member)
        self.assert_code(client.patch(self.url(collection), {"edit_mode": "owner"}, format="json"), 403,
                         "collection_owner_only")
        self.assert_code(client.delete(self.url(collection)), 403, "collection_owner_only")
        self.assert_code(client.post(self.url(collection, "transfer/"), {"owner": str(self.member.uuid)},
                                     format="json"), 403, "collection_owner_only")
        # Sending the current mode along with other fields is fine.
        self.assertEqual(client.patch(self.url(collection), {"edit_mode": "shared", "name": "z"},
                                      format="json").status_code, 200)

    def test_transfer_to_member(self):
        collection = self.make_collection()
        response = self.as_user(self.owner).post(self.url(collection, "transfer/"), {"owner": str(self.member.uuid)},
                                                 format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["owner"]["username"], "member")
        self.assertFalse(response.data["permissions"]["is_owner"])

    def test_transfer_to_non_member_fails(self):
        collection = self.make_collection()
        response = self.as_user(self.owner).post(self.url(collection, "transfer/"), {"owner": str(self.stranger.uuid)},
                                                 format="json")
        self.assert_code(response, 400, "collection_owner_not_member")

    def test_owner_who_left_counts_as_no_owner(self):
        collection = self.make_collection(edit_mode=EditMode.OWNER)
        self.inventory.users.remove(self.owner)
        client = self.as_user(self.member)
        data = client.get(self.url(collection)).data
        self.assertIsNone(data["owner"])
        self.assertTrue(data["permissions"]["can_take_over"])
        self.assert_code(client.patch(self.url(collection), {"name": "x"}, format="json"), 403, "collection_read_only")

        response = client.post(self.url(collection, "take-over/"))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["owner"]["username"], "member")
        self.assertEqual(client.patch(self.url(collection), {"name": "x"}, format="json").status_code, 200)

    def test_deleted_owner_shared_collection_keeps_working(self):
        collection = self.make_collection()
        self.owner.delete()
        client = self.as_user(self.member)
        self.assertEqual(client.patch(self.url(collection), {"name": "x"}, format="json").status_code, 200)
        self.assert_code(client.delete(self.url(collection)), 403, "collection_owner_only")

    def test_take_over_with_owner_fails(self):
        collection = self.make_collection()
        self.assert_code(self.as_user(self.member).post(self.url(collection, "take-over/")), 409,
                         "collection_has_owner")

    def test_owner_deletes(self):
        collection = self.make_collection()
        self.assertEqual(self.as_user(self.owner).delete(self.url(collection)).status_code, 204)
        self.assertFalse(Collection.objects.exists())


class CollectionEntryTests(CollectionTestCase):
    def add(self, collection, *entries):
        return self.as_user(self.owner).post(
            self.url(collection, "entries/"), {"entries": [str(e.uuid) for e in entries]}, format="json",
        )

    def test_add_articles_and_boxes_twice_is_fine(self):
        collection = self.make_collection()
        self.assertEqual(self.add(collection, self.drill, self.box).status_code, 200)
        response = self.add(collection, self.drill)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["entry_count"], 2)
        self.assertEqual(CollectionEntry.objects.get(entry=self.drill).added_by, self.owner)

    def test_places_are_refused(self):
        self.assert_code(self.add(self.make_collection(), self.shelf), 400, "collection_entry_type")

    def test_entries_of_another_inventory_are_refused(self):
        self.assert_code(self.add(self.make_collection(), self.foreign), 400, "collection_entry_wrong_inventory")
        self.assertFalse(CollectionEntry.objects.exists())

    def test_inaccessible_entries_are_refused(self):
        collection = self.make_collection()
        response = self.as_user(self.member).post(
            self.url(collection, "entries/"), {"entries": [str(self.foreign.uuid)]}, format="json",
        )
        self.assert_code(response, 400, "collection_entry_not_found")

    def test_remove_missing_entry_is_404(self):
        collection = self.make_collection()
        response = self.as_user(self.owner).delete(self.url(collection, f"entries/{self.drill.uuid}/"))
        self.assertEqual(response.status_code, 404)


class CollectionCoverTests(CollectionTestCase):
    def setUp(self):
        super().setUp()
        self.media = tempfile.mkdtemp()
        self.override = override_settings(MEDIA_ROOT=self.media)
        self.override.enable()

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.media, ignore_errors=True)
        super().tearDown()

    def test_upload_read_replace_and_remove(self):
        collection = self.make_collection()
        client = self.as_user(self.member)
        response = client.put(self.url(collection, "cover/"), {"cover": png_file()}, format="multipart")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data["cover"].startswith(f"/api/collections/{collection.uuid}/cover/"))
        collection.refresh_from_db()
        first = collection.cover.name

        image = client.get(self.url(collection, "cover/"))
        self.assertEqual(image.status_code, 200)
        self.assertEqual(self.as_user(self.stranger).get(self.url(collection, "cover/")).status_code, 404)
        # The core media view doesn't hand out covers.
        self.assertEqual(self.as_user(self.member).get(f"/media/{first}").status_code, 404)

        client = self.as_user(self.member)
        client.put(self.url(collection, "cover/"), {"cover": png_file("b.png")}, format="multipart")
        collection.refresh_from_db()
        self.assertNotEqual(collection.cover.name, first)
        self.assertFalse(collection.cover.storage.exists(first))

        response = client.delete(self.url(collection, "cover/"))
        self.assertIsNone(response.data["cover"])
        self.assertEqual(client.get(self.url(collection, "cover/")).status_code, 404)

    def test_address_changes_with_the_cover_only(self):
        collection = self.make_collection()
        client = self.as_user(self.owner)
        addresses = []
        # At the same moment, so the time says nothing about which cover it is.
        with mock.patch("django.utils.timezone.now", return_value=collection.updated_at):
            for _ in range(2):
                response = client.put(self.url(collection, "cover/"), {"cover": png_file()}, format="multipart")
                addresses.append(response.data["cover"])
        self.assertNotEqual(*addresses)
        self.assertEqual(client.get(addresses[1]).status_code, 200)
        renamed = client.patch(self.url(collection), {"name": "Hand tools"}, format="json")
        self.assertEqual(renamed.data["cover"], addresses[1])

    def test_head_request_leaves_the_cover(self):
        collection = self.make_collection()
        client = self.as_user(self.member)
        client.put(self.url(collection, "cover/"), {"cover": png_file()}, format="multipart")
        self.assertEqual(client.head(self.url(collection, "cover/")).status_code, 200)
        collection.refresh_from_db()
        self.assertTrue(collection.cover)
        self.assertTrue(collection.cover.storage.exists(collection.cover.name))
        client.delete(self.url(collection, "cover/"))
        self.assertEqual(client.head(self.url(collection, "cover/")).status_code, 404)

    def test_data_appended_to_a_cover_is_not_stored(self):
        collection = self.make_collection()
        padded = SimpleUploadedFile("cover.png", png_file().read() + b"appended data", content_type="image/png")
        response = self.as_user(self.member).put(self.url(collection, "cover/"), {"cover": padded}, format="multipart")
        self.assertEqual(response.status_code, 200, response.data)
        collection.refresh_from_db()
        with collection.cover.open("rb") as stored:
            content = stored.read()
        self.assertNotIn(b"appended data", content)
        with Image.open(io.BytesIO(content)) as image:
            self.assertEqual(image.format, "PNG")

    def test_cover_metadata_is_not_stored(self):
        collection = self.make_collection()
        buffer = io.BytesIO()
        exif = Image.Exif()
        exif[0x010E] = "taken at home"
        Image.new("RGB", (4, 4), "red").save(buffer, format="JPEG", exif=exif)
        self.assertIn(b"taken at home", buffer.getvalue())
        photo = SimpleUploadedFile("cover.jpg", buffer.getvalue(), content_type="image/jpeg")
        response = self.as_user(self.member).put(self.url(collection, "cover/"), {"cover": photo}, format="multipart")
        self.assertEqual(response.status_code, 200, response.data)
        collection.refresh_from_db()
        with collection.cover.open("rb") as stored:
            self.assertNotIn(b"taken at home", stored.read())

    def test_truncated_cover_is_refused(self):
        collection = self.make_collection()
        buffer = io.BytesIO()
        Image.effect_noise((64, 64), 60).convert("RGB").save(buffer, format="JPEG")
        half = SimpleUploadedFile("cover.jpg", buffer.getvalue()[: len(buffer.getvalue()) // 2], content_type="image/jpeg")
        response = self.as_user(self.member).put(self.url(collection, "cover/"), {"cover": half}, format="multipart")
        self.assertEqual(response.status_code, 400, response.data)
        collection.refresh_from_db()
        self.assertFalse(collection.cover)

    def test_non_image_is_refused(self):
        collection = self.make_collection()
        bad = SimpleUploadedFile("cover.png", b"not an image", content_type="image/png")
        response = self.as_user(self.owner).put(self.url(collection, "cover/"), {"cover": bad}, format="multipart")
        self.assertEqual(response.status_code, 400)

    def test_gif_cover_is_refused(self):
        collection = self.make_collection()
        buffer = io.BytesIO()
        Image.new("RGB", (4, 4), "red").save(buffer, format="GIF")
        gif = SimpleUploadedFile("cover.gif", buffer.getvalue(), content_type="image/gif")
        response = self.as_user(self.owner).put(self.url(collection, "cover/"), {"cover": gif}, format="multipart")
        self.assertEqual(response.status_code, 400)
        collection.refresh_from_db()
        self.assertFalse(collection.cover)

    def test_png_with_wrong_content_is_refused(self):
        collection = self.make_collection()
        buffer = io.BytesIO()
        Image.new("RGB", (4, 4), "red").save(buffer, format="GIF")
        disguised = SimpleUploadedFile("cover.png", buffer.getvalue(), content_type="image/png")
        response = self.as_user(self.owner).put(self.url(collection, "cover/"), {"cover": disguised},
                                                format="multipart")
        self.assertEqual(response.status_code, 400)

    @override_settings(MAX_FILE_SIZE=10)
    def test_oversized_cover_is_refused(self):
        collection = self.make_collection()
        response = self.as_user(self.owner).put(self.url(collection, "cover/"), {"cover": png_file()},
                                                format="multipart")
        self.assertEqual(response.status_code, 400)
        collection.refresh_from_db()
        self.assertFalse(collection.cover)

    def test_cover_needs_edit_rights(self):
        collection = self.make_collection(edit_mode=EditMode.OWNER)
        response = self.as_user(self.member).put(self.url(collection, "cover/"), {"cover": png_file()},
                                                 format="multipart")
        self.assert_code(response, 403, "collection_read_only")


class CollectionModuleTests(CollectionTestCase):
    def test_disabled_module_is_404(self):
        settings = InstanceSettings.get_solo()
        settings.enabled_modules = []
        settings.save()
        self.assertEqual(self.as_user(self.owner).get("/api/collections/").status_code, 404)



class CollectionTakeOverRaceTests(CollectionTestCase):
    def test_take_over_loses_against_an_earlier_one(self):
        collection = self.make_collection()
        self.inventory.users.remove(self.owner)
        third = CustomUser.objects.create_user(username="third", password=CREDENTIAL)
        self.inventory.users.add(third)
        with self.after_loading(lambda: Collection.objects.filter(pk=collection.pk).update(owner=third)):
            response = self.as_user(self.member).post(self.url(collection, "take-over/"))
        self.assert_code(response, 409, "collection_has_owner")
        collection.refresh_from_db()
        self.assertEqual(collection.owner, third)


    def test_take_over_loses_against_an_owner_who_comes_back(self):
        collection = self.make_collection()
        self.inventory.users.remove(self.owner)
        with self.after_loading(lambda: self.inventory.users.add(self.owner)):
            response = self.as_user(self.member).post(self.url(collection, "take-over/"))
        self.assert_code(response, 409, "collection_has_owner")
        collection.refresh_from_db()
        self.assertEqual(collection.owner, self.owner)


class CollectionStaleSaveTests(CollectionTestCase):
    """A request writes only what it changes, so it can't undo a change made after it loaded the collection."""

    def setUp(self):
        super().setUp()
        self.media = tempfile.mkdtemp()
        self.override = override_settings(MEDIA_ROOT=self.media)
        self.override.enable()

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.media, ignore_errors=True)
        super().tearDown()

    def passed_on_after_loading(self, collection):
        return self.after_loading(lambda: Collection.objects.filter(pk=collection.pk).update(
            owner=self.member, edit_mode=EditMode.OWNER,
        ))

    def assert_still_passed_on(self, collection):
        collection.refresh_from_db()
        self.assertEqual(collection.owner, self.member)
        self.assertEqual(collection.edit_mode, EditMode.OWNER)

    def test_rename_keeps_a_change_of_owner_made_meanwhile(self):
        collection = self.make_collection()
        with self.passed_on_after_loading(collection):
            response = self.as_user(self.owner).patch(self.url(collection), {"name": "Hand tools"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assert_still_passed_on(collection)
        self.assertEqual(collection.name, "Hand tools")

    def test_sending_the_loaded_mode_keeps_a_change_of_mode_made_meanwhile(self):
        collection = self.make_collection()
        with self.after_loading(lambda: Collection.objects.filter(pk=collection.pk).update(edit_mode=EditMode.OWNER)):
            response = self.as_user(self.member).patch(
                self.url(collection), {"name": "Hand tools", "edit_mode": EditMode.SHARED}, format="json",
            )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["edit_mode"], EditMode.OWNER)
        collection.refresh_from_db()
        self.assertEqual((collection.name, collection.edit_mode), ("Hand tools", EditMode.OWNER))

    def test_cover_upload_keeps_a_change_of_owner_made_meanwhile(self):
        collection = self.make_collection()
        with self.passed_on_after_loading(collection):
            response = self.as_user(self.owner).put(self.url(collection, "cover/"), {"cover": png_file()},
                                                    format="multipart")
        self.assertEqual(response.status_code, 200, response.data)
        self.assert_still_passed_on(collection)
        self.assertTrue(collection.cover)

    def test_rename_of_a_collection_deleted_meanwhile_is_404(self):
        collection = self.make_collection()
        with self.deleted_after_loading(collection):
            response = self.as_user(self.member).patch(self.url(collection), {"name": "Hand tools"}, format="json")
        self.assertEqual(response.status_code, 404, response.data)
        self.assertFalse(Collection.objects.filter(pk=collection.pk).exists())

    def test_cover_for_a_collection_deleted_meanwhile_leaves_no_file(self):
        collection = self.make_collection()
        with self.deleted_after_loading(collection):
            response = self.as_user(self.owner).put(self.url(collection, "cover/"), {"cover": png_file()},
                                                    format="multipart")
        self.assertEqual(response.status_code, 404, response.data)
        self.assertEqual([name for _, _, names in os.walk(self.media) for name in names], [])

    def test_writes_to_a_collection_deleted_meanwhile_are_404(self):
        client = self.as_user(self.owner)
        requests = {
            "cover": lambda url: client.delete(url("cover/")),
            "add": lambda url: client.post(url("entries/"), {"entries": [str(self.box.pk)]}, format="json"),
            "remove": lambda url: client.delete(url(f"entries/{self.drill.pk}/")),
            "transfer": lambda url: client.post(url("transfer/"), {"owner": str(self.member.uuid)}, format="json"),
        }
        for name, send in requests.items():
            with self.subTest(name):
                collection = self.make_collection()
                collection.entries.set([self.drill])
                client.put(self.url(collection, "cover/"), {"cover": png_file()}, format="multipart")
                with self.deleted_after_loading(collection):
                    response = send(lambda suffix, collection=collection: self.url(collection, suffix))
                self.assertEqual(response.status_code, 404, response.data)
        self.assertFalse(CollectionEntry.objects.exists())

    def test_collection_deleted_while_an_entry_is_removed_is_404(self):
        collection = self.make_collection()
        collection.entries.set([self.drill])

        def delete(sender, instance, **kwargs):
            Collection.objects.filter(pk=instance.pk).delete()

        # Between the removal of the entry and the write to the collection.
        pre_save.connect(delete, sender=Collection)
        self.addCleanup(pre_save.disconnect, delete, sender=Collection)
        response = self.as_user(self.owner).delete(self.url(collection, f"entries/{self.drill.pk}/"))
        self.assertEqual(response.status_code, 404, response.data)

    def test_collection_deleted_before_the_answer_is_404(self):
        collection = self.make_collection()

        def delete(sender, instance, **kwargs):
            Collection.objects.filter(pk=instance.pk).delete()

        post_save.connect(delete, sender=Collection)
        self.addCleanup(post_save.disconnect, delete, sender=Collection)
        response = self.as_user(self.owner).patch(self.url(collection), {"name": "Hand tools"}, format="json")
        self.assertEqual(response.status_code, 404, response.data)

    def test_edit_moves_updated_at(self):
        collection = self.make_collection()
        before = collection.updated_at
        self.as_user(self.owner).patch(self.url(collection), {"description": "Everything with a plug"}, format="json")
        collection.refresh_from_db()
        self.assertEqual(collection.description, "Everything with a plug")
        self.assertGreater(collection.updated_at, before)
