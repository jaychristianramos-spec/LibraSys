from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone

from library.models import Book, Member

_counter = {"n": 0}


def _next():
    _counter["n"] += 1
    return _counter["n"]


def make_book(total=2, available=None, **overrides):
    n = _next()
    data = {
        "isbn": f"978000000{n:04d}",
        "title": f"Test Book {n}",
        "author": f"Author {n}",
        "category": "Computer Science",
        "publisher": "Test Press",
        "publication_year": 2020,
        "total_copies": total,
        "available_copies": total if available is None else available,
    }
    data.update(overrides)
    return Book.objects.create(**data)


def make_member(active=True, **overrides):
    n = _next()
    data = {
        "student_id": f"2024-{n:04d}",
        "full_name": f"Student {n}",
        "email": f"student{n}@example.com",
        "course_year": "BSIT - 3rd Year",
        "contact_number": "09171234567",
        "is_active": active,
    }
    data.update(overrides)
    return Member.objects.create(**data)


def make_user(username="librarian", password="Pass12345!"):
    return get_user_model().objects.create_user(username=username, password=password)


def days_ago(n):
    return timezone.localdate() - timedelta(days=n)
