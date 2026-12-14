"""Fill an empty database with SAMPLE data for demos and screenshots.

Everything goes through the services, so the sample data obeys the same business
rules (and exercises the same repositories) as the real application.
Sample ISBNs, names and e-mail addresses are fictional.
"""
import random
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from library.exceptions import LibraryError
from library.services import BookService, BorrowingService, MemberService

BOOKS = [
    ("Fundamentals of Python Programming", "Maria Santos", "Computer Science", "Mabini Press", 2021, 4),
    ("Data Structures in Practice", "Jose Villanueva", "Computer Science", "Mabini Press", 2020, 3),
    ("Database Systems Made Simple", "Ana Dela Cruz", "Computer Science", "Rizal Publishing", 2019, 3),
    ("Web Development with Django", "Carlo Mendoza", "Computer Science", "Rizal Publishing", 2023, 5),
    ("Introduction to Containers and Docker", "Liza Ramirez", "Computer Science", "Luzon Books", 2024, 3),
    ("Calculus for Beginners", "Pedro Reyes", "Mathematics", "Visayas House", 2018, 2),
    ("Statistics in Everyday Life", "Grace Aquino", "Mathematics", "Visayas House", 2022, 3),
    ("Principles of Physics", "Ramon Bautista", "Science", "Mindanao Academic", 2017, 2),
    ("Environmental Science Today", "Teresa Garcia", "Science", "Mindanao Academic", 2021, 3),
    ("A Short History of the Philippines", "Andres Torres", "History", "Luzon Books", 2016, 3),
    ("Southeast Asia Through the Centuries", "Elena Cruz", "History", "Luzon Books", 2019, 2),
    ("Stories from the Archipelago", "Lourdes Navarro", "Literature", "Rizal Publishing", 2020, 3),
    ("Poetry of the Islands", "Miguel Soriano", "Literature", "Rizal Publishing", 2015, 2),
    ("Principles of Management", "Rosa Fernandez", "Business", "Visayas House", 2022, 3),
    ("Introduction to Accounting", "Daniel Castillo", "Business", "Visayas House", 2018, 2),
]

MEMBERS = [
    ("Juan Dela Cruz", "BSIT - 3rd Year"), ("Maria Clara Reyes", "BSIT - 2nd Year"),
    ("Jose Rizal Santos", "BSCS - 1st Year"), ("Ana Marie Lopez", "BSIT - 4th Year"),
    ("Carlo Miguel Tan", "BSCS - 3rd Year"), ("Sofia Isabel Garcia", "BSIT - 1st Year"),
    ("Mark Anthony Cruz", "BSCS - 2nd Year"), ("Katrina Mae Bautista", "BSIT - 3rd Year"),
    ("Paolo Gabriel Ramos", "BSCS - 4th Year"), ("Angela Nicole Mendoza", "BSIT - 2nd Year"),
]


class Command(BaseCommand):
    help = "Create sample books, members and borrowing history (only if the library is empty)."

    def handle(self, *args, **options):
        books, members, borrowing = BookService(), MemberService(), BorrowingService()
        if books.list_books().exists() or members.list_members().exists():
            self.stdout.write(self.style.WARNING("Database already contains records; nothing was added."))
            return

        rng = random.Random(2026)
        today = timezone.localdate()

        book_ids = []
        for i, (title, author, category, publisher, year, copies) in enumerate(BOOKS, start=1):
            book = books.create_book({
                "isbn": f"978-1-00000-{i:03d}-0", "title": title, "author": author, "category": category,
                "publisher": publisher, "publication_year": year, "total_copies": copies,
            })
            book_ids.append(book.pk)

        member_ids = []
        for i, (name, course) in enumerate(MEMBERS, start=1):
            member = members.register_member({
                "student_id": f"2024-{i:04d}", "full_name": name, "email": f"student{i}@example.com",
                "course_year": course, "contact_number": f"0917{1000000 + i * 1111:07d}",
                "registration_date": today - timedelta(days=200 - i * 5), "is_active": True,
            })
            member_ids.append(member.pk)
        members.set_member_active(member_ids[-1], False)  # one deactivated account for demos

        active_member_ids = member_ids[:-1]

        # Past borrowing history spread over the last ~5 months (all returned)
        for _ in range(45):
            borrowed = today - timedelta(days=rng.randint(30, 150))
            loan_days = rng.randint(3, 20)
            member_id, book_id = rng.choice(active_member_ids), rng.choice(book_ids)
            loan = borrowing.borrow_book(member_id, book_id, borrowed_date=borrowed)
            borrowing.return_book(loan.pk, returned_date=min(borrowed + timedelta(days=loan_days), today))

        # Currently borrowed (on time), and overdue
        for days_ago in (2, 4, 6, 9, 11):
            borrowing.borrow_book(rng.choice(active_member_ids), rng.choice(book_ids), borrowed_date=today - timedelta(days=days_ago))
        for days_ago in (18, 22, 31):
            borrowing.borrow_book(rng.choice(active_member_ids), rng.choice(book_ids), borrowed_date=today - timedelta(days=days_ago))

        # Two books returned today, so "Books Returned Today" on the dashboard is not empty on a fresh install
        returned_today = 0
        for member_id in active_member_ids:
            if returned_today == 2:
                break
            for book_id in book_ids:
                try:
                    loan = borrowing.borrow_book(member_id, book_id, borrowed_date=today - timedelta(days=7))
                except LibraryError:
                    continue  # this member already has this book, or no copy is free; try the next book
                borrowing.return_book(loan.pk, returned_date=today)
                returned_today += 1
                break

        self.stdout.write(self.style.SUCCESS("Sample data created."))
