# Общая логика загрузки изображений, GIF и видео.
# Используется в постах, сообщениях чата и при смене аватарки,
# чтобы проверка форматов и сохранение файлов были в одном месте.
import os
import uuid

from flask import current_app, request
from PIL import Image

# Картинки и анимированные GIF.
IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "gif", "webp"}
ALLOWED_EXTENSIONS = IMAGE_EXTENSIONS

# Видео и MIME-типы для тега <video>.
VIDEO_EXTENSIONS = {
    "mp4": "video/mp4",
    "webm": "video/webm",
    "mov": "video/quicktime",
    "m4v": "video/x-m4v",
    "ogv": "video/ogg",
}

# Значение для атрибута accept у полей выбора файла.
MEDIA_ACCEPT = ".jpg,.jpeg,.png,.gif,.webp,.mp4,.webm,.mov,.m4v,.ogv"


def get_uploaded_media(field_names=("media", "image", "video")):
    """
    Берёт первый непустой файл из указанных полей формы.
    Поля image и video оставлены для совместимости со старыми формами.
    """
    for field_name in field_names:
        uploaded_file = request.files.get(field_name)

        if uploaded_file is not None and uploaded_file.filename:
            return uploaded_file

    return None


def get_file_extension(uploaded_file):
    """Возвращает расширение загруженного файла в нижнем регистре."""
    filename = uploaded_file.filename if uploaded_file else ""

    if not filename or "." not in filename:
        return ""

    return filename.rsplit(".", 1)[1].lower()


def is_valid_image_file(file_path):
    """Проверяет, что файл действительно открывается Pillow как изображение."""
    try:
        with Image.open(file_path) as image:
            image.verify()
    except Exception:
        return False

    return True


def is_valid_video_file(file_path, extension):
    """Проверяет сигнатуру файла, чтобы отсечь случайный текст с расширением видео."""
    try:
        with open(file_path, "rb") as video_file:
            header = video_file.read(16)
    except OSError:
        return False

    if extension in {"mp4", "m4v", "mov"}:
        # В начале MP4/MOV-файла находится блок ftyp.
        return b"ftyp" in header

    if extension == "webm":
        # Сигнатура WebM (EBML).
        return header.startswith(b"\x1a\x45\xdf\xa3")

    if extension == "ogv":
        return header.startswith(b"OggS")

    return False


def remove_upload_file(filename):
    """Удаляет файл из папки загрузок, если он существует."""
    if not filename:
        return

    file_path = os.path.join(
        current_app.config["UPLOAD_FOLDER"],
        os.path.basename(str(filename)),
    )

    if os.path.exists(file_path):
        try:
            os.remove(file_path)
        except OSError:
            # Файл уже удалён или занят — для работы сайта это не критично.
            pass


def save_image(uploaded_file, prefix=""):
    """
    Сохраняет картинку или GIF в static/uploads.
    Возвращает имя файла, пустую строку (файл не выбран) или None при ошибке.
    """
    if uploaded_file is None or not uploaded_file.filename:
        return ""

    extension = get_file_extension(uploaded_file)

    if extension not in IMAGE_EXTENSIONS:
        return None

    # Уникальное имя защищает от совпадений и перезаписи чужих файлов.
    filename = f"{prefix}{uuid.uuid4().hex}.{extension}"
    file_path = os.path.join(current_app.config["UPLOAD_FOLDER"], filename)

    uploaded_file.save(file_path)

    if not is_valid_image_file(file_path):
        remove_upload_file(filename)
        return None

    return filename


def save_video(uploaded_file, prefix=""):
    """
    Сохраняет видео в static/uploads.
    Возвращает имя файла, пустую строку (файл не выбран) или None при ошибке.
    """
    if uploaded_file is None or not uploaded_file.filename:
        return ""

    extension = get_file_extension(uploaded_file)

    if extension not in VIDEO_EXTENSIONS:
        return None

    filename = f"{prefix}{uuid.uuid4().hex}.{extension}"
    file_path = os.path.join(current_app.config["UPLOAD_FOLDER"], filename)

    uploaded_file.save(file_path)

    if not is_valid_video_file(file_path, extension):
        remove_upload_file(filename)
        return None

    return filename


def save_media_file(uploaded_file):
    """
    Определяет тип файла (картинка/GIF или видео) и сохраняет его.
    Возвращает (kind, filename, mime) или None при ошибке.
    Пустой выбор файла возвращает ("", "", "").
    """
    if uploaded_file is None or not uploaded_file.filename:
        return ("", "", "")

    extension = get_file_extension(uploaded_file)

    if extension in IMAGE_EXTENSIONS:
        filename = save_image(uploaded_file)

        if not filename:
            return None

        return ("image", filename, "")

    if extension in VIDEO_EXTENSIONS:
        filename = save_video(uploaded_file)

        if not filename:
            return None

        return ("video", filename, VIDEO_EXTENSIONS[extension])

    return None
