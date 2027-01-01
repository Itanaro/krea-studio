# -*- coding: utf-8 -*-
"""Замерщик видеокарты: /krea/api/gpu."""
import asyncio, os, subprocess, time

from aiohttp import web

from .base import NOWIN, routes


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
