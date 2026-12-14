from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from library.exceptions import (
    BookDeletionError,
    BookNotAvailableError,
    DuplicateLoanError,
    InvalidCopiesError,
    InvalidDateError,
    LoanAlreadyReturnedError,
    MemberInactiveError,
    RecordNotFoundError,
)
from library.models import Loan, LoanStatus
from library.repositories import BorrowRepository
from library.services import BookService, BorrowingService, MemberService

from .helpers import days_ago, make_book, make_member, make_user


class BorrowBookTests(TestCase):
    def setUp(self):
        self.service = BorrowingService()
        self.member = make_member()
        self.book = make_book(total=2)

    def test_borrow_decreases_available_copies_and_sets_14_day_due_date(self):
        user = make_user()
        loan = self.service.borrow_book(self.member.pk, self.book.pk, issued_by=user)
        self.book.refresh_from_db()
        self.assertEqual(self.book.available_copies, 1)
        self.assertEqual(loan.status, LoanStatus.ACTIVE)
        self.assertEqual(loan.due_date, loan.borrowed_date + timedelta(days=14))
        self.assertEqual(loan.issued_by, user)

    def test_cannot_borrow_unavailable_book(self):
        book = make_book(total=1, available=0)
        with self.assertRaises(BookNotAvailableError):
            self.service.borrow_book(self.member.pk, book.pk)
        book.refresh_from_db()
        self.assertEqual(book.available_copies, 0)  # never negative
        self.assertEqual(Loan.objects.count(), 0)

    def test_last_copy_can_be_borrowed_then_book_becomes_unavailable(self):
        book = make_book(total=1)
        other = make_member()
        self.service.borrow_book(self.member.pk, book.pk)
        with self.assertRaises(BookNotAvailableError):
            self.service.borrow_book(other.pk, book.pk)

    def test_inactive_member_cannot_borrow(self):
        inactive = make_member(active=False)
        with self.assertRaises(MemberInactiveError):
            self.service.borrow_book(inactive.pk, self.book.pk)
        self.book.refresh_from_db()
        self.assertEqual(self.book.available_copies, 2)

    def test_same_member_cannot_borrow_same_book_twice(self):
        self.service.borrow_book(self.member.pk, self.book.pk)
        with self.assertRaises(DuplicateLoanError):
            self.service.borrow_book(self.member.pk, self.book.pk)
        self.book.refresh_from_db()
        self.assertEqual(self.book.available_copies, 1)
        self.assertEqual(Loan.objects.count(), 1)

    def test_missing_member_or_book(self):
        with self.assertRaises(RecordNotFoundError):
            self.service.borrow_book(999999, self.book.pk)
        with self.assertRaises(RecordNotFoundError):
            self.service.borrow_book(self.member.pk, 999999)

    def test_future_borrow_date_rejected(self):
        with self.assertRaises(InvalidDateError):
            self.service.borrow_book(self.member.pk, self.book.pk, borrowed_date=timezone.localdate() + timedelta(days=1))

    def test_failure_after_copy_is_taken_rolls_everything_back(self):
        class BrokenBorrowRepository(BorrowRepository):
            def create_borrowing(self, *args, **kwargs):
                raise RuntimeError("simulated failure")

        service = BorrowingService(borrow_repository=BrokenBorrowRepository())
        with self.assertRaises(RuntimeError):
            service.borrow_book(self.member.pk, self.book.pk)
        self.book.refresh_from_db()
        self.assertEqual(self.book.available_copies, 2)  # the decrement was rolled back
        self.assertEqual(Loan.objects.count(), 0)


