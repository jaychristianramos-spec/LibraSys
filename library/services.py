"""Application services: the business rules of LibraSys.

Services sit between the views and the repositories. They decide WHAT is
allowed (an inactive member cannot borrow, a loan cannot be returned twice,
copies must stay consistent) and use repositories to read and write data.
Each repository is injected through the constructor, so tests can replace one.
"""
from datetime import date, timedelta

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
    UserManagementError,
)
from .models import LoanStatus
from .repositories import (
    BookRepository,
    BorrowRepository,
    DatabaseHealthRepository,
    MemberRepository,
    ReportRepository,
    UserRepository,
)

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


# ------------------------------------------------------------------ dashboard & reports
def month_starts(end, count):
    """First day of each of the `count` months ending with the month of `end` (oldest first)."""
    year, month = end.year, end.month
    months = []
    for _ in range(count):
        months.append(date(year, month, 1))
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return list(reversed(months))


def _series(counts, months):
    return [counts.get(m, 0) for m in months]


class DashboardService:
    def __init__(self, report_repository=None, borrow_repository=None):
        self.reports = report_repository or ReportRepository()
        self.loans = borrow_repository or BorrowRepository()

    def count_overdue(self):
        return self.reports.count_overdue(timezone.localdate())

    def get_dashboard(self):
        today = timezone.localdate()
        inventory = self.reports.get_inventory_totals()
        months = month_starts(today, 6)
        start = months[0]
        top = self.reports.get_most_borrowed_books(limit=5)
        categories = self.reports.get_category_distribution()
        overdue = self.loans.get_overdue_borrowings(today)
        return {
            "stats": {
                "total_books": inventory["total_copies"],
                "titles": inventory["titles"],
                "available_books": inventory["available_copies"],
                "borrowed_books": inventory["total_copies"] - inventory["available_copies"],
                "members": self.reports.count_members(),
                "active_members": self.reports.count_members(active_only=True),
                "overdue": overdue.count(),
                "returned_today": self.reports.count_returned_on(today),
            },
            "chart": {
                "months": [m.strftime("%b %Y") for m in months],
                "borrowed": _series(self.reports.get_monthly_borrow_counts(start, today), months),
                "returned": _series(self.reports.get_monthly_return_counts(start, today), months),
                "top_titles": [row["book__title"] for row in top],
                "top_counts": [row["total"] for row in top],
                "categories": [row["category"] for row in categories],
                "category_copies": [row["copies"] for row in categories],
            },
            "recent_borrowings": list(self.loans.get_all_borrowings("newest")[:6]),
            "recent_returns": list(self.loans.search_borrowings(status=LoanStatus.RETURNED, ordering="returned")[:6]),
            "overdue_alerts": list(overdue[:5]),
        }


class ReportTable:
    """A titled table (headers + rows) that can be shown on screen or exported as CSV."""

    def __init__(self, filename, headers, rows):
        self.filename, self.headers, self.rows = filename, headers, rows


