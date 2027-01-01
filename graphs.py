# -*- coding: utf-8 -*-
"""Схемы ComfyUI: рисование (draw_graph), «Довести» (finish_graph), «Промпт по картинке» (describe_graph).
Чистая сборка схемы: ни сети, ни файлов студии."""
import json, random

import folder_paths

from .base import CAST, CHAR, COST, DEPTH_LORA, FIN, NEG, PAL, POSE_LORA, SHOT, SKETCH, STYLE, TE, VAE, is_turbo


def _shade(char):
    """Герой с поправленным цветом волос (см. character.py, shade); сам заказ не меняем: в окне остаётся то, что написано."""
    if not char:
        return char
    out = dict(char, desc=CHAR.shade(char.get("desc") or ""))
    if char.get("two"):
        out["two"] = dict(char["two"], desc=CHAR.shade(char["two"].get("desc") or ""))
    return out


def _costume_end(g, nid, end, n, k):
    """Проход nid из n шагов: первые k ведёт лора костюма, остальные — модель без неё (end). Возвращает номер последнего узла."""
    if k >= n:
        return nid
    a, cut, tail = g[nid]["inputs"], nid + "c", nid + "e"
    g[cut] = {"class_type": "SplitSigmas", "inputs": {"sigmas": a["sigmas"], "step": k}}
    g[tail] = {"class_type": "SamplerCustom", "inputs": dict(a, add_noise=False, sigmas=[cut, 1], latent_image=[nid, 0]) | end}
    a["sigmas"] = [cut, 0]
    return tail


