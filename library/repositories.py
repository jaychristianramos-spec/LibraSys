"""Repository layer: the ONLY place that talks to the database.

Repository Pattern
------------------
Views call services, services apply business rules, and services call
repositories. Repositories translate "what the application needs" into ORM
queries, so no other layer contains query logic.

    Views -> Services -> Repositories -> Django Models/ORM -> PostgreSQL
"""
from datetime import timedelta

from django.db import connection
from django.db.models import F, Q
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


# ---------------------------------------------------------------------- system health
class DatabaseHealthRepository:
    def get_status(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT version()")
            version = cursor.fetchone()[0]
        settings_dict = connection.settings_dict
        return {"version": version, "name": settings_dict["NAME"], "host": settings_dict["HOST"]}
