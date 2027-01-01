# -*- coding: utf-8 -*-
"""Разговор с ComfyUI: поставить заказ, списки моделей и лор, какие узлы стоят."""
import json, os

from aiohttp import web, ClientSession
import folder_paths
from server import PromptServer

from .base import CONTROL_LORAS


async def _post_prompt(graph, extra):
    srv = PromptServer.instance
    port = getattr(srv, "port", 8188) or 8188
    payload = {"prompt": graph, "client_id": extra.get("client_id") or "krea-studio",
               "extra_data": {"extra_pnginfo": {"krea_studio": extra.get("meta", {})}, "krea_studio": extra.get("tag", {})}}
    async with ClientSession() as s:
        async with s.post(f"http://127.0.0.1:{port}/prompt", json=payload) as r:
            data = await r.json(content_type=None)
            if r.status != 200:
                err = data.get("error", {}) if isinstance(data, dict) else {}
                nodes = data.get("node_errors", {}) if isinstance(data, dict) else {}
                msg = err.get("message") or "ComfyUI не принял заказ"
                for ne in nodes.values():
                    for e in ne.get("errors", []):
                        msg += f" — {e.get('details') or e.get('message')}"
                        break
                    break
                raise web.HTTPBadRequest(text=json.dumps({"error": msg}, ensure_ascii=False), content_type="application/json")
            return data["prompt_id"]


def _ref_size(name):
    try:
        from PIL import Image
        with Image.open(os.path.join(folder_paths.get_input_directory(), name)) as im:
            turned = im.getexif().get(274, 1) >= 5   # фото с телефона, лежащее на боку
            return (im.height, im.width) if turned else (im.width, im.height)
    except Exception:
        return None


def _models():
    try:
        return sorted(folder_paths.get_filename_list("diffusion_models"))
    except Exception:
        return []


def _loras():
    try:
        return sorted(l for l in folder_paths.get_filename_list("loras") if os.path.basename(l) not in CONTROL_LORAS)
    except Exception:
        return []


def _vram_mb():
    try:
        import comfy.model_management as mm
        return int(mm.get_total_memory(mm.get_torch_device()) / 2**20)
    except Exception:
        return 0


def _node_names():
    try:
        import nodes
        return set(nodes.NODE_CLASS_MAPPINGS)
    except Exception:
        return set()
