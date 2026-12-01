# -*- coding: utf-8 -*-
"""
Telegram-бот сайта «Путешествие крысы». Запускается на GitHub Actions каждые ~5 минут.

Что умеет:
  • фото с подписью «Название; дата; описание» → новое место (или фото к уже существующему месту с таким названием);
  • геопозиция после фото → координаты этого места; «место» из вложения «Геопозиция» → новое место с названием;
  • текст «Название; дата; описание; 69.34, 88.21» → новое место без фото;
  • /list — список мест, /site — открыть сайт (мини-приложение), /allow <id> — разрешить человеку добавлять (только владелец).

Права: первый, кто напишет боту, становится владельцем. Остальным бот присылает их id — владелец добавляет командой /allow.
Ответы отправляются вторым запуском (--send-replies) только после того, как изменения сохранены на GitHub.
"""
import io
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
STATE = os.path.join(DATA, "bot_state.json")
REPLIES = os.path.join(ROOT, ".bot_replies.json")   # не попадает в репозиторий (.gitignore)
SITE = "https://mbscnsk.github.io/puteshestvie-krysy/"
TOKEN = os.environ.get("TELEGRAM_TOKEN", "").strip()
SIZE, QUALITY = 1600, 80


def api(method, **params):
    data = urllib.parse.urlencode({k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v)
                                   for k, v in params.items()}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/{method}", data=data)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            res = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:  # показываем объяснение Telegram (без токена)
        try:
            desc = json.loads(e.read().decode()).get("description", "")
        except Exception:
            desc = ""
        raise RuntimeError(f"{method}: {e.code} {desc}") from None
    if not res.get("ok"):
        raise RuntimeError(f"{method}: {res}")
    return res["result"]


