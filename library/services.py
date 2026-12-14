"""Application services: the business rules of LibraSys.

Services sit between the views and the repositories. They decide WHAT is
allowed (an inactive member cannot borrow, a loan cannot be returned twice,
copies must stay consistent) and use repositories to read and write data.
Each repository is injected through the constructor, so tests can replace one.
"""
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.utils import timezone

from .exceptions import (
    BookDeletionError,
    BookNotAvailableError,
    DuplicateLoanError,
    InvalidCopiesError,
    InvalidDateError,
    InventoryError,
    LoanAlreadyReturnedError,
    MemberInactiveError,
    RecordNotFoundError,
)
from .models import LoanStatus
from .repositories import BookRepository, BorrowRepository, DatabaseHealthRepository, MemberRepository

LOAN_PERIOD_DAYS = 14


class BookService:
    def __init__(self, book_repository=None):
        self.books = book_repository or BookRepository()

    def list_books(self, query="", category="", availability="", sort="title"):
        return self.books.search_books(
            query=query, category=category or None, availability=availability or None, ordering=sort
        )

    def list_categories(self):
        return self.books.get_categories()

    def get_book(self, book_id):
        book = self.books.get_book_by_id(book_id)
        if book is None:
            raise RecordNotFoundError("Book not found.")
        return book

    def create_book(self, data):
        values = dict(data)
        # A new title has nothing borrowed yet, so every copy is available.
        values["available_copies"] = values["total_copies"]
        return self.books.create_book(**values)

    def update_book(self, book_id, data):
        with transaction.atomic():
            book = self.books.get_book_by_id(book_id, for_update=True)
            if book is None:
                raise RecordNotFoundError("Book not found.")
            values = dict(data)
            values.pop("available_copies", None)  # availability is only changed by borrowing/returning
            new_total = values.get("total_copies", book.total_copies)
            borrowed = book.borrowed_copies
            if new_total < borrowed:
                raise InvalidCopiesError(
                    f"Total copies cannot be lower than the {borrowed} cop"
                    f"{'y' if borrowed == 1 else 'ies'} currently borrowed."
                )
            values["available_copies"] = new_total - borrowed
            return self.books.update_book(book, **values)

    def delete_book(self, book_id):
        with transaction.atomic():
            book = self.books.get_book_by_id(book_id, for_update=True)
            if book is None:
                raise RecordNotFoundError("Book not found.")
            if self.books.has_borrowing_history(book):
                raise BookDeletionError(
                    f'"{book.title}" has borrowing history and cannot be deleted. '
                    "Set its copies aside instead of removing the record."
                )
            try:
                self.books.delete_book(book)
            except ProtectedError as exc:
                raise BookDeletionError(f'"{book.title}" is referenced by borrowing records.') from exc


class MemberService:
    def __init__(self, member_repository=None, borrow_repository=None):
        self.members = member_repository or MemberRepository()
        self.loans = borrow_repository or BorrowRepository()

    def list_members(self, query="", status="", sort="name"):
        return self.members.search_members(query=query, status=status or None, ordering=sort)

    def get_member(self, member_id):
        member = self.members.get_member_by_id(member_id)
        if member is None:
            raise RecordNotFoundError("Member not found.")
        return member

    def register_member(self, data):
        return self.members.create_member(**dict(data))

    def update_member(self, member_id, data):
        member = self.get_member(member_id)
        return self.members.update_member(member, **dict(data))

    def set_member_active(self, member_id, active):
        member = self.get_member(member_id)
        return self.members.update_member(member, is_active=active)

    def get_member_history(self, member_id):
        return self.loans.get_borrowings_for_member(member_id)


