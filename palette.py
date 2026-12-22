# -*- coding: utf-8 -*-
"""Палитра: общий цвет картинки или цвет освещения, выбранные глазами.

Как это доходит до Krea (она понимает только текст, поэтому цвет подаётся двумя путями сразу):
1. «Подмалёвок»: мягкая размытая карта выбранных цветов. Рисование начинается не с чистого шума, а с шума,
   сквозь который чуть-чуть просвечивает карта. Рисунок и композицию она почти не держит, а гамму и свет — да.
2. Фраза в конце промпта с названиями этих цветов и hex-кодами. В поле промпта она не попадает.

palette = {"on": true, "mode": "color"|"light", "strength": 0..1,
           "colors": ["#rrggbb", ...],                      — общий цвет, первый главный
           "light": "#rrggbb", "shadow": "#rrggbb", "x": 0..1, "y": 0..1}   — свет: лампа и цвет теней

Дымка — тем же способом, работает и без палитры:
haze = {"back": {"on", "x", "y", "amount": 0..1}, "front": {то же}}  — за героями и перед ними, x/y — где гуще всего
"""
import math, os, random, re

NAMES = {
    "black": "0a0a0c", "charcoal": "2b2b30", "slate gray": "5b6470", "gray": "8a8a8a", "silver gray": "c0c4c8", "white": "f8f8f6",
    "cream": "f6ead0", "beige": "d8c3a0", "taupe": "8b7a68", "dark brown": "3b2417", "chocolate brown": "5e3820", "warm brown": "8a5a34",
    "copper": "b8693c", "terracotta": "c4603f", "peach": "ffc29a", "apricot": "f9a65a", "orange": "f57c1f", "burnt orange": "c4540f",
    "amber": "ffb020", "golden yellow": "f6c945", "gold": "c99a2e", "yellow": "ffe633", "pale yellow": "fff2a8", "ochre": "b07f28",
    "olive": "6d6b2a", "dark olive green": "3a3f1c", "lime green": "a4dc33", "green": "2f9e44", "emerald green": "0f8f5f", "forest green": "1e4d2b",
    "sage green": "9caf88", "mint green": "a8e6c8", "dark green": "0f2e1c", "teal": "128c8c", "deep teal": "0c4a50", "turquoise": "35cfc9",
    "cyan": "3fe0ff", "pale ice blue": "cfe8f5", "sky blue": "7cc4f0", "azure blue": "2f8fe8", "cobalt blue": "1f4fc0", "royal blue": "3557e0",
    "steel blue": "4f7ba0", "navy blue": "141f4a", "midnight blue": "0d1330", "dusty blue": "8fa6c0", "indigo": "3a2a8c", "violet": "7a3fe0",
    "deep purple": "3c1560", "purple": "7d2fa0", "lavender": "c3b1ee", "plum": "6e2a58", "magenta": "e0269c", "hot pink": "ff4fa3",
    "pink": "ff9ac6", "pale pink": "ffd6e2", "dusty rose": "c98a94", "coral": "ff7a66", "red": "e02424", "crimson": "b0122c",
    "burgundy": "5c0f22", "dark red": "7a0f12", "maroon": "3f0d12",
}


def rgb(h):
    h = re.sub(r"[^0-9a-fA-F]", "", str(h or ""))
    if len(h) != 6:
        return (128, 128, 128)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def hexs(h):
    return "#%02x%02x%02x" % rgb(h)


def lab(c):
    v = [(x / 255) for x in c]
    v = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in v]
    xyz = (0.4124 * v[0] + 0.3576 * v[1] + 0.1805 * v[2], 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2],
           0.0193 * v[0] + 0.1192 * v[1] + 0.9505 * v[2])
    f = [(t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116) for t in (xyz[0] / 0.9505, xyz[1], xyz[2] / 1.089)]
    return 116 * f[1] - 16, 500 * (f[0] - f[1]), 200 * (f[1] - f[2])


_LABS = {k: lab(rgb(v)) for k, v in NAMES.items()}


