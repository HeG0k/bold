# Простые декораторы для защиты страниц.
# Декоратор — это функция, которая оборачивает другую функцию
# и выполняет проверку до её вызова.
from functools import wraps

from flask import abort, flash, g, redirect, url_for


def login_required(view):
    """Пускать на страницу только авторизованных пользователей."""

    @wraps(view)
    def wrapped_view(*args, **kwargs):
        # g.user заполняется в app/__init__.py перед каждым запросом.
        if getattr(g, "user", None) is None:
            flash("Сначала войдите в аккаунт.", "error")
            return redirect(url_for("auth.login"))

        return view(*args, **kwargs)

    return wrapped_view


def admin_required(view):
    """Пускать на страницу только администратора."""

    @wraps(view)
    def wrapped_view(*args, **kwargs):
        user = getattr(g, "user", None)

        if user is None:
            flash("Сначала войдите в аккаунт.", "error")
            return redirect(url_for("auth.login"))

        if user.get("role") != "admin":
            # 403 — «доступ запрещён».
            abort(403)

        return view(*args, **kwargs)

    return wrapped_view
