"""HTTP layer. Views only use forms and services; they never query the database.

Every view follows the same shape: read the request, call a service, then
render a template or redirect.
"""
import csv
from functools import wraps

from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import PasswordChangeView
from django.contrib.messages.views import SuccessMessageMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .exceptions import LibraryError, RecordNotFoundError
from .forms import (
    AdminSetPasswordForm,
    BookForm,
    BorrowForm,
    MemberForm,
    ProfileForm,
    ReportFilterForm,
    ReturnForm,
    UserCreateForm,
    UserEditForm,
)
from .services import (
    BookService,
    BorrowingService,
    DashboardService,
    MemberService,
    ReportService,
    SystemService,
    UserService,
)

BOOK_SORTS = [
    ("title", "Title (A-Z)"),
    ("-title", "Title (Z-A)"),
    ("author", "Author"),
    ("category", "Category"),
    ("-year", "Newest publication"),
    ("year", "Oldest publication"),
    ("available", "Most available"),
    ("newest", "Recently added"),
]


# ------------------------------------------------------------------ small helpers
def _paginate(request, items, per_page=12):
    params = request.GET.copy()
    params.pop("page", None)
    page_obj = Paginator(items, per_page).get_page(request.GET.get("page"))
    return page_obj, params.urlencode()


def _fetch(getter, *args):
    try:
        return getter(*args)
    except RecordNotFoundError as exc:
        raise Http404(str(exc)) from exc


def _error_text(exc):
    if isinstance(exc, ValidationError):
        return " ".join(exc.messages)
    return str(exc)


def _redirect_back(request, default):
    target = request.POST.get("next", "")
    if target and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(target)
    return redirect(default)


# ------------------------------------------------------------------------- system
def admin_required(view):
    """Only administrators may open the page; librarians get a 403 (forbidden) page."""

    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_superuser:
            raise PermissionDenied("Only administrators can do this.")
        return view(request, *args, **kwargs)

    return wrapper


@login_required
def dashboard(request):
    data = DashboardService().get_dashboard()
    return render(request, "dashboard.html", {"nav": "dashboard", "data": data, "chart_data": data["chart"]})


@login_required
def global_search(request):
    q = request.GET.get("q", "").strip()
    results = {"books": [], "members": [], "loans": []}
    if q:
        results = {
            "books": BookService().list_books(q)[:8],
            "members": MemberService().list_members(q)[:8],
            "loans": BorrowingService().list_borrowings(q)[:8],
        }
    return render(request, "search_results.html", {"nav": "search", "q": q, "results": results})


@login_required
def status(request):
    return render(request, "status.html", {"nav": "status", "db": SystemService().get_database_status()})


# --------------------------------------------------------------------------- books
@login_required
def book_list(request):
    service = BookService()
    q = request.GET.get("q", "").strip()
    category = request.GET.get("category", "")
    availability = request.GET.get("availability", "")
    sort = request.GET.get("sort", "title")
    page_obj, qs = _paginate(request, service.list_books(q, category, availability, sort))
    context = {
        "nav": "books", "page_obj": page_obj, "qs": qs, "q": q, "category": category,
        "availability": availability, "sort": sort, "categories": service.list_categories(),
        "sort_options": BOOK_SORTS,
    }
    return render(request, "book_list.html", context)


@login_required
def book_detail(request, pk):
    book = _fetch(BookService().get_book, pk)
    history = BorrowingService().get_book_history(pk)
    return render(request, "book_detail.html", {"nav": "books", "book": book, "loans": history[:10]})


@login_required
def book_create(request):
    form = BookForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            book = BookService().create_book(form.cleaned_data)
        except (LibraryError, ValidationError) as exc:
            form.add_error(None, _error_text(exc))
        else:
            messages.success(request, f'"{book.title}" was added to the catalogue.')
            return redirect("book_detail", pk=book.pk)
    return render(request, "book_form.html", {"nav": "books", "form": form, "book": None})


@login_required
def book_edit(request, pk):
    service = BookService()
    book = _fetch(service.get_book, pk)
    form = BookForm(request.POST or None, instance=book)
    if request.method == "POST" and form.is_valid():
        try:
            book = service.update_book(pk, form.cleaned_data)
        except (LibraryError, ValidationError) as exc:
            form.add_error(None, _error_text(exc))
        else:
            messages.success(request, f'"{book.title}" was updated.')
            return redirect("book_detail", pk=book.pk)
    return render(request, "book_form.html", {"nav": "books", "form": form, "book": book})


@login_required
@require_POST
def book_delete(request, pk):
    try:
        BookService().delete_book(pk)
    except LibraryError as exc:
        messages.error(request, _error_text(exc))
        return redirect("book_detail", pk=pk) if not isinstance(exc, RecordNotFoundError) else redirect("book_list")
    messages.success(request, "The book was deleted.")
    return redirect("book_list")


