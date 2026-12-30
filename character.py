# -*- coding: utf-8 -*-
"""Персонаж: сходство героя по картинке. Подобрано на 4090 (22.12.2026).

Лора Krea 2 ReID (yijunwang2/krea2-reid, Krea 2 Community License) держит причёску, цвета и украшения, а черты лица
сама тянет к типажу модели. Поэтому к ней всегда идёт описание лица словами: его пишет Qwen3-VL по вырезанному лицу.
Реф — чистый кроп «лицо и плечи»: с большой картинки в кадр переезжает и лишнее (одежда, руки, фон).
Лицо ищет YuNet (faces/*.onnx, MIT). Нет cv2 или лицо не нашлось — берём картинку целиком."""
import hashlib, os, re, threading, time

REID = "krea2_reid_rank32.safetensors"
REID_URL = "https://huggingface.co/yijunwang2/krea2-reid/resolve/main/" + REID
REID_SIZE = 228587752
REID_SHA = "a80349faee4a2d80eff9a83820cd523c74cd0bbc6039cee21fa34b084d967944"
NODES = {"TextEncodeKrea2OstrisEdit", "Krea2OstrisEditModelPatch", "FluxKontextMultiReferenceLatentMethod"}
REF_MP = 0.140625   # 384×384 — на таком рефе лору учили
SUB = "krea_char"   # папка вырезанных лиц внутри input ComfyUI
HERE = os.path.dirname(os.path.abspath(__file__))
YUNET = os.path.join(HERE, "faces", "face_detection_yunet_2023mar_int8.onnx")

# Просьба «опиши человека» упирается в отказ («не могу описывать персону»), поэтому: «это нарисованный герой»,
# а начало ответа («A») уже вписано за модель. Примеры народностей не давать — тянет к первому из списка.
FACE_ASK = ("This is a drawn character. Write the character's appearance in one plain sentence, in this order: ethnicity, "
            "woman or man and approximate age, skin tone, eye color and eye shape, face shape, nose, lips, hair color, length and style, "
            "hair ornaments. If the hair is red, say which red: ginger orange, copper or burgundy wine-red. Skip clothing, neck jewelry, pose, emotion, light and background.")


def _pic(o, input_dir):
    """{name, desc} — картинка на месте, описание причёсано."""
    name = str(o["name"]).replace("\\", "/")
    root = os.path.abspath(input_dir)
    p = os.path.abspath(os.path.join(root, name))
    if not p.startswith(root + os.sep) or not os.path.isfile(p):
        raise ValueError("Картинка персонажа не нашлась, положи её в слот ещё раз")
    return {"name": name, "desc": " ".join(str(o.get("desc") or "").split())[:900]}


def clean(o, input_dir):
    """{name, strength, desc, two: {name, desc}, points} из заказа окна -> проверенный словарь или None."""
    if not isinstance(o, dict) or not o.get("name"):
        return None
    res = _pic(o, input_dir)
    try:
        st = min(1.5, max(0.1, float(o.get("strength") or 1.0)))
    except (TypeError, ValueError):
        st = 1.0
    res["strength"] = st
    if isinstance(o.get("two"), dict) and o["two"].get("name"):
        from .cast import clean_points
        res["two"] = _pic(o["two"], input_dir)
        res["points"] = clean_points(o.get("points"))
        res["duo"] = "close" if o.get("duo") == "close" else "free"
    return res


def shade(desc):
    """Бордовые волосы. Описывалка пишет «crimson hair», а Krea понимает это как рыжие; «raspberry» — тоже (пробы 30.12).
    Слова, которые она рисует бордовыми, проверены на Скай."""
    if "cool pink tint" in desc:
        return desc
    return re.sub(r"\b(?:deep |dark |rich |vivid |vibrant )*(?:crimson|burgundy|maroon|raspberry|ruby|magenta|wine|scarlet)(?:[- ]red)?"
                  r"(?: wine-red)?((?:,? (?:long|short|thick|wavy|curly|straight|silky|glossy|shiny|loose|flowing|voluminous|colou?red|red|and))*,? hair)\b(?! ornament)", r"dark burgundy, wine-red\1 with a cool pink tint", desc, count=1, flags=re.I)


def compose(prompt, char):
    """Описание внешности — сразу после заказа, отдельной фразой."""
    d = (char.get("desc") or "").strip().rstrip(".")
    if not d:
        return prompt
    p = prompt.strip()
    return f"{p}{'' if p[-1:] in '.!?' else '.'} The main character is {d[0].lower() + d[1:]}."


# ------------------------------------------------------------------ лица
def _detect(im):
    """[(x, y, w, h, уверенность)] в пикселях картинки, крупные первыми."""
    try:
        import cv2, numpy as np
    except Exception:
        return []
    W, H = im.size
    found = []
    try:   # модель — из памяти: cv2 не открывает пути с русскими буквами
        with open(YUNET, "rb") as f:
            model = np.frombuffer(f.read(), np.uint8)
    except OSError:
        return []
    for side in (640, 1280, 320):
        k = min(1.0, side / max(W, H))
        w, h = max(16, round(W * k)), max(16, round(H * k))
        a = np.asarray(im.resize((w, h)))[:, :, ::-1].copy()
        try:
            _, fs = cv2.FaceDetectorYN.create("onnx", model, np.empty(0, np.uint8), (w, h), 0.5, 0.3, 50).detect(a)
        except Exception:
            return []
        if fs is not None and len(fs):
            found = [(f[0] / k, f[1] / k, f[2] / k, f[3] / k, float(f[14])) for f in fs]
            break
    found = [f for f in found if min(f[2], f[3]) >= 24]
    return sorted(found, key=lambda f: -f[2] * f[3])[:4]


