# -*- coding: utf-8 -*-
"""
Мгновенная подложка карты: одна маленькая картинка района маршрута (~30 КБ),
встроенная прямо в страницу. Пока грузятся плитки Яндекса, карта уже не пустая.

Запускается на Mac из синхронизации (нужны интернет и Pillow). Пересобирает картинку,
только если поменялась область маршрута. Итог — data/map_preview.json.
Плитки: Esri World Street Map (картинка уменьшена и показывается как временный фон).
"""
import base64
import hashlib
import io
import json
import math
import os
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "map_preview.json")
T = 256
URL = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}"


def proj(lat, lon):
    s = math.sin(math.radians(lat))
    return (lon + 180) / 360 * T, (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * T


def make(force=False):
    from PIL import Image  # есть на Mac пользователя

    with open(os.path.join(ROOT, "data", "places.json"), encoding="utf-8") as f:
        pts = [p for p in json.load(f) if p.get("lat") is not None and p.get("show", True)]
    if not pts:
        return "нет мест с координатами"
    ws = [proj(p["lat"], p["lon"]) for p in pts]
    a, b = min(w[0] for w in ws), min(w[1] for w in ws)
    c, d = max(w[0] for w in ws), max(w[1] for w in ws)
    m = max(c - a, d - b, 0.002) * 0.75  # поля вокруг маршрута: с запасом и для высокой карты на телефоне
    a, b, c, d = a - m, b - m, c + m, d + m
    key = hashlib.sha1(json.dumps([round(v, 4) for v in (a, b, c, d)]).encode()).hexdigest()[:12]
    if not force and os.path.exists(OUT):
        try:
            with open(OUT, encoding="utf-8") as f:
                if json.load(f).get("key") == key:
                    return "без изменений"
        except Exception:
            pass

    z = min(14, math.ceil(math.log2(1000 / (c - a))))
    k = 2 ** z
    px0, py0, px1, py1 = a * k, b * k, c * k, d * k
    W, H = round(px1 - px0), round(py1 - py0)
    img = Image.new("RGB", (W, H), (238, 238, 238))
    for ty in range(int(py0 // T), int(py1 // T) + 1):
        for tx in range(int(px0 // T), int(px1 // T) + 1):
            req = urllib.request.Request(URL.format(z=z, x=tx, y=ty), headers={"User-Agent": "rat-trip-site"})
            try:
                with urllib.request.urlopen(req, timeout=20) as r:
                    tile = Image.open(io.BytesIO(r.read())).convert("RGB")
                img.paste(tile, (round(tx * T - px0), round(ty * T - py0)))
            except Exception as e:
                print("Плитка не скачалась:", z, tx, ty, e)
    sc = min(1.0, 1000 / W)
    img = img.resize((max(1, round(W * sc)), max(1, round(H * sc))), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=50, optimize=True, progressive=True)
    data = {"key": key, "x0": a, "y0": b, "x1": c, "y1": d,
            "img": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")}
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, OUT)
    return f"подложка обновлена: {img.size[0]}×{img.size[1]}, {len(buf.getvalue()) // 1024} КБ"


if __name__ == "__main__":
    import sys
    print(make(force="--force" in sys.argv))
