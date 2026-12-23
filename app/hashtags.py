# Хештеги в тексте записей: извлечение при публикации и подсветка ссылками.
import re

from flask import url_for
from markupsafe import Markup, escape

# Хештег — знак # в начале слова или после пробела/знака препинания,
# затем до 50 букв, цифр или символов подчёркивания (кириллица тоже подходит).
HASHTAG_RE = re.compile(r"(?<!\w)#(\w{1,50})", re.UNICODE)


def extract_hashtags(text):
    """Возвращает список уникальных хештегов в нижнем регистре."""
    hashtags = []

    for match in HASHTAG_RE.finditer(text or ""):
        tag = match.group(1).lower()

        if tag not in hashtags:
            hashtags.append(tag)

    return hashtags


def linkify_hashtags(text):
    """
    Безопасно экранирует текст и превращает #хештеги в ссылки на ленту
    с фильтром по этой метке.
    """
    text = str(text or "")
    parts = []
    last_index = 0

    for match in HASHTAG_RE.finditer(text):
        # Обычный текст экранируем, чтобы символы < и > не сломали вёрстку.
        parts.append(str(escape(text[last_index:match.start()])))

        tag = match.group(1).lower()
        href = url_for("posts.feed", q="#" + tag)
        parts.append(
            f'<a href="{escape(href)}" '
            'class="font-medium text-purple-400 transition hover:text-purple-300 hover:underline">'
            f"{escape(match.group(0))}</a>"
        )
        last_index = match.end()

    parts.append(str(escape(text[last_index:])))

    return Markup("".join(parts))
