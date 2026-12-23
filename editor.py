#!/usr/bin/env python3
"""Draw the trackball's pointer curve. Drag a point and let go to try it; it lasts while this app is open. "Apply to system" keeps it.
Double-click = add a point, right-click = remove one, arrow keys = nudge, Tab = next point, Ctrl+Z = undo."""
import collections, fcntl, json, math, os, re, subprocess, sys, threading, time
import gi
gi.require_version("Gdk", "3.0"); gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk
import challenge as G
import follow as F
import curve as C
import glide as S

OLD = [(0, 1.0), (.15, 1.07), (.25, 1.36), (.4, 1.70), (.62, 2.02), (.87, 2.37), (1.25, 2.88), (1.75, 3.49), (10, 3.5)]  # measured on one trackball at speed setting 1.0
BG, GRID, INK, AMBER, BLUE, GREEN, RED = [tuple(int(h[i:i+2], 16) / 255 for i in (0, 2, 4)) for h in
    ("0f1318", "2c3540", "f2f5f8", "ffb524", "8cc4ff", "5fe08a", "ff8080")]
L, R, T, B = 86, 30, 92, 196
TOPS = (2, 3, 4, 6, 8, 10, 15, 20, 30)      # how high the chart can go; what a dot may be is C.FMAX
def viewpath(): return os.path.join(os.path.dirname(C.SAVE), "view.json")
CSS = b"""window{background:#0f1318} button{background:#26303b;color:#f2f5f8;border:2px solid #5b6b7c;border-radius:8px;
 padding:10px 16px;font-size:17px;font-weight:bold;box-shadow:none;text-shadow:none} button:hover{background:#3a4857}
 button.main{border-color:#ffb524} button:backdrop,button:backdrop label{color:#f2f5f8} button:disabled,button:disabled label,button:disabled:backdrop label{color:#8794a1;border-color:#3a4550} button.small { padding: 2px 14px; font-size: 18px; } #note { font-size: 19px; } #alarm { color: #ff9a8f; font-size: 19px; } label { color: #eef2f7; font-size: 17px; font-weight: bold; } entry { background: #26303a; color: #ffffff; caret-color: #ffffff; font-size: 19px; padding: 6px 12px; border: 2px solid #8a97a6; border-radius: 7px; } menuitem, menuitem label { font-size: 19px; padding: 6px; } """

DRAFTS, UNSAVED = 3, "Unsaved, "
FLAT = [[0, 1.0], [1, 1.0], [C.VMAX, 1.0]]
def clock(): return int(time.monotonic() * 1000) & 0xffffffff      # the same clock as the trackball's reports
def old(v):
    for (a, p), (b, q) in zip(OLD, OLD[1:]):
        if v <= b: return p + (q - p) * (v - a) / (b - a)
    return 3.5

