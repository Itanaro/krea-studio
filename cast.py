# -*- coding: utf-8 -*-
"""Герои в кадре: один или двое, у каждого своя картинка, своё описание и своё место.

Кадр делится между героями по точкам «где голова»: каждый кусочек картинки принадлежит ближайшей голове.
Дальше модель (Krea 2, single-stream) при внимании получает не всё сразу, а только своё:
  — кусочки героя А видят общий промпт, описание А и картинку А; кусочки Б — своё;
  — описания и картинки друг друга не видят, поэтому внешность не перетекает;
  — между собой кусочки картинки видятся (иначе кадр развалится), но часть слоёв можно развести (apart).
Без масок: слово «маска» означало бы матрицу «всё на всё», вместо этого внимание считается по группам.

Почему свой узел вместо Krea2OstrisEditModelPatch: тот подменяет forward модели и не запускает обёртки,
а «Глубина» (Krea2ControlApply) работает обёрткой. С ним реф позы молча не действовал.
К лицу героя можно добавить картинку костюма (wear): вторая картинка того же героя, соседу она не видна.

Два режима картинок (CastModel, joint). joint=False: картинки проходят модель один раз сами по себе (t=0), дальше берутся
из запаса — так учили ReID (kv_cache у ostris). joint=True: картинки идут вместе с кадром на каждом шаге и видят его —
для лор, которые учили без kv_cache."""
import json, math, re

NODES = {}
try:
    import torch
    import torch.nn.functional as F
    import comfy.conds, comfy.utils, comfy.ldm.common_dit, comfy.patcher_extension, node_helpers
    from comfy.ldm.flux.layers import timestep_embedding
    from comfy.ldm.flux.math import apply_rope
    from comfy.ldm.modules.attention import optimized_attention_masked
    from comfy.text_encoders.krea2 import KREA2_TEMPLATE
    READY = True
except Exception as e:   # не ComfyUI или другая версия — студия работает по-старому
    print("[krea-studio] cast.py выключен:", e)
    READY = False

SIGMA = 0.88   # мужчина и женщина: герои ложатся поверх черновика с этого шума (0.75 — ближе к черновику, см. sides)
APART = 0.0   # доля первых слоёв, где половины кадра не видят друг друга


# просьба целиком, с началом ответа: так Qwen отвечает одним словом, а не рассуждает
SIDE_ASK = ("<|im_start|>user\n<|vision_start|><|image_pad|><|vision_end|>Two people are in this picture. "
            "Is the person on the {0} a man or a woman?<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\nThe person on the {0} is a")


# ------------------------------------------------------------------ места и слова
def clean_points(p):
    """[[x, y], [x, y]] в долях кадра. Мусор — слева и справа."""
    try:
        r = [[min(0.98, max(0.02, float(a))), min(0.98, max(0.02, float(b)))] for a, b in p][:2]
        if len(r) == 2 and math.hypot(r[0][0] - r[1][0], r[0][1] - r[1][1]) >= 0.06:
            return r
    except (TypeError, ValueError):
        pass
    return [[0.3, 0.35], [0.7, 0.35]]


def places(points):
    """Где кто — словами, чтобы и сам кадр сложился так же."""
    (ax, ay), (bx, by) = points
    if abs(ax - bx) >= 0.6 * abs(ay - by):
        return ("on the left", "on the right") if ax < bx else ("on the right", "on the left")
    return ("at the top", "at the bottom") if ay < by else ("at the bottom", "at the top")


def _low(d):
    return d[0].lower() + d[1:] if d.split(" ")[0] in ("A", "An", "The") else d


def who(desc):
    """Кто это в двух словах — начало описания: «a man of East Asian ethnicity»."""
    d = desc.strip()
    m = re.search(r"\b(young |old |elderly |little )?(wom[ae]n|man|girl|boy|lady|male|female)\b", d, re.I)
    if not m:
        return ""
    w = m.group(0).lower().replace("female", "woman")
    return ("an " if w[0] in "aeiou" else "a ") + ("man" if w == "male" else w)


