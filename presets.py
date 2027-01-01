# -*- coding: utf-8 -*-
"""Пресеты, последние настройки окна, библиотека промптов."""
import re, time, uuid

from aiohttp import web

from .base import DEFAULT_PRESETS, NO_CACHE, PRESETS, PROMPTS, SETTINGS, _read_json, _write_json, routes
from .comfy_api import _loras, _models


@routes.get("/krea/api/presets")
async def _presets_get(request):
    mine = _read_json(PRESETS, [])
    return web.json_response(_builtin_presets() + [p for p in mine if not p.get("builtin")])


def _builtin_presets():
    """Встроенные пресеты — только те, чья модель есть на диске; лоры, которых нет, выкидываем
    (у коллег может не быть VisualNOVA, Albron или RAW). Пресет «X + лора» без этой лоры не показываем —
    он совпал бы с «X чистая». Если на диске нет ни одной нужной модели — отдаём все как есть."""
    models, loras = set(_models()), set(_loras())
    out = []
    for p in DEFAULT_PRESETS:
        have = [l for l in p.get("loras", []) if l["name"] in loras]
        if p.get("loras") and len(have) < len(p["loras"]):
            continue
        fast = _fp8_twin(p["model"])
        if fast in models:   # быстрая копия fp8 — первой
            out.append(dict(p, id=p["id"] + "-fp8", model=fast, name=p["name"] + " ⚡ fp8"))
        if p["model"] in models:
            out.append(p)
    return out or DEFAULT_PRESETS


def _fp8_twin(model):
    """visualnova_krea2_turbo_bf16.safetensors -> visualnova_krea2_turbo_fp8_scaled.safetensors (папка та же)"""
    if not model or "fp8" in model.lower():
        return ""
    stem = re.sub(r"\.safetensors$", "", model, flags=re.I)
    stem = re.sub(r"_(bf16|fp16|fp32)$", "", stem, flags=re.I)
    return stem + "_fp8_scaled.safetensors"


@routes.post("/krea/api/presets")
async def _presets_set(request):
    data = await request.json()
    mine = [p for p in (data if isinstance(data, list) else []) if not p.get("builtin")]
    _write_json(PRESETS, mine)
    return web.json_response({"ok": True, "count": len(mine)})


@routes.get("/krea/api/settings")
async def _settings_get(request):
    return web.json_response(_read_json(SETTINGS, {}))


@routes.post("/krea/api/settings")
async def _settings_set(request):
    _write_json(SETTINGS, await request.json())
    return web.json_response({"ok": True})


@routes.get("/krea/api/prompts")
async def _prompts_get(request):
    return web.json_response(_read_json(PROMPTS, []), headers=NO_CACHE)


@routes.post("/krea/api/prompts")
async def _prompts_set(request):
    data = await request.json()
    items = [{"id": str(x.get("id") or uuid.uuid4().hex[:8]), "name": str(x.get("name") or "")[:120],
              "text": str(x.get("text") or ""), "t": x.get("t") or int(time.time())}
             for x in (data if isinstance(data, list) else []) if isinstance(x, dict) and x.get("text")]
    _write_json(PROMPTS, items)
    return web.json_response({"ok": True, "count": len(items)})
