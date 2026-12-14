"""Part C: user management, roles and settings."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from library.exceptions import UserManagementError
from library.services import UserService

from .helpers import make_user

User = get_user_model()
STRONG = "Library-Pass-2026"


def make_admin(username="admin", password=STRONG):
    return User.objects.create_superuser(username=username, password=password, email=f"{username}@example.com")


class PermissionTests(TestCase):
    def test_librarian_gets_403_on_every_user_page(self):
        librarian = make_user()
        other = make_admin()
        self.client.force_login(librarian)
        for name, args in [("user_list", []), ("user_create", []), ("user_edit", [other.pk]),
                           ("user_password", [other.pk])]:
            response = self.client.get(reverse(name, args=args))
            self.assertEqual(response.status_code, 403, name)
            self.assertContains(response, "Access denied", status_code=403)
        response = self.client.post(reverse("user_toggle", args=[other.pk]))
        self.assertEqual(response.status_code, 403)
        other.refresh_from_db()
        self.assertTrue(other.is_active)

    def test_librarian_does_not_see_user_management_link(self):
        self.client.force_login(make_user())
        response = self.client.get(reverse("book_list"))
        self.assertNotContains(response, reverse("user_list"))

    def test_admin_sees_user_pages(self):
        admin = make_admin()
        self.client.force_login(admin)
        response = self.client.get(reverse("user_list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "admin")
        for name, args in [("user_create", []), ("user_edit", [admin.pk]), ("user_password", [admin.pk])]:
            self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 200, name)


class AdminUserViewTests(TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.client.force_login(self.admin)

    def test_admin_creates_librarian_with_hashed_password(self):
        response = self.client.post(reverse("user_create"), {
            "username": "newlib", "first_name": "New", "last_name": "Librarian", "email": "new@example.com",
            "role": "librarian", "password1": STRONG, "password2": STRONG,
        })
        self.assertRedirects(response, reverse("user_list"))
        user = User.objects.get(username="newlib")
        self.assertFalse(user.is_superuser)
        self.assertTrue(user.is_active)
        self.assertNotEqual(user.password, STRONG)
        self.assertTrue(user.check_password(STRONG))
        self.client.logout()
        self.assertTrue(self.client.login(username="newlib", password=STRONG))

    def test_admin_creates_administrator(self):
        self.client.post(reverse("user_create"), {
            "username": "boss", "role": "admin", "password1": STRONG, "password2": STRONG,
        })
        user = User.objects.get(username="boss")
        self.assertTrue(user.is_superuser and user.is_staff)

    def test_duplicate_username_and_weak_password_are_rejected(self):
        make_user(username="taken")
        response = self.client.post(reverse("user_create"), {
            "username": "TAKEN", "role": "librarian", "password1": STRONG, "password2": STRONG,
        })
        self.assertContains(response, "already taken")
        response = self.client.post(reverse("user_create"), {
            "username": "weak", "role": "librarian", "password1": "12345", "password2": "12345",
        })
        self.assertContains(response, "too short")
        response = self.client.post(reverse("user_create"), {
            "username": "typo", "role": "librarian", "password1": STRONG, "password2": STRONG + "x",
        })
        self.assertContains(response, "do not match")
        self.assertFalse(User.objects.filter(username__in=["weak", "typo"]).exists())

    def test_admin_cannot_demote_or_deactivate_self(self):
        response = self.client.post(reverse("user_edit", args=[self.admin.pk]), {
            "first_name": "", "last_name": "", "email": "", "role": "librarian", "is_active": "on",
        })
        self.assertContains(response, "cannot remove your own administrator access")
        response = self.client.post(reverse("user_edit", args=[self.admin.pk]), {
            "first_name": "", "last_name": "", "email": "", "role": "admin",
        })
        self.assertContains(response, "cannot remove your own administrator access")
        response = self.client.post(reverse("user_toggle", args=[self.admin.pk]), follow=True)
        self.assertContains(response, "cannot remove your own administrator access")
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_superuser and self.admin.is_active)

    def test_admin_can_edit_and_deactivate_another_user(self):
        librarian = make_user()
        response = self.client.post(reverse("user_edit", args=[librarian.pk]), {
            "first_name": "Lib", "last_name": "Rarian", "email": "lib@example.com", "role": "librarian", "is_active": "on",
        })
        self.assertRedirects(response, reverse("user_list"))
        librarian.refresh_from_db()
        self.assertEqual(librarian.get_full_name(), "Lib Rarian")
        self.client.post(reverse("user_toggle", args=[librarian.pk]))
        librarian.refresh_from_db()
        self.assertFalse(librarian.is_active)
        self.client.logout()
        self.assertFalse(self.client.login(username="librarian", password="Pass12345!"))

    def test_admin_can_demote_another_admin_when_one_remains(self):
        second = make_admin("second")
        self.client.post(reverse("user_edit", args=[second.pk]), {"role": "librarian", "is_active": "on"})
        second.refresh_from_db()
        self.assertFalse(second.is_superuser)

    def test_password_reset_for_another_user(self):
        librarian = make_user()
        response = self.client.post(reverse("user_password", args=[librarian.pk]), {"password1": STRONG, "password2": STRONG})
        self.assertRedirects(response, reverse("user_list"))
        librarian.refresh_from_db()
        self.assertTrue(librarian.check_password(STRONG))
        self.assertFalse(librarian.check_password("Pass12345!"))

    def test_password_reset_rejects_password_like_username(self):
        target = make_user(username="dalisay2026")
        response = self.client.post(reverse("user_password", args=[target.pk]),
                                    {"password1": "dalisay2026", "password2": "dalisay2026"})
        self.assertContains(response, "too similar")

    def test_admin_resetting_own_password_stays_signed_in(self):
        new = "Another-Strong-Pass-99"
        self.client.post(reverse("user_password", args=[self.admin.pk]), {"password1": new, "password2": new})
        self.assertEqual(self.client.get(reverse("user_list")).status_code, 200)

    def test_unknown_user_is_404(self):
        self.assertEqual(self.client.get(reverse("user_edit", args=[99999])).status_code, 404)


class LastAdministratorRuleTests(TestCase):
    def test_last_active_administrator_cannot_be_removed(self):
        only_admin = make_admin()
        acting = make_user(username="someone")  # service-level check, independent of the view's permission check
        service = UserService()
        with self.assertRaisesMessage(UserManagementError, "At least one active administrator must remain."):
            service.update_user(only_admin.pk, {"role": "librarian", "is_active": True}, acting_user=acting)
        with self.assertRaisesMessage(UserManagementError, "At least one active administrator must remain."):
            service.set_active(only_admin.pk, False, acting_user=acting)
        only_admin.refresh_from_db()
        self.assertTrue(only_admin.is_superuser and only_admin.is_active)

    def test_inactive_admins_do_not_count(self):
        active_admin = make_admin()
        inactive_admin = make_admin("old")
        inactive_admin.is_active = False
        inactive_admin.save()
        with self.assertRaises(UserManagementError):
            UserService().set_active(active_admin.pk, False, acting_user=make_user())


class SettingsTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.client.force_login(self.user)

    def test_settings_page_and_profile_update(self):
        response = self.client.get(reverse("settings"))
        self.assertContains(response, "14 days")
        self.assertContains(response, "Connected")
        response = self.client.post(reverse("settings"), {"first_name": "Maria", "last_name": "Cruz", "email": "maria@example.com"})
        self.assertRedirects(response, reverse("settings"))
        self.user.refresh_from_db()
        self.assertEqual((self.user.first_name, self.user.email), ("Maria", "maria@example.com"))

    def test_change_own_password(self):
        response = self.client.post(reverse("password_change"), {
            "old_password": "Pass12345!", "new_password1": STRONG, "new_password2": STRONG,
        })
        self.assertRedirects(response, reverse("settings"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(STRONG))
        self.assertEqual(self.client.get(reverse("settings")).status_code, 200)  # still signed in

    def test_wrong_old_password_is_rejected(self):
        response = self.client.post(reverse("password_change"), {
            "old_password": "wrong", "new_password1": STRONG, "new_password2": STRONG,
        })
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("Pass12345!"))
