# -*- coding: utf-8 -*-
"""Кнопка «Сделать быструю копию»: запуск fp8.py отдельным процессом и его состояние."""
import asyncio, os, subprocess, sys, time

from aiohttp import web
import folder_paths

from .base import DATA, FP8, HERE, NOWIN, _read_json, _write_json, routes
from .comfy_api import _models
from .presets import _fp8_twin


_fp8_cache = {}


async def _fp8_info(models):
    """{модель: {"size_gb", "can": можно сделать быструю копию, "twin": имя копии, если уже есть}}"""
    if FP8 is None:
        return {}

    def work():
        out = {}
        for m in models:
            try:
                p = folder_paths.get_full_path("diffusion_models", m)
                st = os.stat(p)
                key = (p, st.st_size, st.st_mtime)
                if key not in _fp8_cache:
                    _fp8_cache[key] = FP8.can_convert(p)
                twin = _fp8_twin(m)
                out[m] = {"size_gb": round(st.st_size / 2**30, 1), "can": _fp8_cache[key],
                          "twin": twin if twin in models else ""}
            except Exception:
                pass
        return out
    return await asyncio.get_running_loop().run_in_executor(None, work)


FP8_STATUS = os.path.join(DATA, "fp8-status.json")
_fp8_proc = {"p": None}


@routes.post("/krea/api/fp8/start")
async def _fp8_start(request):
    if FP8 is None:
        return web.json_response({"ok": False, "error": "нет fp8.py — обнови студию"}, status=500)
    if _fp8_proc["p"] is not None and _fp8_proc["p"].poll() is None:
        return web.json_response({"ok": False, "error": "уже делаю копию"}, status=409)
    o = await request.json()
    model = o.get("model") or ""
    if model not in _models():
        return web.json_response({"ok": False, "error": "модель не найдена"}, status=400)
    src = folder_paths.get_full_path("diffusion_models", model)
    dst = FP8.fp8_name(src)
    if os.path.exists(dst):
        return web.json_response({"ok": False, "error": "быстрая копия уже есть"}, status=409)
    os.makedirs(DATA, exist_ok=True)
    # отдельный процесс с пониженным приоритетом: окно и рисование не тормозят
    flags = (0x00004000 | NOWIN) if os.name == "nt" else 0   # BELOW_NORMAL_PRIORITY_CLASS
    _fp8_proc["p"] = subprocess.Popen([sys.executable, "-s", os.path.join(HERE, "fp8.py"), src, dst, FP8_STATUS],
                                      creationflags=flags, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _write_json(FP8_STATUS, {"state": "work", "pct": 0, "left": 0, "src": model, "time": time.time()})
    return web.json_response({"ok": True})


@routes.get("/krea/api/fp8/status")
async def _fp8_status(request):
    st = _read_json(FP8_STATUS, {})
    p = _fp8_proc["p"]
    if st.get("state") == "work" and (p is None or p.poll() is not None) and time.time() - st.get("time", 0) > 30:
        st = {"state": "error", "error": "копия прервалась (Krea перезапускалась?) — нажми ещё раз"}
    return web.json_response(st)
