# -*- coding: utf-8 -*-
"""
Игра «Прятки с крысой» для бота «Путешествие крысы».

В чат («нору») бот пишет только две вещи: объявление о находке и напоминание раз в неделю. Остальное — в личке и в мини-приложении.
• «Я спрятал» (подтверждается в мини-приложении → /start hide в личке бота) — в чат НИЧЕГО не приходит,
  что крыса спрятана, видно только в мини-приложении; кто прятал — секрет до находки.
• «Я нашёл» (подтверждение → /start found) — человек присылает боту фото; бот переспрашивает про комментарий
  («Нет, не отправил» → пишет его), затем просит точку кнопками (геопозиция / выбор на карте);
  в чат приходит одно объявление с фото, подписью, кто нашёл и кто прятал; находка становится местом на карте.
• По средам после 10:00 по Норильску — короткое напоминание, всегда разное и не выдающее, спрятана ли крыса.
"""
import datetime
import os
import random

NRS = datetime.timezone(datetime.timedelta(hours=7))  # время Норильска
SITE_PICK = "https://mbscnsk.github.io/puteshestvie-krysy/?pick=1"  # выбор точки на карте (мини-приложение)

HIDE = [
    "🙈 Крыса спрятана! Где-то шуршит маленький хвост. Кто найдёт первым — тому слава и почёт.",
    "🤫 Тсс… Крыса залегла на дно. Проверьте ящики, подоконники и карманы коллег.",
    "🐀 Крыса ушла в подполье. Агентурные данные: она ближе, чем кажется.",
    "🔎 Объявлен розыск крысы. Особые приметы: хвост, наглость, обаяние.",
    "🎲 Игра началась! Крыса спрятана. Подсказка: она точно не в отпуске.",
    "🫣 Крыса спряталась и тихонько хихикает. Найдёте — фото в студию!",
    "🧀 Крыса спрятана. Говорят, её видели рядом с чем-то вкусным…",
    "🚨 Внимание всем постам! Крыса покинула зону видимости. Повышенная бдительность.",
    "🕵️ Кто-то из вас спрятал крысу. Кто — не скажем. Где — тем более.",
    "🌚 Крыса растворилась в полярной ночи. Включайте фонарики.",
    "📦 Крыса упакована, спрятана и ждёт. Первый, кто найдёт, — герой дня.",
    "🐾 Следы обрываются… Крыса спрятана. Ищите по запаху сыра.",
    "🎩 Фокус-покус — и крысы нет! Верните её из шляпы, пока она не обжилась.",
    "🗝️ Крыса в тайнике. Ключ от тайника — у самого внимательного из вас.",
]
FOUND = [
    "🎉 Крыса найдена! Глаз-алмаз сегодня у: {finder}.",
    "🏆 Есть контакт! Крысу засекли. Герой дня — {finder}.",
    "🐀✨ Попалась, хвостатая! Находка от: {finder}.",
    "🔦 Операция «Хвост» завершена. Отличился агент {finder}.",
    "🧀 Сыр сработал! Крыса в руках у: {finder}.",
    "📸 Фото с места событий! Крысу нашли — спасибо, {finder}!",
    "🥁 Барабанная дробь… Крыса найдена! Аплодисменты: {finder}.",
    "🎯 В яблочко! {finder} раскрывает тайну крысиного убежища.",
    "🐾 Хвост пойман! Следопыт недели — {finder}.",
    "🚀 Миссия выполнена! Крыса возвращается в строй. Спасибо, {finder}!",
]
SAD = [
    "🐀 Крыса сидит без дела и грустно смотрит в окно. Может, кто-нибудь её спрячет?",
    "🥺 Крыса скучает. Ей хочется приключений — спрячьте её куда-нибудь интересное!",
    "📉 Индекс крысиного счастья падает. Срочно нужна новая нора!",
    "🐀 Крыса пересчитала все крошки на столе. Дважды. Ей очень скучно.",
    "🛋️ Крыса лежит на диване и вздыхает: «Неужели никто не хочет поиграть?»",
    "🧀 Крыса доела последний сыр и ждёт новое укрытие.",
    "🌧️ Крысиное настроение: пасмурно. Спрячьте её — станет солнечно.",
    "📢 Крыса официально заявляет: ей нужна новая тайная квартира.",
    "🐀 Крыса тренируется прятаться сама. Получается плохо. Помогите!",
    "☕ Крыса допила третий кофе и всё ещё никем не спрятана. Тоска.",
    "🎻 Крыса играет грустную мелодию на маленькой скрипке. Спрячьте её уже!",
]
FRIDAY = [
    "🍻 Пятница! А с кем же крыска проведёт выходные? Спрячьте её у себя — будет весело.",
    "🎉 Пятница, вечер близко. Крыса собирает рюкзак, но не знает, к кому идти…",
    "🕺 Выходные на носу! Крыса ищет компанию. Кто приютит?",
    "🍕 Крыса мечтает о пицце и сериалах на выходных. Кто составит компанию?",
    "🏕️ Пятница! Крыса хочет на выходные в новое место. Куда её спрячем?",
    "💃 Пятничный вопрос: у кого на выходных тусуется крыса? Пока ни у кого 😢",
    "🛏️ Крыса присмотрела мягкий уголок на выходные. Осталось решить — чей.",
    "🎒 Крыса собрала чемоданчик. Выходные — у кого-то из вас. Кто первый?",
]
STILL = [
    "🔎 Крыса прячется уже {days}. Кто-нибудь вообще ищет?",
    "🙈 {days} в укрытии. Крыса уже обжилась и повесила шторки.",
    "🐀 Тайник держится {days}. Подсказка: проверьте места, где вы ещё не смотрели.",
    "⏳ {days} без следов. Крыса довольна. Искатели — не очень.",
    "🕵️ Крыса прячется {days}. Тот, кто её спрятал, загадочно улыбается.",
    "🧀 {days} в подполье. Крыса начала откладывать сыр на зиму.",
    "📣 Напоминаем: крыса всё ещё не найдена ({days}). Награда — вечная слава!",
]
STILL_FRIDAY = [
    "🍻 Пятница, а крыса всё ещё в тайнике ({days}). Неужели проведёт выходные в одиночестве?",
    "🎉 Пятница! Крыса прячется {days} и, кажется, планирует остаться в тайнике на все выходные.",
    "🕯️ Пятничный вечер, крыса в укрытии уже {days}. Найдите её — и выходные спасены!",
]

