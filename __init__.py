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
import asyncio, json, os, random, re, subprocess, sys, time, datetime, uuid

from aiohttp import web, ClientSession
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
WEB = os.path.join(HERE, "web")
# D:\ComfyUI  (base_path = D:\ComfyUI\ComfyUI_windows_portable\ComfyUI)
HOME = os.path.dirname(os.path.dirname(os.path.abspath(folder_paths.base_path)))
DATA = os.path.join(HOME, "krea-studio")
PRESETS = os.path.join(DATA, "presets.json")
SETTINGS = os.path.join(DATA, "settings.json")
PROMPTS = os.path.join(DATA, "prompts.json")   # библиотека промптов
OUT_SUB = "krea_studio"
NOWIN = 0x08000000 if os.name == "nt" else 0
REPO = "Itanaro/krea-studio"
RAW_VERSION = f"https://raw.githubusercontent.com/{REPO}/main/version.json"
ZIP_URL = f"https://codeload.github.com/{REPO}/zip/refs/heads/main"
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


# ------------------------------------------------------------------ мелочи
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


# ------------------------------------------------------------------ графы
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


# ------------------------------------------------------------------ ComfyUI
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


# ------------------------------------------------------------------ маршруты
routes = PromptServer.instance.routes
NO_CACHE = {"Cache-Control": "no-store"}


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


def _vram_mb():
    try:
        import comfy.model_management as mm
        return int(mm.get_total_memory(mm.get_torch_device()) / 2**20)
    except Exception:
        return 0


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


def _node_names():
    try:
        import nodes
        return set(nodes.NODE_CLASS_MAPPINGS)
    except Exception:
        return set()


_gpu_cache = {"t": 0, "v": None}
_nv = {"lib": None, "h": None, "failed": False}


def _nvml():
    """Видеокарта напрямую через nvml.dll — в сотни раз легче, чем запускать nvidia-smi каждую секунду."""
    if _nv["failed"]:
        return None
    try:
        import ctypes
        if _nv["lib"] is None:
            names = ["nvml.dll", os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "nvml.dll"),
                     r"C:\Program Files\NVIDIA Corporation\NVSMI\nvml.dll"] if os.name == "nt" else ["libnvidia-ml.so.1"]
            lib = None
            for n in names:
                try:
                    lib = ctypes.CDLL(n)
                    break
                except OSError:
                    continue
            if lib is None or lib.nvmlInit_v2() != 0:
                raise OSError("nvml")
            h = ctypes.c_void_p()
            if lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(h)) != 0:
                raise OSError("nvml handle")
            _nv.update(lib=lib, h=h)
        lib, h = _nv["lib"], _nv["h"]

        class Mem(ctypes.Structure):
            _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]

        class Util(ctypes.Structure):
            _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]
        mem, util = Mem(), Util()
        temp, power = ctypes.c_uint(0), ctypes.c_uint(0)
        name = ctypes.create_string_buffer(96)
        if lib.nvmlDeviceGetMemoryInfo(h, ctypes.byref(mem)) != 0:
            raise OSError("nvml mem")
        lib.nvmlDeviceGetUtilizationRates(h, ctypes.byref(util))
        lib.nvmlDeviceGetTemperature(h, 0, ctypes.byref(temp))
        lib.nvmlDeviceGetPowerUsage(h, ctypes.byref(power))
        lib.nvmlDeviceGetName(h, name, 96)
        return {"name": name.value.decode("utf-8", "replace"), "used": mem.used / 2**20, "total": mem.total / 2**20,
                "util": float(util.gpu), "temp": float(temp.value), "power": power.value / 1000.0}
    except Exception:
        _nv["failed"] = True
        return None


def _krea_vram_mb():
    """Сколько видеопамяти держит сама Krea (этот процесс ComfyUI): модели в динамической памяти + запас PyTorch."""
    try:
        import torch
        if not torch.cuda.is_available():
            return None
        b = torch.cuda.memory_reserved()
        try:
            import comfy_aimdo.control as aimdo
            b += int(aimdo.get_total_vram_usage() or 0)
        except Exception:
            pass
        return round(b / 1048576)
    except Exception:
        return None