def texts(prompt, descs, points):
    """-> (общий текст, [личный текст А, личный Б]).
    В общем — сцена и кто с какой стороны, без внешности (с внешностью кадры выходят скованнее). Стороны стоят первыми:
    иначе Krea сажает слева того, кто раньше назван в промпте, и героям достаются чужие тела."""
    pl = places(points)
    d = [x.strip().rstrip(".") for x in descs]
    p = prompt.strip()
    p += "" if p[-1:] in ".!?" else "."
    n = [who(x) for x in d]
    first = [0, 1] if pl[0] in ("on the left", "at the top") else [1, 0]
    side = ", ".join(f"{n[i]} {pl[i]}" for i in first) if all(n) and n[0] != n[1] else ""
    common = (side[0].upper() + side[1:] + ". " if side else "") + p
    own = [f"{p} The person {pl[i]} is {_low(d[i]) or 'the character from the picture'}." for i in range(2)]
    return common, own


def _sex(desc):
    n = who(desc)
    return "" if not n else "woman" if re.search(r"wom|girl|lady", n) else "man"


def sides(descs, points):
    """Нужен ли черновик: -> кто слева («man» или «woman») или "".
    Мужчину и женщину Krea сажает так, как привыкла (в танце женщина слева), и слова про стороны её не перебивают:
    героям доставались чужие тела. Поэтому сначала рисуем черновик без картинок, смотрим, кто где (KreaStudioCastSide),
    если наоборот — отражаем, и только потом кладём героев."""
    a, b = (_sex(x) for x in descs)
    return (a if points[0][0] < points[1][0] else b) if a and b and a != b and places(points)[0] in ("on the left", "on the right") else ""


def draft(prompt, descs):
    """Промпт черновика: сцена и внешность обоих, без сторон."""
    p = prompt.strip()
    return p + ("" if p[-1:] in ".!?" else ".") + "".join(f" The {_sex(x)} is {_low(x.strip().rstrip('.'))}." for x in descs)


def mirrored(left, says):
    """left — кто должен быть слева; says — что описывалка ответила про левого и про правого. Отражаем, только если оба ответа против."""
    got = [(re.match(r"\W*(woman|man)\b", t or "", re.I) or [None, ""])[1].lower() for t in says]
    return bool(got[0] and got[1] and got[0] != got[1] and got[0] != left)


def assign(points, faces, W, H):
    """Найденные лица [(x, y, w, h, …)] -> уточнённые точки. Лиц меньше двух — точки остаются как были."""
    faces = sorted(faces, key=lambda f: -f[2] * f[3])[:2]
    if len(faces) < 2 or faces[1][2] * faces[1][3] < 0.2 * faces[0][2] * faces[0][3]:   # второе «лицо» втрое меньше — не герой
        return points
    c = [(float((f[0] + f[2] / 2) / W), float((f[1] + f[3] / 2) / H)) for f in faces]
    d = lambda a, b: math.hypot((a[0] - b[0]) * W, (a[1] - b[1]) * H)
    if d(points[0], c[0]) + d(points[1], c[1]) > d(points[0], c[1]) + d(points[1], c[0]):
        c.reverse()
    return [list(c[0]), list(c[1])]


