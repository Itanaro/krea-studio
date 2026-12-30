# -*- coding: utf-8 -*-
"""Костюм: одеть героиню в одежду с картинки.

Лора Krea 2 Edit Outfit Transfer (AliveAi) переносит одежду с рефа. Училась она на снимках «одежда на теле без головы,
светлый ровный фон», поэтому реф готовим так же: голову отрезаем (иначе в кадр переезжает и лицо), ровный фон делаем белым,
лишние поля убираем. К картинке всегда идёт описание одежды словами (пишет Qwen3-VL) и волшебная фраза «transfer the outfit»."""
import hashlib, os, threading, time

LORA = "krea_outfittransfer.safetensors"
LORA_URL = "https://huggingface.co/AliveAi/Krea-2-Edit-Outfit-Transfer/resolve/main/" + LORA
LORA_SIZE = 1142684152
LORA_SHA = "4d1033032a1a24bb9b09c44b44514c6791241ebc7b91ffe4f5edd70830a8804d"
JOINT = False   # как картинки идут в модель, см. cast.py (выбирается пробами)
OPEN = True   # решение Алисы 22.12: всем, с кнопкой загрузки; False — карточка только там, где файл уже лежит
REF_MP = 1.0
SUB = "krea_costume"
TRIGGER = "transfer the outfit"

COST_ASK = ("This is a costume design sheet. Describe only the clothing in one plain sentence of at most 70 words: each garment with its "
            "color, fabric and cut, neckline, sleeves, trims and embroidery, belt, jewelry, gloves, legwear and shoes. "
            "Skip the person, face, hair, pose, background and light. Do not guess what is not visible.")


def clean(o, input_dir):
    """{name, strength, desc} из заказа окна -> проверенный словарь или None."""
    if not isinstance(o, dict) or not o.get("name"):
        return None
    root = os.path.abspath(input_dir)
    name = str(o["name"]).replace("\\", "/")
    p = os.path.abspath(os.path.join(root, name))
    if not p.startswith(root + os.sep) or not os.path.isfile(p):
        raise ValueError("Картинка костюма не нашлась, положи её в слот ещё раз")
    try:
        st = min(1.5, max(0.1, float(o.get("strength") or 1.0)))
    except (TypeError, ValueError):
        st = 1.0
    return {"name": name, "strength": st, "desc": " ".join(str(o.get("desc") or "").split())[:900]}


def compose(prompt, cost, lora=True):
    d = (cost.get("desc") or "").strip().rstrip(".")
    p = prompt.strip()
    end = "" if p[-1:] in ".!?" else "."
    if not lora:   # «Довести»: рефа и лоры там нет, одежда уже на картинке, нужны только слова
        return f"{p}{end} The main character is wearing {d[0].lower() + d[1:]}." if d else p
    return f"{p}{end} The main character is wearing {d[0].lower() + d[1:]}, {TRIGGER}." if d else f"{p}{end} {TRIGGER.capitalize()}."


def lead(n):
    """Сколько первых шагов из n ведёт лора костюма. Проверено на 4090 (30.12): 3 из 8 хватает на крой и вышивку,
    с 5 из 8 свет кадра уже глохнет и кожа становится фотографической."""
    return max(1, round(n * 3 / 8))


def wear(desc, cost, lora=True):
    """Описание героя вместе с одеждой: для кадра на двоих."""
    a, b = (str(x or "").strip().rstrip(".") for x in (desc, cost.get("desc")))
    return ", wearing ".join(x for x in (a or "a person", b[:1].lower() + b[1:] if b else "the outfit from the picture") if x) + (", " + TRIGGER if lora else "")


