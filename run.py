# Точка входа в приложение Bold.
# Здесь мы создаём Flask-приложение и запускаем его через Socket.IO-сервер,
# чтобы работал чат в реальном времени.
from app import create_app, socketio

app = create_app()

if __name__ == "__main__":
    # debug=True удобен во время учёбы: сервер сам перезапускается после
    # изменения Python-файлов и показывает ошибки в браузере.
    # allow_unsafe_werkzeug=True разрешает использовать встроенный сервер
    # Flask для локального учебного проекта (в продакшене так делать нельзя).
    socketio.run(app, debug=True, host="127.0.0.1", port=5000, allow_unsafe_werkzeug=True)
