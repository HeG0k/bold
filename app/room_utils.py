# Общие имена комнат Socket.IO для чата.

def make_room_name(first_id, second_id):
    """
    Имя комнаты для двух пользователей.
    ID сортируются, поэтому у обоих участников получится одно и то же имя:
    room_меньшийID_большийID
    """
    sorted_ids = sorted([str(first_id), str(second_id)])
    return f"room_{sorted_ids[0]}_{sorted_ids[1]}"


def make_user_room(user_id):
    """Личная комната пользователя для персональных событий (например, реакций)."""
    return f"user_{user_id}"
