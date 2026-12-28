# -*- coding: utf-8 -*-
"""Палитра (общий цвет картинки или цвет света, выбранные глазами), дымка и тип освещения.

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
    h = ", mostly on the left side" if x < 0.34 else ", mostly on the right side" if x > 0.66 else ""
    return v + h


def haze_phrase(z):
    # проверено на 4090 (22.12): слова veil и wisps рисуют буквально ткань и ленты дыма — не использовать
    s = ""
    if "back" in z:
        a, w = z["back"]["amount"], haze_where(z["back"]["x"], z["back"]["y"])
        if a < 0.34:
            s += (f" The air behind the characters is slightly hazy, {w}: the distant background looks a little faded "
                  "and softened by atmospheric perspective.")
        elif a < 0.7:
            s += (f" Soft smooth fog fills the air behind the characters, {w}: the background there is pale, low in contrast "
                  "and dissolves into the fog. The characters themselves stay clear and sharp.")
        else:
            s += (f" Very dense, thick fog fills the background behind the characters, {w}, almost hiding the distant background. "
                  "The characters themselves stay clear and sharp.")
    if "front" in z:
        a, y, w = z["front"]["amount"], z["front"]["y"], haze_where(z["front"]["x"], z["front"]["y"])
        if a < 0.34:
            s += f" A little soft, blurry fog hangs close to the camera, {w}, so that part of the picture is slightly faded."
        elif a < 0.7:
            s += (f" Soft, smooth, blurry fog hangs close to the camera in front of the characters, {w}, "
                  "fading out that part of the picture with a gentle gradient.")
        else:
            s += (f" Very dense, thick, soft out-of-focus fog fills the foreground between the camera and the characters, {w}, "
                  "covering that part of the picture." + (" The faces stay clear." if y > 0.5 else ""))
    return s


# Тип освещения: (полная фраза; она же без цвета — когда цвет света задан палитрой). Имена и картинки — в web/palette.js
LIGHTS = {
    "day": ("bright natural midday daylight from a clear sky, crisp shadows, clean true colors", "bright midday sunlight, crisp shadows"),
    "overcast": ("soft diffused light of an overcast day, pale grey sky, almost no shadows, muted colors", "soft diffused light of an overcast day, almost no hard shadows"),
    "dawn": ("early dawn light, a pale pink and lilac sky, cool soft shadows, the first delicate warm rays near the horizon", "early dawn light, soft shadows, the first delicate rays near the horizon"),
    "golden": ("golden hour sunlight, low warm sun shining from the side, long soft shadows, glowing golden rim light on hair and skin", "low sun shining from the side, long soft shadows, a glowing rim light on hair and skin"),
    "sunset": ("dramatic sunset light, a burning orange and crimson sky, warm red light on the faces, deep violet shadows", "dramatic sunset light, a burning sky with glowing clouds, light on the faces, deep shadows"),
    "dusk": ("blue hour twilight after sunset, deep blue ambient light, a faint warm glow left on the horizon", "twilight after sunset, dim ambient light, a faint glow left on the horizon"),
    "night": ("dark night, very low light, deep blue-black shadows, only faint cool ambient light on the faces", "dark night, very low light, deep shadows, only faint ambient light on the faces"),
    "moon": ("cold silver moonlight from a full moon, blue shadows, a pale rim light on hair and shoulders", "moonlight from a full moon, a rim light on hair and shoulders"),
    "city": ("night city light, glowing windows and street lamps, colorful out-of-focus bokeh lights behind, mixed warm and cool reflections on the faces", "night city light, glowing windows and street lamps, out-of-focus bokeh lights behind, reflections on the faces"),
    "aurora": ("northern lights, a night sky filled with green and violet aurora ribbons, soft green glow on the faces and shoulders", "northern lights, a night sky filled with aurora ribbons, a soft glow on the faces and shoulders"),
    "storm": ("thunderstorm light, a dark stormy sky with a lightning flash, harsh cold white-blue light, very deep shadows", "thunderstorm light, a dark stormy sky with a lightning flash, harsh light, very deep shadows"),
    "lamp": ("warm incandescent light bulbs, cozy yellow-orange indoor lamp light, soft warm shadows", "cozy indoor light of incandescent lamps, soft shadows"),
    "candle": ("candlelight, many small warm flames, soft flickering golden light from below, deep dark surroundings", "candlelight, many small flames, soft flickering light, deep dark surroundings"),
    "fire": ("light of a burning fireplace, strong orange glow from one side, dancing warm highlights and deep brown shadows", "light of a burning fireplace, a strong glow from one side, dancing highlights and deep shadows"),
    "neon": ("vivid neon glow from outside the frame, pink light from one side and cyan light from the other, glossy reflections, dark surroundings", "vivid neon glow from outside the frame, glossy reflections, dark surroundings"),
    "club": ("nightclub stage light, colored spotlights in magenta and blue, visible light beams, dark background", "nightclub stage light, spotlights with visible light beams, dark background"),
    "blinds": ("hard sunlight coming through window blinds, sharp parallel stripes of light and shadow falling across the faces and bodies", "hard light coming through window blinds, sharp parallel stripes of light and shadow falling across the faces and bodies"),
    "rays": ("volumetric god rays, visible beams of light falling from above through the air with floating dust", "volumetric god rays, visible beams of light in the air with floating dust"),
    "magic": ("magical glow, a mysterious luminous turquoise and gold light with floating glowing particles, dark surroundings", "magical glow, a mysterious luminous light with floating glowing particles, dark surroundings"),
    # студийные схемы: описан сам свет, а не приборы (софтбоксы и лампы Krea рисует прямо в кадр), поэтому работают и в обычной сцене
    "gloss": ("glossy fashion editorial light falling softly from straight above, sculpted cheekbones, a soft shadow under the nose and chin, luminous highlights on the skin and shoulders, smooth dark grey surroundings", "glossy fashion editorial light falling softly from straight above, sculpted cheekbones, a soft shadow under the nose and chin, luminous highlights on the skin and shoulders, smooth dark surroundings"),
    "side": ("dark studio portrait light: bright soft white side light clearly shapes one side of the face, neck, arm and hip, the other side melts into black shadow, the background is almost black", "dark studio portrait light: bright soft side light clearly shapes one side of the face, neck, arm and hip, the other side melts into deep shadow, the background is very dark"),
    "slit": ("a narrow slanted patch of hard white light falls on the face and shoulder and on the wall behind, with razor-sharp shadow edges on the skin, everything around is in deep shadow", "a narrow slanted patch of hard light falls on the face and shoulder and on the wall behind, with razor-sharp shadow edges on the skin, everything around is in deep shadow"),
    "rim": ("rim lighting only, the silhouette is outlined on both sides by crisp thin white edge light, faces dimly visible, everything else is black", "rim lighting only, the silhouette is outlined on both sides by crisp thin bright edge light, faces dimly visible, everything else is very dark"),
    "flash": ("direct on-camera flash, hard frontal white light, bright flat skin, a crisp dark shadow right behind on the wall, darker surroundings, candid paparazzi look", "direct on-camera flash, hard frontal light, brightly lit skin, a crisp dark shadow right behind on the wall, darker surroundings, candid paparazzi look"),
    "under": ("hard light from below, shining upward on the chin, cheeks and brows, tall shadows rising up the wall behind, theatrical and uneasy",) * 2,
    "backdrop": ("studio light, the plain background is flooded with one saturated red color, clean neutral white light on the characters, natural skin tones", "studio light, the plain background is flooded with one saturated color, clean neutral light on the characters, natural skin tones"),
    "white": ("bright high-key studio light, a seamless pure white background, soft even light from all sides, very light shadows", "bright high-key studio light, a seamless clean light background, soft even light from all sides, very light shadows"),
}


def compose(prompt, p, z, light):
    """Промпт + фразы про тип освещения, палитру и дымку (в поле промпта Алисы ничего не меняется)."""
    pt = phrase(p) if p and p.get("text", True) else ""
    s = prompt
    if light in LIGHTS:
        s += f" The lighting of the whole scene: {LIGHTS[light][1 if pt else 0]}."
        if pt and p["mode"] == "light":
            pt = pt.replace("The scene is lit by", "The color of this light:", 1)
    return s + pt + (haze_phrase(z) if z and z.get("text", True) else "")


def where(x, y):
    v = "above" if y < 0.34 else "below" if y > 0.66 else ""
    h = "the left" if x < 0.34 else "the right" if x > 0.66 else ""
    if v and h:
        return f"{v} on {h}"
    if v or h:
        return v or h
    return "behind the characters in the center of the frame, outlining them with a rim light"


MAP_ONLY = 0.25   # слабее этого — фразы нет, работает одна карта: лёгкий сдвиг гаммы


def phrase(p):
    st = p["strength"]
    if st < MAP_ONLY:
        return ""

    def nm(h):
        return f"{name(h)} ({h})"
    if p["mode"] == "light":
        li, sh, w = nm(p["light"]), nm(p["shadow"]), where(p["x"], p["y"])
        if st < 0.5:
            return f" The scene is lit by gentle, subtle {li} light coming from {w}, with soft {sh} shadows; skin and clothing mostly keep their natural colors."
        if st < 0.8:
            return f" The scene is lit by {li} light coming from {w}; the shadows and the unlit parts of the scene are {sh}."
        return f" The scene is lit by very strong, saturated {li} light coming from {w}, and nothing else; everything unlit falls into deep {sh} shadow."
    cs = list(dict.fromkeys(nm(c) for c in p["colors"]))
    lst = cs[0] if len(cs) == 1 else ", ".join(cs[:-1]) + " and " + cs[-1]
    if st < 0.5:
        return (f" Subtle color grading: the background, the light and the shadows lean gently toward {lst}, "
                "while skin, hair and clothing keep their natural colors.")
    if st < 0.8:
        return f" Cohesive color grading of the whole image: the background, the light and the shadows are {lst}. Clothing and objects stay as described."
    return (f" The entire image is strongly tinted in a limited color palette of {lst}: the background, the light, the shadows, "
            "the skin highlights and the clothing all take on these colors.")


def sigma0(p, z=None):
    """С какого уровня шума начинать: 1.0 — карты не видно, меньше — карта держит сильнее.
    Проверено на 4090: ниже ~0.89 карта вылезает в картинку цветным туманом."""
    for q in (p, z):
        if q and q.get("sigma") is not None:
            return min(1.0, max(0.5, float(q["sigma"])))
    s = 1.0
    if p:
        st = p["strength"]
        s = 0.955 - 0.04 * st / MAP_ONLY if st < MAP_ONLY else 0.965 - 0.06 * (st - MAP_ONLY) / (1 - MAP_ONLY)
    if z:
        s = min(s, 0.955 - 0.03 * max(z[k]["amount"] for k in ("back", "front") if k in z))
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
