# -*- coding: utf-8 -*-
"""Быстрая копия модели Krea 2: bf16 (26 ГБ) -> fp8 со шкалами (13 ГБ), как у Comfy-Org.

Зачем: VisualNOVA в bf16 весит 24,4 ГБ и не влезает в 24 ГБ видеокарты целиком — ComfyUI
каждый шаг докачивает куски из оперативки. Копия fp8 влезает целиком (и в оперативку
коллег с 32 ГБ тоже), а на RTX 40xx половина слоёв ещё и считается в fp8 напрямую.

Формат — тот же, что у официальных krea2_*_fp8_scaled от Comfy-Org:
  <слой>.weight        float8_e4m3fn
  <слой>.weight_scale  float32, одно число (вес = fp8 * шкала)
  __metadata__["_quantization_metadata"] = {"layers": {<слой>: {"format": "float8_e4m3fn"[, "full_precision_matrix_mult": true]}}}
Слои attn.gate / attn.wo / mlp.down считаются в полной точности (как у Comfy-Org), остальное — как было.

Читает и пишет по одному тензору — памяти нужно мало. Исходник не трогает.
  python -s fp8.py ВХОД.safetensors ВЫХОД.safetensors [status.json]
"""
import json, os, struct, sys, time

FP8_MAX = 448.0
QUANT_SUFFIXES = ("attn.wq", "attn.wk", "attn.wv", "attn.wo", "attn.gate", "mlp.up", "mlp.gate", "mlp.down")
FULL_PRECISION = ("attn.gate", "attn.wo", "mlp.down")
DT_SIZE = {"BF16": 2, "F16": 2, "F32": 4, "F8_E4M3": 1, "F8_E5M2": 1, "U8": 1, "I64": 8, "I32": 4}


def read_header(path):
    with open(path, "rb") as f:
        n = struct.unpack("<Q", f.read(8))[0]
        h = json.loads(f.read(n))
    return h, 8 + n


def fp8_name(name):
    base = os.path.basename(name)
    stem = base[:-len(".safetensors")] if base.endswith(".safetensors") else base
    for tag in ("_bf16", "_fp16", "_fp32"):
        if stem.lower().endswith(tag):
            stem = stem[:-len(tag)]
            break
    return os.path.join(os.path.dirname(name), stem + "_fp8_scaled.safetensors")


def is_quantized(path):
    try:
        h, _ = read_header(path)
    except Exception:
        return False
    md = h.get("__metadata__") or {}
    return "_quantization_metadata" in md or any(v.get("dtype", "").startswith("F8") for k, v in h.items() if k != "__metadata__")


def can_convert(path):
    """bf16/fp16-модель Krea 2 (по именам слоёв), ещё не fp8."""
    try:
        h, _ = read_header(path)
    except Exception:
        return False
    if is_quantized(path):
        return False
    layers = [k[:-len(".weight")] for k, v in h.items()
              if k != "__metadata__" and k.endswith(".weight") and v["dtype"] in ("BF16", "F16")
              and len(v["shape"]) == 2 and k[:-len(".weight")].endswith(QUANT_SUFFIXES)]
    return len(layers) >= 100


def _status(path, **kw):
    if not path:
        return
    kw["time"] = time.time()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(kw, f, ensure_ascii=False)
    os.replace(tmp, path)


