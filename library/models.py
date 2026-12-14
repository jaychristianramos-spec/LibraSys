"""Database models: the "Django Models / ORM" layer of the architecture.

Models describe the data and the integrity rules that the database itself must
enforce (check constraints, unique constraints, protected foreign keys). Business
workflows such as borrowing and returning live in services.py.
"""
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Book(TimeStampedModel):
    isbn = models.CharField(
        "ISBN",
        max_length=20,
        unique=True,
        validators=[RegexValidator(r"^[0-9Xx\-]{10,20}$", "Enter a valid ISBN (10 to 20 digits or hyphens).")],
    )
    title = models.CharField(max_length=255)
    author = models.CharField(max_length=255)
    category = models.CharField(max_length=100)
    publisher = models.CharField(max_length=255, blank=True)
    publication_year = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1000), MaxValueValidator(2100)]
    )
    total_copies = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    available_copies = models.PositiveIntegerField()

    class Meta:
        ordering = ["title"]
        indexes = [
            models.Index(fields=["title"], name="book_title_idx"),
            models.Index(fields=["category"], name="book_category_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(available_copies__lte=F("total_copies")),
                name="book_available_lte_total",
            ),
            models.CheckConstraint(condition=Q(total_copies__gte=1), name="book_total_copies_gte_1"),
        ]

    def __str__(self):
        return self.title

    @property
    def book_code(self):
        return f"BK-{self.pk:04d}" if self.pk else "New"

    @property
    def borrowed_copies(self):
        return self.total_copies - self.available_copies

    @property
    def date_added(self):
        return self.created_at


class Member(TimeStampedModel):
    student_id = models.CharField(max_length=20, unique=True)
    full_name = models.CharField(max_length=150)
    email = models.EmailField(unique=True)
    course_year = models.CharField("Course and year", max_length=100)
    contact_number = models.CharField(
        max_length=20,
        validators=[RegexValidator(r"^[0-9+\-\s()]{7,20}$", "Enter a valid contact number.")],
    )
    registration_date = models.DateField(default=timezone.localdate)
    is_active = models.BooleanField("Account active", default=True)

    class Meta:
        ordering = ["full_name"]
        indexes = [models.Index(fields=["full_name"], name="member_name_idx")]

    def __str__(self):
        return f"{self.student_id} - {self.full_name}"

    @property
    def status_label(self):
        return "Active" if self.is_active else "Inactive"


class LoanStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "Active"
    RETURNED = "RETURNED", "Returned"


class Loan(TimeStampedModel):
    """One borrowing transaction: a member borrows one copy of a book."""

    book = models.ForeignKey(Book, on_delete=models.PROTECT, related_name="loans")
    member = models.ForeignKey(Member, on_delete=models.PROTECT, related_name="loans")
    borrowed_date = models.DateField(default=timezone.localdate)
    due_date = models.DateField()
    returned_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=LoanStatus.choices, default=LoanStatus.ACTIVE)
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="loans_issued"
    )
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="loans_received"
    )

    class Meta:
        ordering = ["-borrowed_date", "-id"]
        indexes = [
            models.Index(fields=["status", "due_date"], name="loan_status_due_idx"),
            models.Index(fields=["borrowed_date"], name="loan_borrowed_idx"),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(due_date__gte=F("borrowed_date")), name="loan_due_after_borrowed"),
            models.CheckConstraint(
                condition=Q(returned_date__isnull=True) | Q(returned_date__gte=F("borrowed_date")),
                name="loan_returned_after_borrowed",
            ),
            models.CheckConstraint(
                condition=(Q(status="ACTIVE", returned_date__isnull=True))
                | (Q(status="RETURNED", returned_date__isnull=False)),
                name="loan_status_matches_returned_date",
            ),
            # A member cannot hold two unreturned copies of the same book.
            models.UniqueConstraint(
                fields=["book", "member"],
                condition=Q(status="ACTIVE"),
                name="unique_active_loan_per_book_member",
            ),
        ]

    def __str__(self):
        return f"Loan #{self.pk}: {self.book_id} -> {self.member_id} ({self.status})"

    @property
    def is_returned(self):
        return self.status == LoanStatus.RETURNED

    @property
    def is_overdue(self):
        return self.status == LoanStatus.ACTIVE and self.due_date < timezone.localdate()

    @property
    def days_overdue(self):
        """Days past the due date, measured until the return date (or today if unreturned)."""
        end = self.returned_date or timezone.localdate()
        return max((end - self.due_date).days, 0)