class ReturnBookTests(TestCase):
    def setUp(self):
        self.service = BorrowingService()
        self.member = make_member()
        self.book = make_book(total=2)
        self.loan = self.service.borrow_book(self.member.pk, self.book.pk)

    def test_return_restores_copy_and_marks_returned(self):
        user = make_user()
        loan = self.service.return_book(self.loan.pk, received_by=user)
        self.book.refresh_from_db()
        self.assertEqual(self.book.available_copies, 2)
        self.assertEqual(loan.status, LoanStatus.RETURNED)
        self.assertEqual(loan.returned_date, timezone.localdate())
        self.assertEqual(loan.received_by, user)

    def test_same_loan_cannot_be_returned_twice(self):
        self.service.return_book(self.loan.pk)
        with self.assertRaises(LoanAlreadyReturnedError):
            self.service.return_book(self.loan.pk)
        self.book.refresh_from_db()
        self.assertEqual(self.book.available_copies, 2)  # not incremented a second time

    def test_return_date_validation(self):
        with self.assertRaises(InvalidDateError):
            self.service.return_book(self.loan.pk, returned_date=timezone.localdate() + timedelta(days=1))
        with self.assertRaises(InvalidDateError):
            self.service.return_book(self.loan.pk, returned_date=self.loan.borrowed_date - timedelta(days=1))

    def test_unknown_loan(self):
        with self.assertRaises(RecordNotFoundError):
            self.service.return_book(999999)

    def test_member_can_borrow_again_after_returning(self):
        self.service.return_book(self.loan.pk)
        again = self.service.borrow_book(self.member.pk, self.book.pk)
        self.assertEqual(again.status, LoanStatus.ACTIVE)


class OverdueTests(TestCase):
    def setUp(self):
        self.service = BorrowingService()
        self.book = make_book(total=5)

    def test_only_unreturned_loans_past_due_are_overdue(self):
        late = self.service.borrow_book(make_member().pk, self.book.pk, borrowed_date=days_ago(20))
        recent = self.service.borrow_book(make_member().pk, self.book.pk, borrowed_date=days_ago(3))
        due_today = self.service.borrow_book(make_member().pk, self.book.pk, borrowed_date=days_ago(14))
        returned_late = self.service.borrow_book(make_member().pk, self.book.pk, borrowed_date=days_ago(30))
        self.service.return_book(returned_late.pk)

        overdue_ids = {loan.pk for loan in self.service.list_overdue()}
        self.assertEqual(overdue_ids, {late.pk})
        self.assertNotIn(recent.pk, overdue_ids)
        self.assertNotIn(due_today.pk, overdue_ids)  # due today is not yet overdue
        late.refresh_from_db()
        self.assertTrue(late.is_overdue)
        self.assertEqual(late.days_overdue, 6)

    def test_overdue_severity_filter_and_search(self):
        member_a = make_member(full_name="Maria Santos")
        member_b = make_member(full_name="Jose Reyes")
        self.service.borrow_book(member_a.pk, self.book.pk, borrowed_date=days_ago(18))  # 4 days overdue
        long_overdue = self.service.borrow_book(member_b.pk, self.book.pk, borrowed_date=days_ago(40))  # 26 days
        self.assertEqual(self.service.list_overdue(severity="1-7").count(), 1)
        self.assertEqual([l.pk for l in self.service.list_overdue(severity="8+")], [long_overdue.pk])
        self.assertEqual(self.service.list_overdue(query="maria").count(), 1)
        self.assertEqual(self.service.list_overdue().count(), 2)


