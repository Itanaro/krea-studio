# -*- coding: utf-8 -*-
"""Докачка одной лоры с Hugging Face в фоне: файл появляется под своим именем только целым и проверенным."""
import hashlib, os, threading, time


class Download:
    def __init__(self, url, size, sha):
        self.url, self.size, self.sha = url, size, sha
        self.name = url.rsplit("/", 1)[-1]
        self._lock = threading.Lock()
        self._st = {"state": "", "pct": 0, "error": ""}

    def status(self):
        return dict(self._st)

    def start(self, folder):
        with self._lock:
            if self._st["state"] == "work":
                return
            self._st.update(state="work", pct=0, error="")
        threading.Thread(target=self._work, args=(folder,), daemon=True).start()

    def _work(self, folder):
        import urllib.request
        dst = os.path.join(folder, self.name)
        tmp = dst + ".part"
        try:
            sha, got = hashlib.sha256(), 0
            req = urllib.request.Request(self.url, headers={"User-Agent": "krea-studio"})
            with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
                while True:
                    b = r.read(1 << 20)
                    if not b:
                        break
                    f.write(b)
                    sha.update(b)
                    got += len(b)
                    self._st["pct"] = min(99, round(100 * got / self.size))
            if sha.hexdigest() != self.sha:
                raise RuntimeError("файл скачался не целиком, нажми ещё раз")
            os.replace(tmp, dst)
            self._st.update(state="done", pct=100, time=time.time())
        except Exception as e:
            try:
                os.remove(tmp)
            except OSError:
                pass
            msg = str(e)
            if "urlopen" in msg or "timed out" in msg or "getaddrinfo" in msg:
                msg = "сайт huggingface.co не открывается (может помочь VPN)"
            self._st.update(state="error", error=msg, time=time.time())
