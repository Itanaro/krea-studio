# -*- coding: utf-8 -*-
"""Krea-студия: общее для всех частей. Пути, модели по умолчанию, размеры, мелкие функции.
Необязательные части (fp8, palette, shot, …) подключаются здесь: сломалась одна — студия работает без неё."""
import json, os, re

from aiohttp import web
import folder_paths
from server import PromptServer

from . import style as STYLE

try:
    from . import fp8 as FP8
except Exception:   # на всякий случай — студия работает и без быстрой копии
    FP8 = None

try:
    from . import palette as PAL
except Exception:
    PAL = None
try:
    from . import shot as SHOT
except Exception:
    SHOT = None

try:
    from . import character as CHAR
except Exception:
    CHAR = None

try:
    from . import sketch as SKETCH
except Exception:
    SKETCH = None

try:
    from . import cast as CAST
    if not CAST.READY:
        CAST = None
except Exception:
    CAST = None
try:
    from . import finish as FIN
except Exception:
    FIN = None

try:
    from . import costume as COST
except Exception:
    COST = None

HERE = os.path.dirname(os.path.abspath(__file__))
# D:\ComfyUI  (base_path = D:\ComfyUI\ComfyUI_windows_portable\ComfyUI)
HOME = os.path.dirname(os.path.dirname(os.path.abspath(folder_paths.base_path)))
DATA = os.path.join(HOME, "krea-studio")
PRESETS = os.path.join(DATA, "presets.json")
SETTINGS = os.path.join(DATA, "settings.json")
PROMPTS = os.path.join(DATA, "prompts.json")   # библиотека промптов
OUT_SUB = "krea_studio"
NOWIN = 0x08000000 if os.name == "nt" else 0
ENGINE = os.path.join(HOME, "krea-engine.ps1")

TE = "qwen3vl_4b_fp8_scaled.safetensors"
VAE = "qwen_image_vae.safetensors"
POSE_LORA = "krea2_turbo_openpose_controlnet.safetensors"
DEPTH_LORA = "krea2_depth_control_lora.safetensors"
CONTROL_LORAS = {POSE_LORA, DEPTH_LORA} | ({CHAR.REID} if CHAR else set()) | ({COST.LORA} if COST else set()) | ({SKETCH.LORA} if SKETCH else set())
NEG = ("oversaturated, HDR, overly sharp, plastic skin, glossy skin, airbrushed, 3d render, CGI, cartoon, anime, "
       "deformed hands, extra fingers, fused fingers, extra limbs, duplicated person, extra faces, "
       "game UI, dialogue box, text box, buttons, interface, frame, text, logo, watermark, lowres, blurry face, cross-eyed")

# размеры 2K (как в 5-НАРИСОВАТЬ.bat); 1K — ровно вдвое меньше
FORMATS = {"3:4": (1536, 2048), "4:3": (2048, 1536), "16:9": (2048, 1152),
           "9:16": (1152, 2048), "1:1": (2048, 2048), "2:3": (1376, 2048), "3:2": (2048, 1376)}

DEFAULT_PRESETS = [
    {"id": "nova-albron", "name": "VisualNOVA + Albron", "builtin": True,
     "model": "visualnova_krea2_turbo_bf16.safetensors",
     "loras": [{"name": "albron-v1-krea2-krea-2-base-epoch-08.safetensors", "weight": 0.9, "on": True}]},
    {"id": "nova", "name": "VisualNOVA чистая", "builtin": True,
     "model": "visualnova_krea2_turbo_bf16.safetensors", "loras": []},
    {"id": "raw-albron", "name": "Krea RAW + Albron (медленно)", "builtin": True,
     "model": "krea2_raw_fp8_scaled.safetensors",
     "loras": [{"name": "vn1.safetensors", "weight": 0.6, "on": True},
               {"name": "albron-v1-krea2-krea-2-base-epoch-08.safetensors", "weight": 0.7, "on": True}]},
    # обычная Krea 2 Turbo с Hugging Face — у коллег, которым не досталась VisualNOVA
    {"id": "turbo-albron", "name": "Krea 2 Turbo + Albron", "builtin": True,
     "model": "krea2_turbo_fp8_scaled.safetensors",
     "loras": [{"name": "albron-v1-krea2-krea-2-base-epoch-08.safetensors", "weight": 0.9, "on": True}]},
    {"id": "turbo", "name": "Krea 2 Turbo чистая", "builtin": True,
     "model": "krea2_turbo_fp8_scaled.safetensors", "loras": []},
]


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _lora_tag(name):
    """albron-v1-krea2-... -> albron; disney3d_v1_... -> disney3d"""
    return re.split(r"[-_]", os.path.splitext(os.path.basename(name))[0])[0][:18]


def is_turbo(model):
    m = model.lower()
    return "turbo" in m or "nova" in m


def model_defaults(model, with_ref=False):
    """Шаги и CFG по модели: Turbo/VisualNOVA — 8 (10 по рефу) и 1.0; RAW — 52 и 3.5."""
    if is_turbo(model):
        return (10 if with_ref else 8), 1.0
    return 52, 3.5


def size_for(fmt, quality, ref_wh=None):
    if fmt == "ref" and ref_wh:
        r = ref_wh[0] / max(1, ref_wh[1])
        fmt = min(FORMATS, key=lambda k: abs(FORMATS[k][0] / FORMATS[k][1] - r))
    w, h = FORMATS.get(fmt, FORMATS["3:4"])
    if quality == "1k":
        w, h = w // 2, h // 2
    return w - w % 16, h - h % 16, fmt


routes = PromptServer.instance.routes
NO_CACHE = {"Cache-Control": "no-store"}


def _bad(msg):
    return web.HTTPBadRequest(text=json.dumps({"error": msg}, ensure_ascii=False), content_type="application/json")
