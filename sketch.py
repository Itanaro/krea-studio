# -*- coding: utf-8 -*-
"""Набросок -> черновик: Krea дорисовывает грубый скетч или фотобаш, композиция остаётся.

Два вида наброска, потому что держат композицию по-разному:
- color — цветные пятна или фотобаш: рисование начинается с шума, сквозь который просвечивает набросок (как палитра,
  только карта — сам набросок). Чем меньше шума (sigma), тем ближе к наброску.
- lines — рисунок линиями. Белая бумага под шумом дала бы белёсую картинку, поэтому линии ведёт лора
  krea2_lineart_coarse (Cierpliwy, Krea 2 Community License): белые линии на чёрном как реф. Ведёт только первые шаги,
  дальше Krea рисует сама, иначе она честно повторяет кривые руки наброска.
  С персонажем или скелетом место рефа делится по очереди: сначала линии, потом герой.
  В 2K всё это рисуется в 1K, потом увеличивается и дорисовывается: поза ровнее, и «Свобода» значит одно и то же.
  Лоры нет — линии поверх ровного тона и тот же путь, что у color.

sketch = {"name": файл во входной папке, "kind": "auto"|"lines"|"color", "free": 0..1}   — насколько далеко можно уйти
"""
import hashlib, os, re, time

LORA = "krea2_lineart_coarse_edit_v1.safetensors"
LORA_URL = "https://huggingface.co/Cierpliwy/krea2_lineart_edit/resolve/main/" + LORA
LORA_SIZE = 457111992
LORA_SHA = "e3f1f33e559bf9ae6c4c737ffa98c23a7035c0da55063120f6e52237f2d94303"
NODES = {"TextEncodeKrea2OstrisEdit", "Krea2OstrisEditModelPatch", "FluxKontextMultiReferenceLatentMethod"}
SUB = "krea_sketch"

try:
    from .dl import Download
    DL = Download(LORA_URL, LORA_SIZE, LORA_SHA)
except ImportError:
    DL = None


def _num(v, d):
    try:
        v = float(v)
        return min(1.0, max(0.0, v)) if v == v else d
    except (TypeError, ValueError):
        return d


def load(path):
    """Картинка без прозрачности: тёмный рисунок кладём на белое, светлый — на тёмное."""
    import numpy as np
    from PIL import Image, ImageOps
    with Image.open(path) as src:
        im = ImageOps.exif_transpose(src)
        if im.mode in ("RGBA", "LA", "P", "PA"):
            im = im.convert("RGBA")
            a = np.asarray(im.resize((256, 256)), "float32")
            w = a[..., 3]
            lum = float((a[..., :3].mean(-1) * w).sum() / max(1.0, w.sum()))
            im = Image.alpha_composite(Image.new("RGBA", im.size, (255,) * 4 if lum < 150 else (24, 24, 28, 255)), im)
        return im.convert("RGB")


def guess(im):
    """lines — почти вся картинка одного тона (бумага) и почти без цвета; иначе color."""
    import numpy as np
    a = np.asarray(im.copy().resize((384, 384)), "float32")
    lum, chroma = a.mean(-1), a.max(-1) - a.min(-1)
    hist, edges = np.histogram(lum, 32, (0, 256))
    paper = (edges[int(hist.argmax())] + 4)
    near = np.abs(lum - paper) < 22
    return "lines" if near.mean() > 0.6 and (paper > 170 or paper < 60) and (chroma > 60).mean() < 0.04 else "color"


def clean(o, input_dir):
    """{name, kind, free} из заказа окна -> проверенный словарь с определённым видом наброска или None."""
    if not isinstance(o, dict) or not o.get("name"):
        return None
    name = str(o["name"]).replace("\\", "/")
    root = os.path.abspath(input_dir)
    p = os.path.abspath(os.path.join(root, name))
    if not p.startswith(root + os.sep) or not os.path.isfile(p):
        raise ValueError("Набросок не нашёлся, положи его в слот ещё раз")
    kind = o.get("kind")
    if kind not in ("lines", "color"):
        try:
            kind = guess(load(p))
        except Exception:
            raise ValueError("Не смогла открыть набросок, сохрани его в PNG или JPG")
    out = {"name": name, "kind": kind, "free": _num(o.get("free"), 0.5)}
    for k in ("sigma", "end", "lora", "refine"):   # только для проб
        if k in o:
            out[k] = o[k]
    return out


