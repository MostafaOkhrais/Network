"""Real speed-test engine (stdlib only).

Everything here measures real traffic against Cloudflare's public speed-test
edge (speed.cloudflare.com):
  * Ping     - many HTTPS round trips on one kept-alive connection (min/avg/jitter/loss)
  * Download - several parallel connections pulling random data; bytes are
               counted as they arrive, slow-start warm-up is excluded
  * Upload   - several parallel connections pushing incompressible random
               data; bytes are counted as they are handed to the network
Nothing is simulated or estimated from a tiny sample.
"""
import http.client
import json
import os
import ssl
import statistics
import threading
import time

HOST = "speed.cloudflare.com"
TIMEOUT = 8
WARMUP = 2.5          # seconds ignored (TCP slow start)
DURATION = 10.0       # seconds measured after warm-up
DL_THREADS = 6
UL_THREADS = 4
DL_CHUNK = 25_000_000
UL_CHUNK = 2_000_000
_CTX = ssl.create_default_context()
_PAYLOAD = os.urandom(256 * 1024)  # incompressible, so compression can't fake speed


def _conn():
    return http.client.HTTPSConnection(HOST, timeout=TIMEOUT, context=_CTX)


def server_info():
    """Your public IP and the Cloudflare data-centre you are testing against."""
    try:
        c = _conn()
        c.request("GET", "/cdn-cgi/trace")
        d = dict(l.split("=", 1) for l in c.getresponse().read().decode().splitlines() if "=" in l)
        c.close()
        return {"ip": d.get("ip", "?"), "colo": d.get("colo", "?"), "country": d.get("loc", "?")}
    except Exception:
        return {}


def measure_ping(on_update=None, count=25):
    """Returns dict(min, avg, jitter, loss) in ms / percent."""
    samples, lost = [], 0
    c = _conn()
    try:
        c.request("GET", "/__down?bytes=0")  # open TLS + warm up, not counted
        c.getresponse().read()
    except Exception:
        pass
    for i in range(count):
        try:
            t = time.perf_counter()
            c.request("GET", "/__down?bytes=0", headers={"Cache-Control": "no-cache"})
            c.getresponse().read()
            samples.append((time.perf_counter() - t) * 1000)
        except Exception:
            lost += 1
            c.close()
            c = _conn()
        if on_update:
            on_update(samples[-1] if samples else None, (i + 1) / count)
        time.sleep(0.05)
    c.close()
    if not samples:
        raise RuntimeError("No ping replies - check your internet connection")
    jitter = (statistics.mean(abs(a - b) for a, b in zip(samples, samples[1:]))
              if len(samples) > 1 else 0.0)
    return {"min": min(samples), "avg": statistics.mean(samples),
            "jitter": jitter, "loss": lost * 100 / count}


class _Counter:
    def __init__(self):
        self.n = 0
        self.lock = threading.Lock()

    def add(self, k):
        with self.lock:
            self.n += k


def _run(worker, threads, on_update):
    """Run workers, sample the byte counter, return Mbit/s over the measured window."""
    counter, stop = _Counter(), threading.Event()
    errors = []
    ts = [threading.Thread(target=worker, args=(counter, stop, errors), daemon=True)
          for _ in range(threads)]
    for t in ts:
        t.start()
    start = time.perf_counter()
    base_n = base_t = None
    hist = []
    result = 0.0
    try:
        while True:
            time.sleep(0.1)
            now = time.perf_counter() - start
            n = counter.n
            hist.append((now, n))
            if base_t is None and now >= WARMUP:
                base_t, base_n = now, n
            # live speed: last ~1 second
            old = next((h for h in hist if h[0] >= now - 1.0), hist[0])
            if now > old[0]:
                live = (n - old[1]) * 8 / (now - old[0]) / 1e6
                frac = min(now / (WARMUP + DURATION), 1.0)
                if on_update:
                    on_update(live, frac)
            if base_t is not None and now - base_t >= DURATION:
                result = (n - base_n) * 8 / (now - base_t) / 1e6
                break
            if now > WARMUP + DURATION + 8 or (not any(t.is_alive() for t in ts)):
                if base_t is None or n == 0:
                    raise RuntimeError(errors[0] if errors else "Transfer failed")
                result = (n - base_n) * 8 / max(now - base_t, 0.1) / 1e6
                break
    finally:
        stop.set()
    return result


def measure_download(on_update=None):
    def worker(counter, stop, errors):
        c = _conn()
        try:
            while not stop.is_set():
                c.request("GET", f"/__down?bytes={DL_CHUNK}",
                          headers={"Cache-Control": "no-cache"})
                r = c.getresponse()
                while not stop.is_set():
                    b = r.read(65536)
                    if not b:
                        break
                    counter.add(len(b))
                if not stop.is_set():
                    r.read()
        except Exception as e:
            errors.append(str(e))
        finally:
            c.close()
    return _run(worker, DL_THREADS, on_update)


def measure_upload(on_update=None):
    def worker(counter, stop, errors):
        c = _conn()
        try:
            while not stop.is_set():
                c.putrequest("POST", "/__up")
                c.putheader("Content-Length", str(UL_CHUNK))
                c.putheader("Content-Type", "application/octet-stream")
                c.endheaders()
                sent = 0
                while sent < UL_CHUNK and not stop.is_set():
                    piece = _PAYLOAD[: min(len(_PAYLOAD), UL_CHUNK - sent)]
                    c.send(piece)
                    sent += len(piece)
                    counter.add(len(piece))
                if stop.is_set():
                    break
                c.getresponse().read()
        except Exception as e:
            errors.append(str(e))
        finally:
            c.close()
    return _run(worker, UL_THREADS, on_update)
