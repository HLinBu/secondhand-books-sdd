from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase

User = get_user_model()

ADMIN_LOG_WRITE_PERMISSIONS = [
    "backoffice.add_adminlog",
    "backoffice.change_adminlog",
    "backoffice.delete_adminlog",
]


class RoleIsSingleSourceOfTruthTests(TestCase):
    """AI-10：後台權限只由 role 決定，不另外存一份（HW5 design review #1）。

    用 QuerySet.update() 改角色不會呼叫 save()，所以任何「存起來的副本」都會過期。
    """

    def test_role_change_via_queryset_update_still_controls_admin_access(self):
        user = User.objects.create_user(email="m@example.com", password="Test-pass-123")
        User.objects.filter(pk=user.pk).update(role=User.Role.ADMIN)
        user = User.objects.get(pk=user.pk)
        self.assertTrue(user.is_staff)

    def test_demotion_via_queryset_update_revokes_admin_access(self):
        admin = User.objects.create_superuser(email="a@example.com", password="Test-pass-123")
        User.objects.filter(pk=admin.pk).update(role=User.Role.MEMBER)
        admin = User.objects.get(pk=admin.pk)
        self.assertFalse(admin.is_staff)
        self.assertFalse(admin.has_perm("accounts.change_user"))

    def test_member_has_no_admin_access(self):
        member = User.objects.create_user(email="m@example.com", password="Test-pass-123")
        self.assertFalse(member.is_staff)
        self.assertFalse(member.has_perm("accounts.view_user"))
        self.assertFalse(member.has_module_perms("accounts"))


class AdminRolePermissionTests(TestCase):
    """管理員不是 superuser：權限由權限系統決定，AdminLog 因此保持唯讀（P-05、FR-030）。"""

    def setUp(self):
        self.admin = User.objects.create_superuser(email="a@example.com", password="Test-pass-123")

    def test_admin_is_not_superuser(self):
        self.assertFalse(self.admin.is_superuser)

    def test_admin_cannot_change_admin_log(self):
        for permission in ADMIN_LOG_WRITE_PERMISSIONS:
            with self.subTest(permission=permission):
                self.assertFalse(self.admin.has_perm(permission))

    def test_admin_can_view_admin_log(self):
        self.assertTrue(self.admin.has_perm("backoffice.view_adminlog"))
        self.assertTrue(self.admin.has_module_perms("backoffice"))

    def test_admin_can_manage_users(self):
        self.assertTrue(self.admin.is_staff)
        self.assertTrue(self.admin.has_perm("accounts.change_user"))

    def test_suspended_admin_has_no_permissions(self):
        User.objects.filter(pk=self.admin.pk).update(is_active=False)
        admin = User.objects.get(pk=self.admin.pk)
        self.assertFalse(admin.has_perm("accounts.change_user"))


class AdminSiteAccessTests(TestCase):
    """後台入口實際依 role 放行（Django admin 讀取 is_staff）。"""

    def test_admin_role_can_open_admin_site(self):
        admin = User.objects.create_superuser(email="a@example.com", password="Test-pass-123")
        self.client.force_login(admin)
        self.assertEqual(self.client.get("/admin/").status_code, 200)

    def test_member_is_redirected_away_from_admin_site(self):
        member = User.objects.create_user(email="m@example.com", password="Test-pass-123")
        self.client.force_login(member)
        response = self.client.get("/admin/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response["Location"])

    def test_createsuperuser_command_creates_admin_role(self):
        call_command("createsuperuser", interactive=False, email="root@example.com", verbosity=0)
        self.assertEqual(User.objects.get(email="root@example.com").role, User.Role.ADMIN)