class BookServiceTests(TestCase):
    def setUp(self):
        self.service = BookService()
        self.borrowing = BorrowingService()

    def _data(self, **extra):
        data = {
            "isbn": "9781234567890",
            "title": "Intro to Testing",
            "author": "A. Tester",
            "category": "Science",
            "publisher": "",
            "publication_year": 2021,
            "total_copies": 3,
        }
        data.update(extra)
        return data

    def test_create_sets_all_copies_available(self):
        book = self.service.create_book(self._data())
        self.assertEqual((book.total_copies, book.available_copies), (3, 3))

    def test_duplicate_isbn_rejected(self):
        self.service.create_book(self._data())
        with self.assertRaises(ValidationError):
            self.service.create_book(self._data(title="Another"))

    def test_total_copies_cannot_drop_below_borrowed(self):
        book = make_book(total=3)
        self.borrowing.borrow_book(make_member().pk, book.pk)
        self.borrowing.borrow_book(make_member().pk, book.pk)
        with self.assertRaises(InvalidCopiesError):
            self.service.update_book(book.pk, {"total_copies": 1})
        book.refresh_from_db()
        self.assertEqual((book.total_copies, book.available_copies), (3, 1))

    def test_changing_total_copies_keeps_borrowed_count(self):
        book = make_book(total=3)
        self.borrowing.borrow_book(make_member().pk, book.pk)  # 1 borrowed
        self.service.update_book(book.pk, {"total_copies": 5})
        book.refresh_from_db()
        self.assertEqual((book.total_copies, book.available_copies), (5, 4))
        self.service.update_book(book.pk, {"total_copies": 1})  # exactly the borrowed amount
        book.refresh_from_db()
        self.assertEqual((book.total_copies, book.available_copies), (1, 0))

    def test_available_copies_cannot_be_edited_directly(self):
        book = make_book(total=3)
        self.service.update_book(book.pk, {"title": "Renamed", "available_copies": 0})
        book.refresh_from_db()
        self.assertEqual((book.title, book.available_copies), ("Renamed", 3))

    def test_book_with_history_cannot_be_deleted_but_clean_book_can(self):
        used = make_book()
        self.borrowing.borrow_book(make_member().pk, used.pk)
        with self.assertRaises(BookDeletionError):
            self.service.delete_book(used.pk)
        self.assertTrue(type(used).objects.filter(pk=used.pk).exists())

        unused = make_book()
        self.service.delete_book(unused.pk)
        self.assertFalse(type(unused).objects.filter(pk=unused.pk).exists())

    def test_list_filters(self):
        make_book(title="Python Basics", category="Computer Science", total=1, available=0)
        make_book(title="World History", category="History", total=2)
        self.assertEqual(self.service.list_books(query="python").count(), 1)
        self.assertEqual(self.service.list_books(category="History").count(), 1)
        self.assertEqual(self.service.list_books(availability="unavailable").count(), 1)
        self.assertEqual(self.service.list_books(availability="available").count(), 1)
        self.assertEqual(self.service.list_books(sort="-title").first().title, "World History")


class MemberServiceTests(TestCase):
    def setUp(self):
        self.service = MemberService()

    def _data(self, **extra):
        data = {
            "student_id": "2024-9999",
            "full_name": "Ana Cruz",
            "email": "ana@example.com",
            "course_year": "BSIT - 2nd Year",
            "contact_number": "09171234567",
            "registration_date": timezone.localdate(),
            "is_active": True,
        }
        data.update(extra)
        return data

    def test_register_and_update(self):
        member = self.service.register_member(self._data())
        self.service.update_member(member.pk, self._data(full_name="Ana M. Cruz"))
        self.assertEqual(self.service.get_member(member.pk).full_name, "Ana M. Cruz")

    def test_duplicate_student_id_or_email_rejected(self):
        self.service.register_member(self._data())
        with self.assertRaises(ValidationError):
            self.service.register_member(self._data(email="other@example.com"))
        with self.assertRaises(ValidationError):
            self.service.register_member(self._data(student_id="2024-0001"))

    def test_activate_deactivate_and_search(self):
        member = self.service.register_member(self._data())
        self.service.set_member_active(member.pk, False)
        self.assertEqual(self.service.list_members(status="inactive").count(), 1)
        self.assertEqual(self.service.list_members(status="active").count(), 0)
        self.assertEqual(self.service.list_members(query="cruz").count(), 1)
        self.service.set_member_active(member.pk, True)
        self.assertEqual(self.service.list_members(status="active").count(), 1)

    def test_borrowing_history(self):
        member = make_member()
        book = make_book()
        loan = BorrowingService().borrow_book(member.pk, book.pk)
        self.assertEqual([l.pk for l in self.service.get_member_history(member.pk)], [loan.pk])
