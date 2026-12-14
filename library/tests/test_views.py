from django.test import TestCase
from django.urls import reverse

from library.models import Book, Loan, LoanStatus, Member
from library.services import BorrowingService

from .helpers import days_ago, make_book, make_member, make_user


class AuthTests(TestCase):
    def test_pages_require_login(self):
        for name in ["dashboard", "status", "book_list", "member_list", "borrow_list", "return_list", "overdue_list"]:
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 302, name)
            self.assertIn(reverse("login"), response["Location"])

    def test_login_and_logout(self):
        make_user()
        self.assertEqual(self.client.get(reverse("login")).status_code, 200)
        response = self.client.post(reverse("login"), {"username": "librarian", "password": "Pass12345!"})
        self.assertRedirects(response, reverse("dashboard"), fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse("book_list")).status_code, 200)
        self.client.post(reverse("logout"))
        self.assertEqual(self.client.get(reverse("book_list")).status_code, 302)

    def test_wrong_password_rejected(self):
        make_user()
        response = self.client.post(reverse("login"), {"username": "librarian", "password": "nope"})
        self.assertContains(response, "Incorrect username or password")


class LoggedInTestCase(TestCase):
    def setUp(self):
        self.user = make_user()
        self.client.force_login(self.user)


class BookViewTests(LoggedInTestCase):
    BOOK_POST = {
        "isbn": "9781111111111", "title": "Added Through The Form", "author": "Form Author",
        "category": "Science", "publisher": "", "publication_year": 2022, "total_copies": 3,
    }

    def test_every_list_and_status_page_renders(self):
        make_book(); make_member()
        for name in ["dashboard", "status", "book_list", "book_create", "member_list", "member_create",
                     "borrow_list", "borrow_create", "return_list", "return_history", "overdue_list"]:
            response = self.client.get(reverse(name), follow=True)
            self.assertEqual(response.status_code, 200, name)

    def test_create_book_through_form_makes_all_copies_available(self):
        response = self.client.post(reverse("book_create"), self.BOOK_POST)
        book = Book.objects.get(isbn="9781111111111")
        self.assertRedirects(response, reverse("book_detail", args=[book.pk]))
        self.assertEqual((book.total_copies, book.available_copies), (3, 3))
        self.assertContains(self.client.get(reverse("book_list")), "Added Through The Form")

    def test_duplicate_isbn_shows_error_not_crash(self):
        self.client.post(reverse("book_create"), self.BOOK_POST)
        response = self.client.post(reverse("book_create"), self.BOOK_POST)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "already exists")
        self.assertEqual(Book.objects.count(), 1)

    def test_edit_book_cannot_lower_total_below_borrowed(self):
        book, member = make_book(total=3), make_member()
        BorrowingService().borrow_book(member.pk, book.pk)
        BorrowingService().borrow_book(make_member().pk, book.pk)
        data = dict(self.BOOK_POST, isbn=book.isbn, title=book.title, total_copies=1)
        response = self.client.post(reverse("book_edit", args=[book.pk]), data)
        self.assertContains(response, "cannot be lower")
        book.refresh_from_db()
        self.assertEqual(book.total_copies, 3)

    def test_search_filter_and_sort_in_list(self):
        make_book(title="Python Handbook", category="Computer Science")
        make_book(title="Ancient History", category="History")
        response = self.client.get(reverse("book_list"), {"q": "python", "category": "Computer Science", "sort": "-title"})
        self.assertContains(response, "Python Handbook")
        self.assertNotContains(response, "Ancient History")

    def test_delete_book_without_history_works_but_with_history_is_blocked(self):
        clean = make_book()
        self.client.post(reverse("book_delete", args=[clean.pk]))
        self.assertFalse(Book.objects.filter(pk=clean.pk).exists())

        used = make_book()
        BorrowingService().borrow_book(make_member().pk, used.pk)
        response = self.client.post(reverse("book_delete", args=[used.pk]), follow=True)
        self.assertContains(response, "cannot be deleted")
        self.assertTrue(Book.objects.filter(pk=used.pk).exists())

    def test_delete_requires_post(self):
        book = make_book()
        self.assertEqual(self.client.get(reverse("book_delete", args=[book.pk])).status_code, 405)

    def test_unknown_book_is_404(self):
        self.assertEqual(self.client.get(reverse("book_detail", args=[999999])).status_code, 404)