class ReportService:
    # (kind used in the URL, label shown in the Export CSV menu)
    EXPORT_CHOICES = [
        ("inventory", "Book inventory"),
        ("members", "Registered members"),
        ("borrowings", "Borrowing history"),
        ("returns", "Returning history"),
        ("overdue", "Overdue books"),
        ("most-borrowed", "Most borrowed books"),
        ("monthly", "Monthly statistics"),
    ]
    EXPORT_KINDS = [kind for kind, _ in EXPORT_CHOICES]

    def __init__(self, report_repository=None, book_repository=None, member_repository=None):
        self.reports = report_repository or ReportRepository()
        self.books = book_repository or BookRepository()
        self.members = member_repository or MemberRepository()

    def list_categories(self):
        return self.books.get_categories()

    def _months(self, date_from, date_to, today):
        end = date_to or today
        if date_from:
            span = (end.year - date_from.year) * 12 + (end.month - date_from.month) + 1
            count = min(max(span, 1), 24)
        else:
            count = 12
        return month_starts(end, count), end

    def _monthly(self, date_from, date_to, category, today):
        months, end = self._months(date_from, date_to, today)
        start = months[0] if not date_from else max(months[0], date_from)
        borrowed = self.reports.get_monthly_borrow_counts(start, end, category or None)
        returned = self.reports.get_monthly_return_counts(start, end, category or None)
        return months, _series(borrowed, months), _series(returned, months)

    def build_report(self, date_from=None, date_to=None, category="", today=None):
        today = today or timezone.localdate()
        category = category or None
        inventory = self.reports.get_inventory_totals()
        books = self.books.get_all_books(category=category)
        borrowings = self.reports.get_borrowings(date_from, date_to, category)
        returns = self.reports.get_returns(date_from, date_to, category)
        overdue = self.reports.get_overdue(today, category)
        top = self.reports.get_most_borrowed_books(10, date_from, date_to, category)
        months, borrowed, returned = self._monthly(date_from, date_to, category, today)
        distribution = self.reports.get_category_distribution()
        if category:
            distribution = [row for row in distribution if row["category"] == category]
        return {
            "summary": {
                "titles": books.count(),
                "total_copies": sum(b.total_copies for b in books),
                "available_copies": sum(b.available_copies for b in books),
                "borrowed_copies": sum(b.borrowed_copies for b in books),
                "members": self.reports.count_members(),
                "active_members": self.reports.count_members(active_only=True),
                "borrowings": borrowings.count(),
                "returns": returns.count(),
                "overdue": overdue.count(),
                "library_total_copies": inventory["total_copies"],
            },
            "books": books,
            "borrowings": borrowings,
            "returns": returns,
            "overdue": overdue,
            "most_borrowed": top,
            "monthly": list(zip([m.strftime("%b %Y") for m in months], borrowed, returned)),
            "chart": {
                "months": [m.strftime("%b %Y") for m in months],
                "borrowed": borrowed,
                "returned": returned,
                "top_titles": [row["book__title"] for row in top],
                "top_counts": [row["total"] for row in top],
                "categories": [row["category"] for row in distribution],
                "category_copies": [row["copies"] for row in distribution],
            },
        }

    def get_export_table(self, kind, date_from=None, date_to=None, category="", today=None):
        today = today or timezone.localdate()
        category = category or None
        if kind == "inventory":
            rows = [
                [b.book_code, b.isbn, b.title, b.author, b.category, b.publisher, b.publication_year,
                 b.total_copies, b.available_copies, b.borrowed_copies,
                 timezone.localtime(b.date_added).date().isoformat()]
                for b in self.books.get_all_books(category=category)
            ]
            return ReportTable("inventory.csv", ["Book ID", "ISBN", "Title", "Author", "Category", "Publisher",
                                                 "Year", "Total", "Available", "Borrowed", "Date added"], rows)
        if kind == "members":
            rows = [
                [m.student_id, m.full_name, m.email, m.course_year, m.contact_number,
                 m.registration_date.isoformat(), m.status_label]
                for m in self.members.get_all_members()
            ]
            return ReportTable("members.csv", ["Student ID", "Name", "Email", "Course and year", "Contact",
                                               "Registered", "Status"], rows)
        if kind in ("borrowings", "returns"):
            loans = (self.reports.get_borrowings if kind == "borrowings" else self.reports.get_returns)(
                date_from, date_to, category)
            rows = [
                [l.pk, l.book.title, l.book.isbn, l.member.full_name, l.member.student_id, l.borrowed_date.isoformat(),
                 l.due_date.isoformat(), l.returned_date.isoformat() if l.returned_date else "", l.get_status_display()]
                for l in loans
            ]
            return ReportTable(f"{kind}.csv", ["Loan #", "Book", "ISBN", "Member", "Student ID", "Borrowed", "Due",
                                               "Returned", "Status"], rows)
        if kind == "overdue":
            rows = [
                [l.pk, l.member.full_name, l.member.student_id, l.member.contact_number, l.book.title,
                 l.borrowed_date.isoformat(), l.due_date.isoformat(), (today - l.due_date).days]
                for l in self.reports.get_overdue(today, category)
            ]
            return ReportTable("overdue.csv", ["Loan #", "Member", "Student ID", "Contact", "Book", "Borrowed",
                                               "Due", "Days overdue"], rows)
        if kind == "most-borrowed":
            top = self.reports.get_most_borrowed_books(50, date_from, date_to, category)
            rows = [[i, r["book__title"], r["book__author"], r["book__category"], r["total"]] for i, r in enumerate(top, 1)]
            return ReportTable("most_borrowed.csv", ["Rank", "Title", "Author", "Category", "Times borrowed"], rows)
        if kind == "monthly":
            months, borrowed, returned = self._monthly(date_from, date_to, category, today)
            rows = [[m.strftime("%Y-%m"), b, r] for m, b, r in zip(months, borrowed, returned)]
            return ReportTable("monthly.csv", ["Month", "Borrowed", "Returned"], rows)
        raise RecordNotFoundError("Unknown report.")


