# -*- coding: utf-8 -*-
"""Krea-студия — окно Алисы поверх ComfyUI (Krea 2 / VisualNOVA).

Это «узел» ComfyUI без узлов: он только добавляет страницу и маленькое API
к серверу ComfyUI (127.0.0.1:8188):
  /krea/                 — само окно
  /krea/api/info         — модели и лоры с диска
  /krea/api/gpu          — видеопамять, загрузка, температура (nvidia-smi)
  /krea/api/queue        — поставить заказ (рисунок или «описать картинку»)
  /krea/api/presets      — свои пресеты (D:\\ComfyUI\\krea-studio\\presets.json)
  /krea/api/settings     — последние настройки окна
  /krea/api/gallery      — готовые картинки студии (новые сверху)
  /krea/api/sheet        — склеить лист сравнения лор
  /krea/api/open         — показать файл в проводнике
  /krea/api/update/*     — обновление из публичного репо github.com/Itanaro/krea-studio
  /krea/api/thumb        — маленькое превью картинки (кэш в output\\krea_studio\\.thumbs)
  /krea/api/char/*       — персонаж: вырезать лицо, скачать лору сходства (character.py)
  /krea/api/sketch/*     — набросок: понять вид, скачать лору линий (sketch.py)
  /krea/api/fp8/*        — сделать быструю копию модели fp8 (fp8.py)
Очередь, прогресс и отмена — родные ComfyUI (/queue, /interrupt, /ws).
Картинки: ComfyUI\\output\\krea_studio\\ДАТА\\…png, настройки зашиты в сам PNG.
"""
import os

from aiohttp import web

from .base import CAST, FIN, FORMATS, HERE, HOME, NO_CACHE, PAL, SHOT, routes
from .comfy_api import _loras, _models, _node_names, _vram_mb
from .slots import _char_info, _cost_info, _sketch_info
from .fastcopy import _fp8_info
from .update import _version
from . import graphs, gpu, presets, gallery, orders   # noqa: F401 — каждый добавляет свои адреса /krea/api/…


WEB = os.path.join(HERE, "web")


@routes.get("/krea")
async def _root_redirect(request):
    raise web.HTTPFound("/krea/")


@routes.get("/krea/")
async def _index(request):
    return web.FileResponse(os.path.join(WEB, "index.html"), headers=NO_CACHE)


@routes.get("/krea/static/{name}")
async def _static(request):
    name = os.path.basename(request.match_info["name"])
    p = os.path.join(WEB, name)
    if not os.path.isfile(p):
        raise web.HTTPNotFound()
    return web.FileResponse(p, headers=NO_CACHE)


@routes.get("/krea/api/info")
async def _info(request):
    models = _models()
    return web.json_response({
        "models": models, "loras": _loras(), "formats": list(FORMATS),
        "home": HOME, "has_describe": "TextGenerate" in _node_names(), "version": _version(),
        "vram_mb": _vram_mb(), "fp8": await _fp8_info(models), "char": _char_info(), "cost": _cost_info(),
        "sketch": _sketch_info(), "finish": bool(FIN and PAL),
    })


NODE_CLASS_MAPPINGS = {k: v for m in (SHOT, CAST, FIN) if m for k, v in m.NODES.items()}
NODE_DISPLAY_NAME_MAPPINGS = {}
print("[krea-studio] окно: http://127.0.0.1:8188/krea/")
