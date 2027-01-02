from datetime import time
from io import StringIO
from unittest.mock import Mock, patch

from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from account_auth.models import CustomUser, Notification
from inventory.models import Inventory
from inventory.jobs.date_field_sync import sync_all_date_field_notifications, sync_date_field_notifications
from inventory.jobs.low_stock_sync import sync_all_low_stock_notifications, sync_low_stock_notifications
from inventory.models import ArticleFieldValue, CategoryField, InventoryEntry
from openinvento.daily_scheduler import DailyScheduler
from openinvento.jobs.update_check import check_for_updates
from openinvento.management.commands.run_daily_scheduler import Command
from openinvento.settings_utils import _host_from_url, _normalize_scan_base_url
from third_party_providers.models import ThirdPartyProvider
from third_party_providers.services import get_inventory_provider_api_key


class LowStockNotificationTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(username="stock-user")
        self.inventory = Inventory.objects.create(name="Workshop")
        self.inventory.users.add(self.user)

    def make_article(self, name="Drill", quantity=1, minimum=2, *, tracked=True):
        article = InventoryEntry.objects.create(
            inventory=self.inventory, name=name, type="article", quantity=quantity,
            stock_tracking=tracked,
        )
        field = CategoryField.objects.get(inventory=self.inventory, category=None, key="minimum_quantity")
        article.field_values.create(field=field, value=minimum)
        return article

    def test_creates_and_updates_low_stock_notifications_then_removes_stale_ones(self):
        article = self.make_article()
        sync_low_stock_notifications(self.user)
        notification = Notification.objects.get(user=self.user, kind="low_stock")
        self.assertEqual(notification.title, "Low stock: Drill")
        self.assertEqual(notification.metadata["minimum_quantity"], 2)

        article.quantity = 0
        article.save(update_fields=["quantity"])
        sync_low_stock_notifications(self.user)
        notification.refresh_from_db()
        self.assertEqual(notification.message, "Workshop: 0 left (minimum 2)")
        self.assertEqual(Notification.objects.filter(user=self.user, kind="low_stock").count(), 1)

        article.quantity = 3
        article.save(update_fields=["quantity"])
        sync_low_stock_notifications(self.user)
        self.assertFalse(Notification.objects.filter(pk=notification.pk).exists())

    def test_ignores_invalid_minimum_untracked_and_above_minimum_stock(self):
        untracked = self.make_article("Untracked", tracked=False)
        above = self.make_article("Above", quantity=5)
        invalid = self.make_article("Invalid")
        invalid.field_values.update(value="unknown")

        sync_low_stock_notifications(self.user)

        self.assertFalse(Notification.objects.filter(user=self.user, kind="low_stock").exists())

    def test_removes_stale_low_stock_records_and_preserves_other_notification_kinds(self):
        stale = Notification.objects.create(user=self.user, kind="low_stock", title="Old", source_key="low-stock:article:gone")
        unrelated = Notification.objects.create(user=self.user, kind="info", title="Keep", source_key="low-stock:article:other")
        sync_low_stock_notifications(self.user)
        self.assertFalse(Notification.objects.filter(pk=stale.pk).exists())
        self.assertTrue(Notification.objects.filter(pk=unrelated.pk).exists())

    def test_instance_admin_checks_all_inventories(self):
        admin = CustomUser.objects.create_superuser(username="stock-admin", password="password")
        self.make_article()
        sync_low_stock_notifications(admin)
        self.assertTrue(Notification.objects.filter(user=admin, kind="low_stock").exists())

    def test_bulk_sync_visits_each_user(self):
        with patch("inventory.jobs.low_stock_sync.sync_low_stock_notifications") as sync:
            sync_all_low_stock_notifications()
        self.assertEqual(sync.call_count, CustomUser.objects.count())


class DateNotificationJobTests(TestCase):
    def test_bulk_sync_visits_each_user(self):
        CustomUser.objects.create_user(username="date-sync-user")
        with patch("inventory.jobs.date_field_sync.sync_date_field_notifications") as sync:
            sync_all_date_field_notifications()
        self.assertEqual(sync.call_count, CustomUser.objects.count())

    def test_instance_admin_checks_all_inventories(self):
        admin = CustomUser.objects.create_superuser(username="date-admin", password="password")
        inventory = Inventory.objects.create(name="Outside member inventory")
        article = InventoryEntry.objects.create(inventory=inventory, name="Milk", type="article")
        field = CategoryField.objects.create(inventory=inventory, label="Expiry", key="expiry", field_type="date")
        ArticleFieldValue.objects.create(entry=article, field=field, value=timezone.localdate().isoformat(), notify_on_date=True)

        sync_date_field_notifications(admin)

        self.assertTrue(Notification.objects.filter(user=admin, kind="date_reminder").exists())


