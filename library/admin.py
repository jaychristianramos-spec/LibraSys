from django.contrib import admin

from .models import Book, Loan, Member


class ReadOnlyAdmin(admin.ModelAdmin):
    """Library records are changed through the application (services), never directly here.

    The admin site is kept for managing user accounts; these models are view-only
    so nobody can bypass the borrowing and returning rules.
    """

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Book)
class BookAdmin(ReadOnlyAdmin):
    list_display = ("title", "author", "category", "total_copies", "available_copies")
    search_fields = ("title", "author", "isbn")


@admin.register(Member)
class MemberAdmin(ReadOnlyAdmin):
    list_display = ("student_id", "full_name", "email", "is_active")
    search_fields = ("student_id", "full_name", "email")


@admin.register(Loan)
class LoanAdmin(ReadOnlyAdmin):
    list_display = ("id", "book", "member", "borrowed_date", "due_date", "returned_date", "status")
    list_filter = ("status",)
