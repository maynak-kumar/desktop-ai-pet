"""Bounded synthetic speed checks, independent of Gemini credentials and audio."""
import os
import threading
import time


def measure():
    import http.client
    conn = http.client.HTTPSConnection("speed.cloudflare.com", timeout=4)
    size = 16384
    def transfer(data=None, n=0):
        start = time.monotonic()
        conn.request("POST" if data else "GET", "/__up" if data else f"/__down?bytes={n}",
                     body=data, headers={"Cache-Control":"no-cache"})
        response = conn.getresponse()
        body = response.read(size+1)
        if response.status != 200 or (not data and len(body) != n) or len(body)>size:
            raise ValueError("Invalid probe")
        return time.monotonic()-start
    try:
        transfer(n=1)
        base = transfer(n=1)
        upload = transfer(os.urandom(size))
        download = transfer(n=size)
        return tuple(size*8/1000/max(.001,t-base) for t in (upload,download))
    finally:
        conn.close()


class AutoVoice:
    def __init__(self):
        self.low = False
        self.good = 0
        self.last = None
        self.upload = 256
        self.lock = threading.Lock()

    def record(self, up, down):
        self.upload = up
        if up < 500 or down < 700:
            self.low = True
            self.good = 0
        elif up >= 750 and down >= 1000:
            self.good += 1
            if self.good >= 2:
                self.low = False
        else:
            self.good = 0

    def refresh(self):
        if not self.lock.acquire(False):
            return
        now = time.monotonic()
        if self.last is not None and now-self.last < 55:
            self.lock.release()
            return
        self.last = now
        def worker():
            try:
                self.record(*measure())
            except Exception:
                # Captive portals and blocked probes do not establish bandwidth.
                self.good = 0
            finally:
                self.lock.release()
        threading.Thread(target=worker, daemon=True, name="VoiceSpeed").start()
