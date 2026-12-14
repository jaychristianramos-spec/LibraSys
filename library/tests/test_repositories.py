from datetime import timedelta

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from library.models import Book, Loan, LoanStatus
from library.repositories import BookRepository, BorrowRepository, MemberRepository

from .helpers import days_ago, make_book, make_member


class BookRepositoryTests(TestCase):
    def setUp(self):
        self.repo = BookRepository()

    def test_create_get_update_delete(self):
        book = self.repo.create_book(
            isbn="9780000000001", title="Repo Book", author="R. Author", category="Science",
            publisher="", publication_year=2019, total_copies=2, available_copies=2,
        )
        self.assertEqual(self.repo.get_book_by_id(book.pk).title, "Repo Book")
        self.assertEqual(self.repo.get_book_by_isbn("9780000000001").pk, book.pk)
        self.repo.update_book(book, title="Renamed")
        self.assertEqual(self.repo.get_book_by_id(book.pk).title, "Renamed")
        self.repo.delete_book(book)
        self.assertIsNone(self.repo.get_book_by_id(book.pk))

    def test_search_filter_and_sort(self):
        make_book(title="Alpha Algorithms", author="Zed", category="Computer Science")
        make_book(title="Beta History", author="Amy", category="History", total=1, available=0)
        self.assertEqual(self.repo.search_books("alpha").count(), 1)
        self.assertEqual(self.repo.search_books("amy").count(), 1)  # matches author
        self.assertEqual(self.repo.get_all_books(category="History").count(), 1)
        self.assertEqual(self.repo.get_all_books(availability="available").count(), 1)
        self.assertEqual(self.repo.get_all_books(ordering="author").first().author, "Amy")
        self.assertEqual(self.repo.get_categories(), ["Computer Science", "History"])

    def test_decrement_never_goes_below_zero_and_increment_never_exceeds_total(self):
        book = make_book(total=1)
        self.assertTrue(self.repo.decrement_available_copies(book.pk))
        self.assertFalse(self.repo.decrement_available_copies(book.pk))
        self.assertTrue(self.repo.increment_available_copies(book.pk))
        self.assertFalse(self.repo.increment_available_copies(book.pk))
        book.refresh_from_db()
        self.assertEqual(book.available_copies, 1)


class MemberRepositoryTests(TestCase):
    def test_search_and_status_filter(self):
        repo = MemberRepository()
        make_member(full_name="Maria Santos", course_year="BSCS - 1st Year")
        make_member(full_name="Jose Reyes", active=False)
        self.assertEqual(repo.search_members("maria").count(), 1)
        self.assertEqual(repo.search_members("bscs").count(), 1)
        self.assertEqual(repo.get_all_members(status="inactive").count(), 1)
        self.assertEqual(repo.get_all_members().count(), 2)


class BorrowRepositoryTests(TestCase):
    def setUp(self):
        self.repo = BorrowRepository()
        self.book = make_book(total=3)
        self.member = make_member()

    def _loan(self, borrowed_days_ago=1, member=None):
        borrowed = days_ago(borrowed_days_ago)
        return self.repo.create_borrowing(
            book=self.book, member=member or self.member, borrowed_date=borrowed,
            due_date=borrowed + timedelta(days=14),
        )

    def test_create_active_overdue_and_status_update(self):
        recent = self._loan(1)
        old = self._loan(30, member=make_member())
        self.assertEqual({l.pk for l in self.repo.get_active_borrowings()}, {recent.pk, old.pk})
        self.assertEqual([l.pk for l in self.repo.get_overdue_borrowings()], [old.pk])

        self.repo.update_borrowing_status(recent, LoanStatus.RETURNED, returned_date=timezone.localdate())
        self.assertEqual({l.pk for l in self.repo.get_active_borrowings()}, {old.pk})
        self.assertEqual(self.repo.get_borrowing_by_id(recent.pk).status, LoanStatus.RETURNED)
        self.assertIsNone(self.repo.get_borrowing_by_id(999999))

    def test_history_and_search(self):
        loan = self._loan(2)
        self.assertEqual([l.pk for l in self.repo.get_borrowings_for_member(self.member.pk)], [loan.pk])
        self.assertEqual([l.pk for l in self.repo.get_borrowings_for_book(self.book.pk)], [loan.pk])
        self.assertEqual(self.repo.search_borrowings(self.member.full_name).count(), 1)
        self.assertEqual(self.repo.search_borrowings(self.book.title).count(), 1)
        self.assertEqual(self.repo.search_borrowings("no-such-text").count(), 0)
        self.assertTrue(self.repo.has_active_borrowing(self.member.pk, self.book.pk))


class DatabaseConstraintTests(TestCase):
    """The database itself must reject invalid data, even if the ORM is used directly."""

    def test_available_cannot_exceed_total(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_book(total=2, available=5)

    def test_available_cannot_be_negative(self):
        book = make_book(total=2)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Book.objects.filter(pk=book.pk).update(available_copies=-1)

    def test_two_active_loans_for_same_member_and_book_rejected(self):
        book, member = make_book(total=3), make_member()
        today = timezone.localdate()
        Loan.objects.create(book=book, member=member, borrowed_date=today, due_date=today)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Loan.objects.create(book=book, member=member, borrowed_date=today, due_date=today)

    def test_status_must_match_returned_date(self):
        book, member = make_book(), make_member()
        today = timezone.localdate()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Loan.objects.create(book=book, member=member, borrowed_date=today, due_date=today,
                                status=LoanStatus.RETURNED, returned_date=None)
