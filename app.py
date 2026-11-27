"""NetSpeed - a light, good-looking internet speed test with a desktop widget.

Windows: normal window (shows in the taskbar) + optional small desktop widget.
Idle cost is ~zero: no timers or threads run unless a test is in progress.
"""
import json
import os
import queue
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont

import engine

# ---- palette ---------------------------------------------------------
BG, PANEL, TRACK = "#0b0f19", "#151b2b", "#222b40"
FG, DIM = "#f1f4fb", "#7d889f"
C_PING, C_DL, C_UL = "#ffb547", "#2ee6a6", "#5aa9ff"
FONT = "Segoe UI" if sys.platform == "win32" else "DejaVu Sans"

STATE_FILE = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")),
                          "NetSpeed", "state.json") if sys.platform == "win32" \
    else os.path.expanduser("~/.netspeed.json")


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(st):
    try:
        os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(st, f)
    except Exception:
        pass


STR = {
    "en": dict(sub="Real measured speed", widget="Widget", widget_on="Widget ON", lang="عربي",
               ping="PING", down="DOWNLOAD", up="UPLOAD", ready="Ready", last_dl="Last download",
               p_ping="Measuring ping", p_down="Measuring download", p_up="Measuring upload",
               done="Completed", err="Connection error", start="START TEST",
               testing="TESTING...", again="TEST AGAIN", jitter="Jitter", loss="Loss", minp="Min",
               w_ping="PING ms", w_down="DOWN Mbps", w_up="UP Mbps", w_testing="testing...",
               w_hint="2x click", m_run="Run test", m_open="Open NetSpeed",
               m_top="Always on top", m_close="Close widget", never="no test yet",
               now="just now", mins="{n} min ago", hrs="{n} h ago", days="{n} d ago"),
    "ar": dict(sub="سرعة حقيقية مقاسة", widget="ويدجت", widget_on="ويدجت يعمل", lang="EN",
               ping="البنج", down="التحميل", up="الرفع", ready="جاهز", last_dl="آخر تحميل",
               p_ping="جارٍ قياس البنج", p_down="جارٍ قياس التحميل", p_up="جارٍ قياس الرفع",
               done="اكتمل الفحص", err="خطأ في الاتصال", start="ابدأ الفحص",
               testing="جارٍ الفحص...", again="افحص مرة أخرى", jitter="التذبذب", loss="الفقد",
               minp="الأدنى", w_ping="بنج ms", w_down="تحميل Mbps", w_up="رفع Mbps",
               w_testing="جارٍ الفحص...", w_hint="ضغطتان للفحص", m_run="ابدأ الفحص",
               m_open="فتح NetSpeed", m_top="دائماً في المقدمة", m_close="إغلاق الويدجت",
               never="لا يوجد فحص بعد", now="الآن", mins="قبل {n} دقيقة",
               hrs="قبل {n} ساعة", days="قبل {n} يوم"),
}
LANG = "en"


def tr(key):
    """Translated text, reshaped + bidi-fixed for Tk when Arabic."""
    txt = STR[LANG][key]
    return shape(txt)


def shape(txt):
    if LANG != "ar":
        return txt
    try:
        import arabic_reshaper
        from bidi import get_display
        return get_display(arabic_reshaper.reshape(txt))
    except Exception:
        return txt


def rrect(c, x1, y1, x2, y2, r, **kw):
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return c.create_polygon(pts, smooth=True, **kw)


def fmt(v, digits=1):
    if v is None:
        return "--"
    return f"{v:.0f}" if v >= 100 else f"{v:.{digits}f}"