class BorrowingService:
    loan_period_days = LOAN_PERIOD_DAYS
    STATUS_FILTERS = {"active": LoanStatus.ACTIVE, "returned": LoanStatus.RETURNED}
    SEVERITY_RANGES = {"1-7": (1, 7), "8+": (8, None)}

    def __init__(self, book_repository=None, member_repository=None, borrow_repository=None):
        self.books = book_repository or BookRepository()
        self.members = member_repository or MemberRepository()
        self.loans = borrow_repository or BorrowRepository()

    # ---- the two transactional workflows ----
    def borrow_book(self, member_id, book_id, borrowed_date=None, issued_by=None):
        today = timezone.localdate()
        borrowed_date = borrowed_date or today
        if borrowed_date > today:
            raise InvalidDateError("The borrowing date cannot be in the future.")
        try:
            with transaction.atomic():
                member = self.members.get_member_by_id(member_id)
                if member is None:
                    raise RecordNotFoundError("Member not found.")
                if not member.is_active:
                    raise MemberInactiveError(f"{member.full_name} is deactivated and cannot borrow books.")
                book = self.books.get_book_by_id(book_id)
                if book is None:
                    raise RecordNotFoundError("Book not found.")
                if self.loans.has_active_borrowing(member.pk, book.pk):
                    raise DuplicateLoanError(f'{member.full_name} already has "{book.title}" borrowed.')
                if not self.books.decrement_available_copies(book.pk):
                    raise BookNotAvailableError(f'No copies of "{book.title}" are available right now.')
                return self.loans.create_borrowing(
                    book=book,
                    member=member,
                    borrowed_date=borrowed_date,
                    due_date=borrowed_date + timedelta(days=LOAN_PERIOD_DAYS),
                    issued_by=issued_by,
                )
        except IntegrityError as exc:
            raise DuplicateLoanError("This borrowing duplicates an existing active borrowing.") from exc

    def return_book(self, loan_id, returned_date=None, received_by=None):
        today = timezone.localdate()
        returned_date = returned_date or today
        with transaction.atomic():
            loan = self.loans.get_borrowing_by_id(loan_id, for_update=True)
            if loan is None:
                raise RecordNotFoundError("Borrowing transaction not found.")
            if loan.is_returned:
                raise LoanAlreadyReturnedError("This borrowing was already returned.")
            if returned_date > today:
                raise InvalidDateError("The return date cannot be in the future.")
            if returned_date < loan.borrowed_date:
                raise InvalidDateError("The return date cannot be before the borrowing date.")
            self.loans.update_borrowing_status(
                loan, LoanStatus.RETURNED, returned_date=returned_date, received_by=received_by
            )
            if not self.books.increment_available_copies(loan.book_id):
                raise InventoryError("Copy counts are inconsistent; the return was cancelled.")
            return loan

    # ---- reads ----
    def get_borrowing(self, loan_id):
        loan = self.loans.get_borrowing_by_id(loan_id)
        if loan is None:
            raise RecordNotFoundError("Borrowing transaction not found.")
        return loan

    def list_borrowings(self, query="", status="", sort="newest"):
        return self.loans.search_borrowings(
            query=query,
            status=self.STATUS_FILTERS.get(status),
            overdue_only=(status == "overdue"),
            ordering=sort,
        )

    def list_active_borrowings(self, query=""):
        return self.loans.search_borrowings(query=query, status=LoanStatus.ACTIVE, ordering="due")

    def list_return_history(self, query=""):
        return self.loans.search_borrowings(query=query, status=LoanStatus.RETURNED, ordering="returned")

    def list_overdue(self, query="", severity=""):
        min_days, max_days = self.SEVERITY_RANGES.get(severity, (None, None))
        return self.loans.search_borrowings(
            query=query,
            overdue_only=True,
            overdue_min_days=min_days,
            overdue_max_days=max_days,
            ordering="due",
        )

    def get_book_history(self, book_id):
        return self.loans.get_borrowings_for_book(book_id)

    # ---- choices for the borrowing form ----
    def get_member_choices(self):
        return [(m.pk, f"{m.student_id} - {m.full_name}") for m in self.members.get_all_members(status="active")]

    def get_book_choices(self):
        return [
            (b.pk, f"{b.title} - {b.author} ({b.available_copies} available)")
            for b in self.books.get_all_books(availability="available")
        ]


class SystemService:
    def __init__(self, health_repository=None):
        self.health = health_repository or DatabaseHealthRepository()

    def get_database_status(self):
        try:
            return {"ok": True, **self.health.get_status()}
        except Exception as exc:  # shown on the status page to help diagnose connection problems
            return {"ok": False, "error": str(exc)}