# ------------------------------------------------------------------------- members
@login_required
def member_list(request):
    q = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "")
    page_obj, qs = _paginate(request, MemberService().list_members(q, status_filter))
    context = {"nav": "members", "page_obj": page_obj, "qs": qs, "q": q, "status": status_filter}
    return render(request, "member_list.html", context)


@login_required
def member_detail(request, pk):
    service = MemberService()
    member = _fetch(service.get_member, pk)
    return render(request, "member_detail.html", {"nav": "members", "member": member, "loans": service.get_member_history(pk)})


@login_required
def member_create(request):
    form = MemberForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            member = MemberService().register_member(form.cleaned_data)
        except (LibraryError, ValidationError) as exc:
            form.add_error(None, _error_text(exc))
        else:
            messages.success(request, f"{member.full_name} was registered.")
            return redirect("member_detail", pk=member.pk)
    return render(request, "member_form.html", {"nav": "members", "form": form, "member": None})


@login_required
def member_edit(request, pk):
    service = MemberService()
    member = _fetch(service.get_member, pk)
    form = MemberForm(request.POST or None, instance=member)
    if request.method == "POST" and form.is_valid():
        try:
            member = service.update_member(pk, form.cleaned_data)
        except (LibraryError, ValidationError) as exc:
            form.add_error(None, _error_text(exc))
        else:
            messages.success(request, f"{member.full_name} was updated.")
            return redirect("member_detail", pk=member.pk)
    return render(request, "member_form.html", {"nav": "members", "form": form, "member": member})


@login_required
@require_POST
def member_toggle_active(request, pk):
    service = MemberService()
    member = _fetch(service.get_member, pk)
    updated = service.set_member_active(pk, not member.is_active)
    messages.success(request, f"{updated.full_name}'s account is now {'active' if updated.is_active else 'inactive'}.")
    return _redirect_back(request, "member_list")


# ----------------------------------------------------------------------- borrowing
@login_required
def borrow_list(request):
    q = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "")
    page_obj, qs = _paginate(request, BorrowingService().list_borrowings(q, status_filter))
    context = {"nav": "borrowing", "page_obj": page_obj, "qs": qs, "q": q, "status": status_filter}
    return render(request, "borrow_list.html", context)


@login_required
def borrow_create(request):
    service = BorrowingService()
    initial = {key: request.GET[key] for key in ("member", "book") if request.GET.get(key)}
    form = BorrowForm(
        request.POST or None,
        member_choices=service.get_member_choices(),
        book_choices=service.get_book_choices(),
        initial=initial,
    )
    if request.method == "POST" and form.is_valid():
        try:
            loan = service.borrow_book(
                member_id=form.cleaned_data["member"],
                book_id=form.cleaned_data["book"],
                borrowed_date=form.cleaned_data["borrowed_date"],
                issued_by=request.user,
            )
        except (LibraryError, ValidationError) as exc:
            form.add_error(None, _error_text(exc))
        else:
            messages.success(
                request,
                f'"{loan.book.title}" was issued to {loan.member.full_name}. Due on {loan.due_date:%b %d, %Y}.',
            )
            return redirect("borrow_list")
    return render(request, "borrow_form.html", {"nav": "borrowing", "form": form, "loan_days": service.loan_period_days})


# -------------------------------------------------------------------------- returns
@login_required
def return_list(request):
    q = request.GET.get("q", "").strip()
    page_obj, qs = _paginate(request, BorrowingService().list_active_borrowings(q))
    context = {"nav": "returns", "page_obj": page_obj, "qs": qs, "q": q, "today": timezone.localdate()}
    return render(request, "return_list.html", context)


@login_required
def return_history(request):
    q = request.GET.get("q", "").strip()
    page_obj, qs = _paginate(request, BorrowingService().list_return_history(q))
    return render(request, "return_history.html", {"nav": "returns", "page_obj": page_obj, "qs": qs, "q": q})


@login_required
@require_POST
def return_process(request, pk):
    form = ReturnForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Enter a valid return date.")
        return _redirect_back(request, "return_list")
    try:
        loan = BorrowingService().return_book(pk, returned_date=form.cleaned_data["returned_date"], received_by=request.user)
    except (LibraryError, ValidationError) as exc:
        messages.error(request, _error_text(exc))
    else:
        late = f" It was {loan.days_overdue} day(s) late." if loan.days_overdue else ""
        messages.success(request, f'"{loan.book.title}" returned by {loan.member.full_name}.{late}')
    return _redirect_back(request, "return_list")


# --------------------------------------------------------------------------- overdue
@login_required
def overdue_list(request):
    q = request.GET.get("q", "").strip()
    severity = request.GET.get("severity", "")
    page_obj, qs = _paginate(request, BorrowingService().list_overdue(q, severity))
    context = {"nav": "overdue", "page_obj": page_obj, "qs": qs, "q": q, "severity": severity, "today": timezone.localdate()}
    return render(request, "overdue_list.html", context)


