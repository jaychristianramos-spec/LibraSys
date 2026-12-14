from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("search/", views.global_search, name="search"),
    path("status/", views.status, name="status"),
    path("login/", auth_views.LoginView.as_view(template_name="login.html", redirect_authenticated_user=True), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    # books
    path("books/", views.book_list, name="book_list"),
    path("books/new/", views.book_create, name="book_create"),
    path("books/<int:pk>/", views.book_detail, name="book_detail"),
    path("books/<int:pk>/edit/", views.book_edit, name="book_edit"),
    path("books/<int:pk>/delete/", views.book_delete, name="book_delete"),
    # members
    path("members/", views.member_list, name="member_list"),
    path("members/new/", views.member_create, name="member_create"),
    path("members/<int:pk>/", views.member_detail, name="member_detail"),
    path("members/<int:pk>/edit/", views.member_edit, name="member_edit"),
    path("members/<int:pk>/toggle/", views.member_toggle_active, name="member_toggle"),
    # borrowing and returns
    path("borrowing/", views.borrow_list, name="borrow_list"),
    path("borrowing/new/", views.borrow_create, name="borrow_create"),
    path("returns/", views.return_list, name="return_list"),
    path("returns/history/", views.return_history, name="return_history"),
    path("returns/<int:pk>/process/", views.return_process, name="return_process"),
    path("overdue/", views.overdue_list, name="overdue_list"),
    # reports
    path("reports/", views.reports, name="reports"),
    path("reports/export/<str:kind>/", views.report_export, name="report_export"),
    # user management and settings
    path("users/", views.user_list, name="user_list"),
    path("users/new/", views.user_create, name="user_create"),
    path("users/<int:pk>/edit/", views.user_edit, name="user_edit"),
    path("users/<int:pk>/password/", views.user_password, name="user_password"),
    path("users/<int:pk>/toggle/", views.user_toggle_active, name="user_toggle"),
    path("settings/", views.settings_page, name="settings"),
    path("settings/password/", views.LibraPasswordChangeView.as_view(), name="password_change"),
]