if READY:
    # -------------------------------------------------------------- модель
    def _tokens(dit, lat, bs, device, dtype, index):
        """Латент -> (токены, позиции)."""
        p = dit.patch
        if lat.ndim == 5:
            b, c, t, h, w = lat.shape
            lat = lat.movedim(2, 1).reshape(b * t, c, h, w)
        lat = comfy.ldm.common_dit.pad_to_patch_size(lat.to(device, dtype), (p, p))
        lat = comfy.utils.repeat_to_batch_size(lat, bs)
        b, c, H, W = lat.shape
        h, w = H // p, W // p
        tok = lat.reshape(b, c, h, p, w, p).permute(0, 2, 4, 1, 3, 5).reshape(b, h * w, c * p * p)
        pos = torch.zeros(h, w, 3, device=device, dtype=torch.float32)
        pos[..., 0] = index
        pos[..., 1] = torch.arange(h, device=device, dtype=torch.float32)[:, None]
        pos[..., 2] = torch.arange(w, device=device, dtype=torch.float32)[None, :]
        return tok, pos.reshape(1, h * w, 3).repeat(b, 1, 1), h, w

    def _qkv(attn, x, freqs):
        b, n, _ = x.shape
        q = attn.wq(x).reshape(b, n, attn.heads, -1).transpose(1, 2)
        k = attn.wk(x).reshape(b, n, attn.kvheads, -1).transpose(1, 2)
        v = attn.wv(x).reshape(b, n, attn.kvheads, -1).transpose(1, 2)
        q, k = attn.qknorm(q, k)
        q, k = apply_rope(q, k, freqs)
        return q, k, v

    def _attend(attn, q, k, v, opts):
        r = attn.heads // attn.kvheads
        if r > 1:
            k, v = k.repeat_interleave(r, dim=1), v.repeat_interleave(r, dim=1)
        return optimized_attention_masked(q, k, v, attn.heads, mask=None, skip_reshape=True, transformer_options=opts)

    def _block(block, x, vec, freqs, attend, vec0=None, cut=None):
        """vec0, cut — хвост с позиции cut (картинки героев в режиме joint) идёт со своим временем t=0."""
        s1, m1, g1, s2, m2, g2 = block.mod(vec)
        if cut is not None:
            z = block.mod(vec0)
            n = x.shape[1]
            s1, m1, g1, s2, m2, g2 = (torch.cat((a.expand(-1, cut, -1), b.expand(-1, n - cut, -1)), dim=1)
                                      for a, b in zip((s1, m1, g1, s2, m2, g2), z))
        y = (1 + s1) * block.prenorm(x) + m1
        gate = block.attn.gate(y)
        x = x + g1 * block.attn.wo(attend(*_qkv(block.attn, y, freqs)) * torch.sigmoid(gate))
        return x + g2 * block.mlp((1 + s2) * block.postnorm(x) + m2)

    def _time(dit, t, dtype):
        e = dit.tmlp(timestep_embedding(t, dit.tdim).unsqueeze(1).to(dtype))
        return e, dit.tproj(e)

    def _ref_tokens(dit, refs, bs, device, dtype):
        """Картинки одного героя -> (токены, позиции): лицо — 1, костюм — 2."""
        r = [_tokens(dit, l, bs, device, dtype, i + 1.0)[:2] for i, l in enumerate(refs)]
        first = getattr(dit.first, "original_first", None) or dit.first   # без входа глубины
        return first(torch.cat([a for a, _ in r], 1)), torch.cat([b for _, b in r], 1)

    def _ref_kv(dit, x, timesteps, refs, opts):
        """Картинки героя один раз проходят модель сами по себе (t=0): ключи и значения каждого слоя."""
        bs = x.shape[0] * (x.shape[2] if x.ndim == 5 else 1)
        h, pos = _ref_tokens(dit, refs, bs, x.device, x.dtype)
        _, vec = _time(dit, torch.zeros_like(timesteps), h.dtype)
        freqs, out = dit.pe_embedder(pos), []
        for block in dit.blocks:
            def attend(q, k, v, a=block.attn):
                out.append((k, v))
                return _attend(a, q, k, v, opts)
            h = _block(block, h, vec, freqs, attend)
        return out

    def owners(h, w, points, device):
        """Чей кусочек: 0 — А, 1 — Б (h×w подряд)."""
        y = (torch.arange(h, device=device).float() + 0.5) / h
        x = (torch.arange(w, device=device).float() + 0.5) / w
        r = h / w   # расстояния считаем в пикселях, а не в долях
        d = [((x[None] - px) ** 2 + ((y[:, None] - py) * r) ** 2) for px, py in points]
        return (d[1] < d[0]).long().reshape(-1)

    def groups(segs, own, apart, pics=None):
        """[(кто спрашивает, что видит, чьи картинки из запаса)] — номера токенов.
        segs: длины текстов [общий, А, Б]; own — чей кусочек кадра; pics — номера токенов картинок А и Б (режим joint)."""
        dev = own.device
        s0, sa, sb = segs
        T = s0 + sa + sb
        txt = [torch.arange(0, s0, device=dev), torch.arange(s0, s0 + sa, device=dev), torch.arange(s0 + sa, T, device=dev)]
        img = [T + torch.nonzero(own == i)[:, 0] for i in (0, 1)]
        res = [(txt[0], torch.cat((txt[0], img[0], img[1])), [])]
        for i in (0, 1):
            see = (img[i],) if apart else (img[0], img[1])
            pic = (pics[i],) if pics else ()
            kv = [] if pics else [i]
            res.append((img[i], torch.cat((txt[0], txt[i + 1]) + see + pic), kv))
            res.append((torch.cat((txt[i + 1],) + pic), torch.cat((txt[i + 1], img[i]) + pic), kv))
        return [g for g in res if len(g[0])]

    def _forward(dit, x, timesteps, context, kv, refs, cast, opts):
        """kv — запас по героям, либо None и refs — сами картинки по героям (joint)."""
        temporal = x.ndim == 5
        shape = x.shape
        if temporal:
            x = x.movedim(2, 1).reshape(shape[0] * shape[2], shape[1], shape[3], shape[4])
        bs, _, H, W = x.shape
        tok, pos, h, w = _tokens(dit, x, bs, x.device, x.dtype, 0.0)
        img = dit.first(tok)
        t, vec = _time(dit, timesteps, img.dtype)
        segs = [n for n in cast["segs"]]
        context = dit._unpack_context(context)
        if sum(segs) != context.shape[1]:   # длина текста не та, что при кодировании: считаем всё общим
            segs = [context.shape[1]] + [0] * (len(segs) - 1)
        context = torch.cat([dit.txtmlp(dit.txtfusion(c, mask=None, transformer_options=opts))
                             for c in context.split(segs, dim=1) if c.shape[1]], dim=1)
        T, N = context.shape[1], img.shape[1]
        parts, at, vec0, cut, pics = [context, img], [pos], None, None, None
        if kv is None:
            _, vec0 = _time(dit, torch.zeros_like(timesteps), img.dtype)
            cut, pics, n = T + N, [], T + N
            for r in refs:
                tok, p = _ref_tokens(dit, r, bs, x.device, x.dtype)
                parts.append(tok)
                at.append(p)
                pics.append(torch.arange(n, n + tok.shape[1], device=x.device))
                n += tok.shape[1]
        z = torch.cat(parts, dim=1)
        freqs = dit.pe_embedder(torch.cat([torch.zeros(bs, T, 3, device=x.device, dtype=torch.float32)] + at, dim=1))
        duo = len(segs) == 3 and len(cast["refs"]) == 2
        if duo:
            own = owners(h, w, cast["points"], x.device)
            far, near = groups(segs, own, True, pics), groups(segs, own, False, pics)
        for n, block in enumerate(dit.blocks):
            def attend(q, k, v, a=block.attn, n=n):
                if not duo:   # один герой: картинку видят все
                    ks, vs = [k] + [r[n][0].to(k.dtype) for r in kv or []], [v] + [r[n][1].to(v.dtype) for r in kv or []]
                    return _attend(a, q, torch.cat(ks, 2), torch.cat(vs, 2), opts)
                out = None
                for qi, ki, refs in (far if n < cast["apart"] * len(dit.blocks) else near):
                    ks = torch.cat([k.index_select(2, ki)] + [kv[r][n][0].to(k.dtype) for r in refs], 2)
                    vs = torch.cat([v.index_select(2, ki)] + [kv[r][n][1].to(v.dtype) for r in refs], 2)
                    o = _attend(a, q.index_select(2, qi), ks, vs, opts)
                    if out is None:
                        out = torch.empty(o.shape[0], q.shape[2], o.shape[2], dtype=o.dtype, device=o.device)
                    out[:, qi] = o
                return out
            z = _block(block, z, vec, freqs, attend, vec0, cut)
        p, c = dit.patch, dit.channels
        out = dit.last(z[:, T:T + N], t)
        out = out.reshape(bs, h, w, c, p, p).permute(0, 3, 1, 4, 2, 5).reshape(bs, c, h * p, w * p)[:, :, :H, :W]
        if temporal:
            out = out.reshape(shape[0], shape[2], c, H, W).movedim(1, 2)
        return out

    class CastModel:
        """Узел: учит модель принимать героев из KreaStudioCastText. Обёртки (глубина) продолжают работать."""
        CATEGORY, FUNCTION, RETURN_TYPES = "krea_studio", "run", ("MODEL",)

        @classmethod
        def INPUT_TYPES(cls):
            return {"required": {"model": ("MODEL",)}, "optional": {"joint": ("BOOLEAN", {"default": False})}}

        def run(self, model, joint=False):
            m = model.clone()
            base, dit = m.model, m.get_model_object("diffusion_model")
            old_conds, old_shapes, old_forward = base.extra_conds, base.extra_conds_shapes, dit.forward
            state = {"sigma": None, "kv": {}}

            def extra_conds(**kw):
                out = old_conds(**kw)
                if kw.get("krea_cast") is not None:
                    out["ref_latents"] = comfy.conds.CONDList([base.process_latent_in(l) for l in kw["reference_latents"]])
                    out["krea_cast"] = comfy.conds.CONDConstant(kw["krea_cast"])
                return out

            def extra_conds_shapes(**kw):
                out = old_shapes(**kw)
                if kw.get("krea_cast") is not None:
                    out["ref_latents"] = [1, 16, sum(math.prod(l.size()) for l in kw["reference_latents"]) // 16]
                return out

            def forward(x, timesteps, context, attention_mask=None, ref_latents=None, transformer_options={}, krea_cast=None, **kw):
                if krea_cast is None or not ref_latents:
                    return old_forward(x, timesteps, context, attention_mask=attention_mask, ref_latents=ref_latents,
                                       transformer_options=transformer_options, **kw)
                refs, n = [], 0
                for c in krea_cast["refs"]:   # картинки по героям
                    refs.append(ref_latents[n:n + c])
                    n += c
                kv = None if joint else []
                if not joint:
                    # считаются один раз за прогон: сигма только убывает, выросла — новый прогон
                    sig = float(timesteps.max())
                    if state["sigma"] is None or sig >= state["sigma"]:
                        state["kv"].clear()
                    state["sigma"] = sig
                    for r in refs:
                        key = (x.shape[0],) + tuple((tuple(l.shape), float(l.float().sum()), float(l.float().square().sum())) for l in r)
                        if key not in state["kv"]:
                            state["kv"][key] = _ref_kv(dit, x, timesteps, r, transformer_options)
                        kv.append(state["kv"][key])

                def inner(x, timesteps, context, attention_mask=None, ref_latents=None, transformer_options={}, **kw):
                    return _forward(dit, x, timesteps, context, kv, refs, krea_cast, transformer_options)
                wraps = comfy.patcher_extension.get_all_wrappers(comfy.patcher_extension.WrappersMP.DIFFUSION_MODEL, transformer_options)
                return comfy.patcher_extension.WrapperExecutor.new_class_executor(inner, dit, wraps).execute(
                    x, timesteps, context, attention_mask, None, transformer_options)

            m.add_object_patch("extra_conds", extra_conds)
            m.add_object_patch("extra_conds_shapes", extra_conds_shapes)
            m.add_object_patch("diffusion_model.forward", forward)
            return (m,)

    class CastText:
        """Узел: промпт и герои. Один герой — text и image1. Двое — ещё own1, own2, image2 и points.
        wear1, wear2 — картинка костюма (вторая у того же героя). Размер картинок задают до узла; больше 1 Мп ужмётся."""
        CATEGORY, FUNCTION, RETURN_TYPES = "krea_studio", "run", ("CONDITIONING",)

        @classmethod
        def INPUT_TYPES(cls):
            t = ("STRING", {"multiline": True, "default": ""})
            return {"required": {"clip": ("CLIP",), "vae": ("VAE",), "image1": ("IMAGE",), "text": t},
                    "optional": {"image2": ("IMAGE",), "wear1": ("IMAGE",), "wear2": ("IMAGE",), "own1": t, "own2": t, "points": ("STRING", {"default": ""}),
                                 "apart": ("FLOAT", {"default": APART, "min": 0.0, "max": 1.0, "step": 0.05})}}

        @staticmethod
        def _enc(clip, text, pics=()):
            """Картинка — перед текстом, как при обучении лоры; кодировщик видит её мелко."""
            imgs, head = [], ""
            for image in pics:
                s = image.movedim(-1, 1)
                k = min(1.0, math.sqrt(384 * 384 / (s.shape[2] * s.shape[3])))
                if k < 1:
                    s = comfy.utils.common_upscale(s, max(1, round(s.shape[3] * k)), max(1, round(s.shape[2] * k)), "area", "disabled")
                imgs.append(s.movedim(1, -1))
                head += f"Picture {len(imgs)}: <|vision_start|><|image_pad|><|vision_end|>"
            return clip.encode_from_tokens_scheduled(clip.tokenize(head + text, images=imgs, llama_template=KREA2_TEMPLATE))

        @staticmethod
        def _lat(vae, image):
            s = image.movedim(-1, 1)
            h, w = s.shape[2], s.shape[3]
            k = min(1.0, math.sqrt(1024 * 1024 / (w * h)))
            nw, nh = max(16, round(w * k / 16) * 16), max(16, round(h * k / 16) * 16)
            if (nw, nh) != (w, h):
                s = comfy.utils.common_upscale(s, nw, nh, "area", "disabled")
            return vae.encode(s.movedim(1, -1)[:, :, :, :3])

        def run(self, clip, vae, image1, text, image2=None, wear1=None, wear2=None, own1="", own2="", points="", apart=APART):
            heroes = [[i for i in p if i is not None] for p in ((image1, wear1), (image2, wear2) if image2 is not None else ())]
            heroes = [p for p in heroes if p]
            if len(heroes) == 1:
                cond = self._enc(clip, text, heroes[0])
                cast = {"segs": [cond[0][0].shape[1]], "points": [], "apart": 0.0}
            else:
                parts = [self._enc(clip, text), self._enc(clip, own1, heroes[0]), self._enc(clip, own2, heroes[1])]
                cond = [[torch.cat([p[0][0] for p in parts], dim=1), dict(parts[0][0][1])]]
                cond[0][1].pop("attention_mask", None)
                cast = {"segs": [p[0][0].shape[1] for p in parts], "points": clean_points(json.loads(points or "[]")), "apart": float(apart)}
            cast["refs"] = [len(p) for p in heroes]
            refs = [self._lat(vae, i) for p in heroes for i in p]
            return (node_helpers.conditioning_set_values(cond, {"reference_latents": refs, "krea_cast": cast}),)

    class CastSeat:
        """Узел: нашли лица на готовом кадре — уточняем, чья где половина (для второго прохода)."""
        CATEGORY, FUNCTION, RETURN_TYPES = "krea_studio", "run", ("CONDITIONING",)

        @classmethod
        def INPUT_TYPES(cls):
            return {"required": {"cond": ("CONDITIONING",), "image": ("IMAGE",)}}

        def run(self, cond, image):
            from PIL import Image
            from . import character
            out = []
            H, W = image.shape[1:3]
            try:
                faces = character.detect_all(Image.fromarray((image[0].cpu().numpy() * 255).clip(0, 255).astype("uint8")).convert("RGB"))
            except Exception as e:
                print("[krea-studio] двое: лица не искались:", e)
                faces = []
            for t, d in cond:
                c = d.get("krea_cast")
                if c and c["points"]:
                    p = assign(c["points"], faces, W, H)
                    print(f"[krea-studio] двое: лиц {len(faces)}, места {[[round(v, 2) for v in q] for q in p]}")
                    d = dict(d, krea_cast=dict(c, points=p))
                out.append([t, d])
            return (out,)

    class CastSide:
        """Узел: описывалка (Qwen3-VL самой Креи) смотрит, мужчина слева или женщина; если наоборот — отражаем черновик."""
        CATEGORY, FUNCTION, RETURN_TYPES = "krea_studio", "run", ("IMAGE",)

        @classmethod
        def INPUT_TYPES(cls):
            return {"required": {"clip": ("CLIP",), "image": ("IMAGE",), "left": (["man", "woman"],)}}

        def run(self, clip, image, left):
            says = []
            try:
                for s in ("left", "right"):
                    t = clip.tokenize(SIDE_ASK.format(s), image=image, min_length=1, thinking=False)
                    says.append(clip.decode(clip.generate(t, do_sample=False, max_length=8)))
            except Exception as e:
                print("[krea-studio] двое: не вышло посмотреть, кто где:", e)
                return (image,)
            flip = mirrored(left, says)
            print(f"[krea-studio] двое: слева нужен {left}, на черновике {[t.strip()[:12] for t in says]}{' — отражаю' if flip else ''}")
            return (torch.flip(image, dims=[2]) if flip else image,)

    NODES = {"KreaStudioCastSide": CastSide, "KreaStudioCastModel": CastModel, "KreaStudioCastText": CastText, "KreaStudioCastSeat": CastSeat}
