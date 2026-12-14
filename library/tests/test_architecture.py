"""Verify the Repository Pattern is really used, not just described."""
import ast
from pathlib import Path

from django.test import SimpleTestCase

LIBRARY = Path(__file__).resolve().parent.parent


def _tree(name):
    return ast.parse((LIBRARY / name).read_text(encoding="utf-8"))


def _imports_from(tree):
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            modules.add(("." * node.level) + (node.module or ""))
    return modules


def _orm_calls(tree):
    """Attribute names that mean 'talking to the database' when used on a model."""
    return {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute) and n.attr in {"objects", "raw", "cursor"}}


class RepositoryPatternTests(SimpleTestCase):
    def test_views_never_import_models_or_repositories(self):
        imports = _imports_from(_tree("views.py"))
        self.assertNotIn(".models", imports)
        self.assertNotIn(".repositories", imports)
        self.assertIn(".services", imports)

    def test_views_contain_no_orm_queries(self):
        self.assertEqual(_orm_calls(_tree("views.py")), set())

    def test_services_contain_no_orm_queries_and_use_repositories(self):
        tree = _tree("services.py")
        self.assertEqual(_orm_calls(tree), set())
        self.assertIn(".repositories", _imports_from(tree))

    def test_repositories_are_where_the_orm_lives(self):
        tree = _tree("repositories.py")
        self.assertIn("objects", _orm_calls(tree))
        self.assertIn(".models", _imports_from(tree))

    def test_required_repository_methods_exist(self):
        from library.repositories import BookRepository, BorrowRepository, MemberRepository

        for cls, names in {
            BookRepository: ["get_all_books", "get_book_by_id", "create_book", "update_book", "delete_book", "search_books"],
            MemberRepository: ["get_all_members", "get_member_by_id", "create_member", "update_member", "search_members"],
            BorrowRepository: ["get_all_borrowings", "get_active_borrowings", "create_borrowing", "get_borrowing_by_id", "update_borrowing_status"],
        }.items():
            for name in names:
                self.assertTrue(callable(getattr(cls, name, None)), f"{cls.__name__}.{name} is missing")

    def test_borrow_and_return_use_database_transactions(self):
        source = (LIBRARY / "services.py").read_text(encoding="utf-8")
        self.assertGreaterEqual(source.count("transaction.atomic()"), 2)