def ago_raw(ts):
    t = STR[LANG]
    if not ts:
        return t["never"]
    m = int((time.time() - ts) / 60)
    if m < 1:
        return t["now"]
    if m < 60:
        return t["mins"].format(n=m)
    h = m // 60
    return t["hrs"].format(n=h) if h < 24 else t["days"].format(n=h // 24)


def ago(ts):
    return shape(ago_raw(ts))


def stats(jitter, loss, tail):
    t = STR[LANG]
    return shape(f"{t['jitter']} {jitter:.1f} ms  |  {t['loss']} {loss:.0f}%  |  {tail}")


class App(tk.Tk):
    W, H = 420, 640

    def __init__(self):
        super().__init__()
        self.S = max(1.0, self.winfo_fpixels("1i") / 96.0)
        u = self.u
        self.title("NetSpeed")
        self.configure(bg=BG)
        self.geometry(f"{u(self.W)}x{u(self.H)}")
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.dark_titlebar()

        self.state_d = load_state()
        global LANG
        LANG = self.state_d.get("lang", "en")
        self.last = self.state_d.get("last", {})
        self.q = queue.Queue()
        self.running = False
        self.phase = None
        self.target = self.disp = 0.0
        self.scale_max = 100
        self.widget = None
        self.ticking = False

        self.cv = tk.Canvas(self, width=u(self.W), height=u(self.H), bg=BG,
                            highlightthickness=0, bd=0)
        self.cv.pack()
        self.build_ui()
        self.show_last()
        if self.state_d.get("widget"):
            self.after(300, self.toggle_widget)

    # ---- helpers ------------------------------------------------------
    def u(self, x):
        return int(round(x * self.S))

    def f(self, size, bold=False):
        return (FONT, -self.u(size), "bold" if bold else "normal")

    def dark_titlebar(self):
        if sys.platform != "win32":
            return
        try:
            import ctypes
            self.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.winfo_id())
            v = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(v), 4)
        except Exception:
            pass

    # ---- drawing ------------------------------------------------------
    def build_ui(self):
        c, u = self.cv, self.u
        cx, cy, R = u(210), u(205), u(138)
        self.g = (cx, cy, R)
        c.create_text(u(24), u(26), anchor="w", text="NetSpeed", fill=FG, font=self.f(20, True))
        self.info_t = c.create_text(u(24), u(52), anchor="w", text=tr("sub"),
                                    fill=DIM, font=self.f(11))
        # widget toggle (pill)
        self.wbtn_bg = rrect(c, u(318), u(14), u(396), u(40), u(13), fill=PANEL, outline="")
        self.wbtn_t = c.create_text(u(357), u(27), text=tr("widget"), fill=DIM, font=self.f(11, True))
        for i in (self.wbtn_bg, self.wbtn_t):
            c.tag_bind(i, "<Button-1>", lambda e: self.toggle_widget())
            c.tag_bind(i, "<Enter>", lambda e: c.config(cursor="hand2"))
            c.tag_bind(i, "<Leave>", lambda e: c.config(cursor=""))

        # language pill
        self.lbtn_bg = rrect(c, u(262), u(14), u(308), u(40), u(13), fill=PANEL, outline="")
        self.lbtn_t = c.create_text(u(285), u(27), text=STR[LANG]["lang"], fill=FG, font=self.f(11, True))
        for i in (self.lbtn_bg, self.lbtn_t):
            c.tag_bind(i, "<Button-1>", lambda e: self.toggle_lang())
            c.tag_bind(i, "<Enter>", lambda e: c.config(cursor="hand2"))
            c.tag_bind(i, "<Leave>", lambda e: c.config(cursor=""))

        # gauge
        box = (cx - R, cy - R, cx + R, cy + R)
        w = u(18)
        c.create_arc(*box, start=225, extent=-270, style="arc", width=w, outline=TRACK)
        self.arc = c.create_arc(*box, start=225, extent=-0.01, style="arc", width=w, outline=C_DL)
        self.val_t = c.create_text(cx, cy - u(8), text="--", fill=FG, font=self.f(58, True))
        self.unit_t = c.create_text(cx, cy + u(42), text="Mbps", fill=DIM, font=self.f(14))
        self.phase_t = c.create_text(cx, cy + u(100), text=tr("ready"), fill=DIM, font=self.f(13, True))

        # tiles
        self.tiles = {}
        x, tw, gap, ty, th = u(24), u(112), u(10), u(400), u(92)
        for key, title, unit, col in (("ping", tr("ping"), "ms", C_PING),
                                      ("down", tr("down"), "Mbps", C_DL),
                                      ("up", tr("up"), "Mbps", C_UL)):
            rrect(c, x, ty, x + tw, ty + th, u(16), fill=PANEL, outline="")
            c.create_oval(x + u(14), ty + u(16), x + u(22), ty + u(24), fill=col, outline="")
            c.create_text(x + u(30), ty + u(20), anchor="w", text=title, fill=DIM, font=self.f(10, True))
            t = c.create_text(x + tw // 2, ty + u(52), text="--", fill=FG, font=self.f(28, True))
            c.create_text(x + tw // 2, ty + u(77), text=unit, fill=DIM, font=self.f(10))
            self.tiles[key] = t
            x += tw + gap
        self.extra_t = c.create_text(u(210), u(515), text="", fill=DIM, font=self.f(11))

        # start button
        bx1, by1, bx2, by2 = u(70), u(550), u(350), u(606)
        self.btn_bg = rrect(c, bx1, by1, bx2, by2, u(28), fill=C_DL, outline="")
        self.btn_t = c.create_text(u(210), u(578), text=tr("start"), fill="#04241a",
                                   font=self.f(16, True))
        for i in (self.btn_bg, self.btn_t):
            c.tag_bind(i, "<Button-1>", lambda e: self.start())
            c.tag_bind(i, "<Enter>", lambda e: self.hover(True))
            c.tag_bind(i, "<Leave>", lambda e: self.hover(False))

    def hover(self, on):
        if self.running:
            return
        self.cv.config(cursor="hand2" if on else "")
        self.cv.itemconfig(self.btn_bg, fill="#5ff0bb" if on else C_DL)

    def set_gauge(self, value, color, unit):
        cx, cy, R = self.g
        frac = max(0.0, min(value / self.scale_max, 1.0))
        self.cv.itemconfig(self.arc, extent=-max(270 * frac, 0.01), outline=color)
        self.cv.itemconfig(self.val_t, text=fmt(value))
        self.cv.itemconfig(self.unit_t, text=unit)

    def show_last(self):
        l = self.last
        for k in ("ping", "down", "up"):
            self.cv.itemconfig(self.tiles[k], text=fmt(l.get(k), 0 if k == "ping" else 1))
        if l:
            self.cv.itemconfig(self.extra_t, text=stats(l.get('jitter', 0), l.get('loss', 0), ago_raw(l.get('time'))))
            self.cv.itemconfig(self.val_t, text=fmt(l.get("down")))
            self.scale_max = self.pick_scale(l.get("down") or 0)
            self.set_gauge(l.get("down") or 0, C_DL, "Mbps")
            self.cv.itemconfig(self.phase_t, text=tr("last_dl"))
        self.update_widget()

    @staticmethod
    def pick_scale(v):
        for s in (10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000):
            if v <= s * 0.9:
                return s
        return 10000

    # ---- test control -------------------------------------------------
    def start(self):
        if self.running:
            return
        self.running = True
        self.cv.itemconfig(self.btn_bg, fill=TRACK)
        self.cv.itemconfig(self.btn_t, text=tr("testing"), fill=DIM)
        self.cv.config(cursor="")
        for k in self.tiles:
            self.cv.itemconfig(self.tiles[k], text="--")
        self.cv.itemconfig(self.extra_t, text="")
        self.new = {}
        self.set_phase("ping")
        threading.Thread(target=self.run_test, daemon=True).start()
        self.start_tick()

    def run_test(self):
        post = self.q.put
        try:
            post(("info", engine.server_info()))
            p = engine.measure_ping(lambda ms, fr: post(("live", "ping", ms, fr)))
            post(("result", "ping", p))
            post(("phase", "down"))
            d = engine.measure_download(lambda s, fr: post(("live", "down", s, fr)))
            post(("result", "down", d))
            post(("phase", "up"))
            u = engine.measure_upload(lambda s, fr: post(("live", "up", s, fr)))
            post(("result", "up", u))
            post(("done",))
        except Exception as e:
            post(("error", str(e)))

    PH = {"ping": (C_PING, "ms", "p_ping", 200),
          "down": (C_DL, "Mbps", "p_down", None),
          "up": (C_UL, "Mbps", "p_up", None)}

    def set_phase(self, ph):
        self.phase = ph
        col, unit, text, mx = self.PH[ph]
        self.scale_max = mx or 25
        self.target = self.disp = 0.0
        self.cv.itemconfig(self.phase_t, text=tr(text), fill=col)
        self.unit = unit
        self.update_widget()

    def start_tick(self):
        if not self.ticking:
            self.ticking = True
            self.tick()

    def tick(self):
        try:
            while True:
                m = self.q.get_nowait()
                self.handle(m)
        except queue.Empty:
            pass
        if self.phase:
            col, unit = self.PH[self.phase][0], self.PH[self.phase][1]
            while self.phase != "ping" and self.target > self.scale_max * 0.92 and self.scale_max < 10000:
                self.scale_max = self.pick_scale(self.target * 1.15)
            self.disp += (self.target - self.disp) * 0.25
            self.set_gauge(self.disp, col, unit)
        if self.running or abs(self.disp - self.target) > 0.05:
            self.after(33, self.tick)
        else:
            self.ticking = False

    def handle(self, m):
        k = m[0]
        if k == "info":
            i = m[1]
            if i:
                self.cv.itemconfig(self.info_t, text=f"{i['ip']}  -  Cloudflare {i['colo']}")
        elif k == "live":
            self.target = m[2] if m[2] is not None else self.target
            self.live_widget(m[1], self.target)
        elif k == "phase":
            self.set_phase(m[1])
        elif k == "result":
            key, v = m[1], m[2]
            self.live_widget(key, v["avg"] if key == "ping" else v)
            if key == "ping":
                self.new.update(ping=v["avg"], jitter=v["jitter"], loss=v["loss"])
                self.cv.itemconfig(self.tiles["ping"], text=fmt(v["avg"], 0))
                self.cv.itemconfig(self.extra_t, text=stats(v["jitter"], v["loss"], f"{STR[LANG]['minp']} {v['min']:.0f} ms"))
            else:
                self.new[key] = v
                self.cv.itemconfig(self.tiles[key], text=fmt(v))
                self.target = v
        elif k == "done":
            self.finish(True)
        elif k == "error":
            self.finish(False, m[1])

    def finish(self, ok, err=""):
        self.running = False
        self.phase = None
        if ok:
            self.new["time"] = time.time()
            self.last = self.new
            self.state_d["last"] = self.last
            save_state(self.state_d)
            self.show_last()
            self.cv.itemconfig(self.phase_t, text=tr("done"), fill=C_DL)
        else:
            self.cv.itemconfig(self.phase_t, text=tr("err"), fill="#ff6b6b")
            self.cv.itemconfig(self.extra_t, text=err[:60])
            self.show_last_tiles_only()
        self.cv.itemconfig(self.btn_bg, fill=C_DL)
        self.cv.itemconfig(self.btn_t, text=tr("again"), fill="#04241a")
        self.update_widget()

    def show_last_tiles_only(self):
        for k in ("ping", "down", "up"):
            self.cv.itemconfig(self.tiles[k], text=fmt(self.last.get(k), 0 if k == "ping" else 1))

    # ---- widget -------------------------------------------------------
    def toggle_widget(self):
        if self.widget:
            self.widget.destroy()
            self.widget = None
            self.state_d["widget"] = False
            self.cv.itemconfig(self.wbtn_t, text=tr("widget"), fill=DIM)
        else:
            self.widget = Widget(self)
            self.state_d["widget"] = True
            self.cv.itemconfig(self.wbtn_t, text=tr("widget_on"), fill=C_DL)
        save_state(self.state_d)

    def toggle_lang(self):
        global LANG
        if self.running:
            return
        LANG = "ar" if LANG == "en" else "en"
        self.state_d["lang"] = LANG
        save_state(self.state_d)
        self.cv.delete("all")
        self.build_ui()
        if self.widget:
            self.widget.destroy()
            self.widget = Widget(self)
            self.cv.itemconfig(self.wbtn_t, text=tr("widget_on"), fill=C_DL)
        self.show_last()

    def update_widget(self):
        if self.widget:
            self.widget.refresh()

    def live_widget(self, key, v):
        if self.widget:
            self.widget.live(key, v)

    def on_close(self):
        save_state(self.state_d)
        self.destroy()


class Widget(tk.Toplevel):
    """Small draggable desktop widget. Double-click = run test, right-click = menu."""
    W, H = 250, 118

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        u, self.u = app.u, app.u
        self.overrideredirect(True)
        self.attributes("-alpha", 0.96)
        self.topmost = bool(app.state_d.get("topmost", False))
        self.attributes("-topmost", self.topmost)
        x, y = app.state_d.get("wpos", (app.winfo_screenwidth() - u(self.W) - 40, 60))
        x = min(max(0, x), app.winfo_screenwidth() - 60)
        y = min(max(0, y), app.winfo_screenheight() - 60)
        self.geometry(f"{u(self.W)}x{u(self.H)}+{x}+{y}")
        key = "#010101"
        self.configure(bg=key)
        if sys.platform == "win32":
            self.attributes("-transparentcolor", key)
        self.cv = tk.Canvas(self, width=u(self.W), height=u(self.H), bg=key,
                            highlightthickness=0, bd=0)
        self.cv.pack()
        c = self.cv
        rrect(c, 1, 1, u(self.W) - 1, u(self.H) - 1, u(20), fill=BG, outline=TRACK)
        c.create_text(u(18), u(18), anchor="w", text="NetSpeed", fill=FG, font=app.f(12, True))
        self.sub = c.create_text(u(self.W - 18), u(18), anchor="e", text="", fill=DIM, font=app.f(10))
        self.vals = {}
        for i, (k, title, col) in enumerate((("ping", tr("w_ping"), C_PING),
                                             ("down", tr("w_down"), C_DL),
                                             ("up", tr("w_up"), C_UL))):
            cx = u(18 + 38 + i * 77)
            self.vals[k] = (c.create_text(cx, u(62), text="--", fill=col, font=app.f(24, True)),
                            col)
            c.create_text(cx, u(94), text=title, fill=DIM, font=app.f(9, True))
        c.bind("<ButtonPress-1>", self.press)
        c.bind("<B1-Motion>", self.drag)
        c.bind("<ButtonRelease-1>", self.release)
        c.bind("<Double-Button-1>", lambda e: app.start())
        c.bind("<Button-3>", self.menu)
        self.m = tk.Menu(self, tearoff=0, bg=PANEL, fg=FG, activebackground=C_DL,
                         activeforeground="#04241a", bd=0)
        self.m.add_command(label=tr("m_run"), command=app.start)
        self.m.add_command(label=tr("m_open"), command=self.open_app)
        self.m.add_command(label=tr("m_top"), command=self.flip_top)
        self.m.add_separator()
        self.m.add_command(label=tr("m_close"), command=app.toggle_widget)
        self.refresh()

    def press(self, e):
        self.ox, self.oy = e.x_root - self.winfo_x(), e.y_root - self.winfo_y()

    def drag(self, e):
        self.geometry(f"+{e.x_root - self.ox}+{e.y_root - self.oy}")

    def release(self, e):
        self.app.state_d["wpos"] = (self.winfo_x(), self.winfo_y())
        save_state(self.app.state_d)

    def menu(self, e):
        self.m.tk_popup(e.x_root, e.y_root)

    def open_app(self):
        self.app.deiconify()
        self.app.lift()

    def flip_top(self):
        self.topmost = not self.topmost
        self.attributes("-topmost", self.topmost)
        self.app.state_d["topmost"] = self.topmost
        save_state(self.app.state_d)

    def refresh(self):
        a = self.app
        if a.running:
            self.cv.itemconfig(self.sub, text=tr("w_testing"))
            return
        for k, (item, col) in self.vals.items():
            self.cv.itemconfig(item, text=fmt(a.last.get(k), 0 if k == "ping" else 1) if a.last.get(k) is not None else "--")
        self.cv.itemconfig(self.sub, text=ago(a.last.get("time")) + "  " + tr("w_hint"))

    def live(self, key, v):
        self.cv.itemconfig(self.vals[key][0], text=fmt(v, 0 if key == "ping" else 1))


if __name__ == "__main__":
    App().mainloop()
