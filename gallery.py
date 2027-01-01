# -*- coding: utf-8 -*-
"""Готовые картинки: список, превью, Корзина, показать в папке, лист сравнения лор."""
import asyncio, datetime, json, os, subprocess

from aiohttp import web
import folder_paths

from .base import OUT_SUB, routes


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