def draw_graph(o, seed, prefix):
    """o — настройки окна: model, loras[{name,weight,on}], prompt, w, h, steps, cfg,
    ref (имя во входной папке ComfyUI), control depth|pose|both, strength."""
    model = o["model"]
    ref = o.get("ref") or ""
    control = o.get("control") or "depth"
    strength = float(o.get("strength", 1.0))
    sk = o.get("sketch") if SKETCH and PAL else None
    shot = (o.get("shot") or "") if SHOT and not ref and not sk else ""   # с рефом позы и наброском кадрирование задают они
    zoom = bool(shot and PAL and CHAR and SHOT.two_pass(shot))
    fw, fh = o["w"], o["h"]
    if zoom and fw * fh > 1.6e6:   # крупный в 2K: первый проход — в половинном размере, второй — в полном
        o = dict(o, w=fw // 2, h=fh // 2)
    char = _shade(o.get("char")) if CHAR else None
    cost = o.get("cost") if COST and CAST else None
    if (char or cost) and ref:   # картинку героя и скелет одним проходом не подать: с персонажем позу держит глубина
        control = "depth"
    duo = bool(char and char.get("two") and CAST)
    lines = bool(sk and sk["kind"] == "lines" and sk.get("lora", 1) and is_turbo(model))   # рисунок линиями ведёт лора (sketch.py)
    big = bool(sk) and fw * fh > 1.1e6   # сначала 1K, потом дорисовка в 2K (реф линий больше 1 Мп узел ужимает, и он съезжает)
    if big:
        o = dict(o, w=fw // 2, h=fh // 2)
    use_pose = bool(ref) and control in ("pose", "both")
    use_depth = bool(ref) and control in ("depth", "both")
    apart = lines and bool(char or cost or use_pose)
    descs = [COST.wear(char["desc"], cost) if cost else char["desc"], char["two"]["desc"]] if duo else []
    # мужчина и женщина: сначала черновик без картинок, потом герои поверх него (см. cast.py, sides). С рефом и наброском кто где — уже решено
    left = CAST.sides(descs, char["points"]) if duo and PAL and not ref and not sk else ""
    if left and not zoom and fw * fh > 1.6e6:
        o = dict(o, w=fw // 2, h=fh // 2)
    g = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": model, "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": TE, "type": "krea2", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": VAE}},
        "7": {"class_type": "EmptyLatentImage", "inputs": {"width": o["w"], "height": o["h"], "batch_size": 1}},
    }
    m = m_lines = m_end = ["1", 0]
    if ref:
        g["20"] = {"class_type": "LoadImage", "inputs": {"image": ref}}
    if use_pose:
        pose_w = strength if control == "pose" else 0.8
        g["30"] = {"class_type": "Krea2OstrisEditModelPatch", "inputs": {"model": m, "kv_cache": True}}
        g["31"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["30", 0], "lora_name": POSE_LORA, "strength_model": pose_w}}
        m = ["31", 0]
    if cost:   # одежда: своя лора + картинка костюма (см. costume.py)
        g["38"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": m, "lora_name": COST.LORA, "strength_model": cost["strength"]}}
        m = ["38", 0]
        if not char:
            g["32"] = {"class_type": "KreaStudioCastModel", "inputs": {"model": m, "joint": COST.JOINT}}
            m = ["32", 0]
    if char:   # сходство: своя лора + картинка героя в промпте и в модели (см. character.py)
        g["32"] = ({"class_type": "KreaStudioCastModel", "inputs": {"model": m, "joint": bool(cost) and COST.JOINT}} if CAST else   # узел ostris глушит «Глубину», см. cast.py
                   {"class_type": "Krea2OstrisEditModelPatch", "inputs": {"model": m, "kv_cache": True}})
        g["33"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["32", 0], "lora_name": CHAR.REID, "strength_model": char["strength"]}}
        m = ["33", 0]
        if cost:
            g["42"] = {"class_type": "KreaStudioCastModel", "inputs": {"model": m_end, "joint": False}}
            g["43"] = {"class_type": "LoraLoaderModelOnly", "inputs": dict(g["33"]["inputs"], model=["42", 0])}
            m_end = ["43", 0]
    for i, l in enumerate(x for x in (o.get("loras") or []) if x.get("on", True) and x.get("name")):
        nid = str(400 + i)
        g[nid] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": m, "lora_name": l["name"], "strength_model": float(l.get("weight", 1.0))}}
        m = [nid, 0]
        if apart or left:   # место рефа одно: первые шаги его занимают линии, потом — герой, костюм или скелет
            g[str(450 + i)] = {"class_type": "LoraLoaderModelOnly", "inputs": dict(g[nid]["inputs"], model=m_lines)}
            m_lines = [str(450 + i), 0]
        if cost:   # лора костюма уводит кадр в фотографию и гасит свет: она ведёт первые шаги, дальше рисует та же модель без неё
            g[str(480 + i)] = {"class_type": "LoraLoaderModelOnly", "inputs": dict(g[nid]["inputs"], model=m_end)}
            m_end = [str(480 + i), 0]
    m_plain = m
    if use_depth:
        g["50"] = {"class_type": "DepthAnythingV2Preprocessor", "inputs": {"image": ["20", 0], "ckpt_name": "depth_anything_v2_vitl.pth", "resolution": 1024}}
        g["51"] = {"class_type": "Krea2ControlLoRALoader", "inputs": {"model": m, "lora_name": DEPTH_LORA, "strength": strength}}
        g["52"] = {"class_type": "Krea2ControlImageEncode", "inputs": {
            "control_image": ["50", 0], "vae": ["3", 0], "resize": "match_latent_size", "upscale_method": "lanczos",
            "crop": "center", "channel_mode": "grayscale", "normalize": "per_image_minmax", "invert": False,
            "batch_mode": "independent_images", "latent": ["7", 0]}}
        g["53"] = {"class_type": "Krea2ControlApply", "inputs": {"model": ["51", 0], "control_latent": ["52", 0]}}
        m = ["53", 0]
        if cost:
            g["54"] = {"class_type": "Krea2ControlLoRALoader", "inputs": dict(g["51"]["inputs"], model=m_end)}
            g["55"] = {"class_type": "Krea2ControlApply", "inputs": {"model": ["54", 0], "control_latent": ["52", 0]}}
            m_end = ["55", 0]
    neg = o.get("negative") or NEG
    pal, haze = (o.get("palette"), o.get("haze")) if PAL else (None, None)
    o = dict(o, prompt=STYLE.scene(o["prompt"], bool(PAL and (pal or o.get("light")))))
    if not is_turbo(model):   # RAW (52 шага) карту не «переваривает»: остаётся цветной туман. Там — только фраза
        pal = dict(pal, map=False, strength=max(0.3, pal["strength"])) if pal else None
        haze = dict(haze, map=False) if haze else None
    own = []
    if duo:
        text, own = CAST.texts(o["prompt"], descs, char["points"])
    else:
        text = CHAR.compose(o["prompt"], char) if char else o["prompt"]
        if cost:
            text = COST.compose(text, cost)
    tail = (STYLE.VN if o.get("vn") else "") + (PAL.compose("", pal, haze, o.get("light")) if PAL else "")
    if sk and sk["kind"] == "color":   # плоские пятна тянут к мультяшной заливке
        tail += SKETCH.finish_words(o["prompt"])
    text = SHOT.frame(text, shot, tail) if shot else text + tail
    end = {}   # чем заканчивать кадр с костюмом: слова те же, картинки костюма и волшебной фразы уже нет
    if cost:
        said_end = o["prompt"]
        if duo:
            said_end, own_end = CAST.texts(o["prompt"], [COST.wear(char["desc"], cost, lora=False), char["two"]["desc"]], char["points"])
        else:
            said_end = COST.compose(CHAR.compose(said_end, char) if char else said_end, cost, lora=False)
        said_end = SHOT.frame(said_end, shot, tail) if shot else said_end + tail
    if use_pose:
        g["21"] = {"class_type": "DWPreprocessor", "inputs": {
            "image": ["20", 0], "detect_hand": "enable", "detect_body": "enable", "detect_face": "enable",
            "resolution": 1024, "bbox_detector": "yolox_l.onnx",
            "pose_estimator": "dw-ll_ucoco_384_bs5.torchscript.pt", "scale_stick_for_xinsr_cn": "disable"}}
        g["22"] = {"class_type": "FluxKontextImageScale", "inputs": {"image": ["21", 0]}}
        g["5"] = {"class_type": "TextEncodeKrea2OstrisEdit", "inputs": {"clip": ["2", 0], "prompt": text, "vae": ["3", 0], "image1": ["22", 0]}}
        g["6"] = {"class_type": "TextEncodeKrea2OstrisEdit", "inputs": {"clip": ["2", 0], "prompt": neg, "vae": ["3", 0], "image1": ["22", 0]}}
        g["25"] = {"class_type": "FluxKontextMultiReferenceLatentMethod", "inputs": {"conditioning": ["5", 0], "reference_latents_method": "index_timestep_zero"}}
        g["26"] = {"class_type": "FluxKontextMultiReferenceLatentMethod", "inputs": {"conditioning": ["6", 0], "reference_latents_method": "index_timestep_zero"}}
        pos, ng = ["25", 0], ["26", 0]
    elif cost and not char:
        g["39"] = {"class_type": "LoadImage", "inputs": {"image": cost["name"]}}
        g["40"] = {"class_type": "ImageScaleToTotalPixels", "inputs": {"image": ["39", 0], "upscale_method": "area", "megapixels": COST.REF_MP, "resolution_steps": 16}}
        for n, t in (("25", text), ("26", neg)):
            g[n] = {"class_type": "KreaStudioCastText", "inputs": {"clip": ["2", 0], "vae": ["3", 0], "image1": ["40", 0], "text": t}}
        pos, ng = ["25", 0], ["26", 0]
        g["45"] = {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": said_end}}
        g["46"] = {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": neg}}
        end = {"model": m_end, "positive": ["45", 0], "negative": ["46", 0]}
    elif char:
        g["34"] = {"class_type": "LoadImage", "inputs": {"image": char["name"]}}
        g["35"] = {"class_type": "ImageScaleToTotalPixels", "inputs": {"image": ["34", 0], "upscale_method": "area", "megapixels": CHAR.REF_MP, "resolution_steps": 16}}
        if CAST:
            who = {"clip": ["2", 0], "vae": ["3", 0], "image1": ["35", 0]}
            if duo:
                g["36"] = {"class_type": "LoadImage", "inputs": {"image": char["two"]["name"]}}
                g["37"] = {"class_type": "ImageScaleToTotalPixels", "inputs": {"image": ["36", 0], "upscale_method": "area", "megapixels": CHAR.REF_MP, "resolution_steps": 16}}
                who.update(image2=["37", 0], own1=own[0], own2=own[1], points=json.dumps(char["points"]), apart=CAST.APART)
            if cost:   # вторая картинка первого героя
                g["39"] = {"class_type": "LoadImage", "inputs": {"image": cost["name"]}}
                g["40"] = {"class_type": "ImageScaleToTotalPixels", "inputs": {"image": ["39", 0], "upscale_method": "area", "megapixels": COST.REF_MP, "resolution_steps": 16}}
                who["wear1"] = ["40", 0]
            g["25"] = {"class_type": "KreaStudioCastText", "inputs": dict(who, text=text)}
            if cost:
                bare = {k: v for k, v in who.items() if k != "wear1"}
                g["45"] = {"class_type": "KreaStudioCastText", "inputs": dict(bare, text=said_end, **({"own1": own_end[0], "own2": own_end[1]} if duo else {}))}
                end = {"model": m_end, "positive": ["45", 0], "negative": ["45", 0]}
            if float(o["cfg"]) != 1:   # при CFG 1 негатив не считается вовсе
                g["26"] = {"class_type": "KreaStudioCastText", "inputs": dict(who, text=neg, **({"own1": neg, "own2": neg} if duo else {}))}
        for a, b, t in () if CAST else (("5", "25", text), ("6", "26", neg)):
            g[a] = {"class_type": "TextEncodeKrea2OstrisEdit", "inputs": {"clip": ["2", 0], "prompt": t, "vae": ["3", 0], "image1": ["35", 0]}}
            g[b] = {"class_type": "FluxKontextMultiReferenceLatentMethod", "inputs": {"conditioning": [a, 0], "reference_latents_method": "index_timestep_zero"}}
        pos, ng = ["25", 0], ["26" if "26" in g else "25", 0]
    else:
        g["5"] = {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": text}}
        g["6"] = {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": neg}}
        pos, ng = ["5", 0], ["6", 0]
    if sk and not lines:   # начинаем с самого наброска, от палитры и дымки остаются слова
        base = PAL.paint(pal, o["w"], o["h"], seed, haze) if sk["kind"] == "lines" and (pal or haze) else None
        start = (SKETCH.save(folder_paths.get_input_directory(), sk, o["w"], o["h"], "start", base), SKETCH.sigma(sk, bool(char or cost)))
    else:
        pal_m, haze_m = (x if x and x.get("map", True) else None for x in (pal, haze))
        # палитра и дымка: начинаем с шума, сквозь который просвечивает карта цвета (см. palette.py)
        start = (PAL.save_map(pal_m, o["w"], o["h"], seed, folder_paths.get_input_directory(), haze_m), PAL.sigma0(pal_m, haze_m)) if pal_m or haze_m else None
    g["8"] = {"class_type": "KSampler", "inputs": {
        "model": m, "positive": pos, "negative": ng, "latent_image": ["7", 0], "seed": seed,
        "steps": int(o["steps"]), "cfg": float(o["cfg"]), "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}}
    if start or lines or end:
        if start:
            g["60"] = {"class_type": "LoadImage", "inputs": {"image": start[0]}}
            g["61"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["60", 0], "vae": ["3", 0]}}
        g["62"] = {"class_type": "ManualSigmas", "inputs": {"sigmas": PAL.sigmas(start[1] if start else 1.0, int(o["steps"]))}}
        g["63"] = {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}}
        g["8"] = {"class_type": "SamplerCustom", "inputs": {
            "model": m, "add_noise": True, "noise_seed": seed, "cfg": float(o["cfg"]), "positive": pos, "negative": ng,
            "sampler": ["63", 0], "sigmas": ["62", 0], "latent_image": ["61" if start else "7", 0]}}
    if lines:
        # первые шаги ведёт лора линий, дальше та же модель без неё
        g["80"] = {"class_type": "LoadImage", "inputs": {"image": SKETCH.save(folder_paths.get_input_directory(), sk, o["w"], o["h"], "ref")}}
        g["81"] = {"class_type": "Krea2OstrisEditModelPatch", "inputs": {"model": m_lines if apart else m_plain, "kv_cache": True}}
        g["82"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["81", 0], "lora_name": SKETCH.LORA, "strength_model": float(sk.get("lora", 1))}}
        # пока ведут линии, внешность не описываем: от «the main character is…» Krea берёт героиню крупнее, чем на наброске
        said = text
        if (char or cost) and not duo:
            said = (COST.compose(o["prompt"], cost, lora=False) if cost else o["prompt"]) + tail
        for a, b, t in (("83", "85", said), ("84", "86", neg)):
            g[a] = {"class_type": "TextEncodeKrea2OstrisEdit", "inputs": {"clip": ["2", 0], "prompt": t, "vae": ["3", 0], "image1": ["80", 0]}}
            g[b] = {"class_type": "FluxKontextMultiReferenceLatentMethod", "inputs": {"conditioning": [a, 0], "reference_latents_method": "index_timestep_zero"}}
        n = int(o["steps"])
        more = 1 if cost else 0   # картинка костюма тянет кадр на себя (героиня крупнее, чем на наброске): линии ведут на шаг дольше
        k = min(SKETCH.lead(sk, n) + more, max(1, n // 2 + more) if apart else n)
        g["8"]["inputs"].update(model=["82", 0], positive=["85", 0], negative=["86", 0])
        if k < n:
            g["87"] = {"class_type": "SplitSigmas", "inputs": {"sigmas": ["62", 0], "step": k}}
            g["8"]["inputs"]["sigmas"] = ["87", 0]
            g["88"] = dict(g["8"], inputs=dict(g["8"]["inputs"], model=m, positive=pos, negative=ng, add_noise=False, sigmas=["87", 1], latent_image=["8", 0]))
    if left:
        said = CAST.draft(o["prompt"], descs)
        said = SHOT.frame(said, shot, tail) if shot else said + tail
        g["100"] = {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": said}}
        g["101"] = {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": neg}}
        g["8"]["inputs"].update(model=m_lines, positive=["100", 0], negative=["101", 0])
    n = int(o["steps"])
    last = "88" if "88" in g else "8"
    if end and not left:   # после линий костюму остаётся меньше шагов, но хотя бы половина из них — его
        last = _costume_end(g, last, end, n - k, max(1, (n - k + 1) // 2)) if last == "88" else _costume_end(g, last, end, n, COST.lead(n))
    g["9"] = {"class_type": "VAEDecode", "inputs": {"samples": [last, 0], "vae": ["3", 0]}}
    if big:
        g["90"] = {"class_type": "ImageScale", "inputs": {"image": ["9", 0], "upscale_method": "lanczos", "width": fw, "height": fh, "crop": "disabled"}}
        g["91"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["90", 0], "vae": ["3", 0]}}
        g["92"] = {"class_type": "ManualSigmas", "inputs": {"sigmas": PAL.sigmas(float(sk.get("refine", 0.6)), max(4, round(int(o["steps"]) * 0.6)))}}
        g["93"] = {"class_type": "SamplerCustom", "inputs": {
            "model": m_plain, "add_noise": True, "noise_seed": seed + 1, "cfg": float(o["cfg"]), "positive": pos, "negative": ng,
            "sampler": ["63", 0], "sigmas": ["92", 0], "latent_image": ["91", 0]}}
        if end:   # одежда уже нарисована: дорисовка без лоры костюма
            g["93"]["inputs"].update(end)
        g["94"] = {"class_type": "VAEDecode", "inputs": {"samples": ["93", 0], "vae": ["3", 0]}}
    seen = ["9", 0]
    if left:
        g["110"] = {"class_type": "TextGenerate", "inputs": {"clip": ["2", 0], "prompt": CAST.SIDE_ASK, "image": seen, "max_length": 20, "sampling_mode": "off"}}
        g["102"] = {"class_type": "KreaStudioCastSide", "inputs": {"image": seen, "left": left, "says": ["110", 0]}}
        seen = ["102", 0]
    if left and not zoom:
        if o["w"] != fw:
            g["103"] = {"class_type": "ImageScale", "inputs": {"image": seen, "upscale_method": "lanczos", "width": fw, "height": fh, "crop": "disabled"}}
            seen = ["103", 0]
        sg = CAST.SIGMA_CLOSE if char.get("duo") == "close" else CAST.SIGMA
        g["104"] = {"class_type": "KreaStudioCastSeat", "inputs": {"cond": pos, "image": seen}}
        g["105"] = {"class_type": "VAEEncode", "inputs": {"pixels": seen, "vae": ["3", 0]}}
        g["106"] = {"class_type": "ManualSigmas", "inputs": {"sigmas": PAL.sigmas(sg, max(4, round(int(o["steps"]) * sg)))}}
        g["107"] = {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}}
        g["108"] = {"class_type": "SamplerCustom", "inputs": {
            "model": m, "add_noise": True, "noise_seed": seed + 1, "cfg": float(o["cfg"]), "positive": ["104", 0], "negative": ng,
            "sampler": ["107", 0], "sigmas": ["106", 0], "latent_image": ["105", 0]}}
        last = "108"
        if end:
            g["112"] = {"class_type": "KreaStudioCastSeat", "inputs": {"cond": end["positive"], "image": seen}}
            n = max(4, round(int(o["steps"]) * sg))
            last = _costume_end(g, last, dict(end, positive=["112", 0]), n, COST.lead(n))
        g["109"] = {"class_type": "VAEDecode", "inputs": {"samples": [last, 0], "vae": ["3", 0]}}
    if zoom:
        # по пояс и ближе: вырезаем кадр от найденных лиц, увеличиваем и дорисовываем (см. shot.py)
        g["70"] = {"class_type": "KreaStudioShotCrop", "inputs": {"image": seen, "shot": shot}}
        g["71"] = {"class_type": "ImageScale", "inputs": {"image": ["70", 0], "upscale_method": "lanczos", "width": fw, "height": fh, "crop": "disabled"}}
        g["72"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["71", 0], "vae": ["3", 0]}}
        if duo:   # кадр сдвинулся: чья где половина — по лицам на вырезке
            g["78"] = {"class_type": "KreaStudioCastSeat", "inputs": {"cond": pos, "image": ["71", 0]}}
            pos = ["78", 0]
            if end:
                g["79"] = {"class_type": "KreaStudioCastSeat", "inputs": {"cond": end["positive"], "image": ["71", 0]}}
                end = dict(end, positive=["79", 0])
        g["73"] = {"class_type": "ManualSigmas", "inputs": {"sigmas": PAL.sigmas(SHOT.ZOOM_SIGMA, max(4, round(int(o["steps"]) * 0.75)))}}
        g["74"] = {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}}
        g["75"] = {"class_type": "SamplerCustom", "inputs": {
            "model": m, "add_noise": True, "noise_seed": seed + 1, "cfg": float(o["cfg"]), "positive": pos, "negative": ng,
            "sampler": ["74", 0], "sigmas": ["73", 0], "latent_image": ["72", 0]}}
        last = "75"
        if end:   # платье на вырезке уже есть: лоре хватает одного шага, чтобы поправить крой
            last = _costume_end(g, last, end, max(4, round(int(o["steps"]) * 0.75)), 1)
        g["76"] = {"class_type": "VAEDecode", "inputs": {"samples": [last, 0], "vae": ["3", 0]}}
        g["77"] = {"class_type": "KreaStudioShotPick", "inputs": {"image": seen, "crop": ["70", 0], "always": bool(left) or o["w"] != fw, "refined": ["76", 0]}}
    g["10"] = {"class_type": "SaveImage", "inputs": {"images": ["94" if big else "77" if zoom else "109" if left else "9", 0], "filename_prefix": prefix}}
    return g


def finish_graph(o, image, passes, sigma, seed, prefix):
    """«Довести» (finish.py). o — настройки черновика из его PNG: model, loras, prompt, cfg, свет, палитра, персонаж."""
    g = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": o["model"], "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": TE, "type": "krea2", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": VAE}},
        "4": {"class_type": "LoadImage", "inputs": {"image": image}},
    }
    m = ["1", 0]
    for i, l in enumerate(o["loras"]):
        g[str(400 + i)] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": m, "lora_name": l["name"], "strength_model": float(l.get("weight", 1.0))}}
        m = [str(400 + i), 0]
    # слова плана («в рост», «крупный») не берём: 4K рисуется кусками, и в каждом куске появился бы свой человечек
    o = dict(o, prompt=STYLE.scene(o["prompt"], bool(o.get("palette") or o.get("light"))))
    char = _shade(o.get("char")) if CHAR else o.get("char")
    # двое героев: внешность уже на картинке, а одно описание на весь кадр сделало бы лица одинаковыми
    text = CHAR.compose(o["prompt"], char) if CHAR and char and not char.get("two") else o["prompt"]
    if COST and o.get("cost") and not (char and char.get("two")):
        text = COST.compose(text, o["cost"], lora=False)
    text = PAL.compose(text + (STYLE.VN if o.get("vn") else ""), o.get("palette"), o.get("haze"), o.get("light")) + FIN.SUFFIX
    g["5"] = {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": text}}
    g["6"] = {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": NEG}}
    out = FIN.add_passes(g, m, ["5", 0], ["6", 0], ["3", 0], ["4", 0], passes, sigma, seed, o["cfg"], PAL.sigmas, o["steps"])
    g["10"] = {"class_type": "SaveImage", "inputs": {"images": out, "filename_prefix": prefix}}
    return g


# второй заход, если модель промолчала: с выборкой (как «живой» ответ), другой сид каждый раз
SAMPLE = {"sampling_mode": "on", "sampling_mode.temperature": 0.7, "sampling_mode.top_k": 64, "sampling_mode.top_p": 0.95,
          "sampling_mode.min_p": 0.05, "sampling_mode.repetition_penalty": 1.05}


# Запасные попытки, когда модель молчит (сразу ставит «конец ответа» — так было на Vera.jpg):
# нейтральная просьба без слов про наготу, начало ответа уже вписано за модель (молча закончить
# она не может), другой масштаб картинки и случайная выборка слов.
RETRY_ASK = ("Describe this picture as a prompt for an image generator: 3 to 6 plain English sentences "
             "about the person or people, their clothing, pose, the place, the light and the mood. "
             "Do not mention the art style. Output only the prompt.")
RETRIES = [  # (просьба, начало ответа, мегапиксели)
    (RETRY_ASK, "A", 0.6),
    ("Describe this image in detail in plain English.", "This picture shows", 0.35),
]
RAW_TEMPLATE = ("<|im_start|>user\n<|vision_start|><|image_pad|><|vision_end|>{ask}<|im_end|>\n"
                "<|im_start|>assistant\n<think>\n\n</think>\n\n{prefix}")


def describe_graph(image_name, ask=None, sample=False, attempt=0, face=False, costume=False):
    """Описать картинку текстовым кодировщиком самой Креи (Qwen3-VL 4B) — он и так в памяти.
    attempt 0 — обычная просьба; 1..len(RETRIES) — запасные (см. RETRIES). Возвращает (граф, начало ответа)."""
    mp, prefix = 0.6, ""
    if attempt > 0:
        ask_r, prefix, mp = RETRIES[min(attempt, len(RETRIES)) - 1]
        # текст, начинающийся с <|im_start|>, кодировщик берёт как есть (свой шаблон не накладывает)
        ask = RAW_TEMPLATE.format(ask=ask_r, prefix=prefix)
        sample = True
    if face:   # внешность героя: та же просьба на всех попытках, начало ответа вписано сразу
        prefix = "A"
        ask = RAW_TEMPLATE.format(ask=CHAR.FACE_ASK, prefix=prefix)
    if costume:
        prefix = "A"
        ask = RAW_TEMPLATE.format(ask=COST.COST_ASK, prefix=prefix)
    if not ask:   # начало ответа вписано за модель: иначе на тёмных кадрах она сразу пишет «The light:», без сцены
        prefix = "A"
        ask = RAW_TEMPLATE.format(ask=STYLE.ASK, prefix=prefix)
    g = {
        "1": {"class_type": "CLIPLoader", "inputs": {"clip_name": TE, "type": "krea2", "device": "default"}},
        "2": {"class_type": "LoadImage", "inputs": {"image": image_name}},
        "3": {"class_type": "ImageScaleToTotalPixels", "inputs": {"image": ["2", 0], "upscale_method": "area", "megapixels": mp, "resolution_steps": 1}},
        "4": {"class_type": "TextGenerate", "inputs": dict({"clip": ["1", 0], "prompt": ask, "image": ["3", 0],
                                                         "max_length": 400, "sampling_mode": "off"}, **(SAMPLE if sample else {}))},
        "5": {"class_type": "PreviewAny", "inputs": {"source": ["4", 0]}},
    }
    if sample:
        g["4"]["inputs"]["sampling_mode.seed"] = random.randint(1, 2**31 - 1)
    return g, prefix
