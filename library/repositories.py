"""Repository layer: the ONLY place that talks to the database.

Repository Pattern
------------------
Views call services, services apply business rules, and services call
repositories. Repositories translate "what the application needs" into ORM
queries, so no other layer contains query logic.

    Views -> Services -> Repositories -> Django Models/ORM -> PostgreSQL
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import connection
from django.db.models import Count, F, Q, Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone

from .models import Book, Loan, LoanStatus, Member


# --------------------------------------------------------------------------- books
class BookRepository:
    SORT_OPTIONS = {
        "title": ("title",),
        "-title": ("-title",),
        "author": ("author", "title"),
        "category": ("category", "title"),
        "year": ("publication_year", "title"),
        "-year": ("-publication_year", "title"),
        "newest": ("-created_at",),
        "oldest": ("created_at",),
        "available": ("-available_copies", "title"),
    }

    def get_all_books(self, category=None, availability=None, ordering="title"):
        books = Book.objects.all()
        if category:
            books = books.filter(category=category)
        if availability == "available":
            books = books.filter(available_copies__gt=0)
        elif availability == "unavailable":
            books = books.filter(available_copies=0)
        return books.order_by(*self.SORT_OPTIONS.get(ordering, self.SORT_OPTIONS["title"]), "id")

    def search_books(self, query="", category=None, availability=None, ordering="title"):
        books = self.get_all_books(category=category, availability=availability, ordering=ordering)
        query = (query or "").strip()
        if query:
            books = books.filter(
                Q(title__icontains=query)
                | Q(author__icontains=query)
                | Q(isbn__icontains=query)
                | Q(publisher__icontains=query)
            )
        return books

    def get_book_by_id(self, book_id, for_update=False):
        books = Book.objects.select_for_update() if for_update else Book.objects.all()
        return books.filter(pk=book_id).first()

    def get_book_by_isbn(self, isbn):
        return Book.objects.filter(isbn=isbn).first()

    def create_book(self, **data):
        book = Book(**data)
        book.full_clean()
        book.save()
        return book

    def update_book(self, book, **data):
        for field, value in data.items():
            setattr(book, field, value)
        book.full_clean()
        book.save()
        return book

    def delete_book(self, book):
        book.delete()

    # -- helpers used by the services --
    def get_categories(self):
        return list(Book.objects.order_by("category").values_list("category", flat=True).distinct())

    def has_borrowing_history(self, book):
        return Loan.objects.filter(book_id=book.pk).exists()

    def decrement_available_copies(self, book_id):
        """Atomically take one copy. Returns False when no copy is available."""
        updated = Book.objects.filter(pk=book_id, available_copies__gt=0).update(
            available_copies=F("available_copies") - 1, updated_at=timezone.now()
        )
        return updated == 1

    def increment_available_copies(self, book_id):
        """Atomically put one copy back. Returns False if it would exceed total copies."""
        updated = Book.objects.filter(pk=book_id, available_copies__lt=F("total_copies")).update(
            available_copies=F("available_copies") + 1, updated_at=timezone.now()
        )
        return updated == 1


# ------------------------------------------------------------------------- members
class MemberRepository:
    SORT_OPTIONS = {
        "name": ("full_name",),
        "-name": ("-full_name",),
        "student_id": ("student_id",),
        "newest": ("-registration_date", "-id"),
    }

    def get_all_members(self, status=None, ordering="name"):
        members = Member.objects.all()
        if status == "active":
            members = members.filter(is_active=True)
        elif status == "inactive":
            members = members.filter(is_active=False)
        return members.order_by(*self.SORT_OPTIONS.get(ordering, self.SORT_OPTIONS["name"]), "id")

    def search_members(self, query="", status=None, ordering="name"):
        members = self.get_all_members(status=status, ordering=ordering)
        query = (query or "").strip()
        if query:
            members = members.filter(
                Q(student_id__icontains=query)
                | Q(full_name__icontains=query)
                | Q(email__icontains=query)
                | Q(course_year__icontains=query)
                | Q(contact_number__icontains=query)
            )
        return members

    def get_member_by_id(self, member_id, for_update=False):
        members = Member.objects.select_for_update() if for_update else Member.objects.all()
        return members.filter(pk=member_id).first()

    def get_member_by_student_id(self, student_id):
        return Member.objects.filter(student_id=student_id).first()

    def create_member(self, **data):
        member = Member(**data)
        member.full_clean()
        member.save()
        return member

    def update_member(self, member, **data):
        for field, value in data.items():
            setattr(member, field, value)
        member.full_clean()
        member.save()
        return member


# ------------------------------------------------------------------------ borrowings
class BorrowRepository:
    SORT_OPTIONS = {
        "newest": ("-borrowed_date", "-id"),
        "oldest": ("borrowed_date", "id"),
        "due": ("due_date", "id"),
        "returned": ("-returned_date", "-id"),
    }

    def _base(self):
        return Loan.objects.select_related("book", "member")

    def get_all_borrowings(self, ordering="newest"):
        return self._base().order_by(*self.SORT_OPTIONS.get(ordering, self.SORT_OPTIONS["newest"]))

    def get_active_borrowings(self, ordering="due"):
        return self.get_all_borrowings(ordering).filter(status=LoanStatus.ACTIVE)

    def get_overdue_borrowings(self, today=None, ordering="due"):
        today = today or timezone.localdate()
        return self.get_active_borrowings(ordering).filter(due_date__lt=today)

    def search_borrowings(
        self,
        query="",
        status=None,
        overdue_only=False,
        overdue_min_days=None,
        overdue_max_days=None,
        ordering="newest",
        today=None,
    ):
        today = today or timezone.localdate()
        loans = self.get_all_borrowings(ordering)
        if status:
            loans = loans.filter(status=status)
        if overdue_only:
            loans = loans.filter(status=LoanStatus.ACTIVE, due_date__lt=today)
            if overdue_min_days:
                loans = loans.filter(due_date__lte=today - timedelta(days=overdue_min_days))
            if overdue_max_days:
                loans = loans.filter(due_date__gte=today - timedelta(days=overdue_max_days))
        query = (query or "").strip()
        if query:
            loans = loans.filter(
                Q(member__full_name__icontains=query)
                | Q(member__student_id__icontains=query)
                | Q(book__title__icontains=query)
                | Q(book__author__icontains=query)
                | Q(book__isbn__icontains=query)
            )
        return loans

    def get_borrowing_by_id(self, loan_id, for_update=False):
        loans = self._base()
        if for_update:
            # Lock only the loan row so two simultaneous returns cannot both succeed.
            loans = loans.select_for_update(of=("self",))
        return loans.filter(pk=loan_id).first()

    def get_borrowings_for_member(self, member_id):
        return self.get_all_borrowings().filter(member_id=member_id)

    def get_borrowings_for_book(self, book_id):
        return self.get_all_borrowings().filter(book_id=book_id)

    def has_active_borrowing(self, member_id, book_id):
        return Loan.objects.filter(member_id=member_id, book_id=book_id, status=LoanStatus.ACTIVE).exists()

    def create_borrowing(self, book, member, borrowed_date, due_date, issued_by=None):
        loan = Loan(
            book=book,
            member=member,
            borrowed_date=borrowed_date,
            due_date=due_date,
            status=LoanStatus.ACTIVE,
            issued_by=issued_by,
        )
        loan.full_clean()
        loan.save()
        return loan

    def update_borrowing_status(self, loan, status, returned_date=None, received_by=None):
        loan.status = status
        loan.returned_date = returned_date
        if received_by is not None:
            loan.received_by = received_by
        loan.full_clean()
        loan.save()
        return loan


# ------------------------------------------------------------------ reports / statistics
class ReportRepository:
    """Read-only queries behind the dashboard and the reports module."""

    def get_inventory_totals(self):
        data = Book.objects.aggregate(titles=Count("id"), copies=Sum("total_copies"), available=Sum("available_copies"))
        return {
            "titles": data["titles"] or 0,
            "total_copies": data["copies"] or 0,
            "available_copies": data["available"] or 0,
        }

    def count_members(self, active_only=False):
        members = Member.objects.filter(is_active=True) if active_only else Member.objects.all()
        return members.count()

    def count_active_loans(self):
        return Loan.objects.filter(status=LoanStatus.ACTIVE).count()

    def count_overdue(self, today=None):
        today = today or timezone.localdate()
        return Loan.objects.filter(status=LoanStatus.ACTIVE, due_date__lt=today).count()

    def count_returned_on(self, day):
        return Loan.objects.filter(status=LoanStatus.RETURNED, returned_date=day).count()

    def _monthly(self, loans, date_field):
        rows = (
            loans.annotate(month=TruncMonth(date_field))
            .values("month")
            .annotate(total=Count("id"))
            .order_by("month")
        )
        return {row["month"]: row["total"] for row in rows}

    def get_monthly_borrow_counts(self, start, end, category=None):
        loans = Loan.objects.filter(borrowed_date__gte=start, borrowed_date__lte=end)
        if category:
            loans = loans.filter(book__category=category)
        return self._monthly(loans, "borrowed_date")

    def get_monthly_return_counts(self, start, end, category=None):
        loans = Loan.objects.filter(status=LoanStatus.RETURNED, returned_date__gte=start, returned_date__lte=end)
        if category:
            loans = loans.filter(book__category=category)
        return self._monthly(loans, "returned_date")

    def get_most_borrowed_books(self, limit=5, date_from=None, date_to=None, category=None):
        loans = Loan.objects.all()
        if date_from:
            loans = loans.filter(borrowed_date__gte=date_from)
        if date_to:
            loans = loans.filter(borrowed_date__lte=date_to)
        if category:
            loans = loans.filter(book__category=category)
        return list(
            loans.values("book_id", "book__title", "book__author", "book__category")
            .annotate(total=Count("id"))
            .order_by("-total", "book__title")[:limit]
        )

    def get_category_distribution(self):
        return list(
            Book.objects.values("category")
            .annotate(titles=Count("id"), copies=Sum("total_copies"))
            .order_by("category")
        )

    def get_borrowings(self, date_from=None, date_to=None, category=None):
        loans = Loan.objects.select_related("book", "member").order_by("-borrowed_date", "-id")
        if date_from:
            loans = loans.filter(borrowed_date__gte=date_from)
        if date_to:
            loans = loans.filter(borrowed_date__lte=date_to)
        if category:
            loans = loans.filter(book__category=category)
        return loans

    def get_returns(self, date_from=None, date_to=None, category=None):
        loans = (
            Loan.objects.select_related("book", "member")
            .filter(status=LoanStatus.RETURNED)
            .order_by("-returned_date", "-id")
        )
        if date_from:
            loans = loans.filter(returned_date__gte=date_from)
        if date_to:
            loans = loans.filter(returned_date__lte=date_to)
        if category:
            loans = loans.filter(book__category=category)
        return loans

    def get_overdue(self, today=None, category=None):
        today = today or timezone.localdate()
        loans = (
            Loan.objects.select_related("book", "member")
            .filter(status=LoanStatus.ACTIVE, due_date__lt=today)
            .order_by("due_date", "id")
        )
        if category:
            loans = loans.filter(book__category=category)
        return loans


# ----------------------------------------------------------------------------- users
class UserRepository:
    def _model(self):
        return get_user_model()

    def get_all_users(self, query=""):
        users = self._model().objects.all().order_by("username")
        query = (query or "").strip()
        if query:
            users = users.filter(
                Q(username__icontains=query)
                | Q(first_name__icontains=query)
                | Q(last_name__icontains=query)
                | Q(email__icontains=query)
            )
        return users

    def get_user_by_id(self, user_id, for_update=False):
        users = self._model().objects.select_for_update() if for_update else self._model().objects.all()
        return users.filter(pk=user_id).first()

    def get_user_by_username(self, username):
        return self._model().objects.filter(username__iexact=username).first()

    def create_user(self, username, password, **extra):
        # create_user hashes the password with Django's configured password hasher.
        return self._model().objects.create_user(username=username, password=password, **extra)

    def update_user(self, user, **data):
        for field, value in data.items():
            setattr(user, field, value)
        user.save()
        return user

    def set_password(self, user, raw_password):
        user.set_password(raw_password)
        user.save(update_fields=["password"])
        return user

    def count_active_administrators(self, exclude_id=None, lock=False):
        admins = self._model().objects.filter(is_superuser=True, is_active=True)
        if exclude_id is not None:
            admins = admins.exclude(pk=exclude_id)
        if lock:
            # Lock the administrator rows so two admins cannot demote each other at the same moment.
            return len(admins.select_for_update().values_list("pk", flat=True))
        return admins.count()


# ---------------------------------------------------------------------- system health
class DatabaseHealthRepository:
    def get_status(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT version()")
            version = cursor.fetchone()[0]
        settings_dict = connection.settings_dict
        return {"version": version, "name": settings_dict["NAME"], "host": settings_dict["HOST"]}
