# -*- coding: utf-8 -*-
"""
Игра «Прятки с крысой» для бота «Путешествие крысы».

• «Я спрятал» (подтверждается в мини-приложении → /start hide в личке бота) — в «нору» группы приходит смешное
  сообщение (каждый раз другое), кто прятал — секрет до находки.
• «Я нашёл» (подтверждение → /start found) — человек присылает боту фото с подписью и геопозицию;
  в «нору» приходит объявление с фото, подписью, точкой, кто нашёл и кто прятал; находка становится местом на карте.
• Пн, ср, пт после 10:00 по Норильску — ненавязчивое напоминание, всегда разное:
  крыса свободна — «грустит» (в пятницу — «с кем проведёт выходные?»); давно спрятана — «до сих пор не нашли».
"""
import datetime
import random

NRS = datetime.timezone(datetime.timedelta(hours=7))  # время Норильска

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
        else:
            row = [{"text": "🙈 Я спрятал крысу", "url": self.link("hide")}]
        return {"inline_keyboard": [row, [{"text": "🗺 Карта и летопись", "url": self.link()}]]}

    def home(self):
        h = self.bot.state.get("home") or {}
        if not h.get("chat"):
            return None
        r = {"chat_id": int(h["chat"])}
        if h.get("thread") not in (None, "0"):
            r["message_thread_id"] = int(h["thread"])
        return r

    def announce(self, text, photo=None, pin=False):
        h = self.home()
        if not h:
            return
        r = dict(h, reply_markup=self.buttons(), disable_notification=False)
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
            self.bot.reply(msg, "🤫 Принято! Крыса спрятана. Чат узнает об этом через пару минут, а кто прятал — останется секретом до находки.")
        self.announce(self.pick("hide", HIDE), pin=True)
        who, self.bot.who = self.bot.who, ""          # кто прятал — секрет
        self.bot.log("🙈", "Кто-то спрятал крысу", None, "hide")
        self.bot.who = who

    def start_found(self, msg):
        uid = str(msg["from"]["id"])
        if self.g["status"] != "hidden":
            self.bot.reply(msg, "🤷 Крысу сейчас никто не прятал — искать некого. Спрячьте её! Кнопка «🙈 Я спрятал» — в мини-приложении.")
            return
        if uid == self.g.get("hidden_by"):
            self.bot.reply(msg, "😏 Ты же сам её спрятал! Пусть ищут другие.")
            return
        self.g["hunt"][uid] = msg["date"]
        self.bot.changed = True
        self.bot.reply(msg, "📸 Ура! Пришли сюда фото найденной крысы с подписью — что-нибудь смешное.\n"
                            "Где нашёл — отметим на карте любым способом:\n"
                            "• 📎 → Геопозиция (если ты на месте);\n"
                            "• ссылка из Яндекс/Google Карт или координаты (если уже ушёл);\n"
                            "• или отправь фото ФАЙЛОМ (📎 → Файл) — точка возьмётся из самого фото.")

    def hunting(self, uid, ts):
        t = self.g.get("hunt", {}).get(uid)
        return self.g["status"] == "hidden" and t is not None and ts - t < 6 * 3600

    def found(self, msg, file_id, unique, caption):
        """Фото найденной крысы: закрываем раунд, добавляем место на карту, объявляем в «норе»."""
        uid = str(msg["from"]["id"])
        g = self.g
        g["round"] = g.get("round", 0) + 1
        finder = self.name(msg)
        took = days_text(msg["date"] - g.get("hidden_at", msg["date"]))
        from bot import parse_caption
        title, date, desc, coords = parse_caption(caption or "")
        dt = datetime.datetime.fromtimestamp(msg["date"], NRS).strftime("%d.%m.%Y")
        place = self.bot.new_place(msg, f"Нашлась #{g['round']}" + (f": {title}" if title else ""), dt,
                                   ((caption or "").strip() + "\n" if caption else "") + f"Нашёл(ла): {finder} · прятал(а): {g.get('hidden_name', '?')} · искали {took}",
                                   coords)
        place["icon"] = "🎉"
        self.bot.state["last"][uid] = {"id": place["id"], "t": msg["date"]}
        try:
            self.bot.add_photo(place, file_id, unique)
        except Exception as e:
            print("Фото находки не скачалось:", e)
        if not coords and getattr(self.bot, "last_gps", None):
            coords = self.bot.last_gps  # геометка из фото, отправленного файлом
            place["lat"], place["lon"] = coords
        g["rounds"].append({"round": g["round"], "hidden_name": g.get("hidden_name", "?"), "finder": finder,
                            "hidden_at": g.get("hidden_at"), "found_at": msg["date"], "caption": (caption or "")[:200],
                            "place": place["id"]})
        g.update(status="free", hunt={}, found_at=msg["date"], found_name=finder)
        self.bot.history = [h for h in self.bot.history if not (h.get("place") == place["id"] and h.get("kind") in ("place", "photo"))]
        self.bot.log("🎉", f"нашёл(ла) крысу! Прятал(а): {g['rounds'][-1]['hidden_name']}", place["id"], "found")
        for k in ("hidden_by", "hidden_at"):
            g.pop(k, None)
        self.bot.changed = True
        head = self.pick("found", FOUND).format(finder=finder)
        text = head + (f"\n\n«{caption.strip()}»" if caption and caption.strip() else "") + \
            f"\n\n🙈 Прятал(а): {g.get('hidden_name', '?')}\n⏱ Искали: {took}"
        self.announce(text, photo=(place["photos"][0]["src"] if place.get("photos") else file_id), pin=True)
        self.bot.reply(msg, "🏆 Засчитано! Объявление уйдёт в чат через пару минут." +
                       ("\n📍 Место находки взято из фото/подписи — уже на карте." if coords else
                        "\nГде нашёл? Отправь геопозицию (📎 → Геопозиция) или, если ты уже не там, ссылку из Яндекс/Google Карт."))
        if coords:
            h = self.home()
            if h:
                self.bot.replies.append(dict(h, method="sendVenue", latitude=coords[0], longitude=coords[1],
                                             title="🐀 Вот здесь нашли крысу", address=place.get("title", "")))
        else:
            g["await_geo"] = {"uid": uid, "place": place["id"], "t": msg["date"]}

    def geo(self, msg, lat, lon):
        """Геопозиция после находки — точка на карте и сообщение в «нору»."""
        a = self.g.get("await_geo")
        if not a or a["uid"] != str(msg["from"]["id"]) or msg["date"] - a["t"] > 6 * 3600:
            return False
        place = self.bot.by_id(a["place"])
        if place is not None:
            place["lat"], place["lon"] = round(lat, 6), round(lon, 6)
        self.g.pop("await_geo", None)
        self.bot.changed = True
        h = self.home()
        if h:
            self.bot.replies.append(dict(h, method="sendVenue", latitude=lat, longitude=lon,
                                         title="🐀 Вот здесь нашли крысу", address=(place or {}).get("title", "")))
        self.bot.reply(msg, "📍 Отмечено! Место находки появится на карте через 5–15 минут.")
        return True

    # ---------- напоминания пн/ср/пт
    def reminders(self, now_ts):
        if not self.home():
            return
        if not self.g.get("intro"):  # один раз — объявляем игру в «норе»
            self.g["intro"] = 1
            self.bot.changed = True
            self.announce("🎲 Новая игра — «Прятки с крысой»!\n\n"
                          "🙈 Спрятал крысу — жми «Я спрятал» и подтверди. Чат получит загадку, а кто прятал — секрет до находки.\n"
                          "🎉 Нашёл — жми «Я нашёл», пришли боту фото с весёлой подписью и место (геопозиция, ссылка на карту или фото файлом).\n\n"
                          "По понедельникам, средам и пятницам крыса будет напоминать о себе 🐀", pin=True)
            return
        now = datetime.datetime.fromtimestamp(now_ts, NRS)
        day = now.strftime("%Y-%m-%d")
        if now.weekday() not in (0, 2, 4) or now.hour < 10 or self.g.get("last_remind") == day:
            return
        fri = now.weekday() == 4
        if self.g["status"] == "hidden":
            since = now_ts - self.g.get("hidden_at", now_ts)
            if since < 20 * 3600:
                return  # только что спрятали — не торопим
            lst, cat = (STILL_FRIDAY, "still_fri") if fri else (STILL, "still")
            text = self.pick(cat, lst).format(days=days_text(since))
        else:
            lst, cat = (FRIDAY, "friday") if fri else (SAD, "sad")
            text = self.pick(cat, lst)
        self.g["last_remind"] = day
        self.bot.changed = True
        self.announce(text)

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
