# Главный файл приложения.
# Здесь мы создаём Flask-приложение, подключаем MongoDB и Socket.IO,
# регистрируем все разделы сайта и создаём администратора при первом запуске.
import os
from datetime import datetime

from bson.errors import InvalidId
from bson.objectid import ObjectId
from flask import Flask, flash, g, redirect, request, session, url_for
from flask_pymongo import PyMongo
from flask_socketio import SocketIO
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.security import generate_password_hash

# Глобальные объекты расширений.
# mongo используется во всех роутах как mongo.db.users, mongo.db.posts и т.д.
mongo = PyMongo()

# socketio нужен и в run.py, и в обработчиках чата.
socketio = SocketIO()


def create_app():
    """Создаёт и настраивает Flask-приложение."""

    app = Flask(__name__)

    # Секретный ключ нужен для подписи cookie-сессии.
    # В учебном проекте можно оставить значение по умолчанию.
    app.config["SECRET_KEY"] = os.environ.get(
        "BOLD_SECRET_KEY",
        "bold-kursovaya-secret-key",
    )

    # Подключение к локальной MongoDB.
    # Адрес можно переопределить переменной окружения, например для тестов.
    app.config["MONGO_URI"] = os.environ.get(
        "BOLD_MONGO_URI",
        "mongodb://localhost:27017/bold_db",
    )

    # Папка, куда сохраняются аватарки и картинки постов.
    app.config["UPLOAD_FOLDER"] = os.path.join(app.root_path, "static", "uploads")

    # Ограничиваем размер загружаемого файла: 50 МБ хватает для короткого видео.
    app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024

    # Создаём папку для загрузок, если её ещё нет.
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    # Подключаем MongoDB и Socket.IO.
    # async_mode="threading" работает без eventlet и gevent,
    # поэтому проект проще запустить на обычном Python.
    mongo.init_app(app)
    socketio.init_app(app, async_mode="threading")

    # ------------------------------------------------------------------
    # Загрузка текущего пользователя перед каждым запросом
    # ------------------------------------------------------------------
    @app.before_request
    def load_current_user():
        """
        Берём user_id из сессии и находим пользователя в MongoDB.
        Если пользователь забанен, сразу очищаем сессию.
        """
        g.user = None
        user_id = session.get("user_id")

        if not user_id:
            return

        try:
            user = mongo.db.users.find_one({"_id": ObjectId(user_id)})
        except (InvalidId, TypeError):
            # В cookie мог попасть некорректный ID — просто выходим из аккаунта.
            session.clear()
            return

        if user is None:
            session.clear()
            return

        # is_active=False означает, что администратор заблокировал аккаунт.
        if not user.get("is_active", True):
            session.clear()
            if request.endpoint not in ("static", "auth.login", "auth.register"):
                flash("Ваш аккаунт заблокирован администратором.", "error")
            return

        g.user = user

    # ------------------------------------------------------------------
    # Данные, доступные во всех HTML-шаблонах
    # ------------------------------------------------------------------
    @app.context_processor
    def inject_common_data():
        """Передаёт current_user и год в каждый шаблон."""
        return {
            "current_user": getattr(g, "user", None),
            "current_year": datetime.now().year,
        }

    # Фильтр для красивого вывода даты: {{ post.created_at|datetimeformat }}
    @app.template_filter("datetimeformat")
    def datetimeformat(value):
        if not value:
            return ""
        return value.strftime("%d.%m.%Y %H:%M")

    # Сообщение о слишком большом файле вместо стандартной страницы ошибки.
    @app.errorhandler(RequestEntityTooLarge)
    def handle_large_upload(error):
        flash("Файл слишком большой. Максимальный размер — 50 МБ.", "error")
        return redirect(request.referrer or url_for("posts.feed"))

    # ------------------------------------------------------------------
    # Подключение разделов сайта (Blueprint-ов)
    # Импорты находятся внутри функции, чтобы не было циклического импорта.
    # ------------------------------------------------------------------
    from app.hashtags import linkify_hashtags
    from app.reactions import ensure_reaction_indexes
    from app.routes.admin import admin_bp
    from app.routes.auth import auth_bp
    from app.routes.chat import chat_bp
    from app.routes.communities import communities_bp
    from app.routes.posts import posts_bp
    from app.routes.reactions import reactions_bp
    from app.routes.users import users_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(posts_bp)
    app.register_blueprint(users_bp)
    app.register_blueprint(communities_bp)
    app.register_blueprint(chat_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(reactions_bp)

    # Фильтр шаблонов: превращает #хештеги в тексте поста в ссылки.
    app.add_template_filter(linkify_hashtags, "linkify_hashtags")

    # Подключаем обработчики событий Socket.IO.
    from app.sockets import init_socketio

    init_socketio(socketio)

    # ------------------------------------------------------------------
    # Автосоздание администратора и индекс реакций
    # ------------------------------------------------------------------
    with app.app_context():
        ensure_reaction_indexes()
        admin = mongo.db.users.find_one({"username": "admin"})

        if admin is None:
            mongo.db.users.insert_one(
                {
                    "username": "admin",
                    "email": "admin@bold.local",
                    "password_hash": generate_password_hash("admin123"),
                    "avatar": "",
                    "bio": "Главный администратор социальной сети Bold.",
                    "role": "admin",
                    "is_active": True,
                    "following": [],
                    "followers": [],
                    "created_at": datetime.now(),
                }
            )
            print("Создан администратор: admin / admin123")

    return app
