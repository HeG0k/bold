# Общие операции с сообщениями чата: сохранение, подготовка данных для
# JavaScript и рассылка через Socket.IO. Используется и сокетом, и HTTP-маршрутом
# загрузки файлов, чтобы не дублировать код.
from datetime import datetime

from flask import render_template, url_for

from app import mongo, socketio
from app.reactions import REACTION_EMOJIS, build_reactions_summary
from app.room_utils import make_room_name


def is_emoji_message(text, image="", video=""):
    """Проверяет, является ли сообщение отдельным эмодзи из набора реакций."""
    return not image and not video and text in REACTION_EMOJIS


def create_message(sender, receiver_id, text="", image="", video="", video_mime=""):
    """Создаёт документ сообщения и возвращает его вместе с _id."""
    created_at = datetime.now()
    message = {
        "sender_id": sender["_id"],
        "receiver_id": receiver_id,
        "text": text,
        "image": image,
        "video": video,
        "video_mime": video_mime,
        "kind": "emoji" if is_emoji_message(text, image, video) else "text",
        "created_at": created_at,
    }

    result = mongo.db.messages.insert_one(message)
    message["_id"] = result.inserted_id
    return message


def build_message_payload(message, sender_username):
    """Собирает данные нового сообщения для шаблона чата и JavaScript."""
    message_id = message["_id"]
    image = message.get("image", "")
    video = message.get("video", "")

    reactions_html = render_template(
        "partials/_reactions.html",
        target_type="message",
        target_id=str(message_id),
        reactions=build_reactions_summary([], None),
    )

    return {
        "message_id": str(message_id),
        "sender_id": str(message["sender_id"]),
        "receiver_id": str(message["receiver_id"]),
        "sender_username": sender_username,
        "text": message.get("text", ""),
        "kind": message.get("kind", "text"),
        "image_url": (
            url_for("static", filename=f"uploads/{image}") if image else ""
        ),
        "video_url": (
            url_for("static", filename=f"uploads/{video}") if video else ""
        ),
        "video_mime": message.get("video_mime", ""),
        "time": message["created_at"].strftime("%H:%M"),
        "reactions_html": reactions_html,
    }


def emit_new_message(message, sender_username):
    """Отправляет новое сообщение обоим участникам комнаты и возвращает данные."""
    payload = build_message_payload(message, sender_username)
    socketio.emit(
        "new_message",
        payload,
        to=make_room_name(message["sender_id"], message["receiver_id"]),
    )
    return payload
