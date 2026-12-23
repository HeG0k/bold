# Сообщества: список, создание, страница группы и вступление.
import re
from datetime import datetime

from bson.errors import InvalidId
from bson.objectid import ObjectId
from flask import (
    Blueprint,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    url_for,
)

from app import mongo
from app.decorators import login_required
from app.routes.posts import add_post_display_data

# Все адреса раздела начинаются с /communities.
communities_bp = Blueprint("communities", __name__, url_prefix="/communities")


@communities_bp.route("/")
@login_required
def list_communities():
    """Показывает все сообщества сети."""

    communities = list(mongo.db.communities.find().sort("created_at", -1))

    return render_template("communities/list.html", communities=communities)


@communities_bp.route("/create", methods=["GET", "POST"])
@login_required
def create_community():
    """Создание новой группы."""

    name = ""
    description = ""

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()

        if len(name) < 3 or len(name) > 80:
            flash("Название сообщества должно быть от 3 до 80 символов.", "error")
            return render_template(
                "communities/create.html",
                name=name,
                description=description,
            )

        if len(description) > 500:
            flash("Описание не должно быть длиннее 500 символов.", "error")
            return render_template(
                "communities/create.html",
                name=name,
                description=description,
            )

        # Не разрешаем две группы с одинаковыми названиями.
        existing = mongo.db.communities.find_one(
            {"name": {"$regex": f"^{re.escape(name)}$", "$options": "i"}}
        )

        if existing is not None:
            flash("Сообщество с таким названием уже существует.", "error")
            return render_template(
                "communities/create.html",
                name=name,
                description=description,
            )

        result = mongo.db.communities.insert_one(
            {
                "name": name,
                "description": description,
                "avatar": "",
                "creator_id": g.user["_id"],
                "members": [g.user["_id"]],
                "created_at": datetime.now(),
            }
        )

        flash("Сообщество создано.", "success")
        return redirect(
            url_for("communities.view_community", community_id=result.inserted_id)
        )

    return render_template(
        "communities/create.html",
        name=name,
        description=description,
    )


@communities_bp.route("/<community_id>")
@login_required
def view_community(community_id):
    """Страница сообщества и его лента постов."""

    try:
        object_id = ObjectId(community_id)
    except (InvalidId, TypeError):
        abort(404)

    community = mongo.db.communities.find_one({"_id": object_id})

    if community is None:
        abort(404)

    posts = list(
        mongo.db.posts.find({"community_id": object_id}).sort("created_at", -1)
    )
    add_post_display_data(posts)

    is_member = g.user["_id"] in community.get("members", [])
    is_creator = community.get("creator_id") == g.user["_id"]

    return render_template(
        "communities/view.html",
        community=community,
        posts=posts,
        is_member=is_member,
        is_creator=is_creator,
    )


@communities_bp.route("/<community_id>/membership", methods=["POST"])
@login_required
def toggle_membership(community_id):
    """Кнопка «Вступить / Выйти»."""

    try:
        object_id = ObjectId(community_id)
    except (InvalidId, TypeError):
        abort(404)

    community = mongo.db.communities.find_one({"_id": object_id})

    if community is None:
        abort(404)

    members = community.get("members", [])
    is_member = g.user["_id"] in members

    if is_member:
        # Создатель не может выйти из собственной группы,
        # иначе в ней не останется ответственного человека.
        if community.get("creator_id") == g.user["_id"]:
            flash("Создатель не может выйти из своего сообщества.", "error")
            return redirect(
                url_for("communities.view_community", community_id=object_id)
            )

        mongo.db.communities.update_one(
            {"_id": object_id},
            {"$pull": {"members": g.user["_id"]}},
        )
        flash("Вы вышли из сообщества.", "info")
    else:
        mongo.db.communities.update_one(
            {"_id": object_id},
            {"$addToSet": {"members": g.user["_id"]}},
        )
        flash("Вы вступили в сообщество.", "success")

    return redirect(url_for("communities.view_community", community_id=object_id))