# ------------------------------------------------------------------ подготовка рефа
def _white_bg(im):
    """Прозрачный или ровный фон -> белый, поля обрезаны. Фон с рисунком не трогаем."""
    import numpy as np
    from PIL import Image
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        a = np.asarray(im)[:, :, 3]
        if a.min() < 250:
            white = Image.new("RGBA", im.size, (255, 255, 255, 255))
            return _trim(Image.alpha_composite(white, im).convert("RGB"), a > 24)
    im = im.convert("RGB")
    a = np.asarray(im).astype("int16")
    n = max(2, min(im.size) // 60)
    edge = np.concatenate([a[:n].reshape(-1, 3), a[:, :n].reshape(-1, 3), a[:, -n:].reshape(-1, 3)])   # низ не берём: там ноги
    bg = np.median(edge, axis=0)
    if (np.abs(edge - bg).max(axis=1) <= 14).mean() < 0.9:
        return im
    try:
        import cv2
    except Exception:
        return im
    # только фон, связанный с краем: светлые детали внутри платья остаются
    near = (np.abs(a - bg).max(axis=2) <= 14).astype("uint8")
    _, lab = cv2.connectedComponents(near, connectivity=4)
    ids = set(np.unique(np.concatenate([lab[0], lab[:, 0], lab[:, -1], lab[-1]]))) - {0}
    back = np.isin(lab, list(ids)) & (near > 0)
    soft = cv2.GaussianBlur(back.astype("float32"), (0, 0), 1.0)[:, :, None]
    out = a * (1 - soft) + 255 * soft
    return _trim(Image.fromarray(out.clip(0, 255).astype("uint8")), ~back)


def _trim(im, mask):
    import numpy as np
    ys, xs = np.where(mask.any(axis=1))[0], np.where(mask.any(axis=0))[0]
    if not len(ys) or not len(xs):
        return im
    m = max(im.size) // 40
    return im.crop((max(0, xs[0] - m), max(0, ys[0] - m), min(im.width, xs[-1] + 1 + m), min(im.height, ys[-1] + 1 + m)))


def neck_cut(faces, H):
    """Где резать: чуть ниже подбородка самого крупного лица. None — лица нет или ниже почти ничего не осталось."""
    if not faces:
        return None
    x, y, w, h = faces[0][:4]
    top = int(y + h * 1.08)
    return top if H - top >= max(1.2 * h, 0.25 * H) else None


def crops(path, input_dir, detect):
    """Картинка -> [{name, kind}]: «без головы» (если нашлось лицо) и вся."""
    from PIL import Image, ImageOps
    with Image.open(path) as src:
        im = ImageOps.exif_transpose(src)
        im.load()
    im = _white_bg(im)
    out = os.path.join(input_dir, SUB)
    os.makedirs(out, exist_ok=True)
    res = []
    top = neck_cut(detect(im), im.height)
    boxes = ([((0, top, im.width, im.height), "body")] if top else []) + [((0, 0, im.width, im.height), "all")]
    for box, kind in boxes:
        c = im.crop(box)
        c.thumbnail((2048, 2048))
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
    """Качает лору в фоне; обрыв продолжается с того же места. Под своим именем файл появляется только целым и проверенным."""
    if _dl["state"] == "work":
        return
    _dl.update(state="work", pct=0, error="")

    def work():
        import urllib.error, urllib.request
        dst = os.path.join(folder, LORA)
        tmp = dst + ".part"
        try:
            for attempt in range(6):
                have = os.path.getsize(tmp) if os.path.exists(tmp) else 0
                if have >= LORA_SIZE:
                    break
                try:
                    hd = {"User-Agent": "krea-studio"}
                    if have:
                        hd["Range"] = f"bytes={have}-"
                    with urllib.request.urlopen(urllib.request.Request(LORA_URL, headers=hd), timeout=60) as r:
                        if have and r.status != 206:   # сервер не умеет продолжать — сначала
                            have = 0
                        with open(tmp, "ab" if have else "wb") as f:
                            while True:
                                b = r.read(1 << 20)
                                if not b:
                                    break
                                f.write(b)
                                have += len(b)
                                _dl["pct"] = min(99, int(100 * have / LORA_SIZE))
                except (OSError, urllib.error.URLError):
                    if attempt == 5:
                        raise
                    time.sleep(2 + attempt * 3)
            sha = hashlib.sha256()
            with open(tmp, "rb") as f:
                for b in iter(lambda: f.read(1 << 22), b""):
                    sha.update(b)
            if sha.hexdigest() != LORA_SHA:
                os.remove(tmp)
                raise RuntimeError("файл скачался с ошибкой, нажми ещё раз")
            os.replace(tmp, dst)
            _dl.update(state="done", pct=100, time=time.time())
        except Exception as e:
            msg = str(e)
            if "urlopen" in msg or "timed out" in msg or "getaddrinfo" in msg:
                msg = "сайт huggingface.co не открывается (может помочь VPN)"
            _dl.update(state="error", error=msg, time=time.time())
    threading.Thread(target=work, daemon=True).start()
