"""NetSpeed - simple, honest internet speed test for Windows (Tkinter GUI)."""
import queue
import threading
import tkinter as tk
from tkinter import ttk

import engine

BG, CARD, FG, DIM = "#10141c", "#1a2030", "#e8ecf4", "#8a94a8"
ACC_PING, ACC_DL, ACC_UL = "#f5b942", "#3ddc97", "#4da3ff"


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("NetSpeed")
        self.configure(bg=BG)
        self.geometry("620x470")
        self.resizable(False, False)
        self.q = queue.Queue()
        self.running = False

        tk.Label(self, text="NetSpeed", font=("Segoe UI", 20, "bold"),
                 bg=BG, fg=FG).pack(pady=(14, 0))
        self.info = tk.Label(self, text="Real measurement - Cloudflare network",
                             font=("Segoe UI", 9), bg=BG, fg=DIM)
        self.info.pack()

        row = tk.Frame(self, bg=BG)
        row.pack(pady=18, padx=16, fill="x")
        self.cards = {}
        for key, title, unit, color in (("ping", "PING", "ms", ACC_PING),
                                        ("down", "DOWNLOAD", "Mbps", ACC_DL),
                                        ("up", "UPLOAD", "Mbps", ACC_UL)):
            f = tk.Frame(row, bg=CARD, width=180, height=130)
            f.pack(side="left", expand=True, fill="both", padx=6)
            f.pack_propagate(False)
            tk.Label(f, text=title, font=("Segoe UI", 9, "bold"), bg=CARD, fg=DIM).pack(pady=(14, 0))
            v = tk.Label(f, text="--", font=("Segoe UI", 28, "bold"), bg=CARD, fg=color)
            v.pack(pady=(6, 0))
            tk.Label(f, text=unit, font=("Segoe UI", 9), bg=CARD, fg=DIM).pack()
            self.cards[key] = v

        self.extra = tk.Label(self, text="Jitter: --    Packet loss: --", font=("Segoe UI", 10),
                              bg=BG, fg=DIM)
        self.extra.pack()

        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("N.Horizontal.TProgressbar", troughcolor=CARD, background=ACC_DL,
                        bordercolor=BG, lightcolor=ACC_DL, darkcolor=ACC_DL)
        self.bar = ttk.Progressbar(self, style="N.Horizontal.TProgressbar", maximum=1.0, length=560)
        self.bar.pack(pady=(18, 4))
        self.status = tk.Label(self, text="Ready", font=("Segoe UI", 10), bg=BG, fg=FG)
        self.status.pack()

        self.btn = tk.Button(self, text="START TEST", font=("Segoe UI", 13, "bold"),
                             bg=ACC_DL, fg="#06210f", activebackground="#2fb97c", bd=0,
                             padx=40, pady=8, cursor="hand2", command=self.start)
        self.btn.pack(pady=16)
        self.after(100, self.poll)

    # --- worker side -------------------------------------------------
    def run_test(self):
        post = self.q.put
        try:
            post(("info", engine.server_info()))
            post(("status", "Measuring ping..."))
            p = engine.measure_ping(lambda ms, f: post(("ping_live", ms, f)))
            post(("ping", p))
            post(("status", "Measuring download speed..."))
            d = engine.measure_download(lambda s, f: post(("live", "down", s, f)))
            post(("down", d))
            post(("status", "Measuring upload speed..."))
            u = engine.measure_upload(lambda s, f: post(("live", "up", s, f)))
            post(("up", u))
            post(("done", None))
        except Exception as e:
            post(("error", str(e)))

    # --- UI side -----------------------------------------------------
    def start(self):
        if self.running:
            return
        self.running = True
        self.btn.config(state="disabled", text="TESTING...")
        for v in self.cards.values():
            v.config(text="--")
        self.extra.config(text="Jitter: --    Packet loss: --")
        self.bar["value"] = 0
        threading.Thread(target=self.run_test, daemon=True).start()

    def poll(self):
        try:
            while True:
                m = self.q.get_nowait()
                k = m[0]
                if k == "info" and m[1]:
                    i = m[1]
                    self.info.config(text=f"Your IP: {i['ip']}   |   Server: Cloudflare {i['colo']} ({i['country']})")
                elif k == "status":
                    self.status.config(text=m[1])
                elif k == "ping_live":
                    self.bar["value"] = m[2]
                    if m[1] is not None:
                        self.cards["ping"].config(text=f"{m[1]:.0f}")
                elif k == "ping":
                    p = m[1]
                    self.cards["ping"].config(text=f"{p['avg']:.0f}")
                    self.extra.config(text=f"Jitter: {p['jitter']:.1f} ms    Packet loss: {p['loss']:.0f}%    Min ping: {p['min']:.0f} ms")
                elif k == "live":
                    self.cards[m[1]].config(text=f"{m[2]:.1f}")
                    self.bar["value"] = m[3]
                elif k in ("down", "up"):
                    self.cards[k].config(text=f"{m[1]:.1f}")
                elif k == "done":
                    self.finish("Done - results are real measured transfers")
                elif k == "error":
                    self.finish("Error: " + m[1])
        except queue.Empty:
            pass
        self.after(100, self.poll)

    def finish(self, text):
        self.running = False
        self.status.config(text=text)
        self.btn.config(state="normal", text="TEST AGAIN")


if __name__ == "__main__":
    App().mainloop()