def name(h):
    a = lab(rgb(h))
    return min(_LABS, key=lambda k: (0.6 * (a[0] - _LABS[k][0])) ** 2 + (a[1] - _LABS[k][1]) ** 2 + (a[2] - _LABS[k][2]) ** 2)


def _num(v, d):
    try:
        v = float(v)
        return min(1.0, max(0.0, v)) if math.isfinite(v) else d
    except (TypeError, ValueError):
        return d


def clean(p):
    """Приводит палитру из окна к порядку; выключена или пустая — None."""
    if not isinstance(p, dict) or not p.get("on"):
        return None
    out = {"on": True, "mode": "light" if p.get("mode") == "light" else "color", "strength": _num(p.get("strength"), 0.6)}
    if out["mode"] == "color":
        out["colors"] = [hexs(c) for c in (p.get("colors") or [])[:6]]
        if not out["colors"]:
            return None
    else:
        out.update(light=hexs(p.get("light")), shadow=hexs(p.get("shadow")), x=_num(p.get("x"), 0.5), y=_num(p.get("y"), 0.2))
    for k in ("sigma", "text", "map"):   # только для проб: свои сила карты / без фразы / без карты
        if k in p:
            out[k] = p[k]
    return out


def clean_haze(z):
    """Только включённые слои дымки; нет ни одного — None."""
    out = {}
    for k in ("back", "front"):
        v = (z or {}).get(k) if isinstance(z, dict) else None
        if isinstance(v, dict) and v.get("on"):
            out[k] = {"on": True, "x": _num(v.get("x"), 0.5), "y": _num(v.get("y"), 0.7), "amount": _num(v.get("amount"), 0.5)}
    if out:
        for k in ("sigma", "text", "map"):   # только для проб
            if k in z:
                out[k] = z[k]
    return out or None


def haze_where(x, y):
    v = "in the upper part of the frame" if y < 0.34 else "low along the bottom of the frame" if y > 0.66 else "at mid height"
    h = ", thickest on the left side" if x < 0.34 else ", thickest on the right side" if x > 0.66 else ""
    return v + h


def haze_phrase(z):
    s = ""
    for k in ("back", "front"):
        if k not in z:
            continue
        a, w = z[k]["amount"], haze_where(z[k]["x"], z[k]["y"])
        d = "Thin, delicate" if a < 0.34 else "Soft, clearly visible" if a < 0.7 else "Very dense, thick"
        if k == "back":
            s += f" {d} haze drifts in the background behind the characters, {w}, softening the distant background with atmospheric depth."
        else:
            s += f" {d} out-of-focus wisps of mist float in the foreground, between the camera and the characters, {w}, partly veiling what is behind them."
    return s


def where(x, y):
    v = "above" if y < 0.34 else "below" if y > 0.66 else ""
    h = "the left" if x < 0.34 else "the right" if x > 0.66 else ""
    if v and h:
        return f"{v} on {h}"
    if v or h:
        return v or h
    return "behind the subject, in the center of the frame"


def phrase(p):
    def nm(h):
        return f"{name(h)} ({h})"
    if p["mode"] == "light":
        return (f" The scene is lit by strong {nm(p['light'])} light coming from {where(p['x'], p['y'])}; "
                f"the shadows and the unlit parts of the scene are {nm(p['shadow'])}.")
    cs = list(dict.fromkeys(nm(c) for c in p["colors"]))
    lst = cs[0] if len(cs) == 1 else ", ".join(cs[:-1]) + " and " + cs[-1]
    return f" The whole image has a cohesive limited color palette dominated by {lst}: the background, the light and the shadows share these colors."


def sigma0(p, z=None):
    """С какого уровня шума начинать: 1.0 — карты не видно, меньше — карта держит сильнее."""
    for q in (p, z):
        if q and q.get("sigma") is not None:
            return min(1.0, max(0.5, float(q["sigma"])))
    s = 1.0
    if p:
        s = 0.985 - 0.125 * p["strength"]
    if z:
        s = min(s, 0.97 - 0.05 * max(z[k]["amount"] for k in ("back", "front") if k in z))
    return s


