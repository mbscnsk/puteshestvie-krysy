# -*- coding: utf-8 -*-
"""
Telegram-бот сайта «Путешествие крысы». Запускается на GitHub Actions раз в минуту (будильник cron-job.org).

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
ALLOWED = ["message", "edited_message", "callback_query"]
LIVE_MAX, LIVE_IDLE, LIVE_IDLE_FLOW = 25 * 60, 10 * 60, 15 * 60  # «на связи»: до 25 мин; ждём 10 мин тишины (15 — посреди мастера)
PUBLISH_AFTER = 45  # через сколько секунд тишины выкладывать правки на сайт, не дожидаясь конца сессии


def api(method, **params):
    data = urllib.parse.urlencode({k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v)
                                   for k, v in params.items()}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/{method}", data=data)
    for attempt in range(3):  # «слишком часто» (429) и обрыв связи — подождать и повторить
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                res = json.loads(r.read().decode())
            break
        except urllib.error.HTTPError as e:  # показываем объяснение Telegram (без токена)
            try:
                body = json.loads(e.read().decode())
            except Exception:
                body = {}
            if e.code == 429 and attempt < 2:
                time.sleep(min(int((body.get("parameters") or {}).get("retry_after", 5)), 30) + 1)
                continue
            raise RuntimeError(f"{method}: {e.code} {body.get('description', '')}") from None
        except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
            if attempt < 2:
                time.sleep(3 * (attempt + 1))
                continue
            raise RuntimeError(f"{method}: нет связи с Telegram ({e})") from None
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
    if dt.year < 1950 or dt > today + datetime.timedelta(days=1):  # опечатка в годе (например, 0001 или 2062)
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
        self.need_date = set()    # новые места, у которых человек не указал дату, — спросим
        self.acks = {}            # подтверждения на пачки фото
        self.saw_private = False  # был живой диалог в личке → остаёмся на связи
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
        self.state.setdefault("authors", {})[pid] = str(msg["from"]["id"])  # автор может потом править место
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

    HELP = ("🐀 Я веду карту «Путешествие крысы».\n\n"
            "Проще всего — кнопка «➕ Добавить место»: я спрошу по шагам фото, название, дату, пару слов и где это было.\n"
            "«✏️ Мои места» — поправить своё: название, дату, описание, точку на карте, добавить фото или скрыть место.\n\n"
            "Для тех, кто любит быстро:\n"
            "• фото с подписью «Название; дата; описание» — сразу новое место (без даты — спрошу);\n"
            "• потом геопозиция (📎 → Геопозиция) или ссылка из Яндекс/Google Карт — это точка места;\n"
            "• фото, отправленное файлом (📎 → Файл), приносит свою геометку — точка поставится сама.\n\n"
            "Я просыпаюсь раз в минуту, а пока мы переписываемся (и ещё 10 минут после) — отвечаю сразу. Если кнопка «думает» — значит, я дремлю: отвечу в течение пары минут.\n"
            "/list — все места, /gde — где крыса сейчас, /cancel — отменить.")

    # ================= пошаговый мастер и редактирование (только в личке с ботом) =================
    B_ADD, B_MY, B_HELP, B_CANCEL = "➕ Добавить место", "✏️ Мои места", "❓ Как это работает", "❌ Отмена"
    B_NEXT, B_NOPHOTO, B_SKIP, B_HERE, B_PICK, B_EXIF = "Дальше ➡️", "Без фото", "Пропустить", "📍 Я сейчас здесь", "🗺 Выбрать на карте", "📷 Из фото (файлом)"
    B_DONE, B_CLEAR = "✅ Готово", "Очистить"
    STEPS = ["photo", "title", "date", "desc", "geo"]

    def menu_kb(self):
        return {"keyboard": [[{"text": self.B_ADD}, {"text": self.B_MY}],
                             [{"text": "🗺 Карта", "web_app": {"url": SITE}}, {"text": self.B_HELP}]],
                "resize_keyboard": True, "is_persistent": True}

    def kb(self, *rows):
        """Клавиатура под строкой ввода: строки кнопок + «Отмена» последней строкой."""
        out = [[b if isinstance(b, dict) else {"text": b} for b in row] for row in rows if row]
        out.append([{"text": self.B_CANCEL}])
        return {"keyboard": out, "resize_keyboard": True, "one_time_keyboard": False, "input_field_placeholder": "Ваш ответ…"}

    def geo_kb(self, fl, p=None):
        u = SITE + "?pick=1"
        c = fl.get("coords") or fl.get("photo_gps") or ((p["lat"], p["lon"]) if p and p.get("lat") is not None else None)
        if c:
            u += f"&lat={c[0]}&lon={c[1]}"
        rows = [[{"text": self.B_HERE, "request_location": True}], [{"text": self.B_PICK, "web_app": {"url": u}}]]
        rows.append([self.B_EXIF])
        rows.append([self.B_SKIP] if fl["kind"] == "add" else [])
        return self.kb(*rows)

    EXIF_HOW = "Отправьте фото ФАЙЛОМ: 📎 → Файл → выберите фото — тогда геометка сохранится."

    def exif_refusal(self, fl):
        if fl.get("files_nogps"):
            return ("📷 В присланном файле геометки нет — видимо, камере не разрешена геолокация "
                    "(iPhone: Настройки → Конфиденциальность → Службы геолокации → Камера). Выберите точку другим способом.")
        return "📷 В обычных фото геометки нет — Telegram её стирает. " + self.EXIF_HOW + " Пришлите файл прямо сейчас — проверю."

    def exif_check(self, msg, fl, img):
        """Фото пришло на шаге «Где это?»: файлом с геометкой — берём точку; иначе объясняем, почему нельзя."""
        if not img[2]:
            return None, "📷 Это обычное фото — Telegram стёр из него геометку. " + self.EXIF_HOW
        c = self.file_gps(img[0])
        if not c:
            fl["files_nogps"] = fl.get("files_nogps", 0) + 1
            return None, self.exif_refusal(fl)
        return c, None

    GEO_HELP = ("• «📍 Я сейчас здесь» — если вы на этом месте прямо сейчас;\n"
                "• «🗺 Выбрать на карте» — откроется карта: подвиньте её так, чтобы булавка встала на место, и нажмите «Выбрать эту точку»;\n"
                "• «📷 Из фото (файлом)» — если фото отправлено файлом и в нём есть геометка;\n"
                "• или пришлите ссылку из Яндекс/Google Карт, или 📎 → Геопозиция.")

    def can_edit(self, uid, p):
        return uid == self.state.get("owner") or self.state.setdefault("authors", {}).get(p["id"]) == uid

    @staticmethod
    def msg_img(msg):
        if msg.get("photo"):
            return msg["photo"][-1]["file_id"], msg["photo"][-1]["file_unique_id"], False
        d = msg.get("document") or {}
        if str(d.get("mime_type", "")).startswith("image/"):
            return d["file_id"], d["file_unique_id"], True
        return None

    @staticmethod
    def msg_coords(msg, text):
        """Точка из сообщения: геопозиция, место, выбор на нашей карте, ссылка или координаты текстом."""
        if msg.get("location"):
            return round(msg["location"]["latitude"], 6), round(msg["location"]["longitude"], 6)
        if msg.get("venue"):
            v = msg["venue"]["location"]
            return round(v["latitude"], 6), round(v["longitude"], 6)
        if msg.get("web_app_data"):
            try:
                d = json.loads(msg["web_app_data"].get("data") or "{}")
                return round(float(d["lat"]), 6), round(float(d["lon"]), 6)
            except Exception:
                return None
        if text and not text.startswith("/"):
            return coords_from_text(text)
        return None

    def file_gps(self, file_id):
        """Геометка из фото, отправленного файлом (у обычных фото Telegram её стирает)."""
        try:
            f = api("getFile", file_id=file_id)
            with urllib.request.urlopen(f"https://api.telegram.org/file/bot{TOKEN}/{f['file_path']}", timeout=60) as r:
                raw = r.read()
            from PIL import Image
            try:
                import pillow_heif
                pillow_heif.register_heif_opener()
            except ImportError:
                pass
            return exif_gps(Image.open(io.BytesIO(raw)))
        except Exception as e:
            print("Геометка из файла не прочиталась:", e)
            return None

    def private_ui(self, msg, uid, text):
        """Меню, мастер «Добавить место» и правка своих мест. True — сообщение обработано."""
        st = self.state
        flows = st.setdefault("flow", {})
        fl = flows.get(uid)
        if fl and msg["date"] - fl.get("t", 0) > 86400:
            flows.pop(uid, None)
            fl = None
        if text in (self.B_CANCEL, "/cancel"):
            flows.pop(uid, None)
            self.reply(msg, "Отменил — ничего не сохранено." if fl else "Хорошо 👌", markup=self.menu_kb())
            return True
        if text in (self.B_ADD, "/add", "/start add"):
            flows[uid] = {"kind": "add", "step": "photo", "photos": [], "t": msg["date"]}
            self.ask(msg, flows[uid])
            return True
        if text in (self.B_MY, "/my", "/start my"):
            flows.pop(uid, None)
            self.my_places(msg, uid)
            return True
        if text == self.B_HELP or text.startswith("/start") or text.startswith("/help"):
            flows.pop(uid, None)
            self.reply(msg, self.HELP, markup=self.menu_kb())
            return True
        if fl:
            fl["t"] = msg["date"]
            return self.add_step(msg, uid, fl, text) if fl["kind"] == "add" else self.edit_step(msg, uid, fl, text)
        return False

    # ---------- мастер «Добавить место»
    def ask(self, msg, fl, prefix=""):
        """Задать вопрос текущего шага (заполненные заранее шаги пропускаются)."""
        while fl["step"] in ("title", "date", "desc", "geo") and fl["step"] in fl.get("pre", []):
            fl["step"] = self.STEPS[self.STEPS.index(fl["step"]) + 1] if fl["step"] != "geo" else "finish"
        s = fl["step"]
        if s == "finish":
            return self.add_finish(msg, fl)
        n = self.STEPS.index(s) + 1
        if s == "photo":
            self.reply(msg, prefix + f"📸 Шаг {n} из 5. Пришлите фото — можно сразу несколько.\n"
                                     "Совет: если отправить фото файлом (📎 → Файл), точка на карте возьмётся из фото сама.\n"
                                     "Фото нет — нажмите «Без фото».", markup=self.kb([self.B_NOPHOTO]))
        elif s == "title":
            self.reply(msg, prefix + f"✏️ Шаг {n} из 5. Как назвать место? Например: «Офис ДИ», «Квартира Яна», «Трейл 30 км».",
                       markup=self.kb())
        elif s == "date":
            self.reply(msg, prefix + f"📅 Шаг {n} из 5. Когда это было? Напишите дату (например, 28.11) или нажмите кнопку.",
                       markup=self.kb([{"text": "Сегодня"}, {"text": "Вчера"}], [{"text": "Не помню"}]))
        elif s == "desc":
            self.reply(msg, prefix + f"📝 Шаг {n} из 5. Пара слов — что тут было? Можно смешно 🙂",
                       markup=self.kb([self.B_SKIP]))
        elif s == "geo":
            extra = "\n📷 В фото нашлась геометка — нажмите «Из фото (файлом)», и точка встанет сама." if fl.get("photo_gps") else ""
            self.reply(msg, prefix + f"📍 Шаг {n} из 5. Где это было?\n" + self.GEO_HELP + extra, markup=self.geo_kb(fl))
        return True

    def advance(self, msg, fl, prefix=""):
        fl["step"] = self.STEPS[self.STEPS.index(fl["step"]) + 1] if fl["step"] != "geo" else "finish"
        return self.ask(msg, fl, prefix)

    def add_step(self, msg, uid, fl, text):
        s = fl["step"]
        img = self.msg_img(msg)
        if img and s == "geo" and not msg.get("media_group_id"):  # фото на шаге «Где это?» — пробуем взять точку
            if [img[0], img[1]] not in fl["photos"]:
                fl["photos"].append([img[0], img[1]])
            c, why = self.exif_check(msg, fl, img)
            if c:
                fl["coords"] = fl["photo_gps"] = c
                return self.add_finish(msg, fl)
            self.reply(msg, why + "\nФото сохраню вместе с местом.", markup=self.geo_kb(fl))
            return True
        if img:  # фото принимаем на любом шаге
            fl["photos"].append([img[0], img[1]])
            if img[2] and not fl.get("photo_gps"):
                fl["photo_gps"] = self.file_gps(img[0])
                if not fl["photo_gps"]:
                    fl["files_nogps"] = fl.get("files_nogps", 0) + 1
            elif not img[2]:
                fl["plain"] = fl.get("plain", 0) + 1
            cap = msg.get("caption") or ""
            if cap and not fl.get("title"):  # подпись к фото = название (и дата/описание, если есть)
                t, d, ds, c = parse_caption(cap)
                pre = fl.setdefault("pre", [])
                if t:
                    fl["title"] = t; pre.append("title")
                if d and parse_date(d, msg["date"]):
                    fl["date"] = parse_date(d, msg["date"]); pre.append("date")
                if ds:
                    fl["desc"] = ds; pre.append("desc")
                if c:
                    fl["coords"] = c; pre.append("geo")
            self.acks[uid] = (msg, fl)  # ответим один раз на всю пачку фото
            return True
        if s == "photo":
            if text in (self.B_NEXT, self.B_NOPHOTO, self.B_DONE):
                return self.advance(msg, fl)
            self.reply(msg, "Жду фото 📸 — или нажмите «Без фото».", markup=self.kb([self.B_NEXT if fl["photos"] else self.B_NOPHOTO]))
            return True
        if s == "title":
            if not text or text.startswith("/") or text in (self.B_NEXT, self.B_SKIP):
                return self.ask(msg, fl, "Нужно название 🙂\n")
            ex = self.by_title(text)
            if ex:
                fl["dup"] = ex["id"]
                fl["title"] = text[:120]
                fl["step"] = "dup"
                self.reply(msg, f"Место «{ex['title']}» уже есть на карте. Добавить фото к нему или это другое место?",
                           markup=self.kb([f"📎 Добавить к «{ex['title'][:40]}»"], ["✏️ Другое название"]))
                return True
            fl["title"] = text[:120]
            return self.advance(msg, fl)
        if s == "dup":
            if text.startswith("📎"):
                fl["into"] = fl["dup"]
                return self.add_finish(msg, fl)
            fl["step"] = "title"
            return self.ask(msg, fl, "Хорошо, другое название.\n")
        if s == "date":
            d = parse_date(text, msg["date"])
            if d is None:
                return self.ask(msg, fl, "Не понял дату 🤔\n")
            fl["date"] = d
            return self.advance(msg, fl)
        if s == "desc":
            if not text or text.startswith("/"):
                return self.ask(msg, fl)
            fl["desc"] = "" if text == self.B_SKIP else text[:2000]
            return self.advance(msg, fl)
        if s == "geo":
            if text == self.B_SKIP:
                return self.add_finish(msg, fl)
            if text == self.B_EXIF:
                if fl.get("photo_gps"):
                    fl["coords"] = fl["photo_gps"]
                    return self.add_finish(msg, fl)
                self.reply(msg, self.exif_refusal(fl), markup=self.geo_kb(fl))
                return True
            c = self.msg_coords(msg, text)
            if c:
                fl["coords"] = c
                return self.add_finish(msg, fl)
            return self.ask(msg, fl, "Не нашёл тут точки 🤔\n")
        return False

    def add_finish(self, msg, fl):
        uid = str(msg["from"]["id"])
        self.state["flow"].pop(uid, None)
        if fl.get("into"):
            p = self.by_id(fl["into"])
            new = False
        else:
            p = self.new_place(msg, fl.get("title") or "Без названия", fl.get("date", ""), fl.get("desc", ""), fl.get("coords"))
            self.need_date.discard(p["id"])
            if "date" in fl:
                p["date"] = fl["date"]  # «Не помню» — без даты
            self.state.setdefault("authors", {})[p["id"]] = uid
            new = True
        got = 0
        for fid, uniq in fl.get("photos", []):
            try:
                if self.add_photo(p, fid, uniq):
                    got += 1
                if self.last_gps and p.get("lat") is None:
                    p["lat"], p["lon"] = self.last_gps
            except Exception as e:
                print("Фото не скачалось:", e)
        if p.get("lat") is None and fl.get("coords"):
            p["lat"], p["lon"] = fl["coords"]
        self.changed = True
        self.state["last"][uid] = {"id": p["id"], "t": msg["date"]}
        head = (f"✅ Готово! Новое место «{p['title']}»" if new else f"✅ Фото добавлены к «{p['title']}»") + (f", фото: {got}" if got else "") + "."
        geo = "📍 Точка на карте есть." if p.get("lat") is not None else "📍 Точки пока нет — её можно поставить в «✏️ Мои места»."
        self.reply(msg, f"{head}\n{geo}\nНа сайте появится через пару минут.", markup=self.menu_kb())
        self.card(msg, p)
        return True

    # ---------- «Мои места» и правка
    def my_places(self, msg, uid):
        mine = [p for p in self.places if self.can_edit(uid, p) and not p.get("deleted")]
        if not mine:
            self.reply(msg, "Вы ещё не добавляли мест. Нажмите «➕ Добавить место» — я проведу по шагам.", markup=self.menu_kb())
            return
        rows = [[{"text": f"{'🙈 ' if not p.get('show', True) else ''}{p.get('icon') or '📍'} {p['title'][:40]}"
                          + ("" if p.get("lat") is not None else " · без точки"), "callback_data": f"e:{p['id']}"}]
                for p in mine[::-1][:15]]
        self.reply(msg, "✏️ Какое место поправить?" + (" (показаны последние 15)" if len(mine) > 15 else ""),
                   markup={"inline_keyboard": rows})

    def edit_markup(self, p):
        """Кнопки под сообщением «место добавлено»: сразу видно, что можно поправить."""
        return {"inline_keyboard": [[{"text": "✏️ Изменить", "callback_data": f"e:{p['id']}"},
                                     {"text": "🗺 Открыть карту", "web_app": {"url": SITE}}]]}

    def card(self, msg, p):
        hid = not p.get("show", True)
        desc = p.get("desc") or "без описания"
        t = (f"{p.get('icon') or '📍'} {p['title']}\n📅 {p.get('date') or 'без даты'}\n"
             f"📝 {desc[:300] + ('…' if len(desc) > 300 else '')}\n🗺 {'точка на карте есть' if p.get('lat') is not None else 'точки нет'}\n"
             f"📸 фото: {len(p.get('photos', []))}" + ("\n🙈 скрыто с сайта" if hid else "") + "\n\nЧто поправить? 👇")
        i = p["id"]
        rows = [[{"text": "✏️ Название", "callback_data": f"f:{i}:title"}, {"text": "📅 Дата", "callback_data": f"f:{i}:date"}],
                [{"text": "📝 Описание", "callback_data": f"f:{i}:desc"}, {"text": "📍 Точка", "callback_data": f"f:{i}:geo"}],
                [{"text": "📸 Добавить фото", "callback_data": f"f:{i}:photo"}, {"text": "🗑 Убрать фото", "callback_data": f"f:{i}:rm"}],
                [{"text": "👀 Вернуть на сайт", "callback_data": f"f:{i}:show"} if hid else {"text": "🙈 Скрыть с сайта", "callback_data": f"f:{i}:hide"},
                 {"text": "❌ Удалить место", "callback_data": f"f:{i}:del"}],
                [{"text": "🗺 Открыть карту", "web_app": {"url": SITE}}]]
        if msg["chat"]["type"] != "private":
            rows = rows[:-1]
        r = {"chat_id": msg["chat"]["id"], "reply_markup": {"inline_keyboard": rows}}
        cover = next((ph["src"] for ph in p.get("photos", []) if os.path.exists(os.path.join(ROOT, ph["src"]))), None)
        if cover:  # карточка с первым фото — сразу видно, о каком месте речь
            r.update(method="sendPhoto", photo_path=cover, caption=t)
        else:
            r["text"] = t
        self.replies.append(r)

    def photo_list(self, msg, p):
        """Фото места по одному с кнопкой «Убрать». Убрать можно только присланные через Telegram."""
        mine = [ph for ph in p.get("photos", []) if os.path.basename(ph["src"]).startswith("tg_")]
        if not mine:
            self.reply(msg, "У этого места нет фото из Telegram. Фото, добавленные с компьютера, убирает владелец в папке «Фото».")
            return
        n = len(mine)
        for k, ph in enumerate(mine[:10], 1):
            u = os.path.basename(ph["src"])[3:-4]
            r = {"chat_id": msg["chat"]["id"], "caption": f"Фото {k} из {n}",
                 "reply_markup": {"inline_keyboard": [[{"text": "🗑 Убрать это фото", "callback_data": f"x:{p['id']}:{u}"[:64]}]]}}
            if os.path.exists(os.path.join(ROOT, ph["src"])):
                r.update(method="sendPhoto", photo_path=ph["src"])
            else:
                r.update(text=f"Фото {k} из {n} (превью недоступно)")
                r.pop("caption")
            self.replies.append(r)
        if n > 10:
            self.reply(msg, f"Показал первые 10 из {n}.")

    def photo_remove(self, msg, p, u, undo=False):
        src = f"photos/{p['id']}/tg_{u}.jpg"
        removed = p.setdefault("removed", [])
        if undo:
            ph = next((x for x in removed if x["src"] == src), None)
            if not ph:
                self.reply(msg, "Это фото уже не вернуть из бота — оно ушло в архив при синхронизации. Владелец может вернуть его из папки «Фото/_Архив».")
                return
            removed.remove(ph)
            p["photos"].append(ph)
            self.touched(p, "фото возвращено")
            self.reply(msg, "↩️ Фото вернулось на сайт.")
            return
        ph = next((x for x in p.get("photos", []) if x["src"] == src), None)
        if not ph:
            self.reply(msg, "Этого фото уже нет на сайте.")
            return
        p["photos"].remove(ph)
        removed.append(ph)  # файл не удаляем: при синхронизации на Mac оно уйдёт в «Фото/_Архив»
        self.touched(p, "убрано фото")
        self.reply(msg, f"🗑 Фото убрано с сайта (осталось {len(p['photos'])}).",
                   markup={"inline_keyboard": [[{"text": "↩️ Вернуть", "callback_data": f"u:{p['id']}:{u}"[:64]}]]})

    def touched(self, p, what):
        p["upd"] = int(time.time())  # синхронизация с Mac перенесёт правку в таблицу
        self.changed = True
        self.log("✏️", f"изменил(а) «{p['title']}»: {what}", p["id"], "edit")

    PROMPTS = {"title": ("✏️ Новое название:", None), "date": ("📅 Новая дата (например, 28.11) или кнопка:", "date"),
               "desc": ("📝 Новое описание (или «Очистить»):", "desc"), "geo": ("📍 Где это?\n", "geo"),
               "photo": ("📸 Пришлите фото — можно несколько. Потом нажмите «✅ Готово».", "photo")}

    def on_callback(self, cq):
        uid = str(cq["from"]["id"])
        data = cq.get("data") or ""
        try:
            api("answerCallbackQuery", callback_query_id=cq["id"])
        except Exception:
            pass  # кнопку нажали давно — Telegram уже не ждёт ответа
        m = cq.get("message") or {}
        if not m:
            return
        msg = {"chat": m["chat"], "message_id": m["message_id"], "from": cq["from"], "date": int(time.time())}
        self.who = self.state["names"].get(uid) or cq["from"].get("first_name", "")
        parts = data.split(":")
        if parts[0] == "gf" and len(parts) == 2:  # фото найденной крысы: «Да» / «Нет, не отправил»
            self.game.confirm(msg, uid, parts[1])
            return
        p = self.by_id(parts[1]) if len(parts) > 1 else None
        if not p:
            return
        if not self.can_edit(uid, p):
            self.reply(msg, "Это место добавил другой человек — поправить его может он или владелец бота.")
            return
        if parts[0] == "e":
            self.card(msg, p)
        elif parts[0] in ("x", "u") and len(parts) == 3:
            self.photo_remove(msg, p, parts[2], undo=parts[0] == "u")
        elif parts[0] == "d":  # удаление: с сайта, из «Моих мест», а находка — и из хроники пряток
            p["show"], p["deleted"] = False, int(time.time())
            r = self.game.drop_round(p["id"])
            self.touched(p, "удалено" + (" (находка убрана из хроники)" if r else ""))
            self.reply(msg, f"🗑 «{p['title']}» удалено" + (" вместе с находкой в хронике" if r else "") + ".",
                       markup={"inline_keyboard": [[{"text": "↩️ Вернуть", "callback_data": f"r:{p['id']}"}]]})
        elif parts[0] == "r":
            p["show"] = True
            p.pop("deleted", None)
            r = self.game.restore_round(p["id"])
            self.touched(p, "возвращено" + (" (с находкой в хронике)" if r else ""))
            self.reply(msg, f"↩️ «{p['title']}» снова на месте.", markup=self.menu_kb())
        elif parts[0] == "h":
            p["show"] = False
            self.touched(p, "скрыто с сайта")
            self.reply(msg, f"🙈 «{p['title']}» скрыто с сайта. Вернуть — в «✏️ Мои места».", markup=self.menu_kb())
        elif parts[0] == "f" and len(parts) == 3:
            f = parts[2]
            if f == "hide":
                self.reply(msg, f"Скрыть «{p['title']}» с сайта? Ничего не удалится, вернуть можно в любой момент.",
                           markup={"inline_keyboard": [[{"text": "🙈 Да, скрыть", "callback_data": f"h:{p['id']}"},
                                                        {"text": "Нет", "callback_data": f"e:{p['id']}"}]]})
            elif f == "del":
                found = any(r.get("place") == p["id"] for r in self.game.g.get("rounds", []))
                self.reply(msg, f"Удалить «{p['title']}»? Пропадёт с сайта и из «Моих мест»" +
                           (", находка уберётся из хроники пряток и статистики" if found else "") + ".",
                           markup={"inline_keyboard": [[{"text": "🗑 Да, удалить", "callback_data": f"d:{p['id']}"},
                                                        {"text": "Нет", "callback_data": f"e:{p['id']}"}]]})
            elif f == "rm":
                self.photo_list(msg, p)
            elif f == "show":
                p["show"] = True
                self.touched(p, "снова на сайте")
                self.reply(msg, f"👀 «{p['title']}» снова на сайте.", markup=self.menu_kb())
            elif f in self.PROMPTS:
                fl = {"kind": "edit", "pid": p["id"], "field": f, "t": msg["date"], "photos": 0}
                self.state.setdefault("flow", {})[uid] = fl
                text, k = self.PROMPTS[f]
                now = {"date": p.get("date") or "без даты", "desc": p.get("desc") or "без описания"}.get(f)  # название и так в заголовке
                if now:
                    text = f"Сейчас: «{now[:300]}»\n" + text
                mk = {"date": self.kb([{"text": "Сегодня"}, {"text": "Вчера"}], [{"text": "Не помню"}]),
                      "desc": self.kb([self.B_CLEAR]), "geo": self.geo_kb(fl, p), "photo": self.kb([self.B_DONE])}.get(k, self.kb())
                self.reply(msg, f"«{p['title']}»\n" + text + (self.GEO_HELP if f == "geo" else ""), markup=mk)

    def edit_step(self, msg, uid, fl, text):
        p = self.by_id(fl["pid"])
        if not p:
            self.state["flow"].pop(uid, None)
            return False
        f = fl["field"]
        done = None
        if f == "photo":
            img = self.msg_img(msg)
            if img:
                if self.add_photo(p, img[0], img[1]):
                    fl["photos"] += 1
                    if self.last_gps and p.get("lat") is None:
                        p["lat"], p["lon"] = self.last_gps
                self.acks[uid] = (msg, fl)
                return True
            if text in (self.B_DONE, self.B_NEXT):
                done = f"фото добавлено: {fl['photos']}" if fl["photos"] else "фото не добавлялись"
            else:
                self.reply(msg, "Жду фото 📸 или «✅ Готово».", markup=self.kb([self.B_DONE]))
                return True
        elif f == "title":
            if not text or text.startswith("/"):
                return True
            p["title"] = text[:120]
            done = "новое название"
        elif f == "date":
            d = parse_date(text, msg["date"])
            if d is None:
                self.reply(msg, "Не понял дату 🤔 Например: 28.11, 28.11.2026, «вчера».")
                return True
            p["date"] = d
            done = "дата"
        elif f == "desc":
            if not text or text.startswith("/"):
                return True
            p["desc"] = "" if text == self.B_CLEAR else text[:2000]
            done = "описание"
        elif f == "geo":
            c = self.msg_coords(msg, text)
            img = self.msg_img(msg)
            if img:
                c, why = self.exif_check(msg, fl, img)
                if not c:
                    self.reply(msg, why, markup=self.geo_kb(fl, p))
                    return True
            elif text == self.B_EXIF:
                self.reply(msg, self.exif_refusal(fl), markup=self.geo_kb(fl, p))
                return True
            if not c:
                self.reply(msg, "Не нашёл тут точки 🤔\n" + self.GEO_HELP, markup=self.geo_kb(fl, p))
                return True
            p["lat"], p["lon"] = c
            done = "точка на карте"
        self.state["flow"].pop(uid, None)
        if f != "photo" or fl["photos"]:
            self.touched(p, done)
        self.reply(msg, f"✅ Сохранено ({done}). На сайте — через пару минут.", markup=self.menu_kb())
        self.card(msg, p)
        return True

    def emit_acks(self):
        """Одно подтверждение на пачку фото (альбом приходит несколькими сообщениями)."""
        for uid, (msg, fl) in self.acks.items():
            if fl["kind"] == "add":
                n = len(fl["photos"])
                if fl.get("photo_gps"):
                    gps = "\n📷 В фото есть геометка — на последнем шаге нажмите «Из фото», и точка встанет сама."
                elif fl.get("files_nogps"):
                    gps = "\n📷 В файле геометки нет — точку выберем на последнем шаге."
                elif fl.get("plain") and not fl.get("hinted"):
                    fl["hinted"] = 1
                    gps = "\nℹ️ Обычные фото приходят без геометки. Хотите, чтобы точка взялась из фото, — отправьте его файлом (📎 → Файл). Не обязательно: точку можно выбрать на карте."
                else:
                    gps = ""
                if fl["step"] == "photo":
                    self.reply(msg, f"📸 Фото: {n}. Ещё — просто пришлите. Всё — жмите «Дальше ➡️».{gps}", markup=self.kb([self.B_NEXT]))
                else:
                    self.reply(msg, f"📸 Добавил фото (всего {n}).")
            else:
                self.reply(msg, f"📸 Добавлено: {fl['photos']}. Ещё — пришлите, всё — «✅ Готово».", markup=self.kb([self.B_DONE]))
        self.acks = {}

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
            G.photo_in(msg, img[0], img[1], msg.get("caption") or group_caption or "")
            return
        if (private or in_home) and (msg.get("location") or msg.get("venue") or msg.get("web_app_data")):
            c = self.msg_coords(msg, "")
            if c and G.geo(msg, c[0], c[1]):
                return
        if (private or in_home) and text == self.B_SKIP and G.skip_geo(msg, uid):
            return
        if (private or in_home) and text and not text.startswith("/") and text not in (self.B_HERE, self.B_PICK) and G.text_in(msg, uid, text):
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
            if cmd in ("/add", "/my"):
                self.replies.append({"chat_id": msg["chat"]["id"], "reply_to_message_id": msg["message_id"],
                                     "text": "🐀 Добавлять и править места удобнее в личке — я проведу по шагам 👇",
                                     "reply_markup": {"inline_keyboard": [[{"text": "➕ Добавить место" if cmd == "/add" else "✏️ Мои места",
                                                                            "url": f"https://t.me/{st.get('username')}?start={cmd[1:]}"}]]}})
                return
            # в «норе» добавлять может любой участник группы
        elif uid not in st["allowed"] and not G.is_member(uid):
            if msg["chat"]["type"] == "private":
                self.reply(msg, f"Добавлять места могут участники группы, где живёт крыса. Ваш id: {uid}.\n"
                                f"Попросите владельца отправить боту: /allow {uid}", button=True)
            return
        if private and self.private_ui(msg, uid, text):
            return
        if text.startswith("/start") or text.startswith("/help"):
            if private:  # в группе справкой не отвечаем — рабочий чат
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
            lines = [f"{k}. {p.get('icon', '')} {p.get('title')}" + ("" if p.get("lat") is not None else " (нет точки)")
                     + (f" — фото: {len(p.get('photos', []))}" if p.get("photos") else "") for k, p in enumerate([q for q in self.places if q.get("show", True)], 1)]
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
                               markup=self.menu_kb() if msg["chat"]["type"] == "private" else {"remove_keyboard": True, "selective": True})
                    if msg["chat"]["type"] == "private":
                        self.card(msg, p)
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
                if private:
                    self.reply(msg, "Не понял, к какому месту эта точка. Сначала пришлите фото с подписью «Название», потом геопозицию.")
                return
            p["lat"], p["lon"] = round(loc["latitude"], 6), round(loc["longitude"], 6)
            self.changed = True
            self.reply(msg, f"📍 Точка для «{p['title']}» сохранена. Скоро будет на сайте.", button=True,
                       markup=self.edit_markup(p) if private else None)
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
                if private:  # в группе фото без подписи — просто фото в чате, молчим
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
                self.reply(msg, f"{head}{hint}\nНа сайте — через 2–5 минут.{q}", button=p.get("lat") is not None,
                           markup=DATE_KB if q else (self.edit_markup(p) if private else None))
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
                    if private:
                        self.reply(msg, "Не понял, к какому месту эта точка. Сначала пришлите фото с подписью «Название».")
                    return
                p["lat"], p["lon"] = coords
                self.changed = True
                self.reply(msg, f"📍 Точка для «{p['title']}» сохранена. Скоро будет на сайте.", button=True)
                return
            if title and (coords or (";" in text and private)):  # в группе текст с «;» — скорее болтовня, место только с точкой
                p = self.by_title(title) or self.new_place(msg, title, date, desc, coords)
                if coords and p.get("lat") is None:
                    p["lat"], p["lon"] = coords
                    self.changed = True
                st["last"][uid] = {"id": p["id"], "t": msg["date"]}
                q = self.ask_date(msg, p)
                self.reply(msg, f"🐀 Место «{p['title']}» добавлено." + ("" if p.get("lat") is not None else " Пришлите геопозицию.") + q,
                           markup=DATE_KB if q else (self.edit_markup(p) if private else None))
            elif private:  # в группе на обычную болтовню не отвечаем — рабочий чат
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
        if self.state.get("setup") == 3:
            return
        me = api("getMe")
        cmds = [{"command": "add", "description": "➕ Добавить место по шагам"}, {"command": "my", "description": "✏️ Мои места — поправить"},
                {"command": "start", "description": "Как это работает"}, {"command": "list", "description": "Все места"},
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
        api("setMyDescription", description="Я веду карту «Путешествие крысы». Нажмите «Старт», потом «➕ Добавить место» — я спрошу по шагам фото, название, "
                                            "дату и где это было. «✏️ Мои места» — поправить своё. Кнопка «Карта» внизу открывает сайт.")
        settings_path = os.path.join(DATA, "settings.json")
        settings = load(settings_path, {})
        if settings.get("bot") != me.get("username"):
            settings["bot"] = me.get("username")
            save(settings_path, settings)
            self.changed = True
        self.state["setup"] = 3
        print("Бот настроен:", me.get("username"))

    def run(self, live=False):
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
        t0 = time.time()
        try:
            ups = api("getUpdates", offset=self.state.get("offset", 0), timeout=0, allowed_updates=ALLOWED)
        except RuntimeError as e:  # временный сбой Telegram — не «падаем» (иначе письмо о сбое), заберём через минуту
            print("Telegram недоступен, пропускаю запуск:", e)
            return
        self.process(ups)
        total = len(ups)
        if live and (self.saw_private or self.state.get("flow")):
            total += self.live_loop(t0)
        self.game.reminders(time.time())
        self.save_all()
        if self.changed:
            sys.path.insert(0, os.path.join(ROOT, "tools"))
            import build_site
            print(build_site.build())
        print(f"Обработано сообщений: {total}, ответов в очереди: {len(self.replies)}")

    def process(self, ups):
        if not ups:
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
            if u.get("callback_query"):
                self.saw_private = True
                try:
                    self.on_callback(u["callback_query"])
                except Exception as e:
                    print("Ошибка кнопки:", e)
                continue
            m = u.get("message")
            if m and not m.get("caption") and (m["chat"]["id"], m["message_id"]) in fixed:
                continue
            if not m and u.get("edited_message"):
                m = self.edited(u["edited_message"])
            if not m or "from" not in m:
                continue
            if m["chat"]["type"] == "private":
                self.saw_private = True
            try:
                self.handle(m, group_caps.get(m.get("media_group_id")) if not m.get("caption") else None)
            except Exception as e:  # одно плохое сообщение не должно ломать остальные
                print("Ошибка обработки:", e)
                self.reply(m, "Не получилось обработать это сообщение. Попробуйте ещё раз или пришлите фото обычным способом.")
        self.emit_acks()

    def live_loop(self, t0):
        """Пока человек переписывается с ботом в личке — отвечаем сразу (длинный опрос Telegram), а не раз в минуту.
        Сессия ограничена по времени: потом изменения сохраняются на GitHub и сайт пересобирается."""
        n, last, unpublished = 0, time.time(), False
        print("На связи: живой диалог")
        while True:
            self.flush()
            now = time.time()
            if unpublished and now - last > PUBLISH_AFTER:
                self.publish()  # человек замолчал — выкладываем, сайт обновится через 1–2 минуты
                unpublished = False
            idle = LIVE_IDLE_FLOW if self.state.get("flow") else LIVE_IDLE
            if now - t0 > LIVE_MAX or now - last > idle:
                break
            try:
                ups = api("getUpdates", offset=self.state.get("offset", 0), timeout=int(min(25, LIVE_MAX - (now - t0))) or 1,
                          allowed_updates=ALLOWED)
            except Exception as e:
                print("Опрос не удался:", e)
                time.sleep(3)
                continue
            if ups:
                self.process(ups)
                n += len(ups)
                last = time.time()
                self.save_all()  # чтобы ничего не потерять, если сессию оборвут
                unpublished = unpublished or self.changed
        self.flush()
        print(f"Сессия «на связи» закончена: {int(time.time() - t0)} с")
        return n

    def publish(self):
        """Промежуточное сохранение на GitHub посреди долгой сессии (только в GitHub Actions)."""
        if not os.environ.get("GITHUB_ACTIONS"):
            return
        import subprocess
        self.save_all()
        try:
            sys.path.insert(0, os.path.join(ROOT, "tools"))
            import build_site
            build_site.build()
            g = lambda *a: subprocess.run(["git", "-C", ROOT, *a], capture_output=True, text=True, timeout=120)
            g("add", "-A")
            if g("diff", "--cached", "--quiet").returncode == 0:
                return
            g("commit", "-q", "-m", "Бот: новые места и фото")
            if g("pull", "-q", "--rebase", "origin", "main").returncode != 0:
                g("rebase", "--abort")
                print("Промежуточное сохранение отложено: на GitHub есть свежие изменения")
                return
            if g("push", "-q").returncode != 0:
                print("Промежуточное сохранение не удалось — повторю в конце сессии")
                return
            tok = os.environ.get("GH_TOKEN")
            repo = os.environ.get("GITHUB_REPOSITORY")
            if tok and repo:
                req = urllib.request.Request(f"https://api.github.com/repos/{repo}/pages/builds", data=b"", method="POST",
                                             headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"})
                try:
                    urllib.request.urlopen(req, timeout=20).close()
                except Exception as e:
                    print("Пересборка сайта не запустилась:", e)
            print("Промежуточно сохранено на GitHub")
        except Exception as e:
            print("Промежуточное сохранение не удалось:", e)

    def flush(self):
        if self.replies:
            send_list(self.replies)
            self.replies = []

    def save_all(self):
        now = time.time()
        st = self.state
        st["groups"] = {k: v for k, v in st["groups"].items() if now - v.get("t", 0) < 86400}
        st["await_date"] = {k: v for k, v in st.get("await_date", {}).items() if now - v.get("t", 0) < 86400}
        st["flow"] = {k: v for k, v in st.get("flow", {}).items() if now - v.get("t", 0) < 86400}
        save(os.path.join(DATA, "places.json"), self.places)
        save(os.path.join(DATA, "game.json"), self.game.public())
        save(os.path.join(DATA, "history.json"), self.history)
        save(STATE, st)
        save(REPLIES, self.replies)


def send_list(lst):
    for r in lst:
        r = dict(r)
        try:
            pin = r.pop("pin", False)
            path = r.pop("photo_path", None)
            method = r.pop("method", "sendMessage")
            if r.get("reply_to_message_id"):
                r["allow_sending_without_reply"] = True  # исходное сообщение удалили — всё равно отвечаем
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


def send_replies():
    send_list(load(REPLIES, []))
    if os.path.exists(REPLIES):
        os.remove(REPLIES)


if __name__ == "__main__":
    if not TOKEN:
        print("Токен бота не задан (секрет TELEGRAM_TOKEN) — пропускаю.")
        sys.exit(0)
    if "--send-replies" in sys.argv:
        send_replies()
    else:
        Bot().run(live="--live" in sys.argv)
