from .services import DashboardService


def notifications(request):
    """Adds the overdue count used by the notification bell in the top bar."""
    if not request.user.is_authenticated:
        return {}
    return {"overdue_count": DashboardService().count_overdue()}
