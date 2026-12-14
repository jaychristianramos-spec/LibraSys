"""HTTP layer. Views only use forms and services; they never query the database.

Every view follows the same shape: read the request, call a service, then
render a template or redirect.
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .exceptions import LibraryError, RecordNotFoundError
from .forms import BookForm, BorrowForm, MemberForm, ReturnForm
from .services import BookService, BorrowingService, MemberService, SystemService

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
@login_required
def home(request):
    return redirect("book_list")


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