@routes.get("/krea/api/gpu")
async def _gpu(request):
    if time.time() - _gpu_cache["t"] < 0.8 and _gpu_cache["v"]:
        return web.json_response(_gpu_cache["v"])

    def ask():
        v = _nvml()
        if v:
            return v
        try:
            r = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.used,memory.total,utilization.gpu,temperature.gpu,power.draw",
                                "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5, creationflags=NOWIN)
            parts = [x.strip() for x in r.stdout.strip().splitlines()[0].split(",")]

            def num(x):
                try:
                    return float(x)
                except Exception:
                    return 0.0
            return {"name": parts[0], "used": num(parts[1]), "total": num(parts[2]),
                    "util": num(parts[3]), "temp": num(parts[4]), "power": num(parts[5]) if len(parts) > 5 else 0}
        except Exception as e:
            return {"error": str(e)}
    v = await asyncio.get_running_loop().run_in_executor(None, ask)
    k = _krea_vram_mb()
    if k is not None and v.get("total") and k <= v["total"]:
        v = dict(v, krea=k)
    _gpu_cache.update(t=time.time(), v=v)
    return web.json_response(v)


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


def _recycle(paths):
    """В Корзину Windows (можно вернуть). Не Windows — в output/krea_studio/.trash."""
    paths = [os.path.abspath(p) for p in paths if os.path.isfile(p)]
    if not paths:
        return 0
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", ctypes.c_void_p),
                        ("pTo", ctypes.c_void_p), ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", wintypes.BOOL),
                        ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", ctypes.c_void_p)]
        done = 0
        for i in range(0, len(paths), 200):   # пачками: длинная строка путей — без сюрпризов
            part = paths[i:i + 200]
            src = "\0".join(part) + "\0\0"
            buf = ctypes.create_unicode_buffer(src, len(src))
            # FO_DELETE=3; ALLOWUNDO 0x40 | NOCONFIRMATION 0x10 | SILENT 0x4 | NOERRORUI 0x400 | WANTNUKEWARNING 0x4000
            op = SHFILEOPSTRUCTW(None, 3, ctypes.cast(buf, ctypes.c_void_p), None, 0x40 | 0x10 | 0x4 | 0x400 | 0x4000, False, None, None)
            if ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) == 0 and not op.fAnyOperationsAborted:
                done += len(part)
            else:
                done += sum(1 for x in part if not os.path.exists(x))
        return done
    import shutil
    trash = os.path.join(folder_paths.get_output_directory(), OUT_SUB, ".trash")
    os.makedirs(trash, exist_ok=True)
    for x in paths:
        shutil.move(x, os.path.join(trash, os.path.basename(x)))
    return len(paths)


@routes.post("/krea/api/trash")
async def _trash(request):
    """Убрать картинки студии в Корзину: {items:[{subfolder, filename}]} или {all: true}.
    Трогает только output/krea_studio (не другие картинки ComfyUI); превью удаляются следом."""
    o = await request.json()
    out = os.path.abspath(folder_paths.get_output_directory())
    root = os.path.join(out, OUT_SUB)
    thumbs = os.path.join(root, ".thumbs")

    def run():
        files = []
        if o.get("all"):
            for dp, dns, fns in os.walk(root):
                dns[:] = [d for d in dns if not d.startswith(".")]
                files += [os.path.join(dp, f) for f in fns if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))]
        else:
            for it in o.get("items") or []:
                p = _out_path(it.get("subfolder"), it.get("filename"))
                if p.startswith(root + os.sep) and not p.startswith(thumbs + os.sep):
                    files.append(p)
        n = _recycle(files)
        for p in files:   # превью — просто кэш
            t = os.path.join(thumbs, os.path.relpath(p, out)) + ".jpg"
            if not os.path.exists(p) and os.path.isfile(t):
                try:
                    os.remove(t)
                except OSError:
                    pass
        for dp, dns, fns in sorted(os.walk(root), key=lambda x: -len(x[0])):   # пустые папки дней
            if dp != root and not os.listdir(dp):
                try:
                    os.rmdir(dp)
                except OSError:
                    pass
        return {"ok": True, "asked": len(files), "removed": n}
    try:
        res = await asyncio.get_running_loop().run_in_executor(None, run)
    except web.HTTPException:
        raise
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)
    return web.json_response(res)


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


def _bad(msg):
    return web.HTTPBadRequest(text=json.dumps({"error": msg}, ensure_ascii=False), content_type="application/json")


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


def _png_meta(path):
    try:
        from PIL import Image
        with Image.open(path) as im:
            raw = im.info.get("krea_studio")
            return json.loads(raw) if raw else {}
    except Exception:
        return {}