# напоминание по средам, когда крыса спрятана: не выдаём, что она спрятана (это видно только в приложении)
MYSTERY = [
    "🐀 Крыса передаёт всем привет и загадочно молчит.",
    "🤔 А вы давно заглядывали в крысиное приложение?",
    "🧀 Крыса напоминает: среда — маленькая пятница. Проверьте, где она.",
    "👀 Говорят, крыса что-то задумала. Подробности — в приложении.",
    "🐾 Крыса оставила следы. Или не оставила. Кто знает…",
    "🕵️ Еженедельная сводка: крыса жива, здорова и подозрительно довольна.",
    "📡 Сигнал от крысы получен. Расшифровка — в мини-приложении.",
    "🐀 Крыса просит не забывать про неё. Особенно тех, кто внимательный.",
]


def plural(n, a, b, c):
    n = abs(n) % 100
    if 10 < n < 20:
        return c
    n1 = n % 10
    return a if n1 == 1 else b if 1 < n1 < 5 else c


def days_text(sec):
    d = int(sec // 86400)
    if d < 1:
        h = int(sec // 3600)
        return "меньше часа" if h < 1 else f"{h} {plural(h, 'час', 'часа', 'часов')}"
    return f"{d} {plural(d, 'день', 'дня', 'дней')}"


class Game:
    def __init__(self, bot):
        self.bot = bot
        st = bot.state
        self.g = st.setdefault("game", {"status": "free", "round": 0, "rounds": [], "hunt": {}, "used": {}, "last_remind": ""})

    # ---------- общее
    def pick(self, cat, lst):
        """Случайный текст без повторов, пока не переберём весь список."""
        used = self.g["used"].setdefault(cat, [])
        free = [i for i in range(len(lst)) if i not in used] or list(range(len(lst)))
        if len(free) == len(lst):
            used.clear()
        i = random.choice(free)
        used.append(i)
        return lst[i]

    def link(self, param=""):
        u = self.bot.state.get("username") or ""
        return f"https://t.me/{u}?startapp" + (f"={param}" if param else "")

    def buttons(self):
        if self.g["status"] == "hidden":
            row = [{"text": "🎉 Я нашёл крысу!", "url": self.link("found")}]
        else:  # «Я нашёл» — и когда никто не нажимал «Я спрятал»
            row = [{"text": "🙈 Я спрятал", "url": self.link("hide")}, {"text": "🎉 Я нашёл", "url": self.link("found")}]
        return {"inline_keyboard": [row, [{"text": "🗺 Карта и летопись", "url": self.link()}]]}

    def home(self):
        h = self.bot.state.get("home") or {}
        if not h.get("chat"):
            return None
        r = {"chat_id": int(h["chat"])}
        if h.get("thread") not in (None, "0"):
            r["message_thread_id"] = int(h["thread"])
        return r

    def neutral_buttons(self):
        """Кнопка, по которой не видно, спрятана ли крыса."""
        return {"inline_keyboard": [[{"text": "🗺 Карта и прятки", "url": self.link()}]]}

    def announce(self, text, photo=None, pin=False, markup=None):
        h = self.home()
        if not h:
            return
        r = dict(h, reply_markup=markup or self.buttons(), disable_notification=False)
        if photo:
            r.update(method="sendPhoto", caption=text[:1020])
            if photo.startswith("photos/"):
                r["photo_path"] = photo   # уменьшенный снимок из репозитория — работает и для фото, присланного файлом
            else:
                r["photo"] = photo
        else:
            r.update(text=text)
        if pin:
            r["pin"] = True
        self.bot.replies.append(r)

    def is_member(self, uid):
        """Играть может любой участник группы с «норой» (и разрешённые владельцем)."""
        if uid in self.bot.state.get("allowed", []):
            return True
        ok = self.bot.state.setdefault("members_ok", {})
        if uid in ok:
            return ok[uid]
        h = self.bot.state.get("home") or {}
        res = False
        if h.get("chat"):
            try:
                from bot import api
                m = api("getChatMember", chat_id=int(h["chat"]), user_id=int(uid))
                res = m.get("status") in ("creator", "administrator", "member", "restricted")
            except Exception:
                res = False
        if res:
            ok[uid] = True
        return res

    def name(self, msg):
        f = msg["from"]
        n = (f.get("first_name", "") + " " + f.get("last_name", "")).strip()
        return n or ("@" + f.get("username", "кто-то"))

    # ---------- действия
    def hide(self, msg):
        uid = str(msg["from"]["id"])
        now = msg["date"]
        if self.g["status"] == "hidden":
            self.bot.reply(msg, f"🙈 Крыса уже спрятана ({days_text(now - self.g['hidden_at'])}). Сначала её надо найти!")
            return
        self.g.update(status="hidden", hidden_by=uid, hidden_name=self.name(msg), hidden_at=now)
        self.g["hunt"] = {}
        self.bot.changed = True
        if msg["chat"]["type"] == "private":
            self.bot.reply(msg, "🤫 Принято, крыса спрятана. В чат ничего не уйдёт — это видно только в приложении.")
        who, self.bot.who = self.bot.who, ""          # кто прятал — секрет
        self.bot.log("🙈", "Кто-то спрятал крысу", None, "hide")
        self.bot.who = who

    def start_found(self, msg):
        uid = str(msg["from"]["id"])
        # «Я спрятал» нажимают не все: найти можно и крысу, которую никто не отметил спрятанной
        if self.g["status"] == "hidden" and uid == self.g.get("hidden_by"):
            self.bot.reply(msg, "😏 Ты же сам её спрятал! Пусть ищут другие.")
            return
        self.g["hunt"][uid] = msg["date"]
        self.bot.changed = True
        self.bot.reply(msg, "📸 Пришли фото найденной крысы с подписью. Можно несколько.")

    def hunting(self, uid, ts):
        t = self.g.get("hunt", {}).get(uid)
        return t is not None and ts - t < 6 * 3600

    # ---------- фото находки: сначала переспрашиваем про комментарий
    def photo_in(self, msg, file_id, unique, caption):
        """Фото найденной крысы. Объявление не шлём сразу: убеждаемся, что есть комментарий."""
        uid = str(msg["from"]["id"])
        keep = {k: msg[k] for k in ("message_id", "date", "chat", "from", "message_thread_id") if k in msg}
        caption = (caption or "").strip()
        grp = msg.get("media_group_id")
        p = self.pending_for(uid, msg["date"])
        if p:  # ещё одно фото к той же находке (альбом или следом) — копим, до 10
            if all(x[1] != unique for x in p["photos"]) and len(p["photos"]) < 10:
                p["photos"].append([file_id, unique])
            if p.get("await_text"):  # ждём комментарий — фото просто добавляем
                p["t"] = msg["date"]
                self.bot.changed = True
                if not (grp and grp == p.get("group")):
                    p["group"] = grp
                    self.bot.reply(msg, f"📸 Добавил, фото: {len(p['photos'])}. Жду комментарий.")
                return
            if caption and not p["caption"]:
                p["caption"] = caption
            p["t"] = msg["date"]
            self.bot.changed = True
            if grp and grp == p.get("group"):
                return  # альбом: переспросим один раз — на первое фото
            p["group"] = grp
            self.ask_caption(msg)
            return
        self.g["pending"] = {"uid": uid, "msg": keep, "photos": [[file_id, unique]], "caption": caption, "group": grp,
                             "coords": p.get("coords") if p else None, "t": msg["date"]}
        self.bot.changed = True
        self.ask_caption(msg)

    def ask_caption(self, msg):
        p = self.g["pending"]
        n = len(p["photos"])
        if n > 1:  # фото пришли альбомом — подпись могла прийти позже, но спрашиваем уже сейчас
            self.bot.reply(msg, f"📸 Фото: {n}." + (f" Комментарий: «{p['caption'][:300]}». Отправляем?" if p["caption"] else
                                                    " Ты точно отправил комментарий к ним?"),
                           markup={"inline_keyboard": [[{"text": "✅ Да", "callback_data": "gf:ok"},
                                                        {"text": "✏️ Другой", "callback_data": "gf:edit"}]]} if p["caption"] else
                           {"inline_keyboard": [[{"text": "✍️ Нет, не отправил", "callback_data": "gf:edit"}],
                                                [{"text": "Отправить без комментария", "callback_data": "gf:ok"}]]})
        elif p["caption"]:
            self.bot.reply(msg, f"📸 Комментарий: «{p['caption'][:300]}». Отправляем?",
                           markup={"inline_keyboard": [[{"text": "✅ Да", "callback_data": "gf:ok"},
                                                        {"text": "✏️ Другой", "callback_data": "gf:edit"}]]})
        else:
            self.bot.reply(msg, "📸 Фото есть. Ты точно отправил комментарий к нему?",
                           markup={"inline_keyboard": [[{"text": "✍️ Нет, не отправил", "callback_data": "gf:edit"}],
                                                       [{"text": "Отправить без комментария", "callback_data": "gf:ok"}]]})

    def pending_for(self, uid, ts):
        p = self.g.get("pending")
        if not p or p["uid"] != uid:
            return None
        if ts - p["t"] > 6 * 3600:
            self.g.pop("pending", None)
            return None
        return p

    def confirm(self, msg, uid, action):
        """Кнопки под фото находки: gf:ok — отправляем, gf:edit — человек напишет комментарий."""
        p = self.pending_for(uid, msg["date"])
        if not p:
            return
        if action == "edit":
            p["await_text"] = True
            self.bot.changed = True
            self.bot.reply(msg, "✍️ Напиши комментарий одним сообщением.")
            return
        self.finish(p)

    def text_in(self, msg, uid, text):
        """Текст от того, кто нашёл: точка (координаты/ссылка) или комментарий к фото. True — обработано."""
        p = self.pending_for(uid, msg["date"])
        if not p:
            return False
        from bot import coords_from_text
        c = coords_from_text(text)
        if c:
            p["coords"] = c
            self.bot.changed = True
            self.bot.reply(msg, "📍 Точку запомнил.")
            return True
        if not p.get("await_text") and p["caption"]:
            return False
        p["caption"] = text.strip()[:500]
        self.finish(p)
        return True

    def finish(self, p):
        self.g.pop("pending", None)
        photos = p.get("photos") or [[p["file_id"], p["unique"]]]
        self.found(p["msg"], photos[0][0], photos[0][1], p["caption"], hint=p.get("coords"), more=photos[1:])

    def collage(self, place):
        """Несколько фото находки → один снимок для объявления (2 — рядом, 3–4 — сеткой). None — если фото одно."""
        from bot import ROOT
        srcs = [os.path.join(ROOT, ph["src"]) for ph in place.get("photos", [])[:4] if os.path.exists(os.path.join(ROOT, ph["src"]))]
        if len(srcs) < 2:
            return None
        try:
            from PIL import Image, ImageOps
            ims = [ImageOps.exif_transpose(Image.open(x)).convert("RGB") for x in srcs]
            gap, bg = 10, (20, 22, 36)
            if len(ims) == 2:  # рядом, одной высоты
                H = 1000
                ims = [im.resize((max(1, round(im.width * H / im.height)), H)) for im in ims]
                out = Image.new("RGB", (ims[0].width + ims[1].width + gap, H), bg)
                out.paste(ims[0], (0, 0)); out.paste(ims[1], (ims[0].width + gap, 0))
            else:  # сетка 2×2 из квадратов
                C = 700
                ims = [ImageOps.fit(im, (C, C)) for im in ims]
                rows = 1 if len(ims) <= 2 else 2
                out = Image.new("RGB", (2 * C + gap, rows * C + (rows - 1) * gap), bg)
                for k, im in enumerate(ims):
                    out.paste(im, ((k % 2) * (C + gap), (k // 2) * (C + gap)))
                if len(ims) == 3:  # третье — на всю ширину нижнего ряда, без пустой клетки
                    wide = ImageOps.fit(ImageOps.exif_transpose(Image.open(srcs[2])).convert("RGB"), (2 * C + gap, C))
                    out.paste(wide, (0, C + gap))
            if max(out.size) > 2000:
                out.thumbnail((2000, 2000))
            rel = f"photos/{place['id']}/collage.jpg"
            out.save(os.path.join(ROOT, rel), "JPEG", quality=85)
            return rel
        except Exception as e:
            print("Коллаж не собрался:", e)
            return None

    def found(self, msg, file_id, unique, caption, hint=None, more=()):
        """Фото найденной крысы: закрываем раунд, добавляем место на карту, объявляем в «норе»."""
        uid = str(msg["from"]["id"])
        g = self.g
        g["round"] = g.get("round", 0) + 1
        finder = self.name(msg)
        was_hidden = g["status"] == "hidden"  # нашли, хотя «Я спрятал» никто не нажимал
        hider = g.get("hidden_name", "?") if was_hidden else "🤫 тайный прятальщик"
        took = days_text(msg["date"] - g["hidden_at"]) if was_hidden and g.get("hidden_at") else None
        from bot import parse_caption
        title, date, desc, coords = parse_caption(caption or "")
        dt = datetime.datetime.fromtimestamp(msg["date"], NRS).strftime("%d.%m.%Y")
        place = self.bot.new_place(msg, f"Нашлась #{g['round']}" + (f": {title}" if title else ""), dt,
                                   ((caption or "").strip() + "\n" if caption else "") + f"Нашёл(ла): {finder} · прятал(а): {hider}" + (f" · искали {took}" if took else ""),
                                   coords)
        place["icon"] = "🎉"
        if not coords and hint:
            coords = tuple(hint)
            place["lat"], place["lon"] = coords
        self.bot.state["last"][uid] = {"id": place["id"], "t": msg["date"]}
        for fid, un in [(file_id, unique), *[tuple(x) for x in more]]:
            try:
                self.bot.add_photo(place, fid, un)
            except Exception as e:
                print("Фото находки не скачалось:", e)
        if not coords and getattr(self.bot, "last_gps", None):
            coords = self.bot.last_gps  # геометка из фото, отправленного файлом
            place["lat"], place["lon"] = coords
        g["rounds"].append({"round": g["round"], "hidden_name": hider, "finder": finder,
                            "hidden_at": g.get("hidden_at") if was_hidden else None, "found_at": msg["date"], "caption": (caption or "")[:200],
                            "place": place["id"]})
        g.update(status="free", hunt={}, found_at=msg["date"], found_name=finder)
        self.bot.history = [h for h in self.bot.history if not (h.get("place") == place["id"] and h.get("kind") in ("place", "photo"))]
        self.bot.log("🎉", f"нашёл(ла) крысу! Прятал(а): {g['rounds'][-1]['hidden_name']}", place["id"], "found")
        for k in ("hidden_by", "hidden_at", "hidden_name"):
            g.pop(k, None)
        self.bot.changed = True
        head = self.pick("found", FOUND).format(finder=finder)
        text = head + (f"\n\n«{caption.strip()}»" if caption and caption.strip() else "") + \
            f"\n\n🙈 Прятал(а): {hider}" + (f"\n⏱ Искали: {took}" if took else "")
        cover = self.collage(place) or (place["photos"][0]["src"] if place.get("photos") else file_id)
        g["news"] = {"text": text, "photo": cover, "t": msg["date"]}
        if coords:  # точка уже есть — спрашивать нечего, объявляем
            self.send_news()
            self.bot.reply(msg, "🏆 Засчитано! Место на карте.", markup=self.bot.menu_kb() if msg["chat"]["type"] == "private" else None)
        else:  # объявление уйдёт в чат после ответа «где нашёл» (или «Пропустить»)
            g["await_geo"] = {"uid": uid, "place": place["id"], "t": msg["date"]}
            self.ask_geo(msg, place)

    def send_news(self):
        """Объявление о находке — в чат. Один раз."""
        n = self.g.pop("news", None)
        if n:
            self.bot.changed = True
            self.announce(n["text"], photo=n["photo"])

    def ask_geo(self, msg, place):
        """Сразу выдвигаем кнопки: «Я сейчас здесь» и «Выбрать на карте» (в группе такие кнопки Telegram не даёт)."""
        if msg["chat"]["type"] != "private":
            self.bot.reply(msg, "🏆 Засчитано! Где нашёл? 📎 → Геопозиция.")
            return
        b = self.bot
        kb = {"keyboard": [[{"text": b.B_HERE, "request_location": True}],
                           [{"text": b.B_PICK, "web_app": {"url": SITE_PICK}}],
                           [{"text": b.B_SKIP}]],
              "resize_keyboard": True, "one_time_keyboard": True, "input_field_placeholder": "Где нашёл?"}
        b.reply(msg, "🏆 Засчитано! Где нашёл?", markup=kb)

    def skip_geo(self, msg, uid):
        a = self.g.get("await_geo")
        if not a or a["uid"] != uid:
            return False
        self.g.pop("await_geo", None)
        self.bot.changed = True
        self.send_news()
        self.bot.reply(msg, "👌 Ок, без точки.", markup=self.bot.menu_kb())
        return True

    def geo(self, msg, lat, lon):
        """Геопозиция после находки — точка на карте и сообщение в «нору»."""
        p = self.pending_for(str(msg["from"]["id"]), msg["date"])
        if p:  # точку прислали раньше, чем подтвердили комментарий — запомним
            p["coords"] = (round(lat, 6), round(lon, 6))
            self.bot.changed = True
            self.bot.reply(msg, "📍 Точку запомнил.")
            return True
        a = self.g.get("await_geo")
        if not a or a["uid"] != str(msg["from"]["id"]) or msg["date"] - a["t"] > 6 * 3600:
            return False
        place = self.bot.by_id(a["place"])
        if place is not None:
            place["lat"], place["lon"] = round(lat, 6), round(lon, 6)
        self.g.pop("await_geo", None)
        self.bot.changed = True
        self.send_news()
        self.bot.reply(msg, "📍 Готово, на карте.", markup=self.bot.menu_kb() if msg["chat"]["type"] == "private" else None)
        return True

    # ---------- напоминание раз в неделю, по средам
    def reminders(self, now_ts):
        if not self.home():
            return
        n = self.g.get("news")
        if n and now_ts - n["t"] > 30 * 60:  # нашедший так и не ответил «где нашёл» — объявляем без точки
            self.g.pop("await_geo", None)
            self.send_news()
        if not self.g.get("intro"):  # один раз — объявляем игру в «норе»
            self.g["intro"] = 1
            self.bot.changed = True
            self.announce("🎲 Новая игра — «Прятки с крысой»!\n\n"
                          "🙈 Спрятал крысу — жми «Я спрятал» и подтверди. В чат об этом ничего не придёт.\n"
                          "🎉 Нашёл — жми «Я нашёл», пришли боту фото с весёлой подписью и место (геопозиция, ссылка на карту или фото файлом).\n\n"
                          "Раз в неделю, по средам, крыса будет напоминать о себе 🐀", pin=True)
            return
        now = datetime.datetime.fromtimestamp(now_ts, NRS)
        day = now.strftime("%Y-%m-%d")
        if now.weekday() != 2 or now.hour < 10 or self.g.get("last_remind") == day:  # только по средам, чтобы не засорять чат
            return
        # спрятана крыса или нет, в чате не выдаём: «грустим», только если её правда давно не прятали
        text = self.pick("mystery", MYSTERY) if self.g["status"] == "hidden" else self.pick("sad", SAD)
        self.g["last_remind"] = day
        self.bot.changed = True
        self.announce(text, markup=self.neutral_buttons())

    def drop_round(self, pid):
        """Находку удалили — убираем раунд из хроники и статистики (не насовсем: в removed_rounds)."""
        g = self.g
        r = next((x for x in g.get("rounds", []) if x.get("place") == pid), None)
        if not r:
            return None
        g["rounds"].remove(r)
        g.setdefault("removed_rounds", []).append(r)
        if r.get("round") == g.get("round"):  # удалили последнюю — следующая займёт её номер
            g["round"] = max([x.get("round", 0) for x in g["rounds"]], default=0)
        self.bot.changed = True
        return r

    def restore_round(self, pid):
        g = self.g
        r = next((x for x in g.get("removed_rounds", []) if x.get("place") == pid), None)
        if not r:
            return None
        g["removed_rounds"].remove(r)
        if any(x.get("round") == r.get("round") for x in g["rounds"]):  # номер уже занят — даём следующий
            r["round"] = g.get("round", 0) + 1
        g["round"] = max(g.get("round", 0), r.get("round", 0))
        g["rounds"].append(r)
        g["rounds"].sort(key=lambda x: x.get("found_at") or 0)
        self.bot.changed = True
        return r

    def public(self):
        """Что показывать на сайте (кто прятал текущую крысу — секрет)."""
        g = self.g
        return {"status": g["status"], "hidden_at": g.get("hidden_at"), "found_at": g.get("found_at"),
                "found_name": g.get("found_name"), "round": g.get("round", 0),
                "rounds": [{k: r.get(k) for k in ("round", "hidden_name", "finder", "hidden_at", "found_at", "caption", "place")}
                           for r in g.get("rounds", [])][-30:],
                "stats": self.stats()}

    def stats(self):
        """Зал славы: считается по всем раундам, а не только по последним 30."""
        hid, fnd, fast, long_ = {}, {}, None, None
        for r in self.g.get("rounds", []):
            h, f = r.get("hidden_name") or "?", r.get("finder") or "?"
            hid[h] = hid.get(h, 0) + 1
            fnd[f] = fnd.get(f, 0) + 1
            if r.get("hidden_at") and r.get("found_at"):
                d = r["found_at"] - r["hidden_at"]
                if fast is None or d < fast["sec"]:
                    fast = {"sec": d, "who": f, "round": r.get("round")}
                if long_ is None or d > long_["sec"]:
                    long_ = {"sec": d, "who": h, "round": r.get("round")}
        top = lambda m: sorted(([k, v] for k, v in m.items()), key=lambda x: (-x[1], x[0]))[:10]
        return {"total": len(self.g.get("rounds", [])), "hiders": top(hid), "finders": top(fnd), "fastest": fast, "longest": long_}