def convert(src, dst, status=None):
    import torch
    h, data_start = read_header(src)
    meta = dict(h.pop("__metadata__", None) or {})
    names = list(h.keys())
    quant = {k[:-len(".weight")] for k in names
             if k.endswith(".weight") and h[k]["dtype"] in ("BF16", "F16", "F32") and len(h[k]["shape"]) == 2
             and k[:-len(".weight")].endswith(QUANT_SUFFIXES)}
    if len(quant) < 100:
        raise RuntimeError("Это не похоже на модель Krea 2 в bf16 — переводить нечего.")

    # новый заголовок: порядок тензоров как в исходнике, у слоёв fp8 — ещё шкала
    out = []                       # (имя, dtype, shape, откуда, что делать)
    for k in names:
        v = h[k]
        layer = k[:-len(".weight")] if k.endswith(".weight") else None
        if layer in quant:
            out.append((k, "F8_E4M3", v["shape"], k, "q"))
            out.append((layer + ".weight_scale", "F32", [], k, "s"))
        else:
            out.append((k, v["dtype"], v["shape"], k, "copy"))
    hdr, off = {}, 0
    for name, dt, shape, _, _ in out:
        n = DT_SIZE[dt]
        for s in shape:
            n *= s
        hdr[name] = {"dtype": dt, "shape": shape, "data_offsets": [off, off + n]}
        off += n
    layers = {}
    for layer in sorted(quant):
        conf = {"format": "float8_e4m3fn"}
        if layer.endswith(FULL_PRECISION):
            conf["full_precision_matrix_mult"] = True
        layers[layer] = conf
    meta["_quantization_metadata"] = json.dumps({"layers": layers})
    meta["krea_studio_fp8"] = "fp8 scaled copy of " + os.path.basename(src)
    meta.setdefault("format", "pt")
    hdr["__metadata__"] = {k: str(v) for k, v in meta.items()}
    hb = json.dumps(hdr, separators=(",", ":")).encode("utf-8")
    hb += b" " * ((8 - len(hb) % 8) % 8)

    import shutil
    free = shutil.disk_usage(os.path.dirname(os.path.abspath(dst))).free
    if free < off + (1 << 30):
        raise RuntimeError(f"Мало места на диске: нужно {off / 2**30:.1f} ГБ, свободно {free / 2**30:.1f} ГБ.")

    tdt = {"BF16": torch.bfloat16, "F16": torch.float16, "F32": torch.float32}
    part = dst + ".part"
    total, done, t0 = len(out), 0, time.time()
    worst = 0.0
    scales = {}
    quant_seen = []
    with open(src, "rb") as fi, open(part, "wb") as fo:
        fo.write(struct.pack("<Q", len(hb)))
        fo.write(hb)
        for name, dt, shape, srck, how in out:
            sv = h[srck]
            a, b = sv["data_offsets"]
            if how == "s":
                fo.write(struct.pack("<f", scales.pop(srck)))
            else:
                fi.seek(data_start + a)
                raw = fi.read(b - a)
                if how == "copy":
                    fo.write(raw)
                else:
                    w = torch.frombuffer(bytearray(raw), dtype=tdt[sv["dtype"]]).reshape(sv["shape"]).float()
                    amax = float(w.abs().max())
                    scale = max(amax / FP8_MAX, 1e-12)
                    q = (w / scale).clamp_(-FP8_MAX, FP8_MAX).to(torch.float8_e4m3fn)
                    if len(quant_seen) % 32 == 0:   # выборочная проверка точности
                        err = float(((q.float() * scale - w).norm() / max(float(w.norm()), 1e-12)))
                        worst = max(worst, err)
                    scales[srck] = scale
                    quant_seen.append(srck)
                    fo.write(q.view(torch.uint8).numpy().tobytes())
                    del w, q
            done += 1
            if done % 8 == 0 or done == total:
                el = time.time() - t0
                left = el / done * (total - done)
                _status(status, state="work", pct=round(100 * done / total, 1), left=round(left), src=os.path.basename(src))
    if os.path.getsize(part) != 8 + len(hb) + off:
        raise RuntimeError("Файл записался не целиком.")
    os.replace(part, dst)
    return {"size": os.path.getsize(dst), "layers": len(quant), "err": round(worst, 4), "sec": round(time.time() - t0)}


if __name__ == "__main__":
    src, dst = sys.argv[1], sys.argv[2]
    st = sys.argv[3] if len(sys.argv) > 3 else None
    try:
        _status(st, state="work", pct=0, left=0, src=os.path.basename(src))
        r = convert(src, dst, st)
        _status(st, state="done", pct=100, left=0, src=os.path.basename(src), dst=os.path.basename(dst), **r)
        print(json.dumps(r))
    except Exception as e:
        try:
            if os.path.exists(dst + ".part"):
                os.remove(dst + ".part")
        except Exception:
            pass
        _status(st, state="error", error=str(e), src=os.path.basename(src))
        print("ОШИБКА:", e, file=sys.stderr)
        sys.exit(1)
