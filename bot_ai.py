#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Телеграм-бот с выдуманными людьми — версия с настоящей моделью.

Отличие от bot.py: ответы не из заготовок, а генерирует языковая модель,
поэтому каждая личность держит характер в длинном разговоре и отвечает
по смыслу.

Работает с любым сервисом, у которого OpenAI-совместимый API
(OpenAI, DeepSeek, OpenRouter, Groq, локальный ollama).

Запуск:
    pip install requests
    python bot_ai.py

Что нужно положить в файлы рядом со скриптом (или в переменные окружения):

    token.txt      — токен бота от @BotFather        (BOT_TOKEN)
    api_key.txt    — ключ от сервиса с моделью       (API_KEY)

Настройки модели ниже в блоке CONFIG.
"""

import json
import os
import time

import requests

# ------------------------------------------------------------------ секреты


def read_secret(filename, env_name):
    """Читает секрет: сначала из переменной окружения, потом из файла."""
    value = os.getenv(env_name, "")
    if not value and os.path.exists(filename):
        with open(filename, encoding="utf-8") as f:
            value = f.read().strip()
    return value


TOKEN = read_secret("token.txt", "BOT_TOKEN")
API_KEY = read_secret("api_key.txt", "API_KEY")

# ------------------------------------------------------------------ CONFIG

# Адрес сервиса с моделью. Примеры:
#   DeepSeek:   https://api.deepseek.com/v1        модель: deepseek-chat
#   OpenAI:     https://api.openai.com/v1          модель: gpt-4o-mini
#   OpenRouter: https://openrouter.ai/api/v1       модель: openai/gpt-4o-mini
#   Ollama дома: http://localhost:11434/v1         модель: llama3.1
BASE_URL = os.getenv("MODEL_BASE_URL", "https://api.deepseek.com/v1")
MODEL = os.getenv("MODEL_NAME", "deepseek-chat")

# Сколько последних сообщений помнить (пара «ты» + «он» = 2)
MAX_HISTORY = 20

# ---------------------------------------------------------------- личности

# Промпт — это инструкция модели, кем быть. Чем конкретнее характер,
# тем стабильнее персонаж. Пиши в третьем лице, как описание роли.
from personas import PERSONAS  # 106 личностей, правятся в personas.py

KEYS = list(PERSONAS)

# ------------------------------------------------------------------ память

# chat_id -> {"persona": "злой", "history": [{"role": ..., "content": ...}]}
STATE = {}
STATE_FILE = "state_ai.json"


def load_state():
    global STATE
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, encoding="utf-8") as f:
                STATE = json.load(f)
        except Exception:
            STATE = {}


def save_state():
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(STATE, f, ensure_ascii=False)


# --------------------------------------------------------------- телеграм


def telegram(method, **params):
    url = "https://api.telegram.org/bot{}/{}".format(TOKEN, method)
    try:
        return requests.post(url, json=params, timeout=60).json()
    except Exception as e:
        print("телеграм подвёл:", e)
        return {}


def send(chat_id, text, keyboard=None):
    params = {"chat_id": chat_id, "text": text}
    if keyboard:
        params["reply_markup"] = {"keyboard": keyboard, "resize_keyboard": True}
    telegram("sendMessage", **params)


# ----------------------------------------------------------------- модель


def ask_model(system_prompt, history):
    """Отправляет разговор модели и возвращает её ответ текстом."""
    messages = [{"role": "system", "content": system_prompt}] + history
    try:
        r = requests.post(
            BASE_URL.rstrip("/") + "/chat/completions",
            headers={
                "Authorization": "Bearer " + API_KEY,
                "Content-Type": "application/json",
            },
            json={
                "model": MODEL,
                "messages": messages,
                "temperature": 0.9,
                "max_tokens": 400,
            },
            timeout=90,
        )
    except Exception as e:
        print("модель не отвечает:", e)
        return None

    if r.status_code != 200:
        print("модель вернула", r.status_code, r.text[:300])
        return None

    data = r.json()
    try:
        return data["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError):
        return None


# ------------------------------------------------------------- обработчик


PAGE = 10  # сколько личностей на страницу меню


def show_menu(chat_id, page=0):
    total = len(KEYS)
    pages = (total + PAGE - 1) // PAGE
    page = max(0, min(page, pages - 1))
    chunk = KEYS[page * PAGE:(page + 1) * PAGE]

    lines = ["Кто здесь есть ({} всего, стр. {}/{}):".format(total, page + 1, pages)]
    for key in chunk:
        p = PERSONAS[key]
        lines.append("{} — {}".format(p["name"], p["about"]))
        lines.append("/talk {}".format(key))
    lines.append("")
    lines.append("/reset — забыть разговор, /who — с кем ты сейчас")

    # листалка: назад / вперёд
    nav = []
    prev_page = (page - 1) % pages
    next_page = (page + 1) % pages
    nav.append([{"text": "◀ стр. {}".format(prev_page + 1), "callback_data": "menu:{}".format(prev_page)},
                {"text": "стр. {} ▶".format(next_page + 1), "callback_data": "menu:{}".format(next_page)}])

    keyboard = {"inline_keyboard": nav}
    telegram("sendMessage", chat_id=chat_id, text="\n".join(lines),
             reply_markup=keyboard)


def handle(chat_id, text):
    low = text.strip().lower()

    if low in ("/start", "/menu", "menu", "меню"):
        show_menu(chat_id)
        return

    if low == "/reset":
        STATE.pop(str(chat_id), None)
        save_state()
        send(chat_id, "Разговор стёрт. Начнём заново")
        return

    if low == "/who":
        st = STATE.get(str(chat_id))
        if not st:
            send(chat_id, "Ты пока ни с кем не говоришь. /menu")
        else:
            p = PERSONAS[st["persona"]]
            send(chat_id, "Сейчас с тобой {}: {}".format(p["name"], p["about"]))
        return

    if low.startswith("/talk"):
        parts = text.split(maxsplit=1)
        if len(parts) < 2:
            send(chat_id, "Кого? Напиши /menu и выбери")
            return
        query = parts[1].strip().lower()
        key = query if query in PERSONAS else None
        if key is None:
            for k, p in PERSONAS.items():
                if p["name"].lower() == query:
                    key = k
                    break
        if key is None:
            send(chat_id, "Такого нет. Напиши /menu и выбери")
            return
        STATE[str(chat_id)] = {"persona": key, "history": []}
        save_state()
        send(chat_id, "Это {}: {}".format(PERSONAS[key]["name"],
                                          PERSONAS[key]["about"]))
        return

    st = STATE.get(str(chat_id))
    if not st:
        show_menu(chat_id)
        return

    persona = PERSONAS[st["persona"]]
    st["history"].append({"role": "user", "content": text})

    telegram("sendChatAction", chat_id=chat_id, action="typing")
    reply = ask_model(persona["prompt"], st["history"])

    if not reply:
        # не смогли получить ответ — не теряем сообщение, честно говорим
        st["history"].pop()
        save_state()
        send(chat_id, "Не отвечает сейчас, попробуй ещё раз через минуту")
        return

    st["history"].append({"role": "assistant", "content": reply})
    # помним только последние N сообщений, иначе запрос растёт бесконечно
    st["history"] = st["history"][-MAX_HISTORY:]
    save_state()
    send(chat_id, reply)


def poll():
    offset = None
    print("бот с моделью запущен")
    while True:
        res = telegram("getUpdates", timeout=30, offset=offset,
                       allowed_updates=["message", "callback_query"])
        if not res.get("ok"):
            time.sleep(3)
            continue
        for upd in res.get("result", []):
            offset = upd["update_id"] + 1
            try:
                cb = upd.get("callback_query")
                if cb:
                    data = cb.get("data", "")
                    chat_id = cb["message"]["chat"]["id"]
                    if data.startswith("menu:"):
                        show_menu(chat_id, int(data.split(":")[1]))
                    telegram("answerCallbackQuery",
                             callback_query_id=cb["id"])
                    continue
                msg = upd.get("message")
                if not msg or "text" not in msg:
                    continue
                handle(msg["chat"]["id"], msg["text"])
            except Exception as e:
                print("ошибка в обработке:", e)


if __name__ == "__main__":
    if not TOKEN:
        print("Нет токена бота: положи его в token.txt")
        raise SystemExit(1)
    if not API_KEY:
        print("Нет ключа для модели: положи его в api_key.txt")
        raise SystemExit(1)
    load_state()
    poll()
