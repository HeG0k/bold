# Лента, публикация записей с фото/GIF/видео, лайки, комментарии и удаление постов.
import re
from datetime import datetime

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
from app.decorators import login_required
from app.cleanup import delete_post_completely
from app.hashtags import extract_hashtags
from app.media import (
    get_uploaded_media,
    save_media_file,
)
from app.reactions import (
    build_reactions_summary,
    get_reactions_for_targets,
)

# Blueprint без префикса: главная страница сайта будет доступна по адресу /.
posts_bp = Blueprint("posts", __name__)


def is_ajax_request():
    """
    Проверяет, что запрос пришёл из JavaScript через fetch.
    Такие запросы ждут ответ в формате JSON, а не новую HTML-страницу.
    """
    return (
        request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or request.accept_mimetypes.best == "application/json"
    )


def redirect_after_post_error(community_id):
    """Возвращает пользователя туда, откуда он создавал запись."""
    if community_id:
        return redirect(
            url_for("communities.view_community", community_id=community_id)
        )
    return redirect(url_for("posts.feed"))


def add_post_display_data(posts):
    """
    Добавляет к каждому посту аватар автора, название сообщества и реакции.
    Это удобно, чтобы шаблон не делал запросы к базе самостоятельно.
    """
    current_user = getattr(g, "user", None)
    viewer_id = current_user["_id"] if current_user else None

    for post in posts:
        author = mongo.db.users.find_one(
            {"_id": post.get("author_id")},
            {"avatar": 1},
        )
        post["author_avatar"] = author.get("avatar", "") if author else ""

        post["community_name"] = ""
        if post.get("community_id"):
            community = mongo.db.communities.find_one(
                {"_id": post["community_id"]},
                {"name": 1},
            )
            if community:
                post["community_name"] = community["name"]

    # Реакции на посты и комментарии загружаем пачкой, без запроса на каждый элемент.
    post_ids = [post["_id"] for post in posts if post.get("_id") is not None]
    post_reactions = get_reactions_for_targets("post", post_ids, viewer_id)

    comment_ids = []
    for post in posts:
        for comment in post.get("comments", []):
            comment_id = comment.get("comment_id")
            if comment_id is not None:
                comment_ids.append(comment_id)

    comment_reactions = get_reactions_for_targets(
        "comment",
        comment_ids,
        viewer_id,
    )

    for post in posts:
        post["reactions"] = post_reactions.get(
            post["_id"],
            build_reactions_summary([], viewer_id),
        )

        for comment in post.get("comments", []):
            comment_id = comment.get("comment_id")
            comment["reactions"] = comment_reactions.get(
                comment_id,
                build_reactions_summary([], viewer_id),
            )

    return posts


def build_comment_tree(comments):
    """
    Превращает плоский список комментариев (с parent_id) в дерево.
    Комментарии без parent_id и ответы на несуществующий родитель
    становятся корневыми.
    """
    nodes = {}
    ordered_ids = []

    for comment in comments:
        comment_id = comment.get("comment_id")

        if comment_id is None:
            continue

        comment_copy = dict(comment)
        comment_copy["replies"] = []
        nodes[comment_id] = comment_copy
        ordered_ids.append(comment_id)

    roots = []

    for comment_id in ordered_ids:
        comment = nodes[comment_id]
        parent_id = comment.get("parent_id")

        if parent_id is not None and parent_id in nodes and parent_id != comment_id:
            nodes[parent_id]["replies"].append(comment)
        else:
            roots.append(comment)

    return roots


def mark_comment_search_matches(posts, search_query):
    """
    Отмечает посты, в комментариях которых встречается поисковый запрос.
    По этому признаку карточка слегка подсвечивает кнопку комментариев.
    """
    pattern = re.compile(re.escape(search_query), re.IGNORECASE)

    for post in posts:
        post["search_matched_comment"] = any(
            pattern.search(str(comment.get("text", "")))
            for comment in post.get("comments", [])
        )


