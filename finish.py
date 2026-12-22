# -*- coding: utf-8 -*-
"""«Довести»: понравившийся черновик -> 2K или 4K с дорисовкой деталей (img2img той же моделью и теми же лорами).

Черновик увеличивается, поверх кладётся немного шума (сила = sigma), и Krea дорисовывает его по тому же промпту.
2K рисуется целиком. 4K целиком не влезает ни в модель, ни в память, поэтому на КАЖДОМ шаге кадр считается
внахлёст кусками размером с обычный 2K, а куски сводятся плавно — швов нет, потому что шум и картинка общие.
В конце общий тон и цвет возвращаются от черновика (узел Tone): меняются только детали."""
import math

# sigma первого прохода, подобрано на 4090 (22.12.2026): с 0.35 у 1K меняется цвет глаз, с 0.5 на коже лезут точки и меняются узоры
STRENGTH = {"soft": 0.2, "mid": 0.3, "bold": 0.45}
SECOND = 0.8        # проход в 4K (куски) слабее: картинка 2K уже подробная, иначе лезут веснушки и лишние украшения
STEPS = 5
TILE_PX = 1664 * 2176    # площадь куска (чуть больше кадра 2K)
OVERLAP = 192            # минимальный нахлёст кусков, пикселей
LONG = {"2k": 2048, "4k": 4096}
SUFFIX = " Fine crisp details."   # слова про фактуру кожи рисуют родинки и пятна


def target(w, h, size):
    """Размер результата: длинная сторона 2048/4096, стороны кратны 16. None — увеличивать нечего."""
    k = LONG[size] / max(w, h)
    if k < 1.05:
        return None
    return round(w * k / 16) * 16, round(h * k / 16) * 16


def plan(w, h, size):
    """Проходы [(ширина, высота, кусками)]: из 1K в 4K — через 2K."""
    t = target(w, h, size)
    if not t:
        return []
    out = []
    if size == "4k" and max(w, h) < 1500:
        out.append((*target(w, h, "2k"), False))
    out.append((*t, t[0] * t[1] > TILE_PX * 1.25))
    return out


def spans(n, tile, overlap):
    """Начала кусков по одной оси: равномерно, крайние — вплотную к краям; всё кратно 2 (патч модели)."""
    if tile >= n:
        return [0]
    k = math.ceil((n - overlap) / (tile - overlap))
    return [min(n - tile, round((n - tile) * i / (k - 1) / 2) * 2) for i in range(k)]


def tile_size(w, h):
    """Кусок в пропорциях кадра, площадью около TILE_PX, кратный 16."""
    k = min(1.0, math.sqrt(TILE_PX / (w * h)))
    return math.ceil(w * k / 16) * 16, math.ceil(h * k / 16) * 16


def ramp(n, start, tile, starts):
    """Вес куска вдоль оси: в нахлёсте с соседом плавно 0..1, у края картинки — 1."""
    import torch
    i = starts.index(start)
    w = torch.ones(tile)
    if i > 0:
        o = starts[i - 1] + tile - start
        w[:o] = torch.minimum(w[:o], (torch.arange(o) + 0.5) / o)
    if i < len(starts) - 1:
        o = start + tile - starts[i + 1]
        w[tile - o:] = torch.minimum(w[tile - o:], 1 - (torch.arange(o) + 0.5) / o)
    return w.clamp_min(1e-3)


class Tiles:
    """Узел: модель считает большой кадр кусками внахлёст на каждом шаге."""
    CATEGORY, FUNCTION, RETURN_TYPES = "krea_studio", "run", ("MODEL",)

    @classmethod
    def INPUT_TYPES(cls):
        n = {"default": 1536, "min": 256, "max": 8192, "step": 16}
        return {"required": {"model": ("MODEL",), "tile_w": ("INT", n), "tile_h": ("INT", n), "overlap": ("INT", {"default": OVERLAP, "min": 32, "max": 2048, "step": 16})}}

    def run(self, model, tile_w, tile_h, overlap):
        import torch
        tw, th, ov = tile_w // 8, tile_h // 8, overlap // 8
        m = model.clone()

        def wrapper(apply_model, a):
            x, t, c = a["input"], a["timestep"], a["c"]
            H, W = x.shape[-2:]
            ys, xs = spans(H, min(th, H), ov), spans(W, min(tw, W), ov)
            if len(ys) * len(xs) == 1:
                return apply_model(x, t, **c)
            h, w = min(th, H), min(tw, W)
            out, total = torch.zeros_like(x), torch.zeros((H, W), device=x.device, dtype=x.dtype)
            for y in ys:
                for x0 in xs:
                    k = (ramp(H, y, h, ys)[:, None] * ramp(W, x0, w, xs)[None, :]).to(x)
                    out[..., y:y + h, x0:x0 + w] += apply_model(x[..., y:y + h, x0:x0 + w], t, **c).to(x) * k
                    total[y:y + h, x0:x0 + w] += k
            return out / total

        m.set_model_unet_function_wrapper(wrapper)
        try:   # видеопамять просить под кусок, а не под весь кадр — иначе модель зря выгружается
            import comfy.patcher_extension as pe

            def prep(executor, model_, noise_shape, conds, *args, **kw):
                s = list(noise_shape)
                s[-2], s[-1] = min(th, s[-2]), min(tw, s[-1])
                return executor(model_, s, conds, *args, **kw)
            pe.add_wrapper_with_key(pe.WrappersMP.PREPARE_SAMPLING, "krea_studio_tiles", prep, m.model_options, is_model_options=True)
        except Exception as e:
            print("[krea-studio] довести: оценка памяти обычная:", e)
        return (m,)


