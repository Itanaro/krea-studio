# -*- coding: utf-8 -*-
"""Заказы: /krea/api/queue проверяет настройки окна, собирает схемы и ставит их в очередь ComfyUI."""
import datetime, json, os, random, re, uuid

from aiohttp import web
import folder_paths

from .base import (
    CHAR, COST, FIN, OUT_SUB, PAL, SHOT, SKETCH, _bad, _lora_tag, is_turbo, model_defaults, routes, size_for)
from .graphs import RETRIES, describe_graph, draw_graph, finish_graph
from .comfy_api import _loras, _models, _post_prompt, _ref_size
from .slots import _char_info, _cost_info, _sketch_info
from .presets import _fp8_twin
from .gallery import _out_path, _png_meta


@routes.post("/krea/api/queue")
async def _queue(request):
    """{kind: draw|describe|finish, client_id, ...}
    finish: subfolder, filename, size, strength — «Довести» (см. _queue_finish).
    draw: model, loras, prompt, format, quality(1k|2k), count, seed(None=случайный), steps, cfg,
          ref, control, strength, palette, haze и light {см. palette.py}, shot {см. shot.py}, char {name, strength, desc, two {name, desc}, points} (см. character.py, cast.py), cost {name, strength, desc} (см. costume.py), sketch {name, kind, free} (см. sketch.py), compare {lora, weights[]} — сравнение лоры по весам (один сид).
    batch {group, index, total, from} — ящик заказов (Claude) ставит картинки по одной, чтобы не занимать всю очередь: так они лягут в одну пачку.
    describe: image."""
    o = await request.json()
    cid = o.get("client_id") or "krea-studio"
    if o.get("kind") == "describe":
        img = o.get("image") or ""
        if not img:
            raise web.HTTPBadRequest(text='{"error":"нет картинки"}', content_type="application/json")
        try:
            attempt = max(0, int(o.get("attempt") or 0))
        except (TypeError, ValueError):
            attempt = 0
        face = bool(o.get("face")) and CHAR is not None
        g, prefix = describe_graph(img, o.get("ask"), bool(o.get("sample")), attempt, face, bool(o.get("costume")) and COST is not None)
        pid = await _post_prompt(g, {"client_id": cid, "tag": {"kind": "describe"}})
        return web.json_response({"ids": [pid], "prefix": prefix, "attempts": len(RETRIES)})

    if o.get("kind") == "finish":
        return await _queue_finish(o, cid)

    prompt = (o.get("prompt") or "").strip()
    if not prompt:
        raise web.HTTPBadRequest(text='{"error":"Пустой промпт"}', content_type="application/json")
    model = o.get("model") or ""
    if model not in _models():
        raise web.HTTPBadRequest(text=json.dumps({"error": f"Модель не найдена: {model}"}, ensure_ascii=False), content_type="application/json")
    ref = o.get("ref") or ""
    if ref and not is_turbo(model):
        raise web.HTTPBadRequest(text=json.dumps({"error": "По рефу рисует только Turbo-модель (VisualNOVA)."}, ensure_ascii=False), content_type="application/json")
    char = None
    if CHAR and o.get("char"):
        try:
            char = CHAR.clean(o["char"], folder_paths.get_input_directory())
            if char and not is_turbo(model):
                raise ValueError("«Персонаж» работает только с Turbo-моделью (VisualNOVA)")
            if char and not _char_info()["ready"]:
                raise ValueError("Для «Персонажа» не хватает лоры сходства: скачай её кнопкой в слоте или выключи слот")
        except ValueError as e:
            raise web.HTTPBadRequest(text=json.dumps({"error": str(e)}, ensure_ascii=False), content_type="application/json")
    cost = None
    if COST and o.get("cost"):
        try:
            cost = COST.clean(o["cost"], folder_paths.get_input_directory())
            if cost and not is_turbo(model):
                raise ValueError("«Костюм» работает только с Turbo-моделью (VisualNOVA)")
            if cost and not _cost_info()["ready"]:
                raise ValueError("Для «Костюма» не хватает лоры переодевания: скачай её кнопкой в слоте или выключи слот")
        except ValueError as e:
            raise web.HTTPBadRequest(text=json.dumps({"error": str(e)}, ensure_ascii=False), content_type="application/json")
    sketch = None
    if SKETCH and PAL and o.get("sketch"):
        try:
            sketch = SKETCH.clean(o["sketch"], folder_paths.get_input_directory())
        except ValueError as e:
            raise web.HTTPBadRequest(text=json.dumps({"error": str(e)}, ensure_ascii=False), content_type="application/json")
        if sketch and not _sketch_info()["ready"]:
            sketch["lora"] = 0
    like = sketch["name"] if sketch else ref
    w, h, fmt = size_for(o.get("format") or "3:4", o.get("quality") or "2k", _ref_size(like) if like else None)
    d_steps, d_cfg = model_defaults(model, bool(ref))
    base = dict(o, prompt=prompt, w=w, h=h, format=fmt, char=char, cost=cost, sketch=sketch,
                palette=PAL.clean(o.get("palette")) if PAL else None, light=o.get("light") if PAL and o.get("light") in PAL.LIGHTS else None,
                shot=o.get("shot") if SHOT and o.get("shot") in SHOT.SHOTS and not ref and not sketch else None,
                haze=PAL.clean_haze(o.get("haze")) if PAL else None, vn=o.get("vn") is not False,
                steps=int(o.get("steps") or d_steps), cfg=float(o.get("cfg") or d_cfg))
    day = datetime.datetime.now().strftime("%Y-%m-%d")
    batch = _batch(o)
    group = batch.get("group") or uuid.uuid4().hex[:8]
    prefix = f"{OUT_SUB}/{day}/{datetime.datetime.now().strftime('%H%M%S')}_{group}"
    seed0 = o.get("seed")
    try:
        seed0 = int(seed0) if seed0 not in (None, "", "random") else None
    except Exception:
        seed0 = None

    jobs = []   # (настройки, сид, подпись)
    cmp_ = o.get("compare") or {}
    cmp_loras = list(dict.fromkeys(l for l in (cmp_.get("loras") or [cmp_.get("lora")]) if l))[:4]
    cols = 0
    if cmp_loras and cmp_.get("weights"):
        seeds = [seed0 if seed0 is not None else random.randint(1, 2**31 - 1)]
        for extra in range(1, max(1, min(4, int(cmp_.get("seeds") or 1)))):
            seeds.append(random.randint(1, 2**31 - 1))
        weights = [float(x) for x in cmp_["weights"]][:10]
        cols = len(weights)
        # ряды: сид × лора, столбцы: веса. Остальные лоры из списка слева остаются как есть.
        for sd in seeds:
            for cl in cmp_loras:
                for wgt in weights:
                    loras = [dict(l) for l in (base.get("loras") or []) if l.get("name") != cl]
                    if wgt > 0:
                        loras.append({"name": cl, "weight": wgt, "on": True})
                    jobs.append((dict(base, loras=loras), sd, f"{_lora_tag(cl)} {wgt:g}"))
    else:
        n = max(1, min(16, int(o.get("count") or 4)))
        for i in range(n):
            sd = seed0 + i if seed0 is not None else random.randint(1, 2**31 - 1)
            jobs.append((base, sd, ""))

    if len(jobs) > 80:
        raise web.HTTPBadRequest(text=json.dumps({"error": f"Слишком много картинок за раз ({len(jobs)}), можно до 80 — убери вес, лору или сид."}, ensure_ascii=False), content_type="application/json")
    ids, seeds = [], []
    for i, (st, sd, label) in enumerate(jobs):
        seeds.append(sd)
        meta = {k: st.get(k) for k in ("prompt", "model", "loras", "format", "quality", "w", "h", "steps", "cfg",
                                        "ref", "control", "strength", "preset", "palette", "haze", "light", "shot", "char", "cost", "sketch", "vn")}
        if st.get("sketch"):   # без служебных пометок: «Ещё раз» решит заново, есть ли лора линий
            meta["sketch"] = {k: st["sketch"][k] for k in ("name", "kind", "free")}
        meta.update(seed=sd, group=group, index=i + batch.get("index", 0), label=label, compare=bool(label), cols=cols or None)
        tag = {"kind": "draw", "group": group, "index": i + batch.get("index", 0), "total": batch.get("total") or len(jobs), "label": label,
               "prompt": st["prompt"][:120], "seed": sd}
        if batch.get("from"):
            meta["from"] = tag["from"] = batch["from"]
        ids.append(await _post_prompt(draw_graph(st, sd, prefix), {"client_id": cid, "meta": meta, "tag": tag}))
    return web.json_response({"ids": ids, "seeds": seeds, "labels": [j[2] for j in jobs], "cols": cols,
                              "group": group, "w": w, "h": h, "format": fmt})