@posts_bp.route("/")
@login_required
def feed():
    """
    Главная лента. Вкладка all — все посты, following — подписки.
    q — поиск: по тексту записи или комментариев (вхождение без учёта
    регистра) либо по #хештегу.
    """
    tab = request.args.get("tab", "all")

    search_query = request.args.get("q", "").strip()[:100]

    # Старые ссылки вида /?tag=метка продолжают работать как поиск по хештегу.
    if not search_query:
        legacy_tag = request.args.get("tag", "").strip().lstrip("#").lower()[:50]
        if legacy_tag:
            search_query = "#" + legacy_tag

    if tab == "following":
        # Показываем посты только тех пользователей, на кого мы подписаны.
        following_ids = g.user.get("following", [])
        query = {"author_id": {"$in": following_ids}}
    else:
        tab = "all"
        query = {}

    is_hashtag_search = search_query.startswith("#") and len(search_query) > 1

    if search_query:
        if is_hashtag_search:
            # Хештеги хранятся в нижнем регистре в поле hashtags.
            query["hashtags"] = search_query[1:].strip().lower()[:50]
        else:
            # Ищем вхождение строки в тексте записи или её комментариев.
            # re.escape нужен, чтобы символы вроде . * ( ) искались как
            # обычный текст, а не как шаблон регулярного выражения.
            escaped_query = re.escape(search_query)
            regex = {"$regex": escaped_query, "$options": "i"}
            query["$or"] = [
                {"text": regex},
                {"comments.text": regex},
            ]

    posts = list(mongo.db.posts.find(query).sort("created_at", -1))

    # Если искали обычный текст, запоминаем посты с совпадением в комментариях.
    if search_query and not is_hashtag_search:
        mark_comment_search_matches(posts, search_query)

    add_post_display_data(posts)

    return render_template(
        "posts/feed.html",
        posts=posts,
        tab=tab,
        search_query=search_query,
    )


@posts_bp.route("/posts/create", methods=["POST"])
@login_required
def create_post():
    """Создание обычного поста или поста внутри сообщества."""

    text = request.form.get("text", "").strip()
    media_file = get_uploaded_media()
    community_id_text = request.form.get("community_id", "").strip()

    # В сообщество публиковать записи может только его создатель.
    community_id = None
    community = None

    if community_id_text:
        try:
            community_id = ObjectId(community_id_text)
        except (InvalidId, TypeError):
            flash("Сообщество не найдено.", "error")
            return redirect(url_for("posts.feed"))

        community = mongo.db.communities.find_one({"_id": community_id})

        if community is None:
            flash("Сообщество не найдено.", "error")
            return redirect(url_for("posts.feed"))

        if community.get("creator_id") != g.user["_id"]:
            flash(
                "Публиковать записи в сообществе может только его создатель.",
                "error",
            )
            return redirect(
                url_for("communities.view_community", community_id=community_id)
            )

    # Пост должен содержать хотя бы текст, картинку, GIF или видео.
    if not text and media_file is None:
        flash("Добавьте текст, фото, GIF или видео.", "error")
        return redirect_after_post_error(community_id)

    if len(text) > 2000:
        flash("Текст поста не должен быть длиннее 2000 символов.", "error")
        return redirect_after_post_error(community_id)

    media_kind = ""
    media_filename = ""
    video_mime = ""

    if media_file is not None:
        saved_media = save_media_file(media_file)

        if saved_media is None:
            flash(
                "Можно загрузить фото или GIF в формате JPG, PNG, GIF, WEBP "
                "либо видео в формате MP4, WEBM, MOV, M4V или OGV.",
                "error",
            )
            return redirect_after_post_error(community_id)

        media_kind, media_filename, video_mime = saved_media

    mongo.db.posts.insert_one(
        {
            "author_id": g.user["_id"],
            "author_username": g.user["username"],
            "text": text,
            "image": media_filename if media_kind == "image" else "",
            "video": media_filename if media_kind == "video" else "",
            "video_mime": video_mime if media_kind == "video" else "",
            "hashtags": extract_hashtags(text),
            "community_id": community_id,
            "created_at": datetime.now(),
            "likes": [],
            "comments": [],
        }
    )

    flash("Запись опубликована.", "success")

    if community_id:
        return redirect(
            url_for("communities.view_community", community_id=community_id)
        )

    return redirect(url_for("posts.feed"))


@posts_bp.route("/posts/<post_id>")
@login_required
def post_detail(post_id):
    """Страница одного поста со всеми комментариями."""

    try:
        object_id = ObjectId(post_id)
    except (InvalidId, TypeError):
        abort(404)

    post = mongo.db.posts.find_one({"_id": object_id})

    if post is None:
        abort(404)

    add_post_display_data([post])
    post["comment_tree"] = build_comment_tree(post.get("comments", []))

    return render_template("posts/post_detail.html", post=post)