def api_upload(method, fields, file_field, path):
    """Отправка файла (фото находки) в Telegram."""
    import uuid
    bnd = uuid.uuid4().hex
    parts = []
    for k, v in fields.items():
        v = json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)
        parts.append(f'--{bnd}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    with open(path, "rb") as f:
        data = f.read()
    parts.append(f'--{bnd}\r\nContent-Disposition: form-data; name="{file_field}"; filename="rat.jpg"\r\nContent-Type: image/jpeg\r\n\r\n'.encode() + data + b"\r\n")
    parts.append(f"--{bnd}--\r\n".encode())
    req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/{method}", data=b"".join(parts),
                                 headers={"Content-Type": f"multipart/form-data; boundary={bnd}"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            res = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            desc = json.loads(e.read().decode()).get("description", "")
        except Exception:
            desc = ""
        raise RuntimeError(f"{method}: {e.code} {desc}") from None
    return res["result"]


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save(path, obj):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)


def norm(s):
    s = unicodedata.normalize("NFC", str(s or "")).lower().replace("ё", "е")
    return re.sub(r"\s+", " ", s).strip()


def parse_coords(s):
    """Широта и долгота из текста: 69.34, 88.21 / 69°20'33"N 88°12'44"E / ссылка Google или Яндекс Карт."""
    if not s:
        return None
    s = unicodedata.normalize("NFC", s)
    if "yandex" in s:
        m = re.search(r"(?:pt|ll)=(-?\d+\.\d+)(?:%2C|,)(-?\d+\.\d+)", s)
        if m:
            return float(m.group(2)), float(m.group(1))
    m = re.search(r"!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)", s) or re.search(r"[@=](-?\d+\.\d+),\s*(-?\d+\.\d+)", s)
    if m:
        return float(m.group(1)), float(m.group(2))
    if "°" in s:
        parts = re.findall(r"(\d+(?:[.,]\d+)?)\s*°\s*(?:(\d+(?:[.,]\d+)?)\s*['′’])?\s*(?:(\d+(?:[.,]\d+)?)\s*(?:\"|″|''|”))?\s*([NSEWСЮВЗ])?", s, re.I)
        vals = []
        for d, mi, se, h in parts:
            v = float(d.replace(",", ".")) + float((mi or "0").replace(",", ".")) / 60 + float((se or "0").replace(",", ".")) / 3600
            vals.append(-v if h and h.upper() in "SWЮЗ" else v)
        return (vals[0], vals[1]) if len(vals) >= 2 else None
    m = re.fullmatch(r"\s*(-?\d{1,2}[.,]\d+)[,;\s]+(-?\d{1,3}[.,]\d+)\s*", s)
    if m:
        return float(m.group(1).replace(",", ".")), float(m.group(2).replace(",", "."))
    return None


def exif_gps(im):
    """Координаты из EXIF фото (есть, только если фото отправлено файлом)."""
    try:
        g = im.getexif().get_ifd(0x8825)
        if not g or 2 not in g or 4 not in g:
            return None
        conv = lambda v: float(v[0]) + float(v[1]) / 60 + float(v[2]) / 3600
        lat, lon = conv(g[2]), conv(g[4])
        if str(g.get(1, "N")).strip("b'\"").upper().startswith("S"):
            lat = -lat
        if str(g.get(3, "E")).strip("b'\"").upper().startswith("W"):
            lon = -lon
        if abs(lat) < 1e-6 and abs(lon) < 1e-6:
            return None
        return round(lat, 6), round(lon, 6)
    except Exception:
        return None


SHORT_LINK = re.compile(r"https?://(?:maps\.app\.goo\.gl|goo\.gl/maps|g\.co/kgs|yandex\.(?:ru|com)/maps/-|ya\.cc)/\S+")


def coords_from_text(text):
    """Координаты из текста или ссылки на карту; короткие ссылки Google/Яндекс Карт раскрываем."""
    if not text:
        return None
    c = parse_coords(text)
    if c:
        return c
    for part in re.split(r"[;\n ]+", text):
        c = parse_coords(part)
        if c:
            return c
    m = SHORT_LINK.search(text)
    if not m:
        return None
    try:
        req = urllib.request.Request(m.group(0), headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            final = r.geturl()
            body = r.read(300000).decode("utf-8", "ignore")
    except Exception as e:
        print("Не раскрылась ссылка на карту:", e)
        return None
    c = parse_coords(final)
    if c:
        return c
    for pat, prefix in ((r"(?:ll|pt)=-?\d+\.\d+(?:%2C|,)-?\d+\.\d+", "https://yandex.ru/maps/?"),
                        (r"!3d-?\d+\.\d+!4d-?\d+\.\d+", "https://google.com/maps/"),
                        (r"@-?\d+\.\d+,-?\d+\.\d+", "https://google.com/maps/")):
        mm = re.search(pat, body)
        if mm:
            c = parse_coords(prefix + mm.group(0))
            if c:
                return c
    return None


MONTHS = ["январ", "феврал", "март", "апрел", "ма", "июн", "июл", "август", "сентябр", "октябр", "ноябр", "декабр"]
DATE_KB = {"keyboard": [[{"text": "Сегодня"}, {"text": "Вчера"}], [{"text": "Не помню"}]],
           "one_time_keyboard": True, "resize_keyboard": True, "selective": True,
           "input_field_placeholder": "Дата, например 28.11.2026"}


def parse_date(text, ts):
    """Ответ на «Когда это было?» → «ДД.ММ.ГГГГ»; «не помню» → ""; не похоже на дату → None.
    Понимает: 28.11.2026, 28.11, 28/11/26, «28 ноября», «28 ноября 2026», «сегодня», «вчера», «позавчера»."""
    import datetime
    t = re.sub(r"[\s.!,)]+$", "", (text or "").strip().lower()).replace("ё", "е")
    if not t or len(t) > 30:
        return None
    today = datetime.datetime.utcfromtimestamp(ts + 7 * 3600).date()  # время Норильска
    if re.fullmatch(r"(не помню|не знаю|пропустить|без даты|-)", t):
        return ""
    for word, back in (("позавчера", 2), ("вчера", 1), ("сегодня", 0)):
        if t == word:
            return (today - datetime.timedelta(days=back)).strftime("%d.%m.%Y")
    m = re.fullmatch(r"(\d{1,2})[./-](\d{1,2})(?:[./-](\d{2}|\d{4}))?(?:\s*г(?:ода?)?)?", t)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), m.group(3)
    else:
        m = re.fullmatch(r"(\d{1,2})\s+([а-я]+)(?:\s+(\d{4}))?(?:\s*г(?:ода?)?)?", t)
        if not m:
            return None
        mo = next((i + 1 for i, w in enumerate(MONTHS) if m.group(2).startswith(w) and (i != 4 or m.group(2) in ("май", "мая"))), 0)
        if not mo:
            return None
        d, y = int(m.group(1)), m.group(3)
    try:
        if y:
            yy = int(y) + (2000 if len(y) == 2 else 0)
            dt = datetime.date(yy, mo, d)
        else:
            dt = datetime.date(today.year, mo, d)
            if dt > today:  # без года и в будущем — значит, прошлый год
                dt = datetime.date(today.year - 1, mo, d)
    except ValueError:
        return None
    return dt.strftime("%d.%m.%Y")


def parse_caption(text):
    """«Название; дата; описание; координаты» (разделитель — «;» или новая строка). Координаты можно в любом месте."""
    parts = [p.strip() for p in re.split(r"[;\n]", text or "") if p.strip()]
    coords = None
    rest = []
    # координаты могут быть разбиты «;» — пробуем и пары соседних частей
    i = 0
    while i < len(parts):
        c = parse_coords(parts[i])
        if not c and i + 1 < len(parts):
            c2 = parse_coords(parts[i] + ", " + parts[i + 1])
            if c2 and re.fullmatch(r"-?\d+[.,]\d+", parts[i]) and re.fullmatch(r"-?\d+[.,]\d+", parts[i + 1]):
                coords = c2
                i += 2
                continue
        if c and coords is None:
            coords = c
        else:
            rest.append(parts[i])
        i += 1
    title = rest[0] if rest else ""
    date, desc = "", ""
    if len(rest) == 1 and len(title) > 40:
        # подпись одной фразой без «;»: название — первая часть фразы, вся фраза — описание
        m = re.match(r"(.{4,50}?)[,.!?:;—–]\s", title + " ")
        short = m.group(1).strip() if m else title[:40].rsplit(" ", 1)[0] + "…"
        return short[:120], "", title[:2000], coords
    if len(rest) > 1:
        if re.search(r"\d{1,2}[./]\d{1,2}|\b(январ|феврал|март|апрел|ма[йя]|июн|июл|август|сентябр|октябр|ноябр|декабр)", rest[1], re.I) and len(rest[1]) <= 30:
            date = rest[1]
            desc = "; ".join(rest[2:])
        else:
            desc = "; ".join(rest[1:])
    return title[:120], date[:40], desc[:2000], coords


class Bot:
    def __init__(self):
        self.places = load(os.path.join(DATA, "places.json"), [])
        self.state = load(STATE, {"offset": 0, "owner": None, "allowed": [], "names": {}, "last": {}, "groups": {}})
        self.replies = []
        self.changed = False
        self.history = load(os.path.join(DATA, "history.json"), [])
        self.who = ""
        self.need_date = set()  # новые места, у которых человек не указал дату, — спросим
        from game import Game
        self.game = Game(self)

    def log(self, icon, text, place=None, kind=""):
        """Короткая история: кто что добавил/спрятал/нашёл. Похожие подряд события склеиваются."""
        now = int(time.time())
        last = self.history[-1] if self.history else None
        if last and kind and last.get("kind") == kind and last.get("place") == place and last.get("who") == self.who and now - last["t"] < 1800:
            last["n"] = last.get("n", 1) + 1
            last["t"] = now
            return
        self.history.append({"t": now, "icon": icon, "text": text, "who": self.who, "place": place, "kind": kind})
        self.history = self.history[-300:]

    # ---------- места
    def by_title(self, title):
        t = norm(title)
        return next((p for p in self.places if norm(p.get("title")) == t), None)

    def by_id(self, pid):
        return next((p for p in self.places if p.get("id") == pid), None)

    def new_place(self, msg, title, date="", desc="", coords=None):
        pid = f"tg{msg['message_id']}"
        p = self.by_id(pid)
        if p:
            return p
        nums = []
        for q in self.places:
            try:
                nums.append(float(str(q.get("n", "")).replace(",", ".")))
            except ValueError:
                pass
        if not date:
            self.need_date.add(pid)
        date = date or time.strftime("%d.%m.%Y", time.gmtime(msg["date"] + 7 * 3600))  # пока человек не ответит — день сообщения
        p = {"id": pid, "n": str(int(max(nums + [0])) + 1), "title": title, "date": date, "desc": desc,
             "lat": coords[0] if coords else None, "lon": coords[1] if coords else None,
             "icon": "📍", "show": True, "photos": [], "from_telegram": msg["from"].get("first_name", "")}
        self.places.append(p)
        self.log("📍", f"добавил(а) место «{title}»", pid, "place")
        self.changed = True
        return p

    # ---------- фото
    def add_photo(self, place, file_id, unique_id):
        self.last_gps = None
        rel = f"photos/{place['id']}/tg_{unique_id}.jpg"
        if any(ph["src"] == rel for ph in place["photos"]):
            return False
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):
            f = api("getFile", file_id=file_id)
            with urllib.request.urlopen(f"https://api.telegram.org/file/bot{TOKEN}/{f['file_path']}", timeout=120) as r:
                raw = r.read()
            from PIL import Image, ImageOps
            try:
                import pillow_heif
                pillow_heif.register_heif_opener()
            except ImportError:
                pass
            im0 = Image.open(io.BytesIO(raw))
            self.last_gps = exif_gps(im0)
            im = ImageOps.exif_transpose(im0).convert("RGB")
            im.thumbnail((SIZE, SIZE))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            im.save(path, "JPEG", quality=QUALITY, optimize=True, progressive=True)
            w, h = im.size
        else:
            from PIL import Image
            w, h = Image.open(path).size
        place["photos"].append({"src": rel, "w": w, "h": h})
        self.changed = True
        self.log("📸", f"добавил(а) фото к «{place['title']}»", place["id"], "photo")
        return True

    # ---------- ответы
    def ask_date(self, msg, p):
        """Если дату не указали — спрашиваем «Когда это было?» и ждём ответ от этого человека (сутки)."""
        if p["id"] not in self.need_date:
            return ""
        self.need_date.discard(p["id"])
        self.state.setdefault("await_date", {})[str(msg["from"]["id"])] = {"id": p["id"], "t": msg["date"]}
        return "\n\n📅 Когда это было? Напишите дату (например, 28.11) или нажмите кнопку внизу."

    def reply(self, msg, text, button=False, markup=None):
        r = {"chat_id": msg["chat"]["id"], "text": text, "reply_to_message_id": msg["message_id"]}
        if markup:
            r["reply_markup"] = markup
        elif button and msg["chat"]["type"] == "private":
            r["reply_markup"] = {"inline_keyboard": [[{"text": "🗺 Открыть карту", "web_app": {"url": SITE}}]]}
        elif button:
            if self.state.get("main_app") and self.state.get("username"):
                r["reply_markup"] = {"inline_keyboard": [[{"text": "🗺 Открыть карту", "url": f"https://t.me/{self.state['username']}?startapp"}]]}
            else:
                r["reply_markup"] = {"inline_keyboard": [[{"text": "🗺 Открыть сайт", "url": SITE}]]}
        if getattr(self, "pin_next", False):
            r["pin"] = True
            self.pin_next = False
        self.replies.append(r)

    HELP = ("🐀 Я добавляю места на сайт «Путешествие крысы».\n\n"
            "• Фото с подписью — новое место. Подпись: название места, можно с датой и описанием через «;». Если дату не указать — я спрошу. "
            "Если место с таким названием уже есть, фото добавится к нему.\n"
            "• Потом отправьте геопозицию (📎 → Геопозиция) — она станет точкой этого места. Уже не на месте? Пришлите ссылку из Яндекс или Google Карт или координаты.\n"
            "• Фото, отправленное ФАЙЛОМ (📎 → Файл), приносит свою геометку — точка поставится сама.\n"
            "• Можно выбрать место прямо на карте в 📎 → Геопозиция — создастся место с его названием.\n"
            "• Текстом: «Название; дата; описание; 69.34, 88.21».\n\n"
            "Сайт обновляется через 5–15 минут после сообщения.\n/list — все места, /site — открыть карту, /gde — где крыса сейчас.")

    # ---------- обработка
    FUN = ["🐀 Крыса замечена: «{}»!", "🐀 Новая нора: «{}»", "🐀 Шуршит в «{}»… записал!", "🐀 Хвост мелькнул в «{}»",
           "🐀 «{}» — отмечено на карте похождений"]

    def handle(self, msg, group_caption):
        st = self.state
        uid = str(msg["from"]["id"])
        st["names"][uid] = (msg["from"].get("first_name", "") + " " + msg["from"].get("last_name", "")).strip()
        self.who = st["names"][uid] or ("@" + msg["from"].get("username", ""))
        text = msg.get("text") or ""
        private = msg["chat"]["type"] == "private"
        if not st.get("owner") and private:
            st["owner"] = uid
            st["allowed"] = [uid]
            self.changed = True
        G = self.game
        cmd = text.split("@")[0].strip().lower()
        img = None
        if msg.get("photo"):
            img = (msg["photo"][-1]["file_id"], msg["photo"][-1]["file_unique_id"])
        elif msg.get("document") and str(msg["document"].get("mime_type", "")).startswith("image/"):
            img = (msg["document"]["file_id"], msg["document"]["file_unique_id"])
        if private and cmd in ("/start hide", "/hide", "/start found", "/found"):
            if not G.is_member(uid):
                self.reply(msg, "🐀 Играть в прятки могут участники группы, где живёт крыса.")
                return
            (G.hide if "hide" in cmd else G.start_found)(msg)
            return
        in_home = (not private) and (str(msg["chat"]["id"]), str(msg.get("message_thread_id") or 0)) == \
            ((st.get("home") or {}).get("chat"), (st.get("home") or {}).get("thread"))
        if (private or in_home) and img and G.hunting(uid, msg["date"]):
            G.found(msg, img[0], img[1], msg.get("caption") or group_caption or "")
            return
        if (private or in_home) and (msg.get("location") or msg.get("venue")):
            loc = msg.get("location") or msg["venue"]["location"]
            if G.geo(msg, loc["latitude"], loc["longitude"]):
                return
        if (private or in_home) and text and not text.startswith("/") and G.g.get("await_geo"):
            c = coords_from_text(text)
            if c and G.geo(msg, c[0], c[1]):
                return
        if in_home and cmd in ("/hide", "/found"):
            kind = "hide" if cmd == "/hide" else "found"
            self.replies.append({"chat_id": msg["chat"]["id"], "reply_to_message_id": msg["message_id"],
                                 "text": "🐀 Подтвердите в мини-приложении 👇",
                                 "reply_markup": {"inline_keyboard": [[{"text": "✅ Подтвердить", "url": G.link(kind)}]]}})
            return
        if not private:
            # в группе бот живёт в одной теме — «норе». Владелец назначает её командой /here прямо в этой теме.
            home = st.get("home") or {}
            here = (str(msg["chat"]["id"]), str(msg.get("message_thread_id") or 0))
            if text.startswith("/here"):
                if uid == st.get("owner"):
                    st["home"] = {"chat": here[0], "thread": here[1]}
                    self.changed = True
                    self.pin_next = True
                    self.reply(msg, "🐀 Нора обустроена! В этой теме можно присылать фото мест с подписью «Название; дата; описание» "
                                    "и геопозицию — всё попадёт на карту.", button=True)
                return
            if (home.get("chat"), home.get("thread")) != here:
                return  # остальные темы группы бот не трогает
            # в «норе» добавлять может любой участник группы
        elif uid not in st["allowed"] and not G.is_member(uid):
            if msg["chat"]["type"] == "private":
                self.reply(msg, f"Добавлять места могут участники группы, где живёт крыса. Ваш id: {uid}.\n"
                                f"Попросите владельца отправить боту: /allow {uid}", button=True)
            return
        if text.startswith("/start") or text.startswith("/help"):
            self.reply(msg, self.HELP, button=True)
            return
        if text.startswith("/site"):
            self.reply(msg, "Карта путешествия:", button=True)
            return
        if text.startswith("/gde"):
            pts = [p for p in self.places if p.get("lat") is not None and p.get("show", True)]
            if pts:
                p = max(pts, key=lambda q: float(str(q.get("n") or 0).replace(",", ".")) if re.match(r"^\d+([.,]\d+)?$", str(q.get("n") or "")) else 0)
                self.replies.append({"method": "sendVenue", "chat_id": msg["chat"]["id"], "reply_to_message_id": msg["message_id"],
                                     "latitude": p["lat"], "longitude": p["lon"], "title": "🐀 Крыса последний раз была тут",
                                     "address": f"{p.get('icon', '')} {p['title']}".strip()})
            return
        if text.startswith("/list"):
            lines = [f"{p.get('n')}. {p.get('icon', '')} {p.get('title')}" + ("" if p.get("lat") is not None else " (нет точки)")
                     + (f" — фото: {len(p.get('photos', []))}" if p.get("photos") else "") for p in self.places if p.get("show", True)]
            self.reply(msg, "Места на сайте:\n" + "\n".join(lines[-60:]))
            return
        if text.startswith("/allow"):
            if uid != st["owner"]:
                self.reply(msg, "Разрешать может только владелец бота.")
                return
            m = re.search(r"(\d{4,})", text)
            if not m:
                self.reply(msg, "Напишите так: /allow 123456789")
                return
            if m.group(1) not in st["allowed"]:
                st["allowed"].append(m.group(1))
                self.changed = True
            self.reply(msg, f"Готово: {m.group(1)} может добавлять места.")
            return

        last = st["last"].get(uid)
        # ответ на «Когда это было?»
        aw = st.setdefault("await_date", {}).get(uid)
        if aw and text and not text.startswith("/") and msg["date"] - aw["t"] < 86400:
            d = parse_date(text, msg["date"])
            if d is not None:
                st["await_date"].pop(uid, None)
                p = self.by_id(aw["id"])
                if p:
                    p["date"] = d
                    self.changed = True
                    geo = "" if p.get("lat") is not None else "\nОсталось прислать геопозицию (📎 → Геопозиция) — и место будет на карте."
                    self.reply(msg, (f"📅 Записал: «{p['title']}» — {d}." if d else f"📅 Хорошо, «{p['title']}» будет без даты.") + geo,
                               markup={"remove_keyboard": True, "selective": True})
                return
        # место из вложения «Геопозиция» с названием
        if msg.get("venue"):
            v = msg["venue"]
            p = self.by_title(v.get("title")) or self.new_place(msg, v.get("title", "Место"), coords=(v["location"]["latitude"], v["location"]["longitude"]))
            if p.get("lat") is None:
                p["lat"], p["lon"] = round(v["location"]["latitude"], 6), round(v["location"]["longitude"], 6)
                self.changed = True
            st["last"][uid] = {"id": p["id"], "t": msg["date"]}
            q = self.ask_date(msg, p)
            self.reply(msg, f"📍 Место «{p['title']}» на карте. Пришлите фото — подпишите их «{p['title']}» или просто отправьте следующим сообщением.{q}",
                       markup=DATE_KB if q else None)
            return
        # просто геопозиция → к последнему месту
        if msg.get("location"):
            loc = msg["location"]
            p = self.by_id(last["id"]) if last and msg["date"] - last["t"] < 3 * 3600 else None
            if not p:
                self.reply(msg, "Не понял, к какому месту эта точка. Сначала пришлите фото с подписью «Название», потом геопозицию.")
                return
            p["lat"], p["lon"] = round(loc["latitude"], 6), round(loc["longitude"], 6)
            self.changed = True
            self.reply(msg, f"📍 Точка для «{p['title']}» сохранена. Скоро будет на сайте.", button=True)
            return
        # фото (или картинка файлом)
        file_id = unique = None
        if msg.get("photo"):
            big = msg["photo"][-1]
            file_id, unique = big["file_id"], big["file_unique_id"]
        elif msg.get("document") and str(msg["document"].get("mime_type", "")).startswith("image/"):
            file_id, unique = msg["document"]["file_id"], msg["document"]["file_unique_id"]
        if file_id:
            caption = msg.get("caption") or group_caption or ""
            gid = msg.get("media_group_id")
            p = None
            if caption:
                title, date, desc, coords = parse_caption(caption)
                p = self.by_title(title)
                if not p and title:
                    p = self.new_place(msg if not gid else {**msg, "message_id": int(st["groups"].get(gid, {}).get("mid", msg["message_id"]))},
                                       title, date, desc, coords)
                elif p and coords and p.get("lat") is None:
                    p["lat"], p["lon"] = coords
            elif gid and gid in st["groups"]:
                p = self.by_id(st["groups"][gid]["id"])
            elif last and msg["date"] - last["t"] < 3 * 3600:
                p = self.by_id(last["id"])
            if not p:
                self.reply(msg, "Подпишите фото названием места, например: «Офис ДИ; 01.12.2026; как всё было».")
                return
            if gid:
                st["groups"][gid] = {"id": p["id"], "mid": msg["message_id"], "t": msg["date"]}
            st["last"][uid] = {"id": p["id"], "t": msg["date"]}  # запоминаем до скачивания: геопозиция привяжется, даже если фото не скачалось
            added = self.add_photo(p, file_id, unique)
            if self.last_gps and p.get("lat") is None:
                p["lat"], p["lon"] = self.last_gps
                self.changed = True
                self.reply(msg, f"📍 Координаты взяты из фото — «{p['title']}» уже на карте.")
            if gid and not msg.get("caption"):
                return  # на альбом отвечаем один раз — на фото с подписью
            if added:
                hint = "" if p.get("lat") is not None else "\nОтправьте геопозицию (📎 → Геопозиция), чтобы место появилось на карте."
                head = (self.FUN[msg["message_id"] % len(self.FUN)].format(p["title"]) if len(p["photos"]) == 1
                        else f"🐀 Добавлено в «{p['title']}» (фото: {len(p['photos'])}).")
                q = self.ask_date(msg, p)
                self.reply(msg, f"{head}{hint}\nНа сайте — через 5–15 минут.{q}", button=p.get("lat") is not None,
                           markup=DATE_KB if q else None)
            return
        # текстом: «Название; дата; описание; координаты»
        if text and not text.startswith("/"):
            title, date, desc, coords = parse_caption(text)
            if not coords:
                coords = coords_from_text(text)
                if coords and ("http" in text or not title):
                    title = ""
            if coords and not title:
                p = self.by_id(last["id"]) if last and msg["date"] - last["t"] < 6 * 3600 else None
                if not p:
                    self.reply(msg, "Не понял, к какому месту эта точка. Сначала пришлите фото с подписью «Название».")
                    return
                p["lat"], p["lon"] = coords
                self.changed = True
                self.reply(msg, f"📍 Точка для «{p['title']}» сохранена. Скоро будет на сайте.", button=True)
                return
            if title and (coords or ";" in text):
                p = self.by_title(title) or self.new_place(msg, title, date, desc, coords)
                if coords and p.get("lat") is None:
                    p["lat"], p["lon"] = coords
                    self.changed = True
                st["last"][uid] = {"id": p["id"], "t": msg["date"]}
                q = self.ask_date(msg, p)
                self.reply(msg, f"🐀 Место «{p['title']}» добавлено." + ("" if p.get("lat") is not None else " Пришлите геопозицию.") + q,
                           markup=DATE_KB if q else None)
            else:
                self.reply(msg, self.HELP)

    def edited(self, m):
        """Подпись к фото поправили после отправки. Фото уже на сайте — обновляем подпись места;
        фото раньше не приняли (например, не было подписи) — обрабатываем как новое сообщение."""
        if "from" not in m or not m.get("caption"):
            return None
        big = (m.get("photo") or [{}])[-1] if m.get("photo") else (m.get("document") or {})
        uniq = big.get("file_unique_id")
        if not uniq:
            return None
        for p in self.places:
            if any(ph["src"].endswith(f"/tg_{uniq}.jpg") for ph in p.get("photos", [])):
                if p["id"] == f"tg{m['message_id']}":
                    title, date, desc, coords = parse_caption(m["caption"])
                    if title:
                        p["title"], p["desc"] = title, desc
                        if date:
                            p["date"] = date
                        if coords and p.get("lat") is None:
                            p["lat"], p["lon"] = coords
                        self.changed = True
                        self.reply(m, f"✏️ Подпись обновлена: «{p['title']}».")
                return None
        return m

    def setup(self):
        """Один раз после подключения: меню команд, кнопка «Карта» (мини-приложение), описание, имя бота на сайте."""
        if self.state.get("setup") == 2:
            return
        me = api("getMe")
        cmds = [{"command": "start", "description": "Как добавить место"}, {"command": "list", "description": "Все места"},
                {"command": "site", "description": "Открыть карту"}, {"command": "gde", "description": "Где крыса сейчас"}]
        api("setMyCommands", commands=cmds)
        api("setMyCommands", commands=cmds + [{"command": "here", "description": "Сделать эту тему «норой» бота (владелец)"}],
            scope={"type": "all_chat_administrators"})
        try:
            api("setMyName", name="Путешествие крысы")  # красивое имя, даже если в BotFather ввели латиницей
        except Exception as e:
            print("Имя не сменилось:", e)
        api("setChatMenuButton", menu_button={"type": "web_app", "text": "🗺 Карта", "web_app": {"url": SITE}})
        api("setMyShortDescription", short_description="🐀 Карта похождений крысы по Норильску. Присылайте фото и геопозицию — место появится на сайте.")
        api("setMyDescription", description="Я веду карту «Путешествие крысы». Пришлите фото с подписью «Название; дата; описание», "
                                            "потом геопозицию — и место появится на сайте через 5–15 минут. Кнопка «Карта» внизу открывает сайт.")
        settings_path = os.path.join(DATA, "settings.json")
        settings = load(settings_path, {})
        if settings.get("bot") != me.get("username"):
            settings["bot"] = me.get("username")
            save(settings_path, settings)
            self.changed = True
        self.state["setup"] = 2
        print("Бот настроен:", me.get("username"))

    def run(self):
        try:
            me = api("getMe")
            self.state["username"] = me.get("username")
            if bool(me.get("has_main_web_app")) != bool(self.state.get("main_app")):
                self.state["main_app"] = bool(me.get("has_main_web_app"))
                print("Главное мини-приложение:", self.state["main_app"])
                home = self.state.get("home") or {}
                if self.state["main_app"] and home.get("chat"):
                    # мини-приложение только что включили — закрепляем в «норе» кнопку, которая открывает его прямо в Telegram
                    r = {"chat_id": int(home["chat"]), "pin": True,
                         "text": "🐀 Карта похождений крысы теперь открывается прямо в Telegram — жмите кнопку ниже.\n"
                                 "Новое место: фото с подписью «Название; дата; описание», потом геопозиция.",
                         "reply_markup": {"inline_keyboard": [[{"text": "🗺 Открыть карту", "url": f"https://t.me/{me.get('username')}?startapp"}]]}}
                    if home.get("thread") not in (None, "0"):
                        r["message_thread_id"] = int(home["thread"])
                    self.replies.append(r)
                    self.changed = True
        except Exception as e:
            print("getMe не удался:", e)
        try:
            self.setup()
        except Exception as e:
            print("Настройка бота не удалась (повторю в следующий раз):", e)
        ups = api("getUpdates", offset=self.state.get("offset", 0), timeout=0, allowed_updates=["message", "edited_message"])
        if not ups:
            print("Новых сообщений нет.")
            self.game.reminders(time.time())
            save(os.path.join(DATA, "game.json"), self.game.public())
            save(os.path.join(DATA, "history.json"), self.history)
            save(STATE, self.state)
            save(REPLIES, self.replies)
            if self.changed:  # после первой настройки — показать на сайте кнопку «Добавить место»
                sys.path.insert(0, os.path.join(ROOT, "tools"))
                import build_site
                print(build_site.build())
            return
        # подписи альбомов: подпись бывает только у одного фото из альбома
        group_caps = {}
        for u in ups:
            m = u.get("message") or {}
            if m.get("media_group_id") and m.get("caption"):
                group_caps[m["media_group_id"]] = m["caption"]
        # фото без подписи, которую потом дописали, — ждём исправленную версию, чтобы не просить «подпишите»
        fixed = {(u["edited_message"]["chat"]["id"], u["edited_message"]["message_id"]) for u in ups
                 if (u.get("edited_message") or {}).get("caption")}
        for u in ups:
            self.state["offset"] = u["update_id"] + 1
            m = u.get("message")
            if m and not m.get("caption") and (m["chat"]["id"], m["message_id"]) in fixed:
                continue
            if not m and u.get("edited_message"):
                m = self.edited(u["edited_message"])
            if not m or "from" not in m:
                continue
            try:
                self.handle(m, group_caps.get(m.get("media_group_id")) if not m.get("caption") else None)
            except Exception as e:  # одно плохое сообщение не должно ломать остальные
                print("Ошибка обработки:", e)
                self.reply(m, "Не получилось обработать это сообщение. Попробуйте ещё раз или пришлите фото обычным способом.")
        # чистим старые альбомы
        now = time.time()
        self.state["groups"] = {k: v for k, v in self.state["groups"].items() if now - v.get("t", 0) < 86400}
        self.state["await_date"] = {k: v for k, v in self.state.get("await_date", {}).items() if now - v.get("t", 0) < 86400}
        self.game.reminders(time.time())
        save(os.path.join(DATA, "places.json"), self.places)
        save(os.path.join(DATA, "game.json"), self.game.public())
        save(os.path.join(DATA, "history.json"), self.history)
        save(STATE, self.state)
        save(REPLIES, self.replies)
        if self.changed:
            sys.path.insert(0, os.path.join(ROOT, "tools"))
            import build_site
            print(build_site.build())
        print(f"Обработано сообщений: {len(ups)}, ответов: {len(self.replies)}")


def send_replies():
    for r in load(REPLIES, []):
        try:
            pin = r.pop("pin", False)
            path = r.pop("photo_path", None)
            method = r.pop("method", "sendMessage")
            if path and os.path.exists(os.path.join(ROOT, path)):
                res = api_upload(method, r, "photo", os.path.join(ROOT, path))
            else:
                res = api(method, **r)
            if pin and isinstance(res, dict):
                try:
                    api("pinChatMessage", chat_id=r["chat_id"], message_id=res["message_id"], disable_notification=True)
                except Exception as e:
                    print("Не закрепилось:", e)
        except Exception as e:
            print("Не отправлен ответ:", e, "| чат", r.get("chat_id"), "| тема", r.get("message_thread_id"), "| кнопка", json.dumps(r.get("reply_markup"), ensure_ascii=False)[:150])
    if os.path.exists(REPLIES):
        os.remove(REPLIES)


if __name__ == "__main__":
    if not TOKEN:
        print("Токен бота не задан (секрет TELEGRAM_TOKEN) — пропускаю.")
        sys.exit(0)
    if "--send-replies" in sys.argv:
        send_replies()
    else:
        Bot().run()
