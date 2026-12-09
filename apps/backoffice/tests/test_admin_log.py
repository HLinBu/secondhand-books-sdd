from django.contrib.contenttypes.models import ContentType
from django.test import TestCase

from apps.accounts.tests.factories import make_admin, make_user
from apps.backoffice.models import AdminLog
from apps.backoffice.services import record_admin_action


class AdminLogTests(TestCase):
    """P-05、FR-030：後台操作紀錄只能新增，不能修改或刪除。"""

    def setUp(self):
        self.admin = make_admin(email="admin@example.com")
        self.target = make_user()

    def test_record_admin_action_creates_log(self):
        log = record_admin_action(self.admin, self.target, "停權使用者")
        self.assertEqual(AdminLog.objects.count(), 1)
        self.assertEqual(log.actor, self.admin)
        self.assertEqual(log.content, "停權使用者")
        self.assertIsNotNone(log.created_at)

    def test_existing_log_cannot_be_modified(self):
        log = record_admin_action(self.admin, self.target, "原內容")
        log.content = "竄改"
        with self.assertRaises(PermissionError):
            log.save()
        self.assertEqual(AdminLog.objects.get(pk=log.pk).content, "原內容")

    def test_existing_log_cannot_be_deleted(self):
        log = record_admin_action(self.admin, self.target, "內容")
        with self.assertRaises(PermissionError):
            log.delete()
        self.assertEqual(AdminLog.objects.count(), 1)

    def test_bulk_update_and_delete_are_blocked(self):
        record_admin_action(self.admin, self.target, "內容")
        with self.assertRaises(PermissionError):
            AdminLog.objects.all().delete()
        with self.assertRaises(PermissionError):
            AdminLog.objects.all().update(content="竄改")
        self.assertEqual(AdminLog.objects.get().content, "內容")


class AdminLogSnapshotTests(TestCase):
    """HW5 design review #2：紀錄不依賴操作者與對象還存在。"""

    def test_deleting_admin_keeps_log_with_actor_snapshot(self):
        admin = make_admin(email="a@example.com")
        log = record_admin_action(admin, make_user(), "停權使用者")
        admin.delete()  # 修改前 actor 是 PROTECT，這裡會丟出 ProtectedError
        log.refresh_from_db()
        self.assertIsNone(log.actor)
        self.assertEqual(log.actor_label, "a@example.com")
        self.assertEqual(log.content, "停權使用者")

    def test_target_is_stored_as_type_id_and_label(self):
        admin = make_admin()
        target = make_user()
        log = record_admin_action(admin, target, "停權使用者")
        self.assertEqual(log.target_type, ContentType.objects.get_for_model(target))
        self.assertEqual(log.target_id, target.pk)
        self.assertEqual(log.target_label, f"使用者 #{target.pk}")

    def test_target_label_does_not_copy_personal_data(self):
        target = make_user(email="private@example.com", nickname="不該出現的暱稱")
        log = record_admin_action(make_admin(), target, "停權使用者")
        self.assertNotIn("private@example.com", log.target_label)
        self.assertNotIn("不該出現的暱稱", log.target_label)

    def test_logs_can_be_queried_by_target_object(self):
        admin = make_admin()
        first, second = make_user(), make_user()
        record_admin_action(admin, first, "停權使用者")
        record_admin_action(admin, first, "執行刪除帳號申請")
        record_admin_action(admin, second, "停權使用者")
        self.assertEqual(AdminLog.objects.for_target(first).count(), 2)
        self.assertEqual(AdminLog.objects.for_target(second).count(), 1)

    def test_log_survives_deletion_of_target(self):
        admin = make_admin()
        target = make_user()
        target_pk = target.pk
        log = record_admin_action(admin, target, "執行刪除帳號申請")
        target.delete()
        log.refresh_from_db()
        self.assertEqual(log.target_id, target_pk)
        self.assertEqual(log.target_label, f"使用者 #{target_pk}")
