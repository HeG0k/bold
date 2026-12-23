# Обработчики Socket.IO для чата в реальном времени.
# Клиент подключается к комнате двух пользователей и обменивается событиями.
from bson.errors import InvalidId
from bson.objectid import ObjectId
from flask import session
from flask_socketio import emit, join_room

from app import mongo
from app.chat_utils import create_message, emit_new_message
from app.room_utils import make_room_name, make_user_room


def get_active_user():
    """Находит пользователя из сессии Socket.IO и проверяет, что он не забанен."""
    user_id = session.get("user_id")

    if not user_id:
        return None

    try:
        user = mongo.db.users.find_one({"_id": ObjectId(user_id)})
    except (InvalidId, TypeError):
        return None

    if user is None or not user.get("is_active", True):
        return None

    return user


def init_socketio(socketio):
    """Регистрирует события чата. Вызывается из create_app()."""

    @socketio.on("join")
    def handle_join(data):
        """
        Клиент просит подключить его к комнате переписки.
        Проверяем, что запрошенная комната действительно соответствует
        текущему пользователю и выбранному собеседнику.
        """
        user = get_active_user()

        if user is None:
            return

        if not isinstance(data, dict):
            data = {}

        other_id_text = str(data.get("other_id", ""))
        requested_room = data.get("room", "")

        try:
            other_id = ObjectId(other_id_text)
        except (InvalidId, TypeError):
            emit("chat_error", {"message": "Собеседник не найден."})
            return

        other_user = mongo.db.users.find_one(
            {"_id": other_id, "is_active": True}
        )

        if other_user is None or other_id == user["_id"]:
            emit("chat_error", {"message": "Собеседник не найден."})
            return

        correct_room = make_room_name(user["_id"], other_id)

        # Не даём произвольно подключиться к чужой комнате.
        if requested_room != correct_room:
            emit("chat_error", {"message": "Не удалось открыть комнату чата."})
            return

        # Личная комната нужна для персональных событий (реакции на сообщения).
        join_room(make_user_room(user["_id"]))
        join_room(correct_room)
        emit("joined", {"room": correct_room})

    @socketio.on("join_inbox")
    def handle_join_inbox():
        """Подключает к личной комнате, чтобы список диалогов обновлялся сразу."""
        user = get_active_user()

        if user is None:
            return

        join_room(make_user_room(user["_id"]))

    @socketio.on("new_message")
    def handle_new_message(data):
        """Сохраняет новое сообщение и отправляет его обоим участникам."""
        user = get_active_user()

        if user is None:
            return

        if not isinstance(data, dict):
            return

        text = str(data.get("text", "")).strip()
        receiver_id_text = str(data.get("receiver_id", ""))

        if not text:
            return

        if len(text) > 1000:
            emit("chat_error", {"message": "Сообщение длиннее 1000 символов."})
            return

        try:
            receiver_id = ObjectId(receiver_id_text)
        except (InvalidId, TypeError):
            emit("chat_error", {"message": "Собеседник не найден."})
            return

        receiver = mongo.db.users.find_one(
            {"_id": receiver_id, "is_active": True}
        )

        if receiver is None or receiver_id == user["_id"]:
            emit("chat_error", {"message": "Собеседник не найден."})
            return

        message = create_message(user, receiver_id, text=text)
        room_name = make_room_name(user["_id"], receiver_id)

        # На всякий случай подключаем отправителя к комнате
        # и отправляем событие всем участникам этой комнаты.
        join_room(make_user_room(user["_id"]))
        join_room(room_name)
        emit_new_message(message, user["username"])
