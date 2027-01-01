# -*- coding: utf-8 -*-
"""Слоты «Персонаж», «Костюм», «Набросок»: готовы ли, докачка лор, разбор картинки. Сама работа — в character.py, costume.py, sketch.py."""
import asyncio, os

from aiohttp import web
import folder_paths

from .base import CAST, CHAR, COST, PAL, SKETCH, routes
from .comfy_api import _node_names, _ref_size


def _char_info():
    """Слот «Персонаж»: supported — узлы на месте, ready — и лора скачана."""
    if CHAR is None:
        return {"supported": False, "ready": False}
    ok = CHAR.NODES <= _node_names()
    p = folder_paths.get_full_path("loras", CHAR.REID)
    return {"supported": ok, "ready": bool(ok and p and os.path.getsize(p) == CHAR.REID_SIZE), "duo": CAST is not None, "size_mb": round(CHAR.REID_SIZE / 1e6), "dl": CHAR.status()}


def _cost_info():
    """Слот «Костюм»: supported — узлы на месте, ready — и лора скачана."""
    if COST is None or CAST is None:
        return {"supported": False, "ready": False}
    p = folder_paths.get_full_path("loras", COST.LORA)
    ready = bool(p and os.path.getsize(p) == COST.LORA_SIZE)
    return {"supported": ready or COST.OPEN, "ready": ready, "size_mb": round(COST.LORA_SIZE / 1e6), "dl": COST.status()}


@routes.get("/krea/api/cost/status")
async def _cost_status(request):
    return web.json_response(_cost_info())


@routes.post("/krea/api/cost/download")
async def _cost_download(request):
    if COST is None:
        return web.json_response({"error": "нет costume.py — обнови студию"}, status=500)
    if COST.OPEN and not _cost_info()["ready"]:
        COST.download(folder_paths.get_folder_paths("loras")[0])
    return web.json_response(_cost_info())


@routes.post("/krea/api/cost/prepare")
async def _cost_prepare(request):
    """{image: имя во входной папке} -> костюм без головы (если нашлось лицо) и вся картинка."""
    o = await request.json()
    root = os.path.abspath(folder_paths.get_input_directory())
    p = os.path.abspath(os.path.join(root, str(o.get("image") or "")))
    if COST is None or CHAR is None or not p.startswith(root + os.sep) or not os.path.isfile(p):
        return web.json_response({"error": "картинка не нашлась"}, status=400)
    try:
        return web.json_response({"crops": await asyncio.get_running_loop().run_in_executor(None, COST.crops, p, root, CHAR._detect)})
    except Exception as e:
        return web.json_response({"error": f"не смогла открыть картинку: {e}"}, status=500)


def _sketch_info():
    """Слот «Набросок»: supported — работает, ready — скачана лора для рисунка линиями (без неё линии держатся хуже)."""
    if SKETCH is None or PAL is None:
        return {"supported": False, "ready": False}
    p = folder_paths.get_full_path("loras", SKETCH.LORA)
    ok = SKETCH.NODES <= _node_names() and p and os.path.getsize(p) == SKETCH.LORA_SIZE
    return {"supported": True, "ready": bool(ok), "size_mb": round(SKETCH.LORA_SIZE / 1e6), "dl": SKETCH.DL.status()}


@routes.get("/krea/api/sketch/status")
async def _sketch_status(request):
    return web.json_response(_sketch_info())


@routes.post("/krea/api/sketch/download")
async def _sketch_download(request):
    if not _sketch_info()["ready"]:
        SKETCH.DL.start(folder_paths.get_folder_paths("loras")[0])
    return web.json_response(_sketch_info())


@routes.post("/krea/api/sketch/look")
async def _sketch_look(request):
    """{image: имя во входной папке} -> {kind: lines|color, w, h}"""
    o = await request.json()
    try:
        sk = SKETCH.clean({"name": o.get("image")}, folder_paths.get_input_directory())
        w, h = _ref_size(sk["name"])
    except (ValueError, TypeError) as e:
        return web.json_response({"error": str(e)}, status=400)
    return web.json_response({"kind": sk["kind"], "w": w, "h": h})


@routes.get("/krea/api/char/status")
async def _char_status(request):
    return web.json_response(_char_info())


@routes.post("/krea/api/char/download")
async def _char_download(request):
    if CHAR is None:
        return web.json_response({"error": "нет character.py — обнови студию"}, status=500)
    if not _char_info()["ready"]:
        CHAR.download(folder_paths.get_folder_paths("loras")[0])
    return web.json_response(_char_info())


@routes.post("/krea/api/char/faces")
async def _char_faces(request):
    """{image: имя во входной папке} -> вырезанные лица (крупные первыми) и вся картинка последней."""
    o = await request.json()
    root = os.path.abspath(folder_paths.get_input_directory())
    p = os.path.abspath(os.path.join(root, str(o.get("image") or "")))
    if CHAR is None or not p.startswith(root + os.sep) or not os.path.isfile(p):
        return web.json_response({"error": "картинка не нашлась"}, status=400)
    try:
        if o.get("heads"):   # только где лица: точки «кто где» по рефу позы
            return web.json_response({"heads": await asyncio.get_running_loop().run_in_executor(None, CHAR.heads, p)})
        return web.json_response({"crops": await asyncio.get_running_loop().run_in_executor(None, CHAR.crops, p, root)})
    except Exception as e:
        return web.json_response({"error": f"не смогла открыть картинку: {e}"}, status=500)