class Reader(threading.Thread):
    """Follows the trackball's own movement through xinput, to show how fast it is being rolled."""
    def __init__(s):
        super().__init__(daemon=True); s.recent = collections.deque(maxlen=40); s.bins = [0] * 40; s.speed = 0; s.seen = 0; s.proc = None
        s.closing = False; s.tap = None; s.glide = None; s.all, s.speeds = collections.deque(maxlen=2000), collections.deque(maxlen=2000)
    def feed(s, tm, r, a=0):
        s.all.append((tm, r, a))
        if s.recent and not 0 <= tm - s.recent[-1][0] <= 60: s.recent.clear()
        s.recent.append((tm, r))
        w = [q for q in s.recent if tm - q[0] <= 60]
        if len(w) >= 3 and w[-1][0] > w[0][0]:
            s.speed = sum(q[1] for q in w[1:]) / (w[-1][0] - w[0][0]); s.seen = time.monotonic(); s.speeds.append(s.speed)
            s.bins[min(39, int(math.sqrt(min(s.speed, C.VMAX) / C.VMAX) * 40))] += 1
    def run(s):
        while not s.closing:
            try:
                i = C.x("list", "--id-only", C.DEV).strip()
                s.proc = subprocess.Popen(["stdbuf", "-oL", "xinput", "test-xi2", "--root", i], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
                s.dev = i; tm = 0; ax = {}
                for line in s.proc.stdout:
                    if line.startswith("EVENT"): 
                        if ax:
                            z = (0, 0); a, b = ax.get("0", z), ax.get("1", z)
                            if s.glide: k = s.glide.report(tm, a[1], b[1]); a, b = (a[1] * k, a[1]), (b[1] * k, b[1])   # the helper's own sum
                            s.feed(tm, math.hypot(a[1], b[1]), math.hypot(a[0], b[0]))
                            if s.tap: GLib.idle_add(s.tap, tm, a[1], b[1], a[0], b[0])
                        ax = {}
                    elif m := re.match(r"\s+time:\s+(\d+)", line): tm = int(m[1])
                    elif m := re.match(r"\s+([01]): (-?[\d.]+) \((-?[\d.]+)\)", line): ax[m[1]] = (float(m[2]), float(m[3]))
            except (subprocess.SubprocessError, OSError): pass
            if not s.closing: time.sleep(2)
    def restart(s):
        if s.proc and s.proc.poll() is None: s.proc.terminate()
    def close(s): s.closing = True; s.restart()

class Editor:
    def __init__(s, window=None, live=True):
        s.live, s.c, s.undo, s.sel, s.drag, s.before, s.msg = live, C.load(), [], None, False, None, ""
        s.state = C.state() if live else "on"; s.game = None; s.sm = bool(live and S.pid()); s.k = S.wanted(); s.sys = s.copy(), s.k; s.fix = s.keep = None; s.kept = False
        p = Gtk.CssProvider(); p.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), p, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        s.win = window or Gtk.Window(title="Trackball curve")
        s.win.set_default_size(1240, 880)
        s.box = box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); s.win.add(box)
        s.area = Gtk.DrawingArea(can_focus=True); s.area.set_size_request(1000, 640)
        over = Gtk.Overlay(); over.add(s.area); box.pack_start(over, True, True, 0); s.top = s.saved_top()
        s.zoom = z = Gtk.Box(spacing=8, halign=Gtk.Align.END, valign=Gtk.Align.START, margin_top=44, margin_end=R); over.add_overlay(z); s.zl = Gtk.Label(); z.pack_start(s.zl, False, False, 4); s.z = {}
        for k, t in ((-1, "-"), (1, "+")):
            s.z[k] = Gtk.Button(label=t); s.z[k].set_focus_on_click(False); s.z[k].get_style_context().add_class("small"); s.z[k].connect("clicked", lambda _, k=k: s.rescale(k)); z.pack_start(s.z[k], False, False, 0)
        s.area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.KEY_PRESS_MASK)
        for n, f in (("draw", s.draw), ("button-press-event", s.press), ("button-release-event", s.release), ("motion-notify-event", s.motion), ("scroll-event", s.scroll), ("key-press-event", s.key)): s.area.connect(n, f)
        s.row0 = row = Gtk.Box(spacing=12, margin_start=14, margin_end=14, margin_top=14, no_show_all=True); box.pack_start(row, False, False, 0)
        s.alarm = Gtk.Label(xalign=0, wrap=True); s.alarm.set_name("alarm"); row.pack_start(s.alarm, True, True, 0); s.b0 = {}
        for k, t, f in (("back", "Put it back", s.put_back), ("ok", "OK", s.dismiss)):
            s.b0[k] = Gtk.Button(label=t); s.b0[k].set_focus_on_click(False); s.b0[k].connect("clicked", f); row.pack_start(s.b0[k], False, False, 0)
        s.row1 = row = Gtk.Box(spacing=12, margin_start=14, margin_end=14, margin_top=14); box.pack_start(row, False, False, 0); s.b = {}
        s.note = Gtk.Label(xalign=0, wrap=True); s.note.set_name("note"); s.note.set_size_request(-1, 54); row.pack_start(s.note, True, True, 0)
        for k, t, f in (("back", "Back to system curve", s.go_back), ("apply", "Apply to system", s.apply_system)):
            s.b[k] = Gtk.Button(label=t); s.b[k].set_focus_on_click(False); s.b[k].connect("clicked", f); row.pack_start(s.b[k], False, False, 0)
        s.row = row = Gtk.Box(spacing=12, margin=14); box.pack_start(row, False, False, 0)
        for k, t, f in (("toggle", "", s.toggle), ("smooth", "", s.smooth), ("undo", "Undo", s.do_undo), ("slower", "All slower", lambda *_: s.scale(1/1.1)), ("faster", "All faster", lambda *_: s.scale(1.1)), ("flat", "Flat 1x", lambda *_: s.change([list(p) for p in FLAT])), ("jerk", "Smoothness test", lambda *_: s.start(jerk=True)), ("game", "Challenge", s.start), ("reset", "Starter curve", lambda *_: s.change([list(p) for p in C.DEFAULT]))):
            s.b[k] = Gtk.Button(label=t); s.b[k].set_focus_on_click(False); s.b[k].connect("clicked", f); row.pack_start(s.b[k], True, True, 0)
        s.row2 = row = Gtk.Box(spacing=12, margin_start=14, margin_end=14, margin_bottom=14); box.pack_start(row, False, False, 0)
        row.pack_start(Gtk.Label(label="Saved curves:"), False, False, 0)
        s.pick = Gtk.ComboBoxText.new_with_entry(); s.entry = s.pick.get_child(); s.entry.set_max_length(30); s.entry.set_placeholder_text("Pick one to try it, or type a name to save this one"); row.pack_start(s.pick, True, True, 0)
        for k, f in (("reload", s.reload), ("save", s.save_named), ("delete", s.delete_named)):
            s.b[k] = Gtk.Button(); s.b[k].set_focus_on_click(False); s.b[k].connect("clicked", f); row.pack_start(s.b[k], False, False, 0)
        s.rescale(0); s.name = ""; s.sure = s.line = None; s.fresh = False; s.fill(); s.remember(); s.match(); s.pick.connect("changed", s.picked); s.entry.connect("activate", s.save_named)
        if live:
            C.stop_trying(); subprocess.Popen([sys.executable, S.__file__, "guard", str(os.getpid())], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            if s.state != "gone": s.send(lambda: C.apply(s.c), "on")
        s.reader = Reader(); s.smoothing(s.k); s.refresh(); s.area.grab_focus()      # smooth unless it was switched off by hand
        if live: s.reader.start(); GLib.timeout_add(40, s.tick); GLib.timeout_add(2000, s.poll)
        s.win.connect("delete-event", s.closing)
        s.win.connect("destroy", lambda *_: (s.reader.close(), Gtk.main_quit()))
    # --- where things are on screen
    def size(s): a = s.area.get_allocation(); return a.width, a.height
    def px(s, v): return L + math.sqrt(v / C.VMAX) * (s.size()[0] - L - R)
    def py(s, f): return s.size()[1] - B - f / s.top * (s.size()[1] - T - B)
    def at(s, x, y):
        w, h = s.size(); u = min(1, max(0, (x - L) / (w - L - R)))
        return u * u * C.VMAX, min(s.top, max(C.FMIN, (h - B - y) / (h - T - B) * s.top))
    def hit(s, x, y):
        d, i = min((math.hypot(s.px(v) - x, s.py(f) - y), i) for i, (v, f) in enumerate(s.c) if f <= s.top) if any(f <= s.top for _, f in s.c) else (99, 0); return i if d < 28 else None
    # --- how high the chart goes. Only the picture changes, never the curve.
    def saved_top(s):
        try:
            with open(viewpath()) as f: t = json.load(f)["top"]
            return t if t in TOPS else 10
        except (OSError, ValueError, KeyError, TypeError): return 10
    def rescale(s, step):
        i = min(len(TOPS) - 1, max(0, TOPS.index(s.top) + step))
        if TOPS[i] != s.top: s.top = TOPS[i]; C.write(viewpath(), {"top": s.top})
        s.zl.set_text(f"Chart height: {s.top}x"); s.z[-1].set_sensitive(i > 0); s.z[1].set_sensitive(i < len(TOPS) - 1); s.area.queue_draw()
    def scroll(s, _, e):
        if not s.game and not s.drag and e.direction in (Gdk.ScrollDirection.UP, Gdk.ScrollDirection.DOWN): s.rescale(-1 if e.direction == Gdk.ScrollDirection.UP else 1)
        return True
    # --- changing the curve
    def send(s, f, then):
        if not s.live: s.state = then; return
        try: f(); s.state, s.msg = then, ""
        except (subprocess.SubprocessError, OSError): s.state = C.state(); s.msg = "" if s.state == "gone" else "The driver refused this curve. Press Undo."
    def commit(s, before, was=None):
        """Try the curve that is drawn now. before, was: the points and Smooth to go back to with Undo."""
        was = s.k if was is None else was
        if (before, was) != s.profile(): s.undo.append((before, was))
        s.use()
    def use(s):
        """The pointer gets the drawn curve. The system's own curve is only changed by apply_system."""
        C.try_out(s.c, s.k) if s.trying() else C.stop_trying()
        s.kept = False; s.send(lambda: C.apply(s.c), "on"); s.smoothing(s.k); s.remember(); s.match(); s.refresh()
    def trying(s): return s.profile() != s.sys
    def apply_system(s, *_): C.save(s.c); S.want(s.k); s.sys = (s.copy(), s.k); s.use()
    def go_back(s, *_): b, was = s.profile(); s.c, s.k = [list(p) for p in s.sys[0]], s.sys[1]; s.sel = None; s.commit(b, was)
    def label(s, p):
        """What to call a curve in a sentence."""
        n = next((n for n in sorted(C.named(), key=lambda n: (n != s.name, n.lower())) if C.named()[n] == p), None) or next((n for n, e in s.drafts().items() if (e["curve"], e["smooth"]) == p), None)
        return f'"{n}"' if n else "Flat 1x" if p[0] == FLAT else "the starter curve" if p[0] == C.DEFAULT else "the curve you had before"
    def change(s, new): b = s.c; s.c = new; s.sel = None if s.sel is None or s.sel >= len(new) else s.sel; s.commit(b)
    def scale(s, k): s.change([[v, round(min(C.FMAX, max(C.FMIN, f * k)), 3)] for v, f in s.c])
    def do_undo(s, *_):
        if s.undo:
            line = s.line if s.fresh else None; s.c, s.k = s.undo.pop(); s.sel = None; s.use()
            if line and s.line is None: s.drop(line)          # every change undone: nothing left to keep
    # --- curves saved by name. Picking one tries it; Undo goes back.
    def fill(s):
        s.listing(); s.show(s.name); s.labels()
    def listing(s):
        t = s.entry.get_text(); s.filling = True; s.pick.remove_all(); [s.pick.append_text(n) for n in s.all()]; s.entry.set_text(t); s.filling = False
    def show(s, n):
        """This name in the box, and marked in the list if it is there."""
        a = list(s.all()); s.filling = True; s.pick.set_active(a.index(n) if n in a else -1); s.entry.set_text(n); s.filling = False
    # --- drafts: the last few curves without a name, also kept after closing
    def drafts(s):
        """{what the list calls it: draft}, newest first."""
        d, out = C.named(), {}
        for e in C.drafts():
            t = time.localtime(e["when"]); n = base = UNSAVED + time.strftime("%H:%M" if t[:3] == time.localtime()[:3] else "%b %-d %H:%M", t); k = 2
            while n in out or n in d: n = f"{base} ({k})"; k += 1
            out[n] = e
        return dict(reversed(out.items()))
    def all(s): d = C.named(); return {**{n: d[n] for n in sorted(d, key=str.lower)}, **{n: (e["curve"], e["smooth"]) for n, e in s.drafts().items()}}
    def remember(s):
        """Keep the curve on screen, and the system's, as a draft while they have no name. Changes go on in the same draft until something else is picked or applied."""
        old = C.drafts(); d = [dict(e) for e in old if s.nameless((e["curve"], e["smooth"]))]; p = s.copy(), s.k
        find = lambda q: next((e for e in d if (e["curve"], e["smooth"]) == q), None)
        def add(q, when): d.append({"id": max([e["id"] for e in old + d], default=0) + 1, "when": int(when), "curve": q[0], "smooth": q[1]}); return d[-1]["id"]
        if s.nameless(s.sys) and not find(s.sys): add(s.sys, os.path.getmtime(C.SAVE) if os.path.exists(C.SAVE) else time.time())
        if p == s.sys or not s.nameless(p): s.line = None
        elif e := find(p):
            if e["id"] != s.line: s.line, s.fresh = e["id"], False
        elif s.line and (e := next((e for e in d if e["id"] == s.line), None)): e.update(curve=p[0], smooth=p[1], when=int(time.time()))
        else: s.line, s.fresh = add(p, time.time()), True
        d.sort(key=lambda e: (e["when"], e["id"]))
        while len(d) > DRAFTS: d.remove(next(e for e in d if e["id"] != s.line and (e["curve"], e["smooth"]) != s.sys))
        if d != old: C.write(C.draftpath(), d)
        s.listing()
    def drop(s, i): C.write(C.draftpath(), [e for e in C.drafts() if e["id"] != i]); s.listing(); s.match(); s.refresh()
    def profile(s): return s.c, s.k           # what a saved curve holds: the points, and Smooth on or off
    def match(s):
        """The curve in use is one of the saved ones: show that one as selected."""
        d = C.named()
        if d.get(s.name) != s.profile(): s.name = next((n for n in sorted(d, key=str.lower) if d[n] == s.profile()), s.name)
        if d.get(s.name) == s.profile(): s.show(s.name)
        elif not s.typed() or s.typed().startswith(UNSAVED): s.show(next((n for n, e in s.drafts().items() if (e["curve"], e["smooth"]) == s.profile()), s.name))
        elif s.typed() in d: s.show(s.typed())
    def typed(s): return " ".join(s.entry.get_text().split())
    def labels(s):
        n, d, free = s.typed(), s.all(), s.drafts(); s.b["save"].set_label("Replace it?" if s.sure == "save" else "Save"); s.b["delete"].set_label("Really delete?" if s.sure == "delete" else "Delete")
        s.b["reload"].set_label("Reload"); s.b["reload"].set_sensitive(n in d and d[n] != s.profile()); s.b["save"].set_sensitive(bool(n) and n not in free and d.get(n) != s.profile()); s.b["delete"].set_sensitive(n in d and not (n in free and d[n] == s.sys))
    def picked(s, *_):
        if s.filling: return
        s.sure = None; n = s.typed()
        if s.pick.get_active() < 0: return s.labels()
        if n in C.named() and s.unsaved(): GLib.idle_add(s.choose, n) if s.live else s.choose(n)      # after the list has closed
        else: s.reload()
        s.labels()
    def choose(s, n):
        """A saved name was picked while the curve on screen has no name: load that one, or save over it?"""
        r = s.which(n)
        if r == Gtk.ResponseType.OK: s.show(n); s.reload()
        elif r == Gtk.ResponseType.APPLY: s.store(n)
        else: s.show(s.name); s.match(); s.labels()
        return False
    def mine(s): return next((n for n, e in s.drafts().items() if (e["curve"], e["smooth"]) == s.profile()), "Unsaved")
    def which(s, n):
        return s.dialog_box("Not saved yet", f'You picked "{n}", but your curve is not saved yet.',
            f'Load it: your pointer gets "{n}". Your curve stays in the list as "{s.mine()}".\nSave over it: your curve becomes the new "{n}". The old one is replaced.',
            ("Load it", Gtk.ResponseType.OK), ("Save over it", Gtk.ResponseType.APPLY), ("Cancel", Gtk.ResponseType.CANCEL))
    def reload(s, *_):
        """Try the curve with the name in the box, as it was saved. Undo goes back."""
        n, d = s.typed(), s.all()
        if n in d: b, was = s.profile(); s.name = n if n in C.named() else ""; s.c, s.k = d[n]; s.line = None; s.sel = None; s.commit(b, was); s.area.grab_focus()
    def save_named(s, *_):
        n = s.typed()
        if not n or n in s.drafts(): return
        if n in C.named() and C.named()[n] != s.profile() and s.sure != "save": s.sure = "save"; return s.labels()    # a second click replaces it
        s.store(n)
    def store(s, n): C.keep(n, *s.profile()); s.name = n; s.sure = None; s.remember(); s.fill(); s.match(); s.refresh(); s.area.grab_focus(); s.area.queue_draw()
    def delete_named(s, *_):
        n = s.typed()
        if n not in s.all() or (n in s.drafts() and s.all()[n] == s.sys): return
        if s.sure != "delete": s.sure = "delete"; return s.labels()
        if n in (d := s.drafts()):
            here = s.profile() == s.all()[n]; i = d[n]["id"]; s.entry.set_text("")
            if here: s.go_back()                     # it was on screen: the system's curve comes back, Undo still has the draft
            s.sure = None; return s.drop(i)
        C.keep(n, None); s.name = "" if s.name == n else s.name; s.sure = None; s.fill(); s.remember(); s.match(); s.refresh()
    def nameless(s, p): return p not in C.named().values() and p[0] not in (FLAT, C.DEFAULT)
    def unsaved(s): return s.nameless(s.profile())       # two buttons bring those back
    def closing(s, *_):
        """True keeps the window open."""
        return (s.unsaved() or s.trying()) and not s.ask()
    def ask(s):
        """The warning. True = close anyway; Esc and Enter go back."""
        t, u = s.trying(), s.unsaved()
        say = "You are only trying this curve." if t else "This curve is not saved under a name."
        more = (f"If you close now, your pointer goes back to {s.label(s.sys)}." + (f'\nThis curve has no name yet. It stays in the list as "{s.mine()}".' if u else "\nThis curve stays in your saved list.") if t else
                f'Your system keeps using it. In the list it is called "{s.mine()}" for now.\nTo keep it for good: go back, type a name, click Save.')
        r = s.dialog_box("Trying a curve" if t else "Curve not saved", say, more, ("Close", Gtk.ResponseType.CLOSE), *([("Apply to system and close", Gtk.ResponseType.APPLY)] if t else []), ("Go back", Gtk.ResponseType.CANCEL))
        if r == Gtk.ResponseType.APPLY: s.apply_system()
        return r in (Gtk.ResponseType.CLOSE, Gtk.ResponseType.APPLY)
    def dialog_box(s, title, say, more, *buttons):
        """Asks and returns the answer. The last button is the safe one: Enter and Esc."""
        d = Gtk.Dialog(title=title, transient_for=s.win, modal=True); d.set_resizable(False); a = d.get_content_area(); a.set_spacing(14); a.set_border_width(24)
        big = Gtk.Label(xalign=0); big.set_markup(f'<span size="x-large">{GLib.markup_escape_text(say)}</span>')
        a.add(big); a.add(Gtk.Label(xalign=0, label=more))
        for t, r in buttons: b = d.add_button(t, r)
        b.get_style_context().add_class("main"); d.set_default_response(Gtk.ResponseType.CANCEL)
        s.dialog = d; d.show_all(); r = d.run(); d.destroy(); return r
    def called(s): c = C.named().get(s.name); return (": not saved yet" if s.unsaved() else "") if c is None else f': {s.name}' + ("" if c == s.profile() else " (changed)")
    def toggle(s, *_):
        if s.state == "on": s.smoothing(False); s.send(C.off, "off")          # only for comparing: the choice stays
        else: s.kept = False; s.send(lambda: C.apply(s.c), "on"); s.smoothing(s.k)
        s.refresh()
    def smoothing(s, on):
        if on != s.sm and s.live: (S.on if on else S.off)()
        s.sm = on; s.asked = time.monotonic()
    def smooth(s, *_):
        b, was = s.copy(), s.k; s.k = not s.sm; s.commit(b, was)
    # --- something outside this app changed what we set
    def warn(s, what, fix=None, keep=None):
        s.fix, s.keep = fix, keep; s.alarm.set_text(f"{time.strftime('%H:%M')}  Changed outside this app: {what}"); s.b0["back"].set_visible(bool(fix)); s.b0["ok"].show(); s.alarm.show(); s.row0.show()
        if s.live and not s.win.is_active():
            try: subprocess.Popen(["notify-send", "-u", "critical", "Trackball curve", "Changed outside the app: " + what], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError: pass
    def dismiss(s, *_): s.answer(s.keep)          # OK = the change may stay
    def put_back(s, *_): s.answer(s.fix)
    def answer(s, f): s.fix = s.keep = None; s.row0.hide(); f and f(); s.match(); s.refresh()
    def outside(s, now):
        """Compare what is really set with what this app set. Returns the driver state to go on with."""
        disk = C.load(), S.wanted()
        if disk != s.sys:
            old, follow = s.sys, not s.trying(); s.sys = disk
            def back():
                C.save(old[0]); S.want(old[1]); s.sys = old
                if follow: s.c, s.k = [list(p) for p in old[0]], old[1]
                s.use()
            if follow: s.c, s.k = [list(p) for p in disk[0]], disk[1]; s.sel = None
            s.use(); s.warn("your system's curve was replaced." if disk[0] != old[0] else f"Smooth was turned {'on' if disk[1] else 'off'} for your system.", back); return s.state
        if time.monotonic() - getattr(s, "asked", 0) > 3 and (run := bool(S.pid())) != s.sm:
            s.sm = run; s.match(); s.refresh()
            s.warn(f"Smooth was turned {'on' if run else 'off'}.", lambda: s.smoothing(not run), lambda: s.accept(run))
        if s.state == "on" and now == "off":
            if s.sm: s.send(lambda: C.apply(s.c), "on"); s.warn("the driver's curve was switched off. Your pointer did not change, and it is back on."); return s.state
            s.warn("your curve was switched off.", lambda: s.send(lambda: C.apply(s.c), "on"))
        elif s.state == now == "on" and not s.sm and not s.kept and not C.driver_has(s.c):
            s.kept = True; s.warn("the driver was given a different curve.", lambda: s.commit(s.c))
        return now
    def accept(s, run):
        """OK to a Smooth that something else switched: it may stay, for the system too if that is what was in use."""
        was = s.trying(); s.k = run
        if not was: S.want(run); s.sys = s.sys[0], run
        s.use()
    def move(s, i, v, f):
        if 0 < i < len(s.c) - 1:
            lo, hi = math.sqrt(s.c[i-1][0]) + .08, math.sqrt(s.c[i+1][0]) - .08
            s.c[i][0] = round(min(hi, max(lo, math.sqrt(v)))**2, 4) if lo < hi else s.c[i][0]
        s.c[i][1] = round(min(C.FMAX, max(C.FMIN, f)), 3)
    def copy(s): return [list(p) for p in s.c]
    # --- the challenge fills the screen; Esc leaves it
    def start(s, *_, jerk=False):
        s.zoom.hide(); s.row.hide(); s.row2.hide(); s.row1.hide(); s.row0.hide(); s.win.fullscreen() if s.live else None; s.sel = None
        GLib.timeout_add(600, s.begin, jerk)
    def begin(s, jerk=False):
        name = ("smooth" if s.sm else "mine") if s.state == "on" else "old"
        s.game = F.Follow(s.size(), s.copy(), name, clock()) if jerk else G.Challenge(s.size(), s.copy(), name)
        if jerk and s.live: s.area.get_window().set_event_compression(False); s.area.add_tick_callback(s.frame)     # every pointer position, not one per frame
        s.reader.tap = s.game.report; s.area.grab_focus(); s.area.queue_draw(); return False
    def frame(s, *_):
        if not isinstance(s.game, F.Follow): s.area.get_window().set_event_compression(True); return False
        if s.game.stage != "done": s.game.tick(clock()); s.area.queue_draw()
        return True
    def leave(s):
        s.reader.tap = None; s.game = None; s.zoom.show(); s.row.show(); s.row2.show(); s.row1.show(); s.row0.set_visible(bool(s.fix or s.keep)); s.win.unfullscreen() if s.live else None; s.area.queue_draw()
    # --- mouse and keys. The curve changes on release: changing it mid-drag would move the pointer under your hand.
    def press(s, _, e):
        s.area.grab_focus()
        if s.game:
            if e.button == 1 and e.type == Gdk.EventType.BUTTON_PRESS:
                if s.game.stage == "done": s.leave()
                else: s.game.click(e.time, e.x, e.y); s.area.queue_draw()
            return True
        i = s.hit(e.x, e.y)
        if e.button == 3 and i and i < len(s.c) - 1 and not s.drag: s.change(s.c[:i] + s.c[i+1:]); return True
        if e.button != 1: return True
        if e.type == Gdk.EventType._2BUTTON_PRESS:
            v, f = s.at(e.x, e.y)
            if i is None and len(s.c) < 12 and all(abs(math.sqrt(v) - math.sqrt(p[0])) > .08 for p in s.c):
                new = sorted(s.copy() + [[round(v, 4), round(f, 3)]]); s.change(new); s.sel = min(range(len(new)), key=lambda k: abs(new[k][0] - v))
        elif e.type == Gdk.EventType.BUTTON_PRESS: s.sel = i; s.drag = i is not None; s.before = s.copy()
        s.area.queue_draw(); return True
    def motion(s, _, e):
        if s.game:
            if s.game.stage != "done": s.game.motion(e.time, e.x, e.y); s.area.queue_draw()
            return True
        if s.drag: s.move(s.sel, *s.at(e.x, e.y)); s.area.queue_draw()
    def release(s, _, e):
        if e.button == 1 and s.drag:
            s.drag = False
            if s.before != s.c: s.commit(s.before)
    def key(s, _, e):
        k = Gdk.keyval_name(e.keyval)
        if s.game:
            if k == "Escape": s.leave()
            return True
        if s.drag: return True
        if k in ("Tab", "ISO_Left_Tab"): s.sel = ((-1 if s.sel is None else s.sel) + (1 if k == "Tab" else -1)) % len(s.c)
        elif k == "z" and e.state & Gdk.ModifierType.CONTROL_MASK: s.do_undo()
        elif k in ("Up", "Down", "Left", "Right") and s.sel is not None:
            b = s.copy(); v, f = s.c[s.sel]
            s.move(s.sel, (max(0, math.sqrt(v) + {"Left": -.05, "Right": .05}.get(k, 0)))**2, f + {"Up": .1, "Down": -.1}.get(k, 0))
            if b != s.c: s.commit(b)
        elif k == "Delete" and s.sel and s.sel < len(s.c) - 1: s.change(s.c[:s.sel] + s.c[s.sel+1:])
        else: return False
        s.area.queue_draw(); return True
    # --- keeping up with the trackball
    def tick(s): 
        if time.monotonic() - s.reader.seen < .7: s.area.queue_draw(); s.idle = False
        elif not getattr(s, "idle", False): s.idle = True; s.area.queue_draw()
        return True
    def poll(s):
        if s.drag: return True
        now = s.outside(C.state()); was = s.state
        if now != "gone" and (was == "gone" or now == "lost"):
            s.reader.restart()
            if now == "lost" and s.want: s.send(lambda: C.apply(s.c), "on"); now = s.state
        if now != was: s.state = now; s.refresh()
        return True
    def refresh(s):
        if s.state in ("on", "off"): s.want = s.state == "on"
        elif not hasattr(s, "want"): s.want = False
        s.b["smooth"].set_label("Smooth: ON" if s.sm else "Smooth: off")
        s.reader.glide = S.Glide(C.smooth(s.c)) if s.sm else None
        s.b["toggle"].set_label("Compare: Linux default" if s.state == "on" else "Back to my curve")
        t = s.trying(); s.note.set_text(f"TRYING this curve, only while this app is open. When you close, your pointer goes back to {s.label(s.sys)}." if t else "This is your system's curve. It stays on after you close this app.")
        for k in ("back", "apply"): s.b[k].set_sensitive(t)
        (s.b["apply"].get_style_context().add_class if t else s.b["apply"].get_style_context().remove_class)("main")
        s.b["undo"].set_sensitive(bool(s.undo)); s.sure = None; s.labels(); s.area.queue_draw()
    # --- drawing
    def text(s, g, x, y, t, size=17, col=INK, bold=False, anchor=0):
        g.select_font_face("DejaVu Sans", 0, 1 if bold else 0); g.set_font_size(size); g.set_source_rgb(*col)
        g.move_to(x - g.text_extents(t).x_advance * anchor, y); g.show_text(t); g.new_path()
    def draw(s, _, g):
        w, h = s.size(); g.set_source_rgb(*BG); g.paint(); bottom = h - B
        if s.game: return s.draw_game(g, w, h)
        top = max(s.reader.bins) or 1
        g.set_source_rgb(.17, .25, .33)
        for i, n in enumerate(s.reader.bins):
            a, b = s.px((i/40)**2 * C.VMAX), s.px(((i+1)/40)**2 * C.VMAX); k = n / top * (bottom - T) * .35; g.rectangle(a, bottom - k, b - a - 1, k)
        g.fill(); g.set_line_width(1)
        step = next(k for k in (.5, 1, 2, 5) if s.top / k <= 6)
        for f in (i * step for i in range(int(s.top / step) + 1)):
            g.set_source_rgb(*GRID); g.move_to(L, s.py(f)); g.line_to(w - R, s.py(f)); g.stroke(); s.text(g, L - 12, s.py(f) + 6, f"{f:g}x", anchor=1)
        for v in (.25, 1, 2, 4, 6, 10):
            g.set_source_rgb(*GRID); g.move_to(s.px(v), T); g.line_to(s.px(v), bottom); g.stroke()
        for v, t in ((.14, "fine work"), (1.2, "normal"), (3.2, "quick"), (7.4, "hard flick")): s.text(g, s.px(v), bottom + 28, t, 18, bold=True, anchor=.5)
        s.text(g, (L + w - R) / 2, bottom + 60, "Rolling faster  >>      Dark bars: how fast you have been rolling", 16, BLUE, anchor=.5)
        q = list(s.reader.all); y = bottom + 92
        for k, t in enumerate(("min", "average", "max")): s.text(g, L + 440 + k * 150, y, t, 17, BLUE, True, 1)
        for n, (t, v, u) in enumerate((("Time between reports, ms", G.pace(q), ".1f"), ("Roll speed, counts per ms", G.mam(list(s.reader.speeds)), ".2f"), ("Pointer multiplier", G.mam([a / b for _, b, a in q if a and b]), ".2f"))):
            s.text(g, L, y + 28 * (n + 1), t, 17)
            for k in range(3): s.text(g, L + 440 + k * 150, y + 28 * (n + 1), format(v[k], u) if v else "-", 19, INK, True, 1)
        on = s.state == "on"; pts = C.points(s.c); mine = C.smooth(s.c) if s.sm else lambda v: C.effective(pts, v)
        g.save(); g.rectangle(L - 14, T - 4, w - L - R + 28, bottom - T + 8); g.clip()
        for f, col, wd, dash in ((old, BLUE, 3, (9, 7)), (mine, AMBER, 5, ())):
            g.set_source_rgba(*col, 1 if (f is mine) == on else .55); g.set_line_width(wd); g.set_dash(dash)
            for i in range(201): v = (i / 200)**2 * C.VMAX; (g.line_to if i else g.move_to)(s.px(v), s.py(f(v)))
            g.stroke()
        g.set_dash(()); g.restore()
        if s.top > 3.5: s.text(g, w - R - 6, s.py(3.5) + 24, "Linux default", 17, BLUE, True, 1)
        for i, (v, f) in enumerate(s.c):
            if f > s.top:                                # above the chart: say so instead of losing it
                x = s.px(v); g.move_to(x, T + 2); g.line_to(x - 10, T + 18); g.line_to(x + 10, T + 18); g.close_path(); g.set_source_rgb(*AMBER); g.fill()
                s.text(g, x + (15 if v < 5 else -15), T + 18, f"{f:.1f}x", 17, AMBER, True, 0 if v < 5 else 1); continue
            g.arc(s.px(v), s.py(f), 13 if i == s.sel else 10, 0, 7); g.set_source_rgb(*(INK if i == s.sel else BG)); g.fill_preserve(); g.set_source_rgb(*AMBER); g.set_line_width(4); g.stroke()
        t = s.trying(); head, col = {"on": (("Trying" if t else "System curve") + (s.called() or (": new curve" if t else "")) + (", smooth" if s.sm else ", not smooth"), AMBER if t else GREEN), "off": ("Comparing: the Linux default is on", BLUE), "lost": ("Linux default is on (trackball reconnected)", BLUE), "gone": ("Trackball is not connected", RED)}[s.state]
        s.text(g, L, 32, s.msg or head, 23, RED if s.msg else col, True)
        s.text(g, L, 58, "Drag a dot and let go to try it.  Double-click adds a dot, right-click removes one.", 16)
        if time.monotonic() - s.reader.seen < .7 and s.reader.speed > 0:
            v = min(s.reader.speed, C.VMAX); f = (mine if on else old)(v)
            if f <= s.top: g.arc(s.px(v), s.py(f), 8, 0, 7); g.set_source_rgb(*GREEN); g.fill()
            s.text(g, w - R, 32, f"now {f:.1f}x", 23, GREEN, True, 1)
        if s.sel is not None and s.sel < len(s.c) and s.c[s.sel][1] <= s.top:
            v, f = s.c[s.sel]; x, y = s.px(v), s.py(f); left = s.sel == 0
            s.text(g, x + (18 if left else -18), y - 20 if y > T + 40 else y + 38, f"{f:.1f}x", 24, INK, True, 0 if left else 1)

    def draw_game(s, g, w, h):
        if isinstance(s.game, F.Follow): return s.draw_follow(g, w, h)
        c = s.game; mid = w / 2
        def disc(x, y, r, col): g.arc(x, y, r, 0, 7); g.set_source_rgb(*col); g.fill()
        say = {"dots": f"1 of 3:  Click each amber dot   ({c.i + 1} of {len(G.DOTS)})", "lane": "2 of 3:  Go to the green dot, then stay inside the lane to the amber dot",
               "creep": "3 of 3:  Go to the green dot, then creep to the amber dot as SLOWLY as you can", "done": "Done. Click anywhere to go back."}[c.stage]
        s.text(g, mid, 44, say, 26, INK, True, .5); s.text(g, mid, 74, {"mine": "Your curve", "smooth": "Your curve, smoothed,"}.get(c.name, "The Linux default") + " is on.   Esc = stop", 17, BLUE, anchor=.5)
        if c.stage == "dots":
            x, y, r = c.dot(); g.arc(x, y, r + 16, 0, 7); g.set_source_rgb(.45, .5, .55); g.set_line_width(2); g.stroke(); disc(x, y, r, AMBER)
        elif c.stage in ("lane", "creep"):
            a, b = c.track(); g.set_line_width(2 * G.LANE); g.set_source_rgb(.17, .25, .33); g.set_line_join(1)
            for i in range(161): x = a + (b - a) * i / 160; (g.line_to if i else g.move_to)(x, c.track_y(x))
            g.stroke(); disc(a, c.track_y(a), 14, GREEN); disc(b, c.track_y(b), 14, AMBER)
            if len(c.trail) > 1:
                g.set_source_rgb(*INK); g.set_line_width(2)
                for i, p in enumerate(c.trail): (g.line_to if i else g.move_to)(*p)
                g.stroke()
        else:
            s.table(g, mid, 215, G.past(), G.ROWS, 500, 400, 115)
    def table(s, g, mid, top, runs, rows, first, run, step):
        """Min, average and max of the last runs side by side."""
        x0 = mid - 620; col = lambda k, c: x0 + first + k * run + c * step
        s.text(g, x0, top - 37, "" if rows is F.ROWS else "Lower is better", 17, BLUE)
        for k, (when, name, _) in enumerate(runs):
            s.text(g, col(k, 1), top - 75, f"{when} {dict(mine='your curve', smooth='smoothed').get(name, 'Linux default')}", 20, BLUE if name == "old" else AMBER, True, .6)
            for c, t in enumerate(("min", "average", "max")): s.text(g, col(k, c), top - 37, t, 17, BLUE, True, 1)
        for n, (key, label) in enumerate(rows):
            y = top + n * 37; big = key == "score"; s.text(g, x0, y, label, 20, GREEN if big else INK, big)
            for k, (_, _, res) in enumerate(runs):
                v = (res or {}).get(key); v = v if isinstance(v, tuple) else (None, v, None)
                for c in range(3):
                    if v[c] is not None: s.text(g, col(k, c), y, f"{v[c]:g}", 26 if big else 21, GREEN if big else INK, True, 1)
    def draw_follow(s, g, w, h):
        c = s.game; mid = w / 2; now = clock()
        s.text(g, mid, 74, {"mine": "Your curve", "smooth": "Your curve, smoothed,"}.get(c.name, "The Linux default") + " is on.   Esc = stop", 17, BLUE, anchor=.5)
        if c.stage == "done":
            s.text(g, mid, 44, "Done. Click anywhere to go back." if c.result else "The pointer hardly moved, so nothing was saved. Click anywhere to go back.", 26, INK, True, .5)
            return s.table(g, mid, 215, F.past(), F.ROWS, 440, 290, 90)
        s.text(g, mid, 44, "Put the pointer on the dot and get ready" if c.stage == "wait" else "Follow the dot. Close is good enough, just keep rolling.", 26, INK, True, .5)
        x, y = c.dot(now); g.set_source_rgb(*AMBER); g.arc(x, y, 26, 0, 7); g.fill(); g.set_source_rgb(*BG); g.arc(x, y, 18, 0, 7); g.fill()
        if c.stage == "wait": s.text(g, x, y - 60, str(max(1, c.left(now))), 64, GREEN, True, .5)

class Chooser:
    """First start: which pointer is this for? run() gives its name, or None."""
    def __init__(s, names):
        s.d = d = Gtk.Dialog(title="Trackball curve"); a = d.get_content_area(); a.set_spacing(14); a.set_border_width(24); s.r = []
        p = Gtk.CssProvider(); p.load_from_data(CSS); Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), p, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        t = Gtk.Label(xalign=0); t.set_markup('<span size="x-large">Which one is your trackball or mouse?</span>'); a.add(t)
        for n in names: s.r.append(Gtk.RadioButton.new_with_label_from_widget(s.r[0] if s.r else None, n)); a.add(s.r[-1])
        a.add(Gtk.Label(xalign=0, label="Only this one gets your curve. You can change it later:\ndelete device.txt and start again." if names else "No mouse or trackball found. Connect it and start again."))
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        if names: d.add_button("Use this one", Gtk.ResponseType.OK).get_style_context().add_class("main"); d.set_default_response(Gtk.ResponseType.OK)
    def run(s):
        s.d.show_all(); r = s.d.run(); n = next((b.get_label() for b in s.r if b.get_active()), None); s.d.destroy(); return n if r == Gtk.ResponseType.OK else None
def likely(names): return sorted(set(names), key=lambda n: ("ball" not in n.lower(), "mouse" not in n.lower(), n.lower()))

if __name__ == "__main__":
    if os.environ.get("WAYLAND_DISPLAY"): sys.exit("This works on X11 only: log in with an X11 (Xorg) session.")
    if not C.device():
        try: n = Chooser(likely(n for n, _ in C.pointers())).run()
        except (OSError, subprocess.SubprocessError): sys.exit("xinput is needed: install the package 'xinput'.")
        if not n: sys.exit()
        with open(C.DEVICE, "w") as f: f.write(n + "\n")
        C.DEV = "pointer:" + n
    os.makedirs(os.path.expanduser("~/.local/state"), exist_ok=True)
    one = open(os.path.expanduser("~/.local/state/trackball-curve-app.lock"), "w")
    try: fcntl.flock(one, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError: sys.exit("The app is already open.")          # two windows would each try their own curve
    e = Editor(); e.win.set_focus_on_map(False); e.win.show_all(); Gtk.main()