# ------------------------------------------------------------------------------ users
class UserService:
    ROLE_LABELS = {"librarian": "Librarian", "admin": "Administrator"}

    def __init__(self, user_repository=None):
        self.users = user_repository or UserRepository()

    @staticmethod
    def role_of(user):
        return "admin" if user.is_superuser else "librarian"

    def list_users(self, query=""):
        return self.users.get_all_users(query)

    def get_user(self, user_id):
        user = self.users.get_user_by_id(user_id)
        if user is None:
            raise RecordNotFoundError("User not found.")
        return user

    def create_user(self, data):
        values = dict(data)
        username = values.pop("username").strip()
        if self.users.get_user_by_username(username):
            raise UserManagementError(f'The username "{username}" is already taken.')
        role = values.pop("role")
        password = values.pop("password1")
        values.pop("password2", None)
        values.update(is_superuser=(role == "admin"), is_staff=(role == "admin"), is_active=True)
        try:
            with transaction.atomic():
                return self.users.create_user(username, password, **values)
        except IntegrityError as exc:  # two admins creating the same username at the same moment
            raise UserManagementError(f'The username "{username}" is already taken.') from exc

    def update_user(self, user_id, data, acting_user):
        with transaction.atomic():
            user = self.users.get_user_by_id(user_id, for_update=True)
            if user is None:
                raise RecordNotFoundError("User not found.")
            values = dict(data)
            role = values.pop("role")
            is_active = values.pop("is_active", False)
            self._check_account_change(user, acting_user, becomes_admin=(role == "admin"), becomes_active=is_active)
            values.update(is_superuser=(role == "admin"), is_staff=(role == "admin"), is_active=is_active)
            return self.users.update_user(user, **values)

    def set_active(self, user_id, active, acting_user):
        with transaction.atomic():
            user = self.users.get_user_by_id(user_id, for_update=True)
            if user is None:
                raise RecordNotFoundError("User not found.")
            self._check_account_change(user, acting_user, becomes_admin=user.is_superuser, becomes_active=active)
            return self.users.update_user(user, is_active=active)

    def reset_password(self, user_id, new_password):
        user = self.get_user(user_id)
        return self.users.set_password(user, new_password)

    def update_profile(self, user, data):
        return self.users.update_user(user, **dict(data))

    def _check_account_change(self, user, acting_user, becomes_admin, becomes_active):
        if user.pk == acting_user.pk and (not becomes_admin or not becomes_active):
            raise UserManagementError("You cannot remove your own administrator access or deactivate your own account.")
        was_active_admin = user.is_superuser and user.is_active
        if was_active_admin and not (becomes_admin and becomes_active):
            if self.users.count_active_administrators(exclude_id=user.pk, lock=True) == 0:
                raise UserManagementError("At least one active administrator must remain.")
