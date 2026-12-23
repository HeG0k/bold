# Отдельный модуль реакций.
# Реакции хранятся в собственной коллекции reactions и могут быть привязаны
# к постам, комментариям и сообщениям чата. Один пользователь может поставить
# только одну реакцию на один объект: повторное нажатие убирает её,
# а выбор другого эмодзи заменяет предыдущий.
from datetime import datetime

from bson.errors import InvalidId
from pymongo.errors import DuplicateKeyError

from app import mongo

# Доступные реакции: ключ хранится в базе, эмодзи и подпись показываются в интерфейсе.
REACTION_TYPES = {
    "heart": {"emoji": "❤️", "label": "Нравится"},
    "fire": {"emoji": "🔥", "label": "Огонь"},
    "like": {"emoji": "👍", "label": "Класс"},
    "laugh": {"emoji": "😂", "label": "Смешно"},
    "wow": {"emoji": "😮", "label": "Вау"},
}

# Типы объектов, к которым можно прикрепить реакцию.
SUPPORTED_TARGET_TYPES = ("post", "comment", "message")

# Те же эмодзи можно отправлять как отдельные сообщения в чате.
REACTION_EMOJIS = {meta["emoji"] for meta in REACTION_TYPES.values()}


def ensure_reaction_indexes():
    """Создаёт уникальный индекс: одна реакция пользователя на объект."""
    mongo.db.reactions.create_index(
        [("target_type", 1), ("target_id", 1), ("user_id", 1)],
        unique=True,
        name="unique_user_target_reaction",
    )


def is_valid_reaction_type(reaction_type):
    """Проверяет, что тип реакции входит в список доступных."""
    return reaction_type in REACTION_TYPES


def build_reactions_summary(reaction_docs, user_id=None):
    """
    Собирает сводку по всем типам реакций для одного объекта.
    Возвращает список словарей с эмодзи, количеством и признаком «моя реакция».
    Все типы присутствуют в ответе, даже если их ещё никто не выбрал —
    так интерфейсу проще рисовать кнопки.
    """
    counts = {}
    my_reactions = set()

    for document in reaction_docs:
        reaction_type = document.get("type")

        if reaction_type not in REACTION_TYPES:
            continue

        counts[reaction_type] = counts.get(reaction_type, 0) + 1

        if user_id is not None and document.get("user_id") == user_id:
            my_reactions.add(reaction_type)

    summary = []

    for reaction_type, meta in REACTION_TYPES.items():
        summary.append(
            {
                "type": reaction_type,
                "emoji": meta["emoji"],
                "label": meta["label"],
                "count": counts.get(reaction_type, 0),
                "mine": reaction_type in my_reactions,
            }
        )

    return summary


def get_reactions_summary(target_type, target_id, user_id=None):
    """Возвращает сводку реакций для одного объекта."""
    documents = list(
        mongo.db.reactions.find(
            {"target_type": target_type, "target_id": target_id}
        )
    )
    return build_reactions_summary(documents, user_id)


def get_reactions_for_targets(target_type, target_ids, user_id=None):
    """
    Загружает реакции сразу для списка объектов одним запросом.
    Возвращает словарь: ID объекта -> сводка реакций.
    """
    unique_ids = []
    seen_ids = set()

    for target_id in target_ids:
        if target_id is None or target_id in seen_ids:
            continue
        seen_ids.add(target_id)
        unique_ids.append(target_id)

    result = {
        target_id: build_reactions_summary([], user_id)
        for target_id in unique_ids
    }

    if not unique_ids:
        return result

    documents = mongo.db.reactions.find(
        {
            "target_type": target_type,
            "target_id": {"$in": unique_ids},
        }
    )

    grouped = {}

    for document in documents:
        grouped.setdefault(document.get("target_id"), []).append(document)

    for target_id, target_documents in grouped.items():
        if target_id in result:
            result[target_id] = build_reactions_summary(
                target_documents,
                user_id,
            )

    return result


def toggle_reaction(target_type, target_id, user_id, reaction_type):
    """
    Ставит, меняет или убирает реакцию пользователя.
    Возвращает новую сводку реакций для объекта.
    """
    if not is_valid_reaction_type(reaction_type):
        return None

    existing = mongo.db.reactions.find_one(
        {
            "target_type": target_type,
            "target_id": target_id,
            "user_id": user_id,
        }
    )
    now = datetime.now()

    if existing is not None:
        if existing.get("type") == reaction_type:
            mongo.db.reactions.delete_one({"_id": existing["_id"]})
        else:
            mongo.db.reactions.update_one(
                {"_id": existing["_id"]},
                {"$set": {"type": reaction_type, "updated_at": now}},
            )
    else:
        try:
            mongo.db.reactions.insert_one(
                {
                    "target_type": target_type,
                    "target_id": target_id,
                    "user_id": user_id,
                    "type": reaction_type,
                    "created_at": now,
                    "updated_at": now,
                }
            )
        except DuplicateKeyError:
            # Если два запроса пришли одновременно, просто обновляем реакцию.
            mongo.db.reactions.update_one(
                {
                    "target_type": target_type,
                    "target_id": target_id,
                    "user_id": user_id,
                },
                {"$set": {"type": reaction_type, "updated_at": now}},
            )

    return get_reactions_summary(target_type, target_id, user_id)
