# -*- coding: utf-8 -*-
"""План: общий, в рост, по колено, по пояс, по грудь, крупный. Подобрано на 4090 (22.12.2026).

Общий, в рост и по колено Krea рисует по словам. Ближе она слушается через раз: поза и одежда из промпта перевешивают,
а настоящий крупный словами не выходит вовсе (рядом появляется второе, гигантское лицо). Поэтому «по пояс», «по грудь» и
«крупный» — в два прохода: кадр → находим лица (YuNet, character.py) и вырезаем под план → увеличиваем и дорисовываем.
При рефе позы план не применяется: кадрирование задаёт реф."""
import re

SHOTS = {   # (начало промпта, конец промпта)
    "wide": ("Wide shot from a distance.", "The characters are seen in full length from head to toe, with a lot of empty space around them; "
             "the surroundings take up most of the picture."),
    "full": ("Full-length wide shot, the characters are visible from head to toe, with their feet and the floor in the frame.",
             "The whole bodies including the feet are inside the frame, with some space above the heads and below the feet."),
    "knee": ("Three-quarter shot, the characters are framed from the knees up.", "The bottom edge of the frame cuts at the knees."),
    "waist": ("Medium shot from the waist up.", "The heads are fully inside the frame with empty space above the hair; "
              "the bottom edge of the frame cuts at the waist."),
    "bust": ("Head and shoulders portrait.", "Tightly cropped head-and-shoulders framing: large faces in the center, shoulders at the bottom edge, "
             "arms and hands out of frame."),
}
SHOTS["close"] = SHOTS["bust"]
# Второй проход: высота кадра в «лицах» (рамка YuNet: брови–подбородок) отступ от верха лица до края, поля по бокам
VIEW = {"close": (2.5, 0.65, 0.5), "bust": (3.5, 0.85, 0.9), "waist": (4.9, 0.95, 1.0)}
BLIND = {"close": (0.62, 0.05), "waist": (0.7, 0.02)}   # лицо не нашлось: берём верх кадра (доля, отступ)
ZOOM_SIGMA = 0.75   # сила дорисовки
ENOUGH = 0.88       # кадр и так почти нужный — оставляем как есть, без второго прохода


def crop_box(shot, W, H, faces):
    """Прямоугольник (x, y, w, h) в пропорциях кадра. faces — [(x, y, w, h, ...)], крупные первыми."""
    whole = (0, 0, W, H)
    if shot not in VIEW:
        return whole
    if not faces:
        if shot not in BLIND or (shot == "waist" and W > H):   # в широком кадре вырезка вслепую срезала бы головы
            return whole
        k, top = BLIND[shot]
        w, h = round(W * k), round(H * k)
        return (W - w) // 2, min(round(H * top), H - h), w, h
    big = max(max(f[2], f[3]) for f in faces)
    fs = [f for f in faces if max(f[2], f[3]) >= 0.55 * big]   # мелкие лица — фон, они кадр не держат
    x0, x1 = min(f[0] for f in fs), max(f[0] + f[2] for f in fs)
    y0, y1 = min(f[1] for f in fs), max(f[1] + f[3] for f in fs)
    n, head, side = VIEW[shot]
    # пара: в кадр должны войти все лица с волосами
    h = max(n * big, (y1 - y0) + (head + 0.7) * big, ((x1 - x0) + side * big) * H / W)
    if h >= ENOUGH * H:
        return whole
    w = h * W / H
    x = min(max(0, (x0 + x1) / 2 - w / 2), W - w)
    y = min(max(0, y0 - head * big), H - h)
    return int(x), int(y), int(w), int(h)


def two_pass(shot):
    return shot in VIEW


