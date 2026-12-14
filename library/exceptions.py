"""Domain exceptions raised by the service layer.

Views catch LibraryError and show the message to the user, so every message
is written for a human reader.
"""


class LibraryError(Exception):
    """Base class for every business-rule violation."""


class RecordNotFoundError(LibraryError):
    """The requested book, member or borrowing does not exist."""


class BookNotAvailableError(LibraryError):
    """No copies of the book are currently available."""


class MemberInactiveError(LibraryError):
    """Only active members may borrow books."""


class DuplicateLoanError(LibraryError):
    """The member already holds an unreturned copy of this book."""


class LoanAlreadyReturnedError(LibraryError):
    """The borrowing was already returned and cannot be returned twice."""


class InvalidCopiesError(LibraryError):
    """Total copies would drop below the number of copies currently borrowed."""


class BookDeletionError(LibraryError):
    """The book has borrowing history, so deleting it would break record integrity."""


class InvalidDateError(LibraryError):
    """A borrowing or return date is not allowed."""


class InventoryError(LibraryError):
    """Copy counts are inconsistent (this should never happen)."""


class UserManagementError(LibraryError):
    """A user-account rule was broken (duplicate username, removing the last administrator, ...)."""
