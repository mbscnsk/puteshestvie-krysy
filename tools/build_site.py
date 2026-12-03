# -*- coding: utf-8 -*-
"""
Сборка сайта из данных репозитория.

Данные:  data/places.json  — места (порядок, название, дата, описание, координаты, значок, фото)
         data/settings.json — заголовок и тексты сайта
         data/regions.json  — районы (подписи на схеме и кнопки на карте)
Фото:    photos/<код места>/*.jpg (уже уменьшенные)
Итог:    index.html — для GitHub Pages и других хостингов (фото — отдельными файлами).
         С ключом --inline <файл> — один самодостаточный файл с фото внутри (для отправки или открытия с диска).

Работает на чистом Python 3 без дополнительных библиотек — и на Mac, и на сервере GitHub.
"""
import base64
import datetime
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")


def load(name, default):
    p = os.path.join(DATA, name)
    if not os.path.exists(p):
        return default
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def sort_key(p):
    try:
        return (0, float(str(p.get("n", "")).replace(",", ".")))
    except ValueError:
        return (1, 0.0)


def build(inline_path=None):
    settings = load("settings.json", {})
    regions = load("regions.json", [])
    allp = load("places.json", [])
    places = [p for p in allp if p.get("show", True)]
    hidden = {p.get("id") for p in allp if not p.get("show", True)}  # удалённые/скрытые места не показываем и в ленте
    places.sort(key=sort_key)

    def photo_src(ph):
        if not inline_path:
            return ph["src"]
        with open(os.path.join(ROOT, ph["src"]), "rb") as f:
            return "data:image/jpeg;base64," + base64.b64encode(f.read()).decode("ascii")

    out = []
    for p in places:
        q = {k: p.get(k) for k in ("id", "n", "title", "date", "desc", "icon", "lat", "lon")}
        q["n"] = str(len(out) + 1)  # номер на сайте — по порядку видимых мест: скрыли/удалили место — номера сдвигаются сами
        for k in ("id", "n", "title", "date", "desc", "icon"):
            q[k] = "" if q[k] is None else str(q[k])
        q["photos"] = [{"src": photo_src(ph), "w": ph.get("w", 4), "h": ph.get("h", 3)}
                       for ph in p.get("photos", []) if os.path.exists(os.path.join(ROOT, ph["src"]))]
        q["area"] = ""
        if regions and q["lat"] is not None:
            best = min(regions, key=lambda r: (r["lat"] - q["lat"]) ** 2 + ((r["lon"] - q["lon"]) * math.cos(math.radians(q["lat"]))) ** 2)
            q["area"] = best["title"]
        out.append(q)

    cover = settings.get("cover")
    if cover and not os.path.exists(os.path.join(ROOT, cover)):
        cover = None
    data = {
        "site": {k: settings.get(k, "") for k in ("title", "subtitle", "lead", "footer", "bot")},
        "places": out, "labels": regions,
        "cover": (photo_src({"src": cover}) if cover else None),
        "game": load("game.json", None),
        "history": [h for h in load("history.json", []) if h.get("place") not in hidden][-80:],
        "preview": {k: v for k, v in (load("map_preview.json", {}) or {}).items() if k != "key"} or None,
        "built": datetime.datetime.utcnow().replace(tzinfo=datetime.timezone.utc).astimezone(
            datetime.timezone(datetime.timedelta(hours=7))).strftime("%d.%m.%Y %H:%M"),  # время Норильска
    }
    data["site"]["title"] = data["site"]["title"] or "Путешествие крысы"
    with open(os.path.join(ROOT, "tools", "template.html"), encoding="utf-8") as f:
        template = f.read()
    target = inline_path or os.path.join(ROOT, "index.html")
    # отпечаток содержимого: если ничего не поменялось, файл не переписываем (и время сборки на сайте не скачет)
    import hashlib
    mark = "<!--v:" + hashlib.sha1((json.dumps({k: v for k, v in data.items() if k != "built"}, ensure_ascii=False, sort_keys=True)
                                    + template).encode("utf-8")).hexdigest()[:16] + "-->"
    if os.path.exists(target):
        with open(target, encoding="utf-8") as f:
            if mark in f.read():
                return target, len(out), sum(len(p["photos"]) for p in out)
    js = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html = template.replace("__TITLE__", data["site"]["title"].replace("<", "&lt;")).replace("__DATA__", js) + mark + "\n"
    tmp = target + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(html)
    os.replace(tmp, target)
    return target, len(out), sum(len(p["photos"]) for p in out)


if __name__ == "__main__":
    inline = None
    if "--inline" in sys.argv:
        inline = sys.argv[sys.argv.index("--inline") + 1]
    t, n, ph = build(inline)
    print(f"Собрано: {t} — мест: {n}, фото: {ph}")
