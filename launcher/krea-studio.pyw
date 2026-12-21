# -*- coding: utf-8 -*-
"""Krea студия: включает Krea (krea-engine.ps1, скрыто) и открывает окно студии.

Запускается ярлыком через pythonw.exe из ComfyUI — без чёрных окон и без VBScript
(в свежих Windows VBScript выключают, и ярлык на .vbs молча не работает).
Лежит в <папка Krea>\\krea-studio\\, движок — в <папка Krea>\\krea-engine.ps1.
"""
import os, subprocess, sys, time, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LOG = os.path.join(HERE, "launcher.log")
NOWIN = 0x08000000   # CREATE_NO_WINDOW


def log(m):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%d.%m %H:%M:%S  ") + m + "\n")
    except Exception:
        pass


def edge():
    """Путь к Microsoft Edge (окно --app без вкладок и адресной строки)."""
    try:
        import winreg
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe") as k:
                    p = winreg.QueryValue(k, None)
                    if p and os.path.isfile(p.strip('"')):
                        return p.strip('"')
            except OSError:
                pass
    except Exception:
        pass
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if base:
            p = os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe")
            if os.path.isfile(p):
                return p
    return None


def main():
    engine = os.path.join(ROOT, "krea-engine.ps1")
    if os.path.isfile(engine):
        subprocess.Popen(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
                          "-File", engine, "-Quiet", "-Owner", "studio"], creationflags=NOWIN, close_fds=True)
        log("включаю движок")
    else:
        log("нет " + engine)
    page = os.path.join(HERE, "start.html")
    url = "file:///" + page.replace("\\", "/")
    e = edge()
    if e:
        subprocess.Popen([e, "--app=" + url, "--window-size=1500,950"], close_fds=True)
        log("открыла окно в Edge")
    else:
        os.startfile(page)   # нет Edge — в браузере по умолчанию
        log("Edge не нашла, открыла в браузере по умолчанию")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log("ошибка: " + traceback.format_exc())
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, "Krea студия не запустилась.\nПодробности: " + LOG, "Krea", 0x10)
        except Exception:
            pass
        sys.exit(1)