class Tone:
    """Узел: общий свет — от черновика (крупные пятна), цвет — тоже, но мельче (глаза, губы, кожа); детали — новые."""
    CATEGORY, FUNCTION, RETURN_TYPES = "krea_studio", "run", ("IMAGE",)

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"image": ("IMAGE",), "source": ("IMAGE",)}}

    def run(self, image, source):
        import torch.nn.functional as F
        a, b = image[..., :3].movedim(-1, 1).float(), source[..., :3].movedim(-1, 1).float()
        H, W = a.shape[-2:]

        def diff(n):
            size = (max(4, round(H / max(H, W) * n)), max(4, round(W / max(H, W) * n)))
            d = F.interpolate(b, size=size, mode="area") - F.interpolate(a, size=size, mode="area")
            d = F.avg_pool2d(F.pad(d, (1, 1, 1, 1), mode="replicate"), 3, 1)   # без пятен на границах клеток
            y = 0.299 * d[:, :1] + 0.587 * d[:, 1:2] + 0.114 * d[:, 2:3]
            return tuple(F.interpolate(x, size=(H, W), mode="bicubic", align_corners=False) for x in (y, d - y))
        out = a + diff(48)[0] + diff(256)[1]
        return (out.clamp(0, 1).movedim(1, -1),)


NODES = {"KreaStudioTiles": Tiles, "KreaStudioTone": Tone}


def add_passes(g, model, pos, neg, vae, image, passes, sigma, seed, cfg, sigmas, steps=STEPS, tone=True):
    """Дописывает в граф g проходы «Довести»; image — выход с черновиком. Возвращает выход с готовой картинкой."""
    src = image
    g["84"] = {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}}
    for i, (w, h, tiled) in enumerate(passes):
        n = lambda k: str(800 + i * 10 + k)
        s = sigma * (SECOND if tiled else 1)
        g[n(0)] = {"class_type": "ImageScale", "inputs": {"image": image, "upscale_method": "lanczos", "width": w, "height": h, "crop": "disabled"}}
        m = model
        if tiled:
            tw, th = tile_size(w, h)
            g[n(1)] = {"class_type": "KreaStudioTiles", "inputs": {"model": model, "tile_w": tw, "tile_h": th, "overlap": OVERLAP}}
            m = [n(1), 0]
            g[n(2)] = {"class_type": "VAEEncodeTiled", "inputs": {"pixels": [n(0), 0], "vae": vae, "tile_size": 1024, "overlap": 128, "temporal_size": 64, "temporal_overlap": 8}}
        else:
            g[n(2)] = {"class_type": "VAEEncode", "inputs": {"pixels": [n(0), 0], "vae": vae}}
        g[n(3)] = {"class_type": "ManualSigmas", "inputs": {"sigmas": sigmas(s, steps)}}
        g[n(4)] = {"class_type": "SamplerCustom", "inputs": {
            "model": m, "add_noise": True, "noise_seed": seed + i, "cfg": cfg, "positive": pos, "negative": neg,
            "sampler": ["84", 0], "sigmas": [n(3), 0], "latent_image": [n(2), 0]}}
        if tiled:
            g[n(5)] = {"class_type": "VAEDecodeTiled", "inputs": {"samples": [n(4), 0], "vae": vae, "tile_size": 1024, "overlap": 128, "temporal_size": 64, "temporal_overlap": 8}}
        else:
            g[n(5)] = {"class_type": "VAEDecode", "inputs": {"samples": [n(4), 0], "vae": vae}}
        image = [n(5), 0]
        if tone:
            g[n(6)] = {"class_type": "KreaStudioTone", "inputs": {"image": image, "source": src}}
            image = [n(6), 0]
    return image
