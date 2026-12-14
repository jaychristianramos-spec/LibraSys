"""Forms: validate user input and hand clean data to the services."""
from django import forms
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
