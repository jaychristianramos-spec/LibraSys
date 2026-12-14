"""Part C: dashboard statistics, reports, CSV export, global search and notifications."""
import csv
import io
from datetime import date

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from library.models import Book, Loan, LoanStatus, Member
from library.repositories import ReportRepository
from library.services import BorrowingService, DashboardService, ReportService, month_starts

from .helpers import days_ago, make_book, make_member, make_user


def _month_of(day):
    return date(day.year, day.month, 1)


class LibraryDataMixin:
    """A small library: 3 books (2 categories), 3 members, returned, active and overdue loans."""

    def build_library(self):
        self.borrowing = BorrowingService()
        self.python = make_book(total=3, title="Python Basics", category="Computer Science")
        self.django = make_book(total=2, title="Django Guide", category="Computer Science")
        self.history = make_book(total=1, title="World History", category="History")
        self.ana, self.ben, self.cara = make_member(), make_member(), make_member()
        make_member(active=False)
        # returned today
        loan = self.borrowing.borrow_book(self.ana.pk, self.python.pk, borrowed_date=days_ago(5))
        self.borrowing.return_book(loan.pk)
        # returned about 40 days ago (previous month)
        old = self.borrowing.borrow_book(self.ben.pk, self.python.pk, borrowed_date=days_ago(45))
        self.borrowing.return_book(old.pk, returned_date=days_ago(40))
        # active, not overdue
        self.borrowing.borrow_book(self.cara.pk, self.django.pk, borrowed_date=days_ago(3))
        # overdue (borrowed 20 days ago, due 6 days ago)
        self.overdue_loan = self.borrowing.borrow_book(self.ana.pk, self.history.pk, borrowed_date=days_ago(20))


class DashboardServiceTests(LibraryDataMixin, TestCase):
    def setUp(self):
        self.build_library()

    def test_dashboard_numbers_match_the_database(self):
        stats = DashboardService().get_dashboard()["stats"]
        books = list(Book.objects.all())
        self.assertEqual(stats["total_books"], sum(b.total_copies for b in books))  # 6 copies
        self.assertEqual(stats["available_books"], sum(b.available_copies for b in books))
        self.assertEqual(stats["borrowed_books"], Loan.objects.filter(status=LoanStatus.ACTIVE).count())
        self.assertEqual(stats["titles"], 3)
        self.assertEqual(stats["members"], Member.objects.count())
        self.assertEqual(stats["active_members"], Member.objects.filter(is_active=True).count())
        self.assertEqual(stats["overdue"], 1)
        self.assertEqual(stats["returned_today"], 1)

    def test_dashboard_updates_after_a_return(self):
        self.borrowing.return_book(self.overdue_loan.pk)
        stats = DashboardService().get_dashboard()["stats"]
        self.assertEqual((stats["overdue"], stats["returned_today"]), (0, 2))

    def test_monthly_chart_is_not_all_zeros(self):
        chart = DashboardService().get_dashboard()["chart"]
        self.assertEqual(len(chart["months"]), 6)
        self.assertEqual(sum(chart["borrowed"]), 4)
        self.assertEqual(sum(chart["returned"]), 2)
        # the loan borrowed 45 days ago is counted in its own month
        months = month_starts(timezone.localdate(), 6)
        self.assertGreaterEqual(chart["borrowed"][months.index(_month_of(days_ago(45)))], 1)

    def test_most_borrowed_and_categories(self):
        chart = DashboardService().get_dashboard()["chart"]
        self.assertEqual(chart["top_titles"][0], "Python Basics")
        self.assertEqual(chart["top_counts"][0], 2)
        self.assertEqual(dict(zip(chart["categories"], chart["category_copies"])), {"Computer Science": 5, "History": 1})


class TruncMonthKeyTests(TestCase):
    def test_monthly_keys_are_first_day_of_month_dates(self):
        """The service looks counts up with date(year, month, 1); the repository keys must match exactly."""
        book, member = make_book(total=2), make_member()
        BorrowingService().borrow_book(member.pk, book.pk, borrowed_date=days_ago(35))
        counts = ReportRepository().get_monthly_borrow_counts(days_ago(400), timezone.localdate())
        self.assertEqual(counts, {_month_of(days_ago(35)): 1})
        key = next(iter(counts))
        self.assertIs(type(key), date)

    def test_month_starts_crosses_the_year(self):
        self.assertEqual(month_starts(date(2026, 2, 15), 3), [date(2025, 12, 1), date(2026, 1, 1), date(2026, 2, 1)])


class ReportServiceTests(LibraryDataMixin, TestCase):
    def setUp(self):
        self.build_library()

    def test_category_filter(self):
        report = ReportService().build_report(category="History")
        self.assertEqual(report["summary"]["titles"], 1)
        self.assertEqual([l.book.title for l in report["borrowings"]], ["World History"])
        self.assertEqual(report["summary"]["overdue"], 1)
        self.assertEqual(report["summary"]["returns"], 0)

    def test_date_filter(self):
        report = ReportService().build_report(date_from=days_ago(10), date_to=timezone.localdate())
        self.assertEqual(report["summary"]["borrowings"], 2)  # borrowed 5 and 3 days ago
        self.assertEqual(report["summary"]["returns"], 1)  # only the return made today
        old_only = ReportService().build_report(date_from=days_ago(60), date_to=days_ago(30))
        self.assertEqual(old_only["summary"]["borrowings"], 1)
        self.assertEqual(old_only["summary"]["returns"], 1)

    def test_monthly_table_counts(self):
        report = ReportService().build_report()
        self.assertEqual(len(report["monthly"]), 12)
        self.assertEqual(sum(row[1] for row in report["monthly"]), 4)
        self.assertEqual(sum(row[2] for row in report["monthly"]), 2)

    def test_unknown_export_is_rejected(self):
        from library.exceptions import RecordNotFoundError

        with self.assertRaises(RecordNotFoundError):
            ReportService().get_export_table("passwords")


