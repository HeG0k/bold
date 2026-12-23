# Универсальный маршрут реакций для постов, комментариев и сообщений чата.
from bson.errors import InvalidId
from bson.objectid import ObjectId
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

from app import mongo, socketio
from app.decorators import login_required
from app.reactions import (
    SUPPORTED_TARGET_TYPES,
    get_reactions_summary,
    is_valid_reaction_type,
    toggle_reaction,
)
from app.room_utils import make_user_room

reactions_bp = Blueprint("reactions", __name__, url_prefix="/reactions")


def wants_json():
    """JavaScript-запросы ждут JSON, обычные формы — редирект."""
    return (
        request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or request.accept_mimetypes.best == "application/json"
    )


def find_target(target_type, object_id):
    """Находит объект, к которому относится реакция."""
    if target_type == "post":
        return mongo.db.posts.find_one({"_id": object_id}, {"_id": 1})

    if target_type == "comment":
        return mongo.db.posts.find_one(
            {"comments.comment_id": object_id},
            {"_id": 1},
        )

    if target_type == "message":
        return mongo.db.messages.find_one(
            {"_id": object_id},
            {"sender_id": 1, "receiver_id": 1},
        )

    return None


def render_reactions_html(target_type, object_id, summary):
    """Рендерит кнопки реакций для одного объекта."""
    return render_template(
        "partials/_reactions.html",
        target_type=target_type,
        target_id=str(object_id),
        reactions=summary,
    )


@reactions_bp.route("/<target_type>/<target_id>", methods=["POST"])
@login_required
def toggle(target_type, target_id):
    """Ставит или убирает реакцию текущего пользователя."""

    if target_type not in SUPPORTED_TARGET_TYPES:
        abort(404)

    try:
        object_id = ObjectId(target_id)
    except (InvalidId, TypeError):
        abort(404)

    reaction_type = request.form.get("type", "").strip()

    if not is_valid_reaction_type(reaction_type):
        if wants_json():
            return (
                jsonify(
                    {
                        "success": False,
                        "message": "Неизвестный тип реакции.",
                    }
                ),
                400,
            )
        flash("Неизвестный тип реакции.", "error")
        return redirect(request.referrer or url_for("posts.feed"))

    target = find_target(target_type, object_id)

    if target is None:
        abort(404)

    # Реагировать на сообщение чата могут только его отправитель и получатель.
    if target_type == "message":
        participants = (target.get("sender_id"), target.get("receiver_id"))
        if g.user["_id"] not in participants:
            abort(403)

    summary = toggle_reaction(
        target_type,
        object_id,
        g.user["_id"],
        reaction_type,
    )
    html = render_reactions_html(target_type, object_id, summary)

    if target_type == "message":
        # Каждому участнику отправляем свой вариант разметки,
        # чтобы подсветка «моя реакция» была верной у обоих.
        participants = (target.get("sender_id"), target.get("receiver_id"))

        for participant_id in participants:
            if participant_id is None:
                continue

            participant_summary = get_reactions_summary(
                target_type,
                object_id,
                participant_id,
            )
            participant_html = render_reactions_html(
                target_type,
                object_id,
                participant_summary,
            )
            socketio.emit(
                "message_reactions",
                {
                    "message_id": str(object_id),
                    "html": participant_html,
                },
                to=make_user_room(participant_id),
            )

    if wants_json():
        return jsonify(
            {
                "success": True,
                "reactions": summary,
                "html": html,
            }
        )

    return redirect(request.referrer or url_for("posts.feed"))