@posts_bp.route("/posts/<post_id>/like", methods=["POST"])
@posts_bp.route("/posts/like/<post_id>", methods=["POST"])
@login_required
def toggle_like(post_id):
    """Ставит или убирает лайк текущего пользователя."""

    try:
        object_id = ObjectId(post_id)
    except (InvalidId, TypeError):
        abort(404)

    post = mongo.db.posts.find_one({"_id": object_id})

    if post is None:
        abort(404)

    user_id = g.user["_id"]
    already_liked = user_id in post.get("likes", [])

    if already_liked:
        # $pull удаляет ID пользователя из массива лайков.
        mongo.db.posts.update_one(
            {"_id": object_id},
            {"$pull": {"likes": user_id}},
        )
    else:
        # $addToSet добавляет ID только один раз, без дублей.
        mongo.db.posts.update_one(
            {"_id": object_id},
            {"$addToSet": {"likes": user_id}},
        )

    # Для JavaScript возвращаем новое состояние кнопки в JSON.
    if is_ajax_request():
        updated_post = mongo.db.posts.find_one(
            {"_id": object_id},
            {"likes": 1},
        )
        likes_count = len(updated_post.get("likes", [])) if updated_post else 0

        return jsonify(
            {
                "success": True,
                "liked": not already_liked,
                "likes_count": likes_count,
            }
        )

    # Без JavaScript пользователя возвращаем на ту же страницу.
    return redirect(request.referrer or url_for("posts.feed"))


def comment_error_response(message, post_id):
    """Ошибка добавления комментария: JSON для AJAX или flash + редирект."""
    if is_ajax_request():
        return jsonify({"success": False, "message": message}), 400

    flash(message, "error")
    return redirect(url_for("posts.post_detail", post_id=post_id))


@posts_bp.route("/posts/<post_id>/comment", methods=["POST"])
@login_required
def add_comment(post_id):
    """Добавляет комментарий или ответ на комментарий во вложенный массив comments."""

    try:
        object_id = ObjectId(post_id)
    except (InvalidId, TypeError):
        abort(404)

    post = mongo.db.posts.find_one({"_id": object_id})

    if post is None:
        abort(404)

    text = request.form.get("text", "").strip()
    parent_id_text = request.form.get("parent_id", "").strip()

    if not text:
        return comment_error_response(
            "Комментарий не может быть пустым.",
            post_id,
        )

    if len(text) > 1000:
        return comment_error_response(
            "Комментарий не должен быть длиннее 1000 символов.",
            post_id,
        )

    parent_id = None

    if parent_id_text:
        try:
            parent_id = ObjectId(parent_id_text)
        except (InvalidId, TypeError):
            parent_id = None

        comment_ids = {
            comment.get("comment_id")
            for comment in post.get("comments", [])
            if comment.get("comment_id") is not None
        }

        if parent_id is None or parent_id not in comment_ids:
            return comment_error_response(
                "Комментарий, на который вы отвечаете, не найден.",
                post_id,
            )

    comment = {
        "comment_id": ObjectId(),
        "author_id": g.user["_id"],
        "author_username": g.user["username"],
        "text": text,
        "parent_id": parent_id,
        "created_at": datetime.now(),
    }

    mongo.db.posts.update_one(
        {"_id": object_id},
        {"$push": {"comments": comment}},
    )

    # JavaScript получает новый комментарий и готовый HTML для вставки.
    if is_ajax_request():
        rendered_comment = dict(comment)
        rendered_comment["replies"] = []
        rendered_comment["reactions"] = build_reactions_summary(
            [],
            g.user["_id"],
        )

        comment_html = render_template(
            "posts/_comment.html",
            comment=rendered_comment,
            post=post,
        )
        parent_id_value = str(parent_id) if parent_id else None

        return jsonify(
            {
                "success": True,
                "comment": {
                    "comment_id": str(comment["comment_id"]),
                    "parent_id": parent_id_value,
                    "author_username": comment["author_username"],
                    "author_profile_url": url_for(
                        "users.profile",
                        username=comment["author_username"],
                    ),
                    "text": comment["text"],
                    "created_at": comment["created_at"].strftime("%d.%m.%Y %H:%M"),
                },
                "parent_id": parent_id_value,
                "html": comment_html,
                "comments_count": len(post.get("comments", [])) + 1,
            }
        )

    flash("Комментарий добавлен.", "success")
    return redirect(url_for("posts.post_detail", post_id=post_id))


@posts_bp.route("/posts/<post_id>/delete", methods=["POST"])
@login_required
def delete_post(post_id):
    """Удаляет пост. Автор может удалить свой, администратор — любой."""

    try:
        object_id = ObjectId(post_id)
    except (InvalidId, TypeError):
        abort(404)

    post = mongo.db.posts.find_one({"_id": object_id})

    if post is None:
        abort(404)

    is_author = post.get("author_id") == g.user["_id"]
    is_admin = g.user.get("role") == "admin"

    if not is_author and not is_admin:
        abort(403)

    # Удаляем пост вместе с файлами и реакциями на него и его комментарии.
    community_id = post.get("community_id")
    delete_post_completely(post)

    flash("Пост удалён.", "info")

    if community_id:
        return redirect(
            url_for("communities.view_community", community_id=community_id)
        )

    return redirect(url_for("posts.feed"))