def ink(im):
    """Рисунок -> линии 0..1 (1 — линия): бумага любого тона, любой цвет карандаша, неровный свет на фото листа."""
    import numpy as np
    from PIL import Image, ImageFilter
    g = im.convert("L")
    a = np.asarray(g, "float32")
    small = g.resize((max(1, g.width // 8), max(1, g.height // 8)), Image.BILINEAR)
    dark_paper = float(np.median(a)) < 110
    f = ImageFilter.MinFilter if dark_paper else ImageFilter.MaxFilter
    bg = small.filter(f(9)).filter(ImageFilter.GaussianBlur(6)).resize(g.size, Image.BICUBIC)
    d = np.asarray(bg, "float32") - a
    if dark_paper:
        d = -d
    top = max(30.0, float(np.percentile(d, 99.5)))
    return np.clip((d / top - 0.12) / 0.6, 0, 1)


def picture(im, kind, w, h, role, base=None):
    """role: ref — белые линии на чёрном для лоры; start — с чего начинать рисование. base — PIL-карта палитры под линии."""
    import numpy as np
    from PIL import Image, ImageOps
    im = ImageOps.fit(im, (w, h), Image.LANCZOS)
    if kind == "color":
        return im
    k = ink(im)
    if role == "ref":
        return Image.fromarray((k * 255).astype("uint8")).convert("RGB")
    b = np.asarray(base if base is not None else Image.new("RGB", (w, h), (118, 112, 112)), "float32")
    return Image.fromarray((b * (1 - 0.8 * k[..., None])).astype("uint8"), "RGB")


def save(input_dir, sk, w, h, role, base=None):
    """Готовит картинку во входной папке ComfyUI, возвращает имя для LoadImage. Старые подчищает."""
    sub = os.path.join(input_dir, SUB)
    os.makedirs(sub, exist_ok=True)
    out = picture(load(os.path.join(input_dir, sk["name"])), sk["kind"], w, h, role, base)
    fn = hashlib.sha1(out.tobytes() + str(out.size).encode()).hexdigest()[:16] + ".png"
    dst = os.path.join(sub, fn)
    if os.path.isfile(dst):
        os.utime(dst)
    else:
        out.save(dst, compress_level=1)
    for f in os.listdir(sub):
        q = os.path.join(sub, f)
        try:
            if os.path.getmtime(q) < time.time() - 2 * 86400:
                os.remove(q)
        except OSError:
            pass
    return SUB + "/" + fn


def sigma(sk, slots=False):
    """Сколько шума на старте. Проверено на 4090: ниже 0.75 остаётся плоский покрас наброска, на 0.95 — только раскладка."""
    if sk.get("sigma") is not None:
        return min(1.0, max(0.3, float(sk["sigma"])))
    # лоры героя и костюма рисуют слабее: плоский фон наброска так и оставался бы заливкой, поэтому шума больше
    return min(0.96, 0.75 + 0.2 * sk["free"] + (0.07 if slots else 0))


def lead(sk, steps):
    """Сколько первых шагов линии ведёт лора. Проверено: все 8 — обводит каракули и оставляет пустые лица, 2–5 — то что надо."""
    e = sk.get("end")
    e = float(e) if e is not None else 0.62 * (1 - 0.8 * sk["free"])
    return min(steps, max(1, round(steps * e)))


def finish_words(prompt):
    """Хвост промпта для цветного наброска: без него плоские пятна дают мультяшную картинку. Просили такой стиль — не мешаем."""
    if re.search(r"\b(anime|manga|cartoon|toon|cel[- ]?shad|flat (colou?rs?|style|shading|illustration)|vector|pixel art|disney|chibi|comic|line ?art|watercolou?r)", prompt, re.I):
        return ""
    return " A finished, richly detailed painting with realistic light, soft shading and textures."
