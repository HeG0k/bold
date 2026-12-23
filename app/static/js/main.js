// Общие сценарии сайта Bold: тема, лайки, реакции, комментарии с ответами,
// живой поиск и предпросмотр выбранных файлов.
// Здесь используется только нативный JavaScript и Fetch API.
// Никакие сторонние библиотеки для этого не нужны.

(function () {
    "use strict";

    // Заголовки, по которым Flask понимает: запрос пришёл из JavaScript
    // и ответ нужен в формате JSON, а не в виде новой HTML-страницы.
    function ajaxHeaders() {
        return {
            "X-Requested-With": "XMLHttpRequest",
            "Accept": "application/json"
        };
    }

    // ------------------------------------------------------------------
    // 0. Переключение тёмной и светлой темы
    // ------------------------------------------------------------------

    function initTheme() {
        const toggle = document.getElementById("theme-toggle");

        if (!toggle) {
            return;
        }

        toggle.addEventListener("click", function () {
            const isLight = document.documentElement.dataset.theme === "light";
            const nextTheme = isLight ? "dark" : "light";

            document.documentElement.dataset.theme = nextTheme;

            try {
                localStorage.setItem("bold-theme", nextTheme);
            } catch (error) {
                // Если localStorage недоступен, тема просто не запомнится.
            }
        });
    }

    // ------------------------------------------------------------------
    // 1. Лайки без перезагрузки страницы
    // ------------------------------------------------------------------

    function initLikes() {
        const forms = document.querySelectorAll(".js-like-form");

        forms.forEach(function (form) {
            form.addEventListener("submit", function (event) {
                event.preventDefault();

                const button = form.querySelector(".js-like-button");

                if (!button || button.disabled) {
                    return;
                }

                button.disabled = true;

                fetch(form.action, {
                    method: "POST",
                    headers: ajaxHeaders(),
                    credentials: "same-origin"
                })
                    .then(function (response) {
                        if (!response.ok) {
                            throw new Error("Сервер не обновил лайк.");
                        }
                        return response.json();
                    })
                    .then(function (data) {
                        if (!data.success) {
                            throw new Error(data.message || "Не удалось обновить лайк.");
                        }

                        updateLikeButton(button, data.liked, data.likes_count);
                    })
                    .catch(function () {
                        // Если JavaScript-запрос не удался, отправляем форму
                        // обычным способом — сайт продолжит работать.
                        form.submit();
                    })
                    .finally(function () {
                        button.disabled = false;
                    });
            });
        });
    }

    // Меняет цвет сердечка, подпись и счётчик после ответа сервера.
    function updateLikeButton(button, liked, likesCount) {
        button.dataset.liked = liked ? "true" : "false";
        button.setAttribute("aria-pressed", liked ? "true" : "false");
        button.setAttribute("aria-label", liked ? "Убрать лайк" : "Поставить лайк");

        button.classList.toggle("text-red-400", liked);
        button.classList.toggle("text-neutral-400", !liked);

        const icon = button.querySelector(".js-like-icon");

        if (icon) {
            icon.classList.toggle("fill-current", liked);
            icon.classList.toggle("fill-none", !liked);
        }

        const label = button.querySelector(".js-like-label");

        if (label) {
            label.textContent = liked ? "Вам нравится" : "Нравится";
        }

        const count = button.querySelector(".js-like-count");

        if (count) {
            count.textContent = likesCount;
        }
    }

    // ------------------------------------------------------------------
    // 2. Реакции на посты, комментарии и сообщения чата
    // ------------------------------------------------------------------

    function initReactions() {
        // Делегирование нужно, чтобы реакции работали и у новых комментариев,
        // и у сообщений, пришедших через Socket.IO без перезагрузки.
        document.addEventListener("submit", function (event) {
            const form = event.target.closest(".js-reaction-form");

            if (!form) {
                return;
            }

            event.preventDefault();

            const widget = form.closest(".js-reactions");
            const button = form.querySelector("button[type='submit']");

            if (!widget || (button && button.disabled)) {
                return;
            }

            if (button) {
                button.disabled = true;
            }

            fetch(form.action, {
                method: "POST",
                headers: ajaxHeaders(),
                body: new FormData(form),
                credentials: "same-origin"
            })
                .then(function (response) {
                    return response.json().then(function (data) {
                        return {
                            ok: response.ok,
                            data: data
                        };
                    });
                })
                .then(function (result) {
                    if (!result.ok || !result.data.success || !result.data.html) {
                        throw new Error(result.data.message || "Не удалось поставить реакцию.");
                    }

                    // Сервер присылает готовую разметку с новыми счётчиками.
                    widget.outerHTML = result.data.html;
                })
                .catch(function () {
                    // Если запрос не удался (например, сессия истекла),
                    // отправляем форму обычным способом.
                    if (button) {
                        button.disabled = false;
                    }
                    form.submit();
                });
        });

        // В чате список реакций может оказаться у нижней границы прокручиваемой
        // истории. При открытии прокручиваем историю так, чтобы он был виден.
        document.addEventListener(
            "toggle",
            function (event) {
                const details = event.target;

                if (!details.matches || !details.matches(".js-reactions details") || !details.open) {
                    return;
                }

                const chatBox = details.closest("#chat-box");
                const menu = details.querySelector("div");

                if (!chatBox || !menu) {
                    return;
                }

                // Ждём отрисовки открытого списка и проверяем его положение.
                window.requestAnimationFrame(function () {
                    if (!details.open) {
                        return;
                    }

                    const boxRect = chatBox.getBoundingClientRect();
                    const menuRect = menu.getBoundingClientRect();

                    if (menuRect.bottom > boxRect.bottom) {
                        chatBox.scrollTop += menuRect.bottom - boxRect.bottom + 8;
                    } else if (menuRect.top < boxRect.top) {
                        chatBox.scrollTop -= boxRect.top - menuRect.top + 8;
                    }
                });
            },
            true
        );
    }

    // ------------------------------------------------------------------
    // 3. Комментарии и вложенные ответы без перезагрузки страницы
    // ------------------------------------------------------------------

    function initComments() {
        // Обработчик общий для страницы: так работают и формы ответов,
        // которые добавились на страницу после AJAX-запроса.
        document.addEventListener("submit", function (event) {
            const form = event.target.closest(".js-comment-form");

            if (!form) {
                return;
            }

            event.preventDefault();

            const textarea = form.querySelector("textarea[name='text']");
            const button = form.querySelector("button[type='submit']");
            const errorBox = form.querySelector(".js-comment-error");

            if (!textarea || !textarea.value.trim()) {
                return;
            }

            if (button) {
                button.disabled = true;
            }

            hideError(errorBox);

            fetch(form.action, {
                method: "POST",
                headers: ajaxHeaders(),
                body: new FormData(form),
                credentials: "same-origin"
            })
                .then(function (response) {
                    return response.json().then(function (data) {
                        return {
                            ok: response.ok,
                            data: data
                        };
                    });
                })
                .then(function (result) {
                    if (!result.ok || !result.data.success) {
                        throw new Error(
                            result.data.message || "Не удалось добавить комментарий."
                        );
                    }

                    const added = appendComment(result.data.html, result.data.parent_id);

                    if (!added) {
                        window.location.reload();
                        return;
                    }

                    updateCommentCounts(result.data.comments_count);

                    textarea.value = "";

                    // После отправки ответа сворачиваем форму под комментарием.
                    const details = form.closest("details");

                    if (details) {
                        details.open = false;
                    } else {
                        textarea.focus();
                    }
                })
                .catch(function (error) {
                    // Если сервер вернул не JSON (например, при истёкшей
                    // сессии), отправляем форму обычным способом.
                    if (error instanceof SyntaxError) {
                        form.submit();
                        return;
                    }

                    showError(
                        errorBox,
                        error.message || "Не удалось добавить комментарий."
                    );
                })
                .finally(function () {
                    if (button) {
                        button.disabled = false;
                    }
                });
        });
    }

    // Вставляет готовый HTML комментария в корневой список или в ответы родителя.
    function appendComment(html, parentId) {
        if (!html) {
            return false;
        }

        let container;

        if (parentId) {
            const parentItem = document.getElementById("comment-" + parentId);

            if (!parentItem) {
                return false;
            }

            container = parentItem.querySelector(":scope > .js-replies");

            if (!container) {
                return false;
            }

            container.classList.remove("hidden");
        } else {
            container = document.getElementById("comments-list");

            if (!container) {
                return false;
            }

            container.classList.remove("hidden");

            const emptyMessage = document.getElementById("comments-empty");

            if (emptyMessage) {
                emptyMessage.classList.add("hidden");
            }
        }

        container.insertAdjacentHTML("beforeend", html);
        return true;
    }

    // Обновляет все счётчики комментариев на странице.
    function updateCommentCounts(count) {
        document.querySelectorAll(".js-comment-count").forEach(function (element) {
            element.textContent = count;
        });
    }

    function showError(box, message) {
        if (!box) {
            return;
        }

        box.textContent = message;
        box.classList.remove("hidden");
    }

    function hideError(box) {
        if (!box) {
            return;
        }

        box.textContent = "";
        box.classList.add("hidden");
    }

    // ------------------------------------------------------------------
    // 4. Живой поиск пользователей
    // ------------------------------------------------------------------

    function initLiveSearch() {
        const input = document.getElementById("search-input");
        const resultsBox = document.getElementById("search-results");

        if (!input || !resultsBox) {
            return;
        }

        const endpoint = resultsBox.dataset.searchUrl;

        if (!endpoint) {
            return;
        }

        let debounceTimer = null;
        let requestController = null;

        input.addEventListener("input", function () {
            const query = input.value.trim();

            clearTimeout(debounceTimer);

            // Небольшая задержка, чтобы не отправлять запрос на каждую букву.
            debounceTimer = setTimeout(function () {
                runSearch(query);
            }, 300);
        });

        function runSearch(query) {
            // Предыдущий запрос больше не нужен — отменяем его.
            if (requestController) {
                requestController.abort();
            }

            requestController = new AbortController();

            const url = new URL(endpoint, window.location.origin);
            url.searchParams.set("q", query);
            url.searchParams.set("format", "json");

            fetch(url, {
                headers: ajaxHeaders(),
                signal: requestController.signal,
                credentials: "same-origin"
            })
                .then(function (response) {
                    if (!response.ok) {
                        throw new Error("Поиск не сработал.");
                    }
                    return response.json();
                })
                .then(function (data) {
                    renderSearchResults(data.users || [], query);
                    updateAddressBar(query);
                })
                .catch(function (error) {
                    // Отменённый запрос — это нормально, ничего не показываем.
                    if (error.name === "AbortError") {
                        return;
                    }

                    // Если сервер вернул HTML вместо JSON, скорее всего,
                    // сессия закончилась. Перезагрузка отправит на вход.
                    if (error instanceof SyntaxError) {
                        window.location.reload();
                        return;
                    }

                    showSearchMessage("Не удалось выполнить поиск. Попробуйте ещё раз.");
                });
        }
    }

    // Перерисовывает список найденных пользователей.
    function renderSearchResults(users, query) {
        const resultsBox = document.getElementById("search-results");

        if (!resultsBox) {
            return;
        }

        resultsBox.innerHTML = "";

        if (!query) {
            hideSearchSummary();
            showSearchMessage("Введите имя пользователя или слово из его профиля.");
            return;
        }

        updateSearchSummary(query, users.length);

        if (!users.length) {
            showSearchMessage("Никого не нашли. Попробуйте другой запрос.");
            return;
        }

        const wrapper = document.createElement("div");
        wrapper.className =
            "bg-neutral-900 rounded-xl border border-neutral-800 shadow-sm overflow-hidden";

        const list = document.createElement("div");
        list.className = "divide-y divide-neutral-800";

        users.forEach(function (user) {
            list.appendChild(buildUserRow(user));
        });

        wrapper.appendChild(list);
        resultsBox.appendChild(wrapper);
    }

    // Одна строка результата поиска.
    function buildUserRow(user) {
        const link = document.createElement("a");
        link.href = user.profile_url || "#";
        link.className = "flex items-center gap-3 px-4 py-4 transition hover:bg-neutral-800/60";

        let avatar;

        if (user.avatar_url) {
            avatar = document.createElement("img");
            avatar.src = user.avatar_url;
            avatar.alt = "Аватар " + (user.username || "");
            avatar.className =
                "h-11 w-11 flex-shrink-0 rounded-full border border-neutral-800 object-cover";
        } else {
            avatar = document.createElement("span");
            avatar.className =
                "flex h-11 w-11 flex-shrink-0 items-center justify-center " +
                "rounded-full bg-neutral-800 text-sm font-semibold text-neutral-300";
            avatar.textContent = String(user.username || "?")
                .charAt(0)
                .toUpperCase();
        }

        const info = document.createElement("div");
        info.className = "min-w-0 flex-1";

        const name = document.createElement("div");
        name.className = "font-semibold text-white";
        name.textContent = user.username || "";

        const bio = document.createElement("p");
        bio.className = "mt-0.5 line-clamp-2 text-sm text-neutral-400";
        bio.textContent = user.bio || "Без описания профиля.";

        info.appendChild(name);
        info.appendChild(bio);

        link.appendChild(avatar);
        link.appendChild(info);
        // Стрелочка вправо — постоянная картинка без пользовательских данных.
        link.insertAdjacentHTML(
            "beforeend",
            '<svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4 flex-shrink-0 text-neutral-600" ' +
                'fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2">' +
                '<path stroke-linecap="round" stroke-linejoin="round" d="M9 5l7 7-7 7" />' +
                "</svg>"
        );

        return link;
    }

    function showSearchMessage(message) {
        const resultsBox = document.getElementById("search-results");

        if (!resultsBox) {
            return;
        }

        const box = document.createElement("div");
        box.className =
            "bg-neutral-900 rounded-xl border border-neutral-800 p-8 text-center shadow-sm";

        const text = document.createElement("p");
        text.className = "text-sm text-neutral-400";
        text.textContent = message;

        box.appendChild(text);
        resultsBox.appendChild(box);
    }

    function updateSearchSummary(query, count) {
        const summary = document.getElementById("search-summary");
        const summaryQuery = document.getElementById("search-summary-query");
        const summaryCount = document.getElementById("search-summary-count");

        if (summary) {
            summary.classList.remove("hidden");
        }

        if (summaryQuery) {
            summaryQuery.textContent = query;
        }

        if (summaryCount) {
            summaryCount.textContent = count;
        }
    }

    function hideSearchSummary() {
        const summary = document.getElementById("search-summary");

        if (summary) {
            summary.classList.add("hidden");
        }
    }

    // Меняет адрес страницы без перезагрузки, чтобы ссылкой можно было
    // поделиться и после обновления остался тот же запрос.
    function updateAddressBar(query) {
        const pageUrl = new URL(window.location.href);

        if (query) {
            pageUrl.searchParams.set("q", query);
        } else {
            pageUrl.searchParams.delete("q");
        }

        window.history.replaceState({}, "", pageUrl);
    }

    // ------------------------------------------------------------------
    // 5. Предпросмотр выбранных изображений, GIF и видео
    // ------------------------------------------------------------------

    function initImagePreviews() {
        const inputs = document.querySelectorAll(
            "input[data-image-preview], input[data-media-preview]"
        );

        inputs.forEach(function (input) {
            const boxId = input.dataset.mediaPreview || input.dataset.imagePreview;
            const box = document.getElementById(boxId);

            if (!box) {
                return;
            }

            const image = box.querySelector("[data-preview-image]");
            const video = box.querySelector("[data-preview-video]");
            const placeholder = box.querySelector("[data-preview-placeholder]");
            const allowVideo = input.hasAttribute("data-media-preview");
            const removeId = input.getAttribute("data-preview-remove-id");
            const removeButton = removeId
                ? document.getElementById(removeId)
                : box.querySelector("[data-preview-remove]");

            // У аватарки блок всегда виден, у файла поста — только при выборе.
            const alwaysVisible = box.hasAttribute("data-preview-static");
            const initialSrc = image ? image.getAttribute("src") : "";

            let objectUrl = null;

            input.addEventListener("change", function () {
                const file = input.files && input.files[0];
                const fileName = file ? String(file.name || "").toLowerCase() : "";
                let kind = "";

                if (file) {
                    const isImage =
                        (file.type && file.type.indexOf("image/") === 0) ||
                        /\.(jpg|jpeg|png|gif|webp)$/.test(fileName);
                    const isVideo =
                        allowVideo &&
                        ((file.type && file.type.indexOf("video/") === 0) ||
                            /\.(mp4|webm|mov|m4v|ogv)$/.test(fileName));

                    if (isImage) {
                        kind = "image";
                    } else if (isVideo) {
                        kind = "video";
                    }
                }

                if (!kind) {
                    resetPreview();
                    return;
                }

                clearObjectUrl();
                objectUrl = URL.createObjectURL(file);

                if (kind === "image") {
                    hideVideo();

                    if (image) {
                        image.src = objectUrl;
                        image.classList.remove("hidden");
                    }
                } else {
                    if (image) {
                        image.classList.add("hidden");
                    }

                    if (video) {
                        video.src = objectUrl;
                        video.classList.remove("hidden");
                    }
                }

                if (placeholder) {
                    placeholder.classList.add("hidden");
                }

                if (removeButton) {
                    removeButton.classList.remove("hidden");
                }

                if (!alwaysVisible) {
                    box.classList.remove("hidden");
                }
            });

            if (removeButton) {
                removeButton.addEventListener("click", resetPreview);
            }

            function clearObjectUrl() {
                if (objectUrl) {
                    URL.revokeObjectURL(objectUrl);
                    objectUrl = null;
                }
            }

            function hideVideo() {
                if (!video) {
                    return;
                }

                video.pause();
                video.removeAttribute("src");
                video.load();
                video.classList.add("hidden");
            }

            // Возвращает всё к состоянию до выбора файла.
            function resetPreview() {
                input.value = "";
                clearObjectUrl();
                hideVideo();

                if (image) {
                    if (initialSrc) {
                        image.src = initialSrc;
                        image.classList.remove("hidden");
                    } else {
                        image.removeAttribute("src");
                        image.classList.add("hidden");
                    }
                }

                if (placeholder) {
                    if (initialSrc) {
                        placeholder.classList.add("hidden");
                    } else {
                        placeholder.classList.remove("hidden");
                    }
                }

                if (removeButton) {
                    removeButton.classList.add("hidden");
                }

                if (!alwaysVisible) {
                    box.classList.add("hidden");
                }
            }
        });
    }

    // ------------------------------------------------------------------
    // Запуск после загрузки страницы
    // ------------------------------------------------------------------

    document.addEventListener("DOMContentLoaded", function () {
        initTheme();
        initLikes();
        initReactions();
        initComments();
        initLiveSearch();
        initImagePreviews();
    });
})();