class Crop:
    """Узел: кадр первого прохода -> вырезка под план. Подошло и так — отдаёт кадр без изменений."""
    CATEGORY, FUNCTION, RETURN_TYPES = "krea_studio", "run", ("IMAGE",)

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"image": ("IMAGE",), "shot": ("STRING", {"default": "close"})}}

    def run(self, image, shot):
        from PIL import Image
        from . import character
        H, W = image.shape[1:3]
        im = Image.fromarray((image[0].cpu().numpy() * 255).clip(0, 255).astype("uint8")).convert("RGB")
        try:
            faces = character._detect(im)
        except Exception as e:
            print("[krea-studio] план: лицо не искалось:", e)
            faces = []
        x, y, w, h = crop_box(shot, W, H, faces)
        print(f"[krea-studio] план {shot}: лиц {len(faces)}, беру {w}x{h} из {W}x{H}")
        return (image[:, y:y + h, x:x + w, :],)


class Pick:
    """Узел: если вырезка не понадобилась, второй проход не запускается (вход «ленивый»)."""
    CATEGORY, FUNCTION, RETURN_TYPES = "krea_studio", "run", ("IMAGE",)

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"image": ("IMAGE",), "crop": ("IMAGE",), "always": ("BOOLEAN", {"default": False}),
                             "refined": ("IMAGE", {"lazy": True})}}

    @staticmethod
    def _need(image, crop, always):
        return always or tuple(crop.shape) != tuple(image.shape)

    def check_lazy_status(self, image, crop, always, refined=None):
        return ["refined"] if refined is None and self._need(image, crop, always) else []

    def run(self, image, crop, always, refined=None):
        return (refined if self._need(image, crop, always) else image,)


NODES = {"KreaStudioShotCrop": Crop, "KreaStudioShotPick": Pick}

LOW = r"\b(laps?|legs?|knees?|feet|foot|toes|shoes?|boots?|barefoot|heels|ankles?|thighs?)\b"
HANDS = r"\b(hips?|hands?|arms?|fingers?|elbows?)\b"


SEAT = re.compile(r"\s*\b(?:(?:is|are)\s+)?(?:sits?|sitting|kneels?|kneeling|lies|lying|perched)\b(?:\s+down)?"
                  r"(?:\s+(?:on|upon|atop)\s+(?:(?!\b(?:in|at|by|near|with|and|while|as|under|behind)\b)[^,.;!?])*(?=[\s,.;!?]|$))?", re.I)


def tidy(prompt, shot):
    """Для планов от пояса и ближе убирает из заказа то, чего в кадре быть не может («рука на бедре», «ноги»):
    иначе Krea отъезжает, чтобы это показать. Первую часть предложения (кто в кадре) не трогает."""
    if shot not in ("waist", "bust", "close"):
        return prompt
    bad = re.compile(LOW if shot == "waist" else LOW + "|" + HANDS, re.I)
    out = []
    for sent in re.split(r"(?<=[.!?])\s+", prompt.strip()):
        end = sent[-1] if sent and sent[-1] in ".!?" else ""
        parts = (sent[:-1] if end else sent).split(", ")
        out.append(", ".join(p for i, p in enumerate(parts) if i == 0 or not bad.search(p)) + end)
    s = " ".join(out)
    # «sits on stone steps» тянет в кадр и ступени, и позу целиком
    s = re.sub(r"(?:^|(?<=[.!?] ))(?:She|He|They|It)[.!?]\s*", "", SEAT.sub("", s))   # «She is sitting.» -> ничего
    s = re.sub(r"\b(?:is |are )?(stand|sit|kneel)ing\b", lambda m: "is" if m.group(0).lower().startswith("is") else "are" if m.group(0).lower().startswith("are") else "posing", s)
    return re.sub(r"\b(stands|sits|kneels)\b", "is", s)


def frame(prompt, shot, tail=""):
    """tail — свет, палитра, дымка: слова плана должны остаться последними, иначе их перебивает описание сцены."""
    if shot not in SHOTS:
        return prompt + tail
    a, b = SHOTS[shot]
    p = tidy(prompt, shot).strip()
    return f"{a} {p}{'' if p[-1:] in '.!?' else '.'}{tail} {b}"