@routes.get("/krea/api/gallery")
async def _gallery(request):
    limit = int(request.rel_url.query.get("limit", "120"))
    root = os.path.join(folder_paths.get_output_directory(), OUT_SUB)

    def build():
        files = []
        for dp, dns, fns in os.walk(root):
            dns[:] = [d for d in dns if not d.startswith(".")]
            for fn in fns:
                if fn.lower().endswith(".png"):
                    p = os.path.join(dp, fn)
                    try:
                        files.append((os.path.getmtime(p), p))
                    except OSError:
                        pass
        files.sort(reverse=True)
        out = []
        for mt, p in files[:limit]:
            rel = os.path.relpath(p, folder_paths.get_output_directory())
            sub, fn = os.path.split(rel)
            out.append({"filename": fn, "subfolder": sub.replace("\\", "/"), "type": "output",
                        "time": mt, "meta": _png_meta(p)})
        return out
    return web.json_response(await asyncio.get_running_loop().run_in_executor(None, build))


def _out_path(sub, fn):
    base = os.path.abspath(folder_paths.get_output_directory())
    p = os.path.abspath(os.path.join(base, sub or "", os.path.basename(fn)))
    if not p.startswith(base + os.sep):
        raise web.HTTPForbidden()
    return p


@routes.post("/krea/api/open")
async def _open(request):
    o = await request.json()
    if o.get("folder") == "root":
        p = os.path.join(folder_paths.get_output_directory(), OUT_SUB)
        os.makedirs(p, exist_ok=True)
        subprocess.Popen(["explorer", p])
    else:
        p = _out_path(o.get("subfolder"), o.get("filename"))
        subprocess.Popen(["explorer", "/select,", p])
    return web.json_response({"ok": True})