def sigmas(start, steps, shift=1.15):
    """Та же шкала, что у «simple» для Krea 2, но с началом в start."""
    e = math.exp(shift)
    t0 = start / (e - (e - 1) * start)      # обратное к sigma = e·t / (1 + (e-1)·t)
    ts = [t0 * (1 - i / steps) for i in range(steps + 1)]
    return ", ".join("%.5f" % (e * t / (1 + (e - 1) * t)) for t in ts)


NEUTRAL = (96, 96, 100)   # под дымкой, когда палитра выключена: средне-серый почти не сдвигает цвет картинки


def paint(p, w, h, seed, z=None):
    """Карта цвета (PIL). Общий цвет — мягкие пятна, раскладка своя у каждого сида; свет — ореол от лампы."""
    import numpy as np
    from PIL import Image
    gw, gh = max(8, w // 16), max(8, h // 16)
    yy, xx = np.mgrid[0:gh, 0:gw].astype("float32")
    asp = w / h
    xx, yy = (xx + 0.5) / gw * asp, (yy + 0.5) / gh
    if not p:
        img = np.zeros((gh, gw, 3), "float32") + np.array(NEUTRAL, "float32")
    elif p["mode"] == "light":
        d = np.sqrt((xx - p["x"] * asp) ** 2 + (yy - p["y"]) ** 2) / math.sqrt(asp)
        t = np.exp(-(d / 0.55) ** 2)[..., None]
        img = np.array(rgb(p["shadow"]), "float32") * (1 - t) + np.array(rgb(p["light"]), "float32") * t
    else:
        r = random.Random(int(seed))
        acc, tot = np.zeros((gh, gw, 3), "float32"), np.zeros((gh, gw, 1), "float32")
        for i, c in enumerate(p["colors"]):
            for _ in range(2):
                cx, cy = r.random() * asp, r.random()
                k = (1.0 / (1 + 0.45 * i)) * np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * 0.2 ** 2))[..., None] + 1e-5 / (1 + i)
                k = k ** 1.5
                acc += k * np.array(rgb(c), "float32")
                tot += k
        img = acc / tot
    for k in ("back", "front"):
        if not z or k not in z:
            continue
        # дымка стелется: пятно вдвое шире, чем выше. Цвет — посветлевший цвет того, что под ней (или лампы)
        v = z[k]
        t = np.exp(-(((xx - v["x"] * asp) / (0.75 * math.sqrt(asp))) ** 2 + ((yy - v["y"]) / 0.26) ** 2))[..., None] * (0.35 + 0.5 * v["amount"])
        base = np.array(rgb(p["light"]), "float32") if p and p["mode"] == "light" else img
        img = img * (1 - t) + (base * 0.45 + 235 * 0.55) * t
    im = Image.fromarray(np.clip(img + 0.5, 0, 255).astype("uint8"), "RGB")
    return im.resize((w, h), Image.BICUBIC)


def save_map(p, w, h, seed, input_dir, z=None):
    """Кладёт карту во входную папку ComfyUI, возвращает имя для LoadImage. Старые карты подчищает."""
    import hashlib, json, time
    sub = os.path.join(input_dir, "krea_palette")
    os.makedirs(sub, exist_ok=True)
    key = [{k: (p or {}).get(k) for k in ("mode", "colors", "light", "shadow", "x", "y")}, {k: (z or {}).get(k) for k in ("back", "front")}]
    fn = hashlib.sha1(json.dumps([key, w, h, seed if p and p["mode"] == "color" else 0], sort_keys=True).encode()).hexdigest()[:16] + ".png"
    dst = os.path.join(sub, fn)
    if os.path.isfile(dst):
        os.utime(dst)
    else:
        paint(p, w, h, seed, z).save(dst, compress_level=1)
    for f in os.listdir(sub):
        q = os.path.join(sub, f)
        try:
            if os.path.getmtime(q) < time.time() - 2 * 86400:
                os.remove(q)
        except OSError:
            pass
    return "krea_palette/" + fn
