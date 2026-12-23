# Регистрация, вход и выход.
# Пароли никогда не храним в открытом виде — только их хэш.
import re
from datetime import datetime

from flask import (
    Blueprint,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from app import mongo

# Blueprint — это отдельный набор страниц сайта.
# URL-префикса нет, поэтому адреса будут /login, /register и /logout.
auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Страница создания нового аккаунта."""

    # Уже вошедшему пользователю регистрация не нужна.
    if getattr(g, "user", None) is not None:
        return redirect(url_for("posts.feed"))

    username = ""
    email = ""

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        password_again = request.form.get("password_again", "")

        # Простые проверки формы. Такой код легко читать и объяснять.
        if len(username) < 3 or len(username) > 30:
            flash("Имя пользователя должно быть от 3 до 30 символов.", "error")
            return render_template("auth/register.html", username=username, email=email)

        if not all(char.isalnum() or char == "_" for char in username):
            flash(
                "В имени пользователя можно использовать латинские буквы, "
                "цифры и знак подчеркивания (_).",
                "error",
            )
            return render_template("auth/register.html", username=username, email=email)

        if "@" not in email or "." not in email.split("@")[-1]:
            flash("Введите корректный email.", "error")
            return render_template("auth/register.html", username=username, email=email)

        if len(password) < 6:
            flash("Пароль должен содержать хотя бы 6 символов.", "error")
            return render_template("auth/register.html", username=username, email=email)

        if password != password_again:
            flash("Пароли не совпадают.", "error")
            return render_template("auth/register.html", username=username, email=email)

        # Ищем совпадения без учёта регистра, чтобы нельзя было создать
        # пользователей Admin и admin.
        existing_user = mongo.db.users.find_one(
            {
                "$or": [
                    {
                        "username": {
                            "$regex": f"^{re.escape(username)}$",
                            "$options": "i",
                        }
                    },
                    {"email": email},
                ]
            }
        )

        if existing_user is not None:
            flash("Пользователь с таким именем или email уже существует.", "error")
            return render_template("auth/register.html", username=username, email=email)

        # Создаём документ пользователя по схеме коллекции users.
        mongo.db.users.insert_one(
            {
                "username": username,
                "email": email,
                "password_hash": generate_password_hash(password),
                "avatar": "",
                "bio": "",
                "role": "user",
                "is_active": True,
                "following": [],
                "followers": [],
                "created_at": datetime.now(),
            }
        )

        flash("Регистрация прошла успешно. Теперь можно войти.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/register.html", username=username, email=email)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Вход по имени пользователя или email."""

    if getattr(g, "user", None) is not None:
        return redirect(url_for("posts.feed"))

    login_value = ""

    if request.method == "POST":
        login_value = request.form.get("login", "").strip()
        password = request.form.get("password", "")

        # Пользователь может войти как по username, так и по email.
        user = mongo.db.users.find_one(
            {
                "$or": [
                    {
                        "username": {
                            "$regex": f"^{re.escape(login_value)}$",
                            "$options": "i",
                        }
                    },
                    {"email": login_value.lower()},
                ]
            }
        )

        if user is None or not check_password_hash(user["password_hash"], password):
            flash("Неверное имя пользователя или пароль.", "error")
            return render_template("auth/login.html", login_value=login_value)

        # Забаненный пользователь не может войти даже с правильным паролем.
        if not user.get("is_active", True):
            flash("Этот аккаунт заблокирован администратором.", "error")
            return render_template("auth/login.html", login_value=login_value)

        # Сохраняем в сессии ID и роль пользователя.
        session.clear()
        session["user_id"] = str(user["_id"])
        session["role"] = user.get("role", "user")

        flash(f"Вы вошли как {user['username']}.", "success")
        return redirect(url_for("posts.feed"))

    return render_template("auth/login.html", login_value=login_value)


@auth_bp.route("/logout")
def logout():
    """Выход из аккаунта."""

    session.clear()
    flash("Вы вышли из аккаунта.", "info")
    return redirect(url_for("auth.login"))
