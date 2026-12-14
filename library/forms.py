"""Forms: validate user input and hand clean data to the services."""
from django import forms
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import Book, Member


class BootstrapFormMixin:
    """Adds Bootstrap 5 CSS classes to every widget."""

    def _apply_bootstrap(self):
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                css = "form-check-input"
            elif isinstance(widget, forms.Select):
                css = "form-select"
            else:
                css = "form-control"
            widget.attrs["class"] = f"{widget.attrs.get('class', '')} {css}".strip()


class BookForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Book
        # available_copies is deliberately absent: only borrowing/returning changes it.
        fields = ["isbn", "title", "author", "category", "publisher", "publication_year", "total_copies"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["total_copies"].help_text = "Copies currently borrowed are kept; you cannot go below them."
        self._apply_bootstrap()


class MemberForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Member
        fields = ["student_id", "full_name", "email", "course_year", "contact_number", "registration_date", "is_active"]
        widgets = {"registration_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()


class BorrowForm(BootstrapFormMixin, forms.Form):
    member = forms.TypedChoiceField(coerce=int, label="Member")
    book = forms.TypedChoiceField(coerce=int, label="Book")
    borrowed_date = forms.DateField(
        label="Borrowing date",
        initial=timezone.localdate,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )

    def __init__(self, *args, member_choices=(), book_choices=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["member"].choices = [("", "Select a member...")] + list(member_choices)
        self.fields["book"].choices = [("", "Select an available book...")] + list(book_choices)
        self._apply_bootstrap()


class ReturnForm(forms.Form):
    returned_date = forms.DateField(required=False)


class ReportFilterForm(BootstrapFormMixin, forms.Form):
    date_from = forms.DateField(required=False, label="From", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    date_to = forms.DateField(required=False, label="To", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    category = forms.ChoiceField(required=False, label="Category")

    def __init__(self, *args, categories=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].choices = [("", "All categories")] + [(c, c) for c in categories]
        self._apply_bootstrap()

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get("date_from"), cleaned.get("date_to")
        if start and end and start > end:
            raise ValidationError("The start date must not be after the end date.")
        return cleaned


ROLE_CHOICES = [("librarian", "Librarian"), ("admin", "Administrator")]


class _PasswordPairMixin:
    """Two matching password fields, checked with Django's password validators."""

    password_user = None  # the account the password is for (lets Django reject passwords too close to the username)

    def clean(self):
        cleaned = super().clean()
        first, second = cleaned.get("password1"), cleaned.get("password2")
        if first and second:
            if first != second:
                self.add_error("password2", "The two passwords do not match.")
            else:
                try:
                    validate_password(first, user=self.password_user)
                except ValidationError as exc:
                    self.add_error("password1", exc)
        return cleaned


class UserCreateForm(_PasswordPairMixin, BootstrapFormMixin, forms.Form):
    username = forms.CharField(max_length=150)
    first_name = forms.CharField(max_length=150, required=False)
    last_name = forms.CharField(max_length=150, required=False)
    email = forms.EmailField(required=False)
    role = forms.ChoiceField(choices=ROLE_CHOICES, initial="librarian")
    password1 = forms.CharField(label="Password", widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    password2 = forms.CharField(label="Confirm password", widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()


class UserEditForm(BootstrapFormMixin, forms.Form):
    first_name = forms.CharField(max_length=150, required=False)
    last_name = forms.CharField(max_length=150, required=False)
    email = forms.EmailField(required=False)
    role = forms.ChoiceField(choices=ROLE_CHOICES)
    is_active = forms.BooleanField(required=False, label="Account active")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()


class AdminSetPasswordForm(_PasswordPairMixin, BootstrapFormMixin, forms.Form):
    password1 = forms.CharField(label="New password", widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    password2 = forms.CharField(label="Confirm new password", widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def __init__(self, *args, user=None, **kwargs):
        self.password_user = user
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()


class ProfileForm(BootstrapFormMixin, forms.Form):
    first_name = forms.CharField(max_length=150, required=False)
    last_name = forms.CharField(max_length=150, required=False)
    email = forms.EmailField(required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()
