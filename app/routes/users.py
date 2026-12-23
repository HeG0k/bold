# Профиль пользователя, редактирование, подписки и поиск людей.
import re

from flask import (
    Blueprint,
    abort,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)

from app import mongo
from app.decorators import login_required
from app.media import remove_upload_file, save_image
from app.routes.posts import add_post_display_data

# Все адреса этого файла начинаются с /users.
users_bp = Blueprint("users", __name__, url_prefix="/users")


def save_avatar(uploaded_file):
    """Сохраняет новую аватарку через общую проверку изображений."""
    return save_image(uploaded_file, prefix="avatar_")


@users_bp.route("/<username>")
@login_required
def profile(username):
    """Показывает профиль пользователя и все его записи."""

    user = mongo.db.users.find_one({"username": username})

    # Заблокированные профили обычным пользователям не показываем.
    if user is None or not user.get("is_active", True):
        abort(404)

    posts = list(
        mongo.db.posts.find({"author_id": user["_id"]}).sort("created_at", -1)
    )
    add_post_display_data(posts)

    # Достаём документы подписчиков и подписок для списков в профиле.
    follower_ids = user.get("followers", [])
    following_ids = user.get("following", [])

    followers = list(
        mongo.db.users.find(
            {"_id": {"$in": follower_ids}, "is_active": True},
            {"username": 1, "avatar": 1},
        ).sort("username", 1)
    )

    following_users = list(
        mongo.db.users.find(
            {"_id": {"$in": following_ids}, "is_active": True},
            {"username": 1, "avatar": 1},
        ).sort("username", 1)
    )

    # Подписан ли текущий пользователь на владельца профиля.
    is_following = g.user["_id"] in follower_ids

    return render_template(
        "users/profile.html",
        user=user,
        posts=posts,
        followers=followers,
        following_users=following_users,
        is_following=is_following,
    )


@users_bp.route("/<username>/edit", methods=["GET", "POST"])
@login_required
def edit_profile(username):
    """Редактировать можно только собственный профиль."""

    if g.user["username"] != username:
        abort(403)

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        bio = request.form.get("bio", "").strip()
        avatar_file = request.files.get("avatar")

        if "@" not in email or "." not in email.split("@")[-1]:
            flash("Введите корректный email.", "error")
            return redirect(url_for("users.edit_profile", username=username))

        if len(bio) > 300:
            flash("Описание «О себе» должно быть не длиннее 300 символов.", "error")
            return redirect(url_for("users.edit_profile", username=username))

        # Email должен быть уникальным у других пользователей.
        email_owner = mongo.db.users.find_one(
            {"email": email, "_id": {"$ne": g.user["_id"]}}
        )

        if email_owner is not None:
            flash("Этот email уже занят другим пользователем.", "error")
            return redirect(url_for("users.edit_profile", username=username))

        avatar_name = save_avatar(avatar_file)

        if avatar_name is None:
            flash(
                "Аватарка должна быть изображением в формате JPG, PNG, GIF или WEBP.",
                "error",
            )
            return redirect(url_for("users.edit_profile", username=username))

        changes = {
            "email": email,
            "bio": bio,
        }

        # Если новую аватарку не выбрали, оставляем старую.
        if avatar_name:
            changes["avatar"] = avatar_name

        mongo.db.users.update_one(
            {"_id": g.user["_id"]},
            {"$set": changes},
        )

        # Старый файл аватарки больше не нужен.
        if avatar_name and g.user.get("avatar"):
            remove_upload_file(g.user["avatar"])

        flash("Профиль обновлён.", "success")
        return redirect(url_for("users.profile", username=username))

    return render_template("users/edit_profile.html", user=g.user)


@users_bp.route("/<username>/follow", methods=["POST"])
@login_required
def toggle_follow(username):
    """Подписаться на пользователя или отписаться от него."""

    target = mongo.db.users.find_one({"username": username})

    if target is None or not target.get("is_active", True):
        abort(404)

    if target["_id"] == g.user["_id"]:
        flash("Нельзя подписаться на самого себя.", "error")
        return redirect(url_for("users.profile", username=username))

    already_following = g.user["_id"] in target.get("followers", [])

    if already_following:
        # Убираем друг друга из списков.
        mongo.db.users.update_one(
            {"_id": g.user["_id"]},
            {"$pull": {"following": target["_id"]}},
        )
        mongo.db.users.update_one(
            {"_id": target["_id"]},
            {"$pull": {"followers": g.user["_id"]}},
        )
        flash(f"Вы отписались от {target['username']}.", "info")
    else:
        # $addToSet не создаёт повторяющихся записей.
        mongo.db.users.update_one(
            {"_id": g.user["_id"]},
            {"$addToSet": {"following": target["_id"]}},
        )
        mongo.db.users.update_one(
            {"_id": target["_id"]},
            {"$addToSet": {"followers": g.user["_id"]}},
        )
        flash(f"Вы подписались на {target['username']}.", "success")

    return redirect(url_for("users.profile", username=username))


@users_bp.route("/search")
@login_required
def search():
    """Поиск пользователей по имени и описанию профиля."""

    query_text = request.args.get("q", "").strip()
    found_users = []

    if query_text:
        # re.escape защищает поиск от специальных символов регулярных выражений.
        safe_query = re.escape(query_text)

        found_users = list(
            mongo.db.users.find(
                {
                    "is_active": True,
                    "$or": [
                        {
                            "username": {
                                "$regex": safe_query,
                                "$options": "i",
                            }
                        },
                        {
                            "bio": {
                                "$regex": safe_query,
                                "$options": "i",
                            }
                        },
                    ],
                },
                {"password_hash": 0},
            )
            .sort("username", 1)
            .limit(50)
        )

    # Живой поиск из JavaScript получает список пользователей в JSON.
    if (
        request.args.get("format") == "json"
        or request.headers.get("X-Requested-With") == "XMLHttpRequest"
    ):
        users_json = []

        for user in found_users:
            avatar_url = ""
            if user.get("avatar"):
                avatar_url = url_for(
                    "static",
                    filename=f"uploads/{user['avatar']}",
                )

            users_json.append(
                {
                    "username": user["username"],
                    "bio": user.get("bio", ""),
                    "avatar_url": avatar_url,
                    "profile_url": url_for(
                        "users.profile",
                        username=user["username"],
                    ),
                }
            )

        return jsonify(
            {
                "success": True,
                "users": users_json,
                "count": len(users_json),
            }
        )

    return render_template(
        "users/search.html",
        users=found_users,
        query_text=query_text,
    )