def _batch(o):
    """batch из заказа -> проверенный словарь (пустой, если заказ из окна)."""
    b = o.get("batch")
    if not isinstance(b, dict):
        return {}
    out = {"from": str(b.get("from") or "")[:60]}
    if re.fullmatch(r"[0-9a-f]{8}", str(b.get("group") or "")):
        out["group"] = b["group"]
        for k in ("index", "total"):
            try:
                out[k] = max(0, min(80, int(b.get(k) or 0)))
            except (TypeError, ValueError):
                out[k] = 0
    return out


async def _queue_finish(o, cid):
    """{kind: finish, subfolder, filename, size: 2k|4k, strength: soft|mid|bold} — всё остальное из самого PNG."""
    if not (FIN and PAL):
        raise _bad("нет finish.py — обнови студию")
    src = _out_path(o.get("subfolder"), o.get("filename") or "")
    root = os.path.abspath(folder_paths.get_output_directory())
    if not src.startswith(os.path.join(root, OUT_SUB) + os.sep) or not os.path.isfile(src):
        raise _bad("Черновик не нашёлся на диске")
    from PIL import Image
    with Image.open(src) as im:
        w, h = im.size
    size = o.get("size") if o.get("size") in FIN.LONG else "2k"
    strength = o.get("strength") if o.get("strength") in FIN.STRENGTH else "mid"
    passes = FIN.plan(w, h, size)
    if not passes:
        raise _bad(f"Картинка уже {w}×{h}, увеличивать до {size.upper()} нечего")
    meta = _png_meta(src)
    models, have = _models(), set(_loras())
    model = meta.get("model") or ""
    if model not in models or not is_turbo(model):   # RAW доводит Turbo: на 4K медленная ушла бы на полчаса
        turbo = [m for m in models if is_turbo(m)]
        model = next((m for m in turbo if m == _fp8_twin(model)), turbo[0] if turbo else "")
    if not model:
        raise _bad("Для «Довести» нужна Turbo-модель (VisualNOVA)")
    loras = [l for l in meta.get("loras") or [] if l.get("name") in have and l.get("on", True)]
    st = dict(meta, model=model, loras=loras, prompt=(meta.get("prompt") or "").strip() or "A finished detailed illustration.",
              cfg=1.0, steps=FIN.STEPS)
    batch = _batch(o)
    seed, group = random.randint(1, 2**31 - 1), batch.get("group") or uuid.uuid4().hex[:8]
    now = datetime.datetime.now()
    fw, fh = passes[-1][:2]
    rel = os.path.relpath(src, root).replace("\\", "/")
    fin = {"size": size, "strength": strength, "from": {"subfolder": os.path.dirname(rel), "filename": os.path.basename(rel)}}
    keep = ("prompt", "model", "loras", "format", "quality", "ref", "control", "strength", "preset", "palette", "haze", "light", "shot", "char", "cost", "sketch", "vn")
    # quality и format — как у черновика: «Ещё 4 таких» рисует снова черновики
    out = dict({k: meta.get(k) for k in keep}, model=model, loras=loras, w=fw, h=fh, steps=FIN.STEPS, cfg=1.0, seed=meta.get("seed"),
               group=group, index=batch.get("index", 0), label="", compare=False, finish=fin)
    tag = {"kind": "finish", "group": group, "index": batch.get("index", 0), "total": batch.get("total") or 1, "label": "довести до " + size.upper(), "prompt": st["prompt"][:120], "seed": seed}
    if batch.get("from"):
        out["from"] = tag["from"] = batch["from"]
    g = finish_graph(st, rel + " [output]", passes, FIN.STRENGTH[strength], seed, f"{OUT_SUB}/{now:%Y-%m-%d}/{now:%H%M%S}_{group}")
    pid = await _post_prompt(g, {"client_id": cid, "meta": out, "tag": tag})
    return web.json_response({"ids": [pid], "meta": out})
