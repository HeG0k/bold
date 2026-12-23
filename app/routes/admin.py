# Админ-панель: блокировка пользователей и удаление любых постов.
from bson.errors import InvalidId
from bson.objectid import ObjectId
from flask import (
    Blueprint,
    abort,
    flash,
    g,
    redirect,
    render_template,
    url_for,
)

from app import mongo
from app.decorators import admin_required
from app.media import remove_upload_file

# Все адреса раздела начинаются с /admin.
admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.route("/")
@admin_required
def dashboard():
    """Главная страница администратора."""

    users = list(
        mongo.db.users.find({}, {"password_hash": 0}).sort("created_at", 1)
    )

    posts = list(
        mongo.db.posts.find(
            {},
            {
                "text": 1,
                "author_username": 1,
                "created_at": 1,
                "image": 1,
                "community_id": 1,
            },
        ).sort("created_at", -1)
    )

    stats = {
        "users": mongo.db.users.count_documents({}),
        "active_users": mongo.db.users.count_documents({"is_active": True}),
        "posts": mongo.db.posts.count_documents({}),
        "communities": mongo.db.communities.count_documents({}),
    }

    return render_template(
        "admin/dashboard.html",
        users=users,
        posts=posts,
        stats=stats,
    )


@admin_bp.route("/users/<user_id>/toggle-ban", methods=["POST"])
@admin_required
def toggle_ban(user_id):
    """Меняет is_active пользователя: банит или разбанивает."""

    try:
        object_id = ObjectId(user_id)
    except (InvalidId, TypeError):
        abort(404)

    user = mongo.db.users.find_one({"_id": object_id})

    if user is None:
        abort(404)

    # Себя блокировать нельзя, иначе можно случайно потерять доступ.
    if user["_id"] == g.user["_id"]:
        flash("Нельзя заблокировать собственный аккаунт.", "error")
        return redirect(url_for("admin.dashboard"))

    new_status = not user.get("is_active", True)

    mongo.db.users.update_one(
        {"_id": object_id},
        {"$set": {"is_active": new_status}},
    )

    if new_status:
        flash(f"Пользователь {user['username']} разблокирован.", "success")
    else:
        flash(f"Пользователь {user['username']} заблокирован.", "info")

    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/posts/<post_id>/delete", methods=["POST"])
@admin_required
def delete_post(post_id):
    """Администратор может удалить любой пост."""

    try:
        object_id = ObjectId(post_id)
    except (InvalidId, TypeError):
        abort(404)

    post = mongo.db.posts.find_one({"_id": object_id})

    if post is None:
        abort(404)

    # Удаляем прикреплённые к посту файлы с диска.
    remove_upload_file(post.get("image"))
    remove_upload_file(post.get("video"))

    mongo.db.posts.delete_one({"_id": object_id})

    flash("Пост удалён администратором.", "info")
    return redirect(url_for("admin.dashboard"))