class ReportViewTests(LibraryDataMixin, TestCase):
    def setUp(self):
        self.build_library()
        self.client.force_login(make_user())

    def _csv(self, kind, **params):
        response = self.client.get(reverse("report_export", args=[kind]), params)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn('filename="librasys_', response["Content-Disposition"])
        return list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))

    def test_reports_page_renders_with_export_menu(self):
        response = self.client.get(reverse("reports"))
        self.assertEqual(response.status_code, 200)
        for kind, label in ReportService.EXPORT_CHOICES:
            self.assertContains(response, reverse("report_export", args=[kind]))
            self.assertContains(response, label)

    def test_reports_page_with_filters(self):
        response = self.client.get(reverse("reports"), {"category": "History", "date_from": "", "date_to": ""})
        self.assertContains(response, "World History")
        self.assertNotContains(response, "Django Guide")

    def test_reports_page_rejects_reversed_dates(self):
        response = self.client.get(reverse("reports"), {"date_from": "2026-12-31", "date_to": "2026-01-01"})
        self.assertContains(response, "The start date must not be after the end date.")

    def test_every_csv_export_downloads(self):
        for kind in ReportService.EXPORT_KINDS:
            rows = self._csv(kind)
            self.assertGreaterEqual(len(rows), 1, kind)

    def test_inventory_csv_matches_database(self):
        rows = self._csv("inventory")
        self.assertEqual(rows[0][:3], ["Book ID", "ISBN", "Title"])
        self.assertEqual(len(rows) - 1, Book.objects.count())
        python = next(r for r in rows if r[2] == "Python Basics")
        self.assertEqual(python[7:10], ["3", "3", "0"])

    def test_csv_respects_category_filter(self):
        rows = self._csv("borrowings", category="History")
        self.assertEqual([r[1] for r in rows[1:]], ["World History"])
        overdue = self._csv("overdue")
        self.assertEqual(len(overdue), 2)
        self.assertEqual(overdue[1][-1], "6")  # days overdue

    def test_csv_neutralises_spreadsheet_formulas(self):
        make_book(title="=HYPERLINK(\"http://evil.example\",\"click\")", author="@SUM(A1:A2)", publisher="+cmd")
        make_member(full_name="-2+3")
        inventory = self._csv("inventory")
        row = next(r for r in inventory if "HYPERLINK" in r[2])
        self.assertTrue(row[2].startswith("'="))
        self.assertTrue(row[3].startswith("'@"))
        self.assertTrue(row[5].startswith("'+"))
        members = self._csv("members")
        self.assertIn("'-2+3", [r[1] for r in members])

    def test_unknown_export_kind_is_404(self):
        self.assertEqual(self.client.get(reverse("report_export", args=["secret"])).status_code, 404)


class LoginRequiredTests(TestCase):
    def test_new_pages_require_login(self):
        urls = [
            reverse("dashboard"), reverse("reports"), reverse("report_export", args=["inventory"]),
            reverse("search"), reverse("settings"), reverse("password_change"), reverse("user_list"),
        ]
        for url in urls:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302, url)
            self.assertIn(reverse("login"), response["Location"])


class SearchAndNotificationTests(LibraryDataMixin, TestCase):
    def setUp(self):
        self.build_library()
        self.client.force_login(make_user())

    def test_global_search_finds_books_members_and_loans(self):
        response = self.client.get(reverse("search"), {"q": "History"})
        self.assertEqual(response.status_code, 200)
        results = response.context["results"]
        self.assertEqual([b.title for b in results["books"]], ["World History"])
        self.assertEqual(len(results["loans"]), 1)
        response = self.client.get(reverse("search"), {"q": self.cara.student_id})
        self.assertEqual([m.pk for m in response.context["results"]["members"]], [self.cara.pk])

    def test_empty_search_shows_hint(self):
        response = self.client.get(reverse("search"))
        self.assertContains(response, "Type something to search")

    def test_notification_bell_shows_overdue_count(self):
        response = self.client.get(reverse("book_list"))
        self.assertEqual(response.context["overdue_count"], 1)
        self.assertContains(response, "1 overdue book")
        self.borrowing.return_book(self.overdue_loan.pk)
        response = self.client.get(reverse("book_list"))
        self.assertEqual(response.context["overdue_count"], 0)
        self.assertContains(response, "No overdue books.")

    def test_dashboard_page_shows_live_numbers(self):
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["data"]["stats"]["returned_today"], 1)
        self.assertContains(response, 'id="chart-data"')
        self.assertContains(response, "World History")  # overdue alert table


class SeedDemoTests(TestCase):
    def test_seed_demo_creates_data_including_returns_today(self):
        from django.core.management import call_command

        call_command("seed_demo", stdout=io.StringIO())
        stats = DashboardService().get_dashboard()["stats"]
        self.assertEqual(stats["titles"], 15)
        self.assertEqual(stats["returned_today"], 2)
        self.assertGreaterEqual(stats["overdue"], 1)
        self.assertGreater(sum(DashboardService().get_dashboard()["chart"]["borrowed"]), 0)
        # running it again changes nothing
        call_command("seed_demo", stdout=io.StringIO())
        self.assertEqual(Book.objects.count(), 15)