@routes.post("/krea/api/sheet")
async def _sheet(request):
    """Склеивает лист сравнения: {items:[{subfolder, filename, label}], cols, title}."""
    o = await request.json()
    items = o.get("items") or []
    if not items:
        raise web.HTTPBadRequest()

    def build():
        from PIL import Image, ImageDraw, ImageFont
        ims = [Image.open(_out_path(it.get("subfolder"), it.get("filename"))).convert("RGB") for it in items]
        cell_w = 640
        cell_h = round(cell_w * ims[0].height / ims[0].width)
        cols = max(1, min(int(o.get("cols") or len(ims)), len(ims)))
        rows = (len(ims) + cols - 1) // cols
        lab, top = 44, 56
        sheet = Image.new("RGB", (cols * cell_w, top + rows * (cell_h + lab)), (18, 16, 20))
        d = ImageDraw.Draw(sheet)
        try:
            f = ImageFont.truetype("segoeui.ttf", 26); ft = ImageFont.truetype("segoeuib.ttf", 28)
        except Exception:
            f = ft = ImageFont.load_default()
        d.text((16, 12), (o.get("title") or "")[:140], fill=(243, 239, 245), font=ft)
        for i, (im, it) in enumerate(zip(ims, items)):
            x, y = (i % cols) * cell_w, top + (i // cols) * (cell_h + lab)
            sheet.paste(im.resize((cell_w, cell_h), Image.LANCZOS), (x, y))
            d.text((x + 12, y + cell_h + 6), str(it.get("label") or ""), fill=(255, 154, 203), font=f)
        day = datetime.datetime.now().strftime("%Y-%m-%d")
        sub = f"{OUT_SUB}/sheets"
        os.makedirs(os.path.join(folder_paths.get_output_directory(), sub), exist_ok=True)
        fn = f"{day}_{datetime.datetime.now().strftime('%H%M%S')}_sravnenie.jpg"
        p = _out_path(sub, fn)
        sheet.save(p, quality=92)
        return {"subfolder": sub, "filename": fn, "path": p}
    res = await asyncio.get_running_loop().run_in_executor(None, build)
    subprocess.Popen(["explorer", "/select,", res["path"]])
    return web.json_response(res)


_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


@routes.get("/krea/api/log")
async def _log(request):
    """Хвост журнала ComfyUI (то, что пишется в comfy.log.err), без цветовых кодов; прогресс-бары — последним состоянием."""
    try:
        import app.logger as al
        entries = list(al.get_logs() or [])
    except Exception as e:
        return web.json_response({"lines": [{"t": time.time(), "line": "журнал недоступен: " + str(e), "bad": True}]})
    lines, buf, t0 = [], "", None
    for e in entries:
        m = str(e.get("m", ""))
        try:
            t = datetime.datetime.fromisoformat(e.get("t")).timestamp()
        except Exception:
            t = time.time()
        buf += m
        while "\n" in buf:
            ln, buf = buf.split("\n", 1)
            segs = [x for x in ln.split("\r") if x.strip()]
            ln = _ANSI.sub("", segs[-1] if segs else "").strip()
            if ln:
                low = ln.lower()
                lines.append({"t": t, "line": datetime.datetime.fromtimestamp(t).strftime("%H:%M:%S") + "  " + ln[:600],
                              "bad": ("error" in low or "traceback" in low or "exception" in low or "out of memory" in low)})
    if buf.strip():
        segs = [x for x in buf.split("\r") if x.strip()]
        ln = _ANSI.sub("", segs[-1] if segs else "").strip()
        if ln:
            lines.append({"t": time.time(), "line": datetime.datetime.now().strftime("%H:%M:%S") + "  " + ln[:600], "bad": False})
    return web.json_response({"lines": lines[-250:]})


THUMB_W = 640


@routes.get("/krea/api/thumb")
async def _thumb(request):
    """Превью 640 px (JPEG) вместо PNG 2K по 6–8 МБ: история листается без тормозов."""
    q = request.rel_url.query
    src = _out_path(q.get("subfolder"), q.get("filename") or "")

    def make():
        if not os.path.isfile(src):
            return None
        rel = os.path.relpath(src, folder_paths.get_output_directory())
        dst = _out_path(os.path.join(OUT_SUB, ".thumbs", os.path.dirname(rel)), os.path.basename(rel) + ".jpg")
        if os.path.isfile(dst) and os.path.getmtime(dst) >= os.path.getmtime(src):
            return dst
        from PIL import Image
        with Image.open(src) as im:
            im = im.convert("RGB")
            if im.width > THUMB_W:
                im = im.resize((THUMB_W, max(1, round(im.height * THUMB_W / im.width))), Image.LANCZOS)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            tmp = dst + ".tmp"
            im.save(tmp, "JPEG", quality=86)
            os.replace(tmp, dst)
        return dst
    try:
        p = await asyncio.get_running_loop().run_in_executor(None, make)
    except Exception:
        p = None
    if not p:
        raise web.HTTPNotFound()
    return web.FileResponse(p, headers={"Cache-Control": "max-age=86400"})


# ------------------------------------------------------------------ быстрая копия fp8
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


# ------------------------------------------------------------------ обновление
def _version():
    return _read_json(os.path.join(HERE, "version.json"), {"version": "0.0.0"})


def _vt(v):
    try:
        return tuple(int(x) for x in str(v).split("."))
    except Exception:
        return (0,)


def _fetch(url, timeout=30):
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "krea-studio", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


@routes.get("/krea/api/update/check")
async def _upd_check(request):
    cur = _version()
    try:
        raw = await asyncio.get_running_loop().run_in_executor(None, lambda: _fetch(RAW_VERSION + f"?t={int(time.time())}", 10))
        latest = json.loads(raw.decode("utf-8-sig"))
    except Exception as e:
        return web.json_response({"current": cur, "error": str(e)})
    return web.json_response({"current": cur, "latest": latest,
                              "available": _vt(latest.get("version")) > _vt(cur.get("version"))})


@routes.post("/krea/api/update/apply")
async def _upd_apply(request):
    """Качает свежий main архивом и раскладывает: код узла — сюда, launcher/ — в HOME/krea-studio/
    (krea-engine.ps1 — в HOME). Пресеты и настройки не трогает."""
    def work():
        import io, zipfile, hashlib
        data = _fetch(ZIP_URL, 120)
        z = zipfile.ZipFile(io.BytesIO(data))
        top = z.namelist()[0].split("/")[0] + "/"
        changed_py = False
        for name in z.namelist():
            if name.endswith("/") or not name.startswith(top):
                continue
            rel = name[len(top):]
            if not rel or rel.startswith((".git", ".github/")):
                continue
            if rel.startswith("launcher/"):
                fn = rel[len("launcher/"):]
                dst = os.path.join(HOME, fn) if fn == "krea-engine.ps1" else os.path.join(DATA, fn)
            else:
                dst = os.path.join(HERE, *rel.split("/"))
            body = z.read(name)
            old = None
            if os.path.isfile(dst):
                with open(dst, "rb") as f:
                    old = f.read()
            if old == body:
                continue
            if dst.endswith(".py") and dst.startswith(HERE):
                changed_py = True
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            tmp = dst + ".new"
            with open(tmp, "wb") as f:
                f.write(body)
            os.replace(tmp, dst)
        return {"ok": True, "version": _version(), "restart": changed_py}
    try:
        return web.json_response(await asyncio.get_running_loop().run_in_executor(None, work))
    except Exception as e:
        return web.json_response({"ok": False, "error": str(e)}, status=500)


@routes.post("/krea/api/restart")
async def _restart(request):
    """Перезапуск движка (нужен после обновления кода узла): отдельный PowerShell выключает и снова включает Krea."""
    if not os.path.isfile(ENGINE):
        return web.json_response({"ok": False, "error": "не нашла krea-engine.ps1"}, status=500)
    rlog = os.path.join(HOME, "krea-restart.log")
    owner = "studio" if _owner() == "studio" else "pult"
    cmd = (f"Start-Sleep -Seconds 1; & '{ENGINE}' -Stop -Quiet; Start-Sleep -Seconds 2; & '{ENGINE}' -Quiet -Owner {owner}")
    args = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-Command", cmd]
    # перезапуск должен пережить выключение самой ComfyUI: отдельная группа процессов и выход из «задания» Windows
    # (иначе Windows гасит его вместе с ComfyUI — так было в 1.2/1.3.1: файлы обновлялись, а движок не перезапускался)
    base = 0x00000200 | NOWIN   # NEW_PROCESS_GROUP | CREATE_NO_WINDOW
    err = ""
    for flags in (base | 0x01000000, base):   # + CREATE_BREAKAWAY_FROM_JOB, если разрешено
        try:
            with open(rlog, "a", encoding="utf-8") as lf:
                lf.write(time.strftime("%d.%m %H:%M:%S  перезапуск после обновления\n"))
                subprocess.Popen(args, creationflags=flags, close_fds=True, stdin=subprocess.DEVNULL, stdout=lf, stderr=lf)
            return web.json_response({"ok": True})
        except OSError as e:
            err = str(e)
    return web.json_response({"ok": False, "error": "не смогла перезапустить: " + err}, status=500)


# ------------------------------------------------------------------ закрыли окно — выключаем Krea
# Только если Krea включил ярлык «Krea студия» (krea-engine.ps1 -Owner studio). Включила тумблером в пульте —
# окно её не выключает, решает тумблер. Ждём, пока доделается очередь (в т.ч. заказы из ящика) и быстрая копия fp8.
OWNER = os.path.join(DATA, "owner.txt")
_STARTED = time.time()
CLOSE_GRACE = 12   # с: перезагрузка окна (F5, обновление) переподключается за 1–2 с


def _owner():
    try:
        if os.path.getmtime(OWNER) < _STARTED - 600:   # записан для прошлого запуска
            return ""
        with open(OWNER, encoding="utf-8-sig") as f:
            return f.read().strip()
    except Exception:
        return ""


def _studio_windows():
    try:
        return sum(1 for sid in list(PromptServer.instance.sockets) if str(sid).startswith("krea-studio-"))
    except Exception:
        return 1


def _queue_busy():
    try:
        return PromptServer.instance.prompt_queue.get_tasks_remaining() > 0
    except Exception:
        return True


def _closer():
    seen, gone_since = False, None
    while True:
        time.sleep(3)
        try:
            if _owner() != "studio" or not os.path.isfile(ENGINE):
                seen, gone_since = False, None
                continue
            if _studio_windows() > 0:
                seen, gone_since = True, None
                continue
            if not seen:
                continue
            busy = _queue_busy() or (_fp8_proc["p"] is not None and _fp8_proc["p"].poll() is None)
            if busy:
                gone_since = None
                continue
            gone_since = gone_since or time.time()
            if time.time() - gone_since >= CLOSE_GRACE:
                print("[krea-studio] окно закрыто — выключаю Krea")
                flags = 0x00000200 | NOWIN
                try:
                    subprocess.Popen(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
                                      "-File", ENGINE, "-Stop", "-Quiet"], creationflags=flags | 0x01000000, close_fds=True)
                except OSError:
                    subprocess.Popen(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
                                      "-File", ENGINE, "-Stop", "-Quiet"], creationflags=flags, close_fds=True)
                return
        except Exception as e:
            print("[krea-studio] сторож окна:", e)


if os.name == "nt":
    import threading
    threading.Thread(target=_closer, name="krea-studio-closer", daemon=True).start()


NODE_CLASS_MAPPINGS = {k: v for m in (SHOT, CAST, FIN) if m for k, v in m.NODES.items()}
NODE_DISPLAY_NAME_MAPPINGS = {}
print("[krea-studio] окно: http://127.0.0.1:8188/krea/")
