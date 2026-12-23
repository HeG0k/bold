# Общее удаление записей и сообществ вместе с файлами и реакциями.
# Используется в админке и при удалении собственных постов, чтобы нигде
# не оставалось «осиротевших» файлов и реакций.
from app import mongo
from app.media import remove_upload_file


def collect_reaction_targets(posts):
    """Собирает ID постов и их комментариев, чтобы удалить их реакции."""
    post_ids = []
    comment_ids = []

    for post in posts:
        post_id = post.get("_id")
        if post_id is not None:
            post_ids.append(post_id)

        for comment in post.get("comments", []):
            comment_id = comment.get("comment_id")
            if comment_id is not None:
                comment_ids.append(comment_id)

    return post_ids, comment_ids


def delete_reactions_for_posts(posts):
    """Удаляет реакции, привязанные к постам и комментариям под ними."""
    post_ids, comment_ids = collect_reaction_targets(posts)

    if post_ids:
        mongo.db.reactions.delete_many(
            {"target_type": "post", "target_id": {"$in": post_ids}}
        )

    if comment_ids:
        mongo.db.reactions.delete_many(
            {"target_type": "comment", "target_id": {"$in": comment_ids}}
        )


def delete_post_completely(post):
    """Удаляет пост, его файлы и реакции на пост и его комментарии."""
    remove_upload_file(post.get("image"))
    remove_upload_file(post.get("video"))
    delete_reactions_for_posts([post])
    mongo.db.posts.delete_one({"_id": post["_id"]})


def delete_community_completely(community):
    """
    Удаляет сообщество целиком: его записи, файлы, реакции на записи
    и комментарии, а также следы членства. Возвращает число удалённых записей.
    """
    community_id = community["_id"]
    posts = list(mongo.db.posts.find({"community_id": community_id}))

    # Сначала убираем файлы записей сообщества с диска.
    for post in posts:
        remove_upload_file(post.get("image"))
        remove_upload_file(post.get("video"))

    # Затем реакции на сами записи и комментарии под ними.
    delete_reactions_for_posts(posts)

    if posts:
        mongo.db.posts.delete_many({"community_id": community_id})

    # У сообщества тоже может быть аватарка.
    remove_upload_file(community.get("avatar"))

    # Членство хранится в документе сообщества, поэтому после его удаления
    # пользователи больше не числятся участниками. На случай старых данных
    # убираем ссылку на сообщество и из пользовательских документов.
    mongo.db.users.update_many(
        {"communities": community_id},
        {"$pull": {"communities": community_id}},
    )

    mongo.db.communities.delete_one({"_id": community_id})
    return len(posts)
