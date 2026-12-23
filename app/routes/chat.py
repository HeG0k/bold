# Личные сообщения: список диалогов, окно переписки и отправка вложений.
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

from app import mongo
from app.chat_utils import (
    create_message,
    delete_chat_messages,
    emit_chat_deleted,
    emit_new_message,
)
from app.decorators import login_required
from app.media import (
    get_uploaded_media,
    remove_upload_file,
    save_media_file,
)
from app.reactions import (
    REACTION_TYPES,
    build_reactions_summary,
    get_reactions_for_targets,
)
from app.room_utils import make_room_name

# Все адреса раздела начинаются с /chat.
chat_bp = Blueprint("chat", __name__, url_prefix="/chat")


def wants_json():
    """JavaScript-запросы ждут JSON, обычные формы — редирект."""
    return (
        request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or request.accept_mimetypes.best == "application/json"
    )


@chat_bp.route("/")
@login_required
def dialogues():
    """Список всех диалогов текущего пользователя."""

    my_id = g.user["_id"]

    # Берём все сообщения, где пользователь отправитель или получатель.
    # Сортируем от новых к старым.
    all_messages = list(
        mongo.db.messages.find(
            {
                "$or": [
                    {"sender_id": my_id},
                    {"receiver_id": my_id},
                ]
            }
        ).sort("created_at", -1)
    )

    dialogues_list = []
    seen_user_ids = set()

    for message in all_messages:
        if message["sender_id"] == my_id:
            other_id = message["receiver_id"]
        else:
            other_id = message["sender_id"]

        # Для каждого собеседника нужен только последний диалог.
        if other_id in seen_user_ids:
            continue

        seen_user_ids.add(other_id)

        other_user = mongo.db.users.find_one(
            {"_id": other_id, "is_active": True}
        )

        if other_user is None:
            continue

        dialogues_list.append(
            {
                "user": other_user,
                "last_message": message,
            }
        )

    return render_template("chat/dialogues.html", dialogues=dialogues_list)


@chat_bp.route("/<user_id>")
@login_required
def room(user_id):
    """История переписки с одним пользователем."""

    try:
        other_id = ObjectId(user_id)
    except (InvalidId, TypeError):
        abort(404)

    other_user = mongo.db.users.find_one(
        {"_id": other_id, "is_active": True}
    )

    if other_user is None:
        abort(404)

    if other_user["_id"] == g.user["_id"]:
        flash("Нельзя открыть переписку с самим собой.", "error")
        return redirect(url_for("chat.dialogues"))

    my_id = g.user["_id"]

    # Находим все сообщения между двумя пользователями в обе стороны.
    messages = list(
        mongo.db.messages.find(
            {
                "$or": [
                    {"sender_id": my_id, "receiver_id": other_id},
                    {"sender_id": other_id, "receiver_id": my_id},
                ]
            }
        ).sort("created_at", 1)
    )

    # Подгружаем реакции на сообщения одним запросом.
    message_ids = [message["_id"] for message in messages]
    message_reactions = get_reactions_for_targets(
        "message",
        message_ids,
        my_id,
    )

    for message in messages:
        message["reactions"] = message_reactions.get(
            message["_id"],
            build_reactions_summary([], my_id),
        )

    room_name = make_room_name(my_id, other_id)

    return render_template(
        "chat/room.html",
        other_user=other_user,
        messages=messages,
        room_name=room_name,
        my_id=str(my_id),
        other_id=str(other_id),
        reaction_types=list(REACTION_TYPES.values()),
    )


@chat_bp.route("/<user_id>/send", methods=["POST"])
@login_required
def send_message(user_id):
    """Отправляет текст, эмодзи или файл и рассылает сообщение в реальном времени."""

    try:
        other_id = ObjectId(user_id)
    except (InvalidId, TypeError):
        abort(404)

    other_user = mongo.db.users.find_one(
        {"_id": other_id, "is_active": True}
    )

    if other_user is None:
        abort(404)

    if other_id == g.user["_id"]:
        if wants_json():
            return (
                jsonify(
                    {
                        "success": False,
                        "message": "Нельзя отправить сообщение самому себе.",
                    }
                ),
                400,
            )
        flash("Нельзя отправить сообщение самому себе.", "error")
        return redirect(url_for("chat.dialogues"))

    def send_error(message):
        if wants_json():
            return jsonify({"success": False, "message": message}), 400
        flash(message, "error")
        return redirect(url_for("chat.room", user_id=other_id))

    text = request.form.get("text", "").strip()
    media_file = get_uploaded_media()

    if not text and media_file is None:
        return send_error("Сообщение не может быть пустым.")

    if len(text) > 1000:
        return send_error("Сообщение длиннее 1000 символов.")

    image = ""
    video = ""
    video_mime = ""

    if media_file is not None:
        saved_media = save_media_file(media_file)

        if saved_media is None:
            return send_error("Не удалось загрузить файл.")

        media_kind, media_filename, mime = saved_media

        if media_kind == "image":
            image = media_filename
        elif media_kind == "video":
            video = media_filename
            video_mime = mime

    try:
        message = create_message(
            g.user,
            other_id,
            text=text,
            image=image,
            video=video,
            video_mime=video_mime,
        )
    except Exception:
        # Если сообщение не сохранилось, не оставляем файл на диске.
        remove_upload_file(image)
        remove_upload_file(video)
        raise

    payload = emit_new_message(message, g.user["username"])

    if wants_json():
        return jsonify({"success": True, "message": payload})

    return redirect(url_for("chat.room", user_id=other_id))


@chat_bp.route("/<user_id>/delete", methods=["POST"])
@login_required
def delete_chat(user_id):
    """Удаляет переписку с пользователем у обоих участников."""

    try:
        other_id = ObjectId(user_id)
    except (InvalidId, TypeError):
        abort(404)

    other_user = mongo.db.users.find_one({"_id": other_id})

    if other_user is None:
        abort(404)

    if other_id == g.user["_id"]:
        flash("Нельзя удалить переписку с самим собой.", "error")
        return redirect(url_for("chat.dialogues"))

    # Удаляем сообщения, файлы и реакции — переписка исчезает у обоих.
    delete_chat_messages(g.user["_id"], other_id)
    emit_chat_deleted(g.user["_id"], other_id, g.user["_id"])

    flash(f"Переписка с {other_user['username']} удалена.", "info")
    return redirect(url_for("chat.dialogues"))