class SchedulerCommandTests(SimpleTestCase):
    def test_parse_schedule_time_defaults_and_parses_configured_value(self):
        command = Command()
        command.stdout = StringIO()
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(command.parse_schedule_time("JOB_TIME"), time(0, 0))
        with patch.dict("os.environ", {"JOB_TIME": "23:45"}):
            self.assertEqual(command.parse_schedule_time("JOB_TIME"), time(23, 45))

    def test_invalid_schedule_time_raises_command_error(self):
        with patch.dict("os.environ", {"JOB_TIME": "25:00"}):
            with self.assertRaisesRegex(CommandError, "JOB_TIME must use 24-hour HH:MM format"):
                Command().parse_schedule_time("JOB_TIME")

    @override_settings()
    def test_handle_registers_configured_jobs_and_runs_scheduler(self):
        command = Command()
        command.stdout = StringIO()
        scheduler = Mock()
        scheduler.jobs = []
        scheduler.register_daily_job.side_effect = lambda name, job, run_at: scheduler.jobs.append(
            {"name": name, "run_at": run_at}
        )
        with (
            patch("openinvento.management.commands.run_daily_scheduler.DailyScheduler", return_value=scheduler),
            patch.dict("os.environ", {
                "DATE_FIELD_NOTIFICATION_TIME": "01:00",
                "LOW_STOCK_NOTIFICATION_TIME": "02:00",
                "ENABLE_UPDATE_CHECKER": "off",
            }, clear=True),
        ):
            command.handle()
        self.assertEqual(scheduler.register_daily_job.call_count, 2)
        scheduler.run_forever.assert_called_once_with()
        self.assertIn("date field notifications at 01:00", command.stdout.getvalue())
        self.assertIn("low stock notifications at 02:00", command.stdout.getvalue())

    def test_handle_includes_update_check_for_truthy_flag(self):
        scheduler = Mock(jobs=[])
        command = Command()
        command.stdout = StringIO()
        with (
            patch("openinvento.management.commands.run_daily_scheduler.DailyScheduler", return_value=scheduler),
            patch.dict("os.environ", {"ENABLE_UPDATE_CHECKER": "yes"}, clear=True),
        ):
            command.handle()
        self.assertEqual(scheduler.register_daily_job.call_count, 3)
        self.assertEqual(scheduler.register_daily_job.call_args_list[-1].args[0], "OpenInvento update check")

    def test_invalid_environment_time_stops_command(self):
        with patch.dict("os.environ", {"DATE_FIELD_NOTIFICATION_TIME": "tomorrow"}, clear=True):
            with self.assertRaises(CommandError):
                Command().handle()


class SmallServiceTests(TestCase):
    def test_provider_lookup_selects_latest_matching_provider_or_none(self):
        inventory = Inventory.objects.create(name="Provider inventory")
        old = ThirdPartyProvider.objects.create(inventory=inventory, provider="openai", type="llm", name="OpenAI", api_key="old")
        newer = ThirdPartyProvider.objects.create(inventory=inventory, provider="openai", type="llm", name="OpenAI 2", api_key="new")
        ThirdPartyProvider.objects.filter(pk=newer.pk).update(updated_at="2030-01-01T00:00:00Z")
        self.assertEqual(get_inventory_provider_api_key(inventory.uuid, provider="openai", provider_type="llm"), ("openai", "new"))
        self.assertEqual(get_inventory_provider_api_key(inventory.uuid, provider_type="missing"), (None, None))
        self.assertNotEqual(old.api_key, newer.api_key)

    def test_update_check_delegates_to_notification_service(self):
        with patch("openinvento.jobs.update_check.create_update_notifications") as create:
            check_for_updates()
        create.assert_called_once_with()

    def test_url_helpers_normalize_hosts_and_reject_scan_paths(self):
        self.assertEqual(_host_from_url("https://[2001:db8::1]:8000"), "[2001:db8::1]")
        self.assertEqual(_normalize_scan_base_url("example.test/"), "http://example.test")
        with self.assertRaisesRegex(ValueError, "remove the user name and password"):
            _normalize_scan_base_url("https://user:secret@example.test")
        with self.assertRaisesRegex(ValueError, "without a path"):
            _normalize_scan_base_url("https://example.test/path")