# --------------------------------------------------------------------------- reports
def _report_filters(request):
    service = ReportService()
    form = ReportFilterForm(request.GET or None, categories=service.list_categories())
    filters = {"date_from": None, "date_to": None, "category": ""}
    if request.GET and form.is_valid():
        filters = {
            "date_from": form.cleaned_data["date_from"],
            "date_to": form.cleaned_data["date_to"],
            "category": form.cleaned_data["category"],
        }
    return service, form, filters


@login_required
def reports(request):
    service, form, filters = _report_filters(request)
    report = service.build_report(**filters)
    params = request.GET.copy()
    params.pop("page", None)
    context = {
        "nav": "reports", "form": form, "report": report, "chart_data": report["chart"],
        "qs": params.urlencode(), "row_limit": 25, "today": timezone.localdate(), "filters": filters,
        "export_kinds": ReportService.EXPORT_CHOICES,
    }
    return render(request, "reports.html", context)


FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _safe_cell(value):
    """Stop spreadsheet programs from running user-typed text that starts with = + - @ (or a tab/return) as a formula."""
    if isinstance(value, str) and value.startswith(FORMULA_PREFIXES):
        return "'" + value
    return value


@login_required
def report_export(request, kind):
    service, form, filters = _report_filters(request)
    table = _fetch(service.get_export_table, kind, filters["date_from"], filters["date_to"], filters["category"])
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="librasys_{table.filename}"'
    response.write("\ufeff")  # byte-order mark so Excel reads accents and special characters correctly
    writer = csv.writer(response)
    writer.writerow(table.headers)
    for row in table.rows:
        writer.writerow([_safe_cell(cell) for cell in row])
    return response


# ------------------------------------------------------------------------------ users
@admin_required
def user_list(request):
    q = request.GET.get("q", "").strip()
    service = UserService()
    users = [(user, service.ROLE_LABELS[service.role_of(user)]) for user in service.list_users(q)]
    return render(request, "user_list.html", {"nav": "users", "users": users, "q": q})


@admin_required
def user_create(request):
    form = UserCreateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            user = UserService().create_user(form.cleaned_data)
        except (LibraryError, ValidationError) as exc:
            form.add_error(None, _error_text(exc))
        else:
            messages.success(request, f'User "{user.get_username()}" was created.')
            return redirect("user_list")
    return render(request, "user_form.html", {"nav": "users", "form": form, "target": None})


@admin_required
def user_edit(request, pk):
    service = UserService()
    target = _fetch(service.get_user, pk)
    initial = {
        "first_name": target.first_name, "last_name": target.last_name, "email": target.email,
        "role": service.role_of(target), "is_active": target.is_active,
    }
    form = UserEditForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            service.update_user(pk, form.cleaned_data, acting_user=request.user)
        except (LibraryError, ValidationError) as exc:
            form.add_error(None, _error_text(exc))
        else:
            messages.success(request, f'User "{target.get_username()}" was updated.')
            return redirect("user_list")
    return render(request, "user_form.html", {"nav": "users", "form": form, "target": target})


@admin_required
def user_password(request, pk):
    service = UserService()
    target = _fetch(service.get_user, pk)
    form = AdminSetPasswordForm(request.POST or None, user=target)
    if request.method == "POST" and form.is_valid():
        user = service.reset_password(pk, form.cleaned_data["password1"])
        if user.pk == request.user.pk:
            update_session_auth_hash(request, user)  # keep the administrator signed in after changing their own password
        messages.success(request, f'The password for "{target.get_username()}" was changed.')
        return redirect("user_list")
    return render(request, "user_password.html", {"nav": "users", "form": form, "target": target})


@admin_required
@require_POST
def user_toggle_active(request, pk):
    service = UserService()
    target = _fetch(service.get_user, pk)
    try:
        updated = service.set_active(pk, not target.is_active, acting_user=request.user)
    except LibraryError as exc:
        messages.error(request, _error_text(exc))
    else:
        messages.success(request, f'"{updated.get_username()}" is now {"active" if updated.is_active else "inactive"}.')
    return redirect("user_list")


# ---------------------------------------------------------------------------- settings
@login_required
def settings_page(request):
    form = ProfileForm(
        request.POST or None,
        initial={"first_name": request.user.first_name, "last_name": request.user.last_name, "email": request.user.email},
    )
    if request.method == "POST" and form.is_valid():
        UserService().update_profile(request.user, form.cleaned_data)
        messages.success(request, "Your profile was updated.")
        return redirect("settings")
    context = {
        "nav": "settings", "form": form, "db": SystemService().get_database_status(),
        "loan_days": BorrowingService.loan_period_days, "time_zone": timezone.get_current_timezone_name(),
    }
    return render(request, "settings.html", context)


class LibraPasswordChangeView(SuccessMessageMixin, PasswordChangeView):
    template_name = "password_change.html"
    success_url = reverse_lazy("settings")
    success_message = "Your password was changed."

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        for field in form.fields.values():
            field.widget.attrs["class"] = "form-control"
        return form

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["nav"] = "settings"
        return context
