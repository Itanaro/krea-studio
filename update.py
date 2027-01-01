# -*- coding: utf-8 -*-
"""Версия, обновление из GitHub, перезапуск движка, журнал ComfyUI, выключение Krea после закрытия окна."""
import asyncio, datetime, json, os, re, subprocess, time

from aiohttp import web
from server import PromptServer

from .base import DATA, ENGINE, HERE, HOME, NOWIN, _read_json, routes
from .fastcopy import _fp8_proc


REPO = "Itanaro/krea-studio"
RAW_VERSION = f"https://raw.githubusercontent.com/{REPO}/main/version.json"
ZIP_URL = f"https://codeload.github.com/{REPO}/zip/refs/heads/main"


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