def detect_all(im):
    """Как _detect, но если лиц меньше двух, ищет ещё и на повёрнутом кадре: лёжа и вниз головой YuNet лица не видит."""
    from PIL import Image
    W, H = im.size
    res = list(_detect(im))
    if len(res) >= 2:
        return res
    for turn in (Image.Transpose.ROTATE_90, Image.Transpose.ROTATE_270, Image.Transpose.ROTATE_180):   # против часовой
        for x, y, w, h, p in _detect(im.transpose(turn)):
            if turn == Image.Transpose.ROTATE_90:
                x, y, w, h = W - y - h, x, h, w
            elif turn == Image.Transpose.ROTATE_270:
                x, y, w, h = y, H - x - w, h, w
            else:
                x, y = W - x - w, H - y - h
            c, r = (x + w / 2, y + h / 2), max(w, h)
            same = [f for f in res if abs(f[0] + f[2] / 2 - c[0]) < 0.6 * max(r, f[2]) and abs(f[1] + f[3] / 2 - c[1]) < 0.6 * max(r, f[3])]
            if not same:
                res.append((x, y, w, h, p))
            elif p > max(f[4] for f in same):   # то же лицо, но увиденное увереннее
                res = [f for f in res if f not in same] + [(x, y, w, h, p)]
    best = max([f[4] for f in res], default=0)
    return sorted([f for f in res if f[4] >= 0.7 * best], key=lambda f: -f[2] * f[3])[:4]


def head_box(face, W, H, others=()):
    """Лицо -> квадрат «голова и плечи» внутри картинки. Если рядом чужие лица, ужимаемся и сдвигаемся, чтобы их не захватить."""
    x, y, w, h = face[:4]
    s = max(w, h)

    def box(k, dx):
        side = min(k * s, W, H)
        l = min(max(0, x + w / 2 - side / 2 + dx * side), W - side)
        t = min(max(0, y - 0.28 * k * s), H - side)
        return l, t, l + side, t + side

    def free(b):   # чужое лицо в кадре и своё целиком внутри
        if b[0] > x or b[2] < x + w or b[1] > y or b[3] < y + h:
            return False
        return not any(o[0] + o[2] * 0.85 > b[0] and o[0] + o[2] * 0.15 < b[2] and o[1] + o[3] * 0.85 > b[1] and o[1] + o[3] * 0.15 < b[3] for o in others)
    best = box(2.7, 0)
    if others and not free(best):
        best = next((c for c in (box(k, d) for k in (2.7, 2.4, 2.1, 1.8, 1.5) for d in (0, -0.15, 0.15, -0.25, 0.25)) if free(c)), box(1.6, 0))
    return tuple(int(round(v)) for v in best)


def _open(path):
    from PIL import Image, ImageOps
    with Image.open(path) as src:
        im = ImageOps.exif_transpose(src)
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGBA", im.size, (90, 90, 90, 255))
            im = Image.alpha_composite(bg, im)
        return im.convert("RGB")


def heads(path):
    """Середины лиц на рефе позы, в долях картинки: [[x, y], …], крупные первыми."""
    im = _open(path)
    return [[float((f[0] + f[2] / 2) / im.width), float((f[1] + f[3] / 2) / im.height)] for f in detect_all(im)]


def crops(path, input_dir):
    """Картинка -> [{name, kind}] : вырезанные головы и вся картинка последней."""
    im = _open(path)
    out = os.path.join(input_dir, SUB)
    os.makedirs(out, exist_ok=True)
    fs = _detect(im)
    boxes = [(head_box(f, *im.size, [o for o in fs if o is not f]), "face") for f in fs] + [((0, 0) + im.size, "all")]
    res = []
    for b, kind in boxes:
        c = im.crop(b)
        c.thumbnail((1024, 1024))
        fn = hashlib.sha1(c.tobytes()).hexdigest()[:16] + ".png"
        p = os.path.join(out, fn)
        if not os.path.exists(p):
            c.save(p)
        res.append({"name": f"{SUB}/{fn}", "kind": kind})
    return res


# ------------------------------------------------------------------ докачка лоры
_dl = {"state": "", "pct": 0, "error": ""}


def status():
    return dict(_dl)


def download(folder):
    """Качает лору в фоне. Файл появляется под своим именем только целым и проверенным."""
    if _dl["state"] == "work":
        return
    _dl.update(state="work", pct=0, error="")

    def work():
        import urllib.request
        dst = os.path.join(folder, REID)
        tmp = dst + ".part"
        try:
            sha, got = hashlib.sha256(), 0
            req = urllib.request.Request(REID_URL, headers={"User-Agent": "krea-studio"})
            with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
                while True:
                    b = r.read(1 << 20)
                    if not b:
                        break
                    f.write(b)
                    sha.update(b)
                    got += len(b)
                    _dl["pct"] = min(99, round(100 * got / REID_SIZE))
            if sha.hexdigest() != REID_SHA:
                raise RuntimeError("файл скачался не целиком, нажми ещё раз")
            os.replace(tmp, dst)
            _dl.update(state="done", pct=100, time=time.time())
        except Exception as e:
            try:
                os.remove(tmp)
            except OSError:
                pass
            msg = str(e)
            if "urlopen" in msg or "timed out" in msg or "getaddrinfo" in msg:
                msg = "сайт huggingface.co не открывается (может помочь VPN)"
            _dl.update(state="error", error=msg, time=time.time())
    threading.Thread(target=work, daemon=True).start()