class MemberViewTests(LoggedInTestCase):
    def test_register_edit_toggle_and_profile(self):
        data = {"student_id": "2024-5555", "full_name": "Test Student", "email": "test5555@example.com",
                "course_year": "BSIT - 1st Year", "contact_number": "09171234567",
                "registration_date": "2026-01-15", "is_active": "on"}
        self.client.post(reverse("member_create"), data)
        member = Member.objects.get(student_id="2024-5555")
        self.assertTrue(member.is_active)

        self.client.post(reverse("member_edit", args=[member.pk]), dict(data, full_name="Renamed Student"))
        member.refresh_from_db()
        self.assertEqual(member.full_name, "Renamed Student")

        self.client.post(reverse("member_toggle", args=[member.pk]))
        member.refresh_from_db()
        self.assertFalse(member.is_active)
        self.assertContains(self.client.get(reverse("member_detail", args=[member.pk])), "Renamed Student")

    def test_inactive_member_not_offered_in_borrow_form(self):
        make_member(full_name="Active Person")
        make_member(full_name="Inactive Person", active=False)
        response = self.client.get(reverse("borrow_create"))
        self.assertContains(response, "Active Person")
        self.assertNotContains(response, "Inactive Person")


class BorrowReturnViewTests(LoggedInTestCase):
    def setUp(self):
        super().setUp()
        self.book, self.member = make_book(total=2), make_member()

    def test_borrow_then_return_updates_copies(self):
        response = self.client.post(reverse("borrow_create"), {
            "member": self.member.pk, "book": self.book.pk, "borrowed_date": days_ago(0).isoformat()})
        self.assertRedirects(response, reverse("borrow_list"))
        self.book.refresh_from_db()
        self.assertEqual(self.book.available_copies, 1)
        loan = Loan.objects.get()
        self.assertEqual(loan.issued_by, self.user)
        self.assertContains(self.client.get(reverse("return_list")), self.member.full_name)

        self.client.post(reverse("return_process", args=[loan.pk]), {"returned_date": ""})
        self.book.refresh_from_db(); loan.refresh_from_db()
        self.assertEqual(self.book.available_copies, 2)
        self.assertEqual(loan.status, LoanStatus.RETURNED)
        self.assertEqual(loan.received_by, self.user)
        self.assertContains(self.client.get(reverse("return_history")), self.member.full_name)

    def test_duplicate_return_is_rejected_and_copies_stay_correct(self):
        loan = BorrowingService().borrow_book(self.member.pk, self.book.pk)
        self.client.post(reverse("return_process", args=[loan.pk]), {})
        response = self.client.post(reverse("return_process", args=[loan.pk]), {}, follow=True)
        self.assertContains(response, "already returned")
        self.book.refresh_from_db()
        self.assertEqual(self.book.available_copies, 2)

    def test_unavailable_book_is_not_offered_and_cannot_be_forced(self):
        gone = make_book(total=1, available=0, title="Fully Borrowed Title")
        self.assertNotContains(self.client.get(reverse("borrow_create")), "Fully Borrowed Title")
        response = self.client.post(reverse("borrow_create"), {
            "member": self.member.pk, "book": gone.pk, "borrowed_date": days_ago(0).isoformat()})
        self.assertEqual(response.status_code, 200)  # form re-shown with an error
        self.assertEqual(Loan.objects.count(), 0)

    def test_borrowing_status_filters(self):
        service = BorrowingService()
        active = service.borrow_book(self.member.pk, self.book.pk)
        done = service.borrow_book(make_member().pk, self.book.pk)
        service.return_book(done.pk)
        only_active = self.client.get(reverse("borrow_list"), {"status": "active"})
        self.assertContains(only_active, self.member.full_name)
        self.assertNotContains(only_active, done.member.full_name)
        only_done = self.client.get(reverse("borrow_list"), {"status": "returned"})
        self.assertContains(only_done, done.member.full_name)
        self.assertNotContains(only_done, active.member.full_name)

    def test_overdue_page_lists_only_overdue_loans(self):
        service = BorrowingService()
        late_member, ok_member = make_member(full_name="Late Borrower"), make_member(full_name="Punctual Borrower")
        service.borrow_book(late_member.pk, self.book.pk, borrowed_date=days_ago(25))
        service.borrow_book(ok_member.pk, self.book.pk, borrowed_date=days_ago(2))
        response = self.client.get(reverse("overdue_list"))
        self.assertContains(response, "Late Borrower")
        self.assertNotContains(response, "Punctual Borrower")
        self.assertContains(response, "11 days")  # 25 days ago -> due 11 days ago

    def test_return_redirect_ignores_external_next_url(self):
        loan = BorrowingService().borrow_book(self.member.pk, self.book.pk)
        response = self.client.post(reverse("return_process", args=[loan.pk]), {"next": "https://evil.example/"})
        self.assertRedirects(response, reverse("return_list"))
