# -*- coding: utf-8 -*-
"""План: общий, в рост, по колено, по пояс, по грудь, крупный. Подобрано на 4090 (22.12.2026).

Слова Krea слушает до «по грудь». Настоящий крупный словами не выходит (рисует второе, гигантское лицо рядом), поэтому
он (и «по пояс» в вертикальных форматах, где Krea оставляла бёдра) делается в два прохода: кадр пошире → вырезаем верх с лицами → увеличиваем и дорисовываем (draw_graph, SHOT_ZOOM).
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
ZOOM = {"waist": (0.7, 0.02), "close": (0.62, 0.05)}   # второй проход: какую долю кадра берём, отступ сверху
ZOOM_SIGMA = 0.75   # сила дорисовки


def zoom(shot, w, h):
    if shot == "waist" and w > h:   # в широких форматах «по пояс» слушается и словами, а вырезка срезала бы головы
        return None
    return ZOOM.get(shot)

LOW = r"\b(laps?|legs?|knees?|feet|foot|toes|shoes?|boots?|barefoot|heels|ankles?|thighs?)\b"
HANDS = r"\b(hips?|hands?|arms?|fingers?|elbows?)\b"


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
    s = re.sub(r"\b(?:is |are )?(stand|sit|kneel)ing\b", lambda m: "is" if m.group(0).lower().startswith("is") else "are" if m.group(0).lower().startswith("are") else "posing", s)
    return re.sub(r"\b(stands|sits|kneels)\b", "is", s)


def frame(prompt, shot):
    if shot not in SHOTS:
        return prompt
    a, b = SHOTS[shot]
    p = tidy(prompt, shot).strip()
    return f"{a} {p}{'' if p[-1:] in '.!?' else '.'} {b}"
