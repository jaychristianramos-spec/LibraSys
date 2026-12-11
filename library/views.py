from django.db import connection
from django.shortcuts import render


def status(request):
    """Part A status page: proves the web container can talk to PostgreSQL."""
    context = {"db_ok": False, "db_version": "", "db_name": "", "db_host": ""}
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT version()")
            context["db_version"] = cursor.fetchone()[0]
        context["db_ok"] = True
    except Exception as exc:  # shown on the page so connection problems are easy to diagnose
        context["db_error"] = str(exc)
    context["db_name"] = connection.settings_dict["NAME"]
    context["db_host"] = connection.settings_dict["HOST"]
    return render(request, "status.html", context)
