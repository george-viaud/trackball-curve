#!/usr/bin/env python3
"""Smooth pointer curve, no root needed.   glide.py on | off | show | login | run [SECONDS]
The driver judges speed from ONE report (counts / time since the last one), so uneven Bluetooth timing becomes jumps. This works the
speed out over the last few reports, uses the drawn curve (curve.json, or the one being tried in the app) and pays the movement out evenly. While it runs the driver's own
movement is multiplied by zero (buttons and scrolling are untouched) and the pointer is moved through XTEST. A watchdog gives the
trackball back to the driver if this stops, crashes or hangs."""
import ctypes, fcntl, math, os, re, select, signal, subprocess, sys, time
import curve as C

LOCK = os.path.expanduser("~/.local/state/trackball-smooth.lock")
LOG = LOCK[:-4] + "log"
ZERO, ONE = "0 0 0 0 0 0 0 0 1".split(), "1 0 0 0 1 0 0 0 1".split()

class Glide:
    """GAP: reports closer than this were only delivered together, count them as this far apart.  TAU: speed is averaged over this.
    PAY: a movement is spread over this. All in ms."""
    def __init__(s, curve, gap=7.5, tau=40, pay=10): s.f, s.gap, s.tau, s.pay = curve, gap, tau, pay; s.t = None; s.v = s.x = s.y = 0.0
    def report(s, t, rx, ry):
        n = math.hypot(rx, ry)
        if s.t is None or not -60 < t - s.t < 120: s.t, s.v = t, n / 40      # after a rest: start gently
        else: u = max(t, s.t + s.gap); dt = u - s.t; s.t = u; s.v += (1 - math.exp(-dt / s.tau)) * (n / dt - s.v)
        m = s.f(s.v); s.x += rx * m; s.y += ry * m
        return m
    def tick(s, ms):
        """What to move now. The rest stays owed, so nothing is lost."""
        k = 1 - math.exp(-ms / s.pay); a, b = s.x * k, s.y * k; s.x -= a; s.y -= b
        return a, b
    def owed(s): return abs(s.x) + abs(s.y) > .02

class Parser:
    """Reads xinput's text. A report is complete at the empty line, so nothing waits for the next one."""
    def __init__(s): s.buf = ""; s.tm = 0; s.ax = {}
    def feed(s, text):
        out = []; *lines, s.buf = (s.buf + text).split("\n")
        for l in lines:
            if m := re.match(r"\s+time:\s+(\d+)", l): s.tm = int(m[1])
            elif m := re.match(r"\s+([01]): (-?[\d.]+) \((-?[\d.]+)\)", l): s.ax[m[1]] = float(m[3])
            elif not l.strip():
                if s.ax: out.append((s.tm, s.ax.get("0", 0.0), s.ax.get("1", 0.0)))
                s.ax = {}
        return out

def play(e, curve):
    """What comes out for recorded reports (time, x, y): the multiplier per report, and the moves per ms as (time, x, y)."""
    g = Glide(C.smooth(curve)); ms, out, i = [], [], 0; t = int(e[0][0]) if e else 0
    while i < len(e) or g.owed():
        if not g.owed() and i < len(e): t = max(t, int(e[i][0]))
        while i < len(e) and e[i][0] <= t: ms.append(g.report(*e[i])); i += 1
        out.append((t, *g.tick(1))); t += 1
    return ms, out

def ids():
    name = C.DEV.split(":", 1)[1]              # none chosen: touch nothing
    try: return [i for n, i in C.pointers() if name and n == name]
    except (subprocess.SubprocessError, OSError): return []
def zeroed(i):
    try: return "Transformation Matrix (" in (t := C.x("list-props", i)) and t.split("Transformation Matrix (")[1].split(":")[1].split(",")[0].strip() == "0.000000"
    except (subprocess.SubprocessError, OSError): return False
def matrix(m, which=None):
    for i in which or ids():
        try: C.x("set-prop", i, "Coordinate Transformation Matrix", *m)
        except (subprocess.SubprocessError, OSError): pass

def pid():
    """The running helper, or None."""
    try:
        with open(LOCK) as f:
            try: fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB); return None
            except OSError: return int(f.read() or 0) or None
    except (OSError, ValueError): return None

def written(path):
    try: return os.stat(path).st_mtime_ns
    except OSError: return None
def watchdog():
    """Child process: hears from the helper twice a second. Silence for 2 s or a closed pipe = give the trackball back."""
    r, w = os.pipe(); boss = os.getpid()
    if os.fork(): os.close(r); return w
    os.close(w); os.setsid(); signal.signal(signal.SIGTERM, signal.SIG_IGN)
    os.closerange(3, r); os.closerange(r + 1, 256)              # do not keep the lock alive
    while select.select([r], [], [], 2)[0] and (b := os.read(r, 64)):
        if b"q" in b: matrix(ONE); os._exit(0)                   # a normal stop
    try: os.kill(boss, signal.SIGKILL)
    except OSError: pass
    time.sleep(.1); matrix(ONE); os._exit(0)

def run(limit=None):
    os.makedirs(os.path.dirname(LOCK), exist_ok=True)
    lock = open(LOCK, "a+")
    try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError: print("already running"); return 1
    lock.truncate(0); lock.write(str(os.getpid())); lock.flush()
    X = ctypes.CDLL("libX11.so.6"); T = ctypes.CDLL("libXtst.so.6"); X.XOpenDisplay.restype = ctypes.c_void_p
    X.XFlush.argtypes = [ctypes.c_void_p]; T.XTestFakeRelativeMotionEvent.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_ulong]
    d = X.XOpenDisplay(None)
    if not d: print("no display"); return 1
    beat = watchdog(); stop = []; [signal.signal(n, lambda *_: stop.append(1)) for n in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)]
    g = Glide(C.smooth(C.current())); readers = {}; stamp = None; fx = fy = 0.0; n = moved = 0
    start = last = time.monotonic(); beaten = looked = heard = 0
    try:
        while not stop and not (limit and time.monotonic() - start > limit):
            now = time.monotonic()
            if now - beaten > .5: os.write(beat, b"."); beaten = now
            if (now - looked > 4 and now - heard > 1 and not g.owed()) or not looked:   # only while the ball rests: a new or reconnected trackball
                looked = now
                for i in ids():
                    if i in readers and not zeroed(i):
                        p, _ = readers.pop(i); p.terminate(); p.wait()     # reconnected: the old reader hears nothing
                    if i not in readers:
                        p = subprocess.Popen(["stdbuf", "-oL", "xinput", "test-xi2", "--root", i], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL); readers[i] = (p, Parser())
                        matrix(ZERO, [i])
            s = written(C.SAVE), written(C.trypath())
            if s != stamp: stamp = s; g.f = C.smooth(C.current())
            fds = {p.stdout.fileno(): (i, q) for i, (p, q) in readers.items()}
            for fd in select.select(list(fds), [], [], .004 if g.owed() else .4)[0]:
                data = os.read(fd, 65536); i, q = fds[fd]
                if not data: readers.pop(i)[0].wait(); continue
                for t, rx, ry in q.feed(data.decode("ascii", "replace")): g.report(t, rx, ry); n += 1; heard = time.monotonic()
            now = time.monotonic(); a, b = g.tick(min(20, (now - last) * 1000)); last = now
            fx += a; fy += b; ix, iy = round(fx), round(fy)
            if ix or iy: T.XTestFakeRelativeMotionEvent(d, ix, iy, 0); X.XFlush(d); fx -= ix; fy -= iy; moved += 1
    finally:
        matrix(ONE)
        for p, _ in readers.values(): p.terminate()
        os.write(beat, b"q"); print(time.strftime("%F %T"), f"stopped: {n} reports, {moved} moves", flush=True)
    return 0

def flag(): return os.path.join(os.path.dirname(C.SAVE), "smooth-off")      # exists = the user chose Smooth off
def wanted(): return not os.path.exists(flag())
def want(on):
    if on and not wanted(): os.remove(flag())
    elif not on: open(flag(), "w").close()
def on():
    if not pid(): subprocess.Popen([sys.executable, os.path.abspath(__file__), "run"], stdin=subprocess.DEVNULL, stdout=(os.makedirs(os.path.dirname(LOG), exist_ok=True), open(LOG, "a"))[1], stderr=subprocess.STDOUT, start_new_session=True)
def off():
    if p := pid(): os.kill(p, signal.SIGTERM)
def restore():
    """Give the trackball the system's curve and its Smooth setting again."""
    C.stop_trying()
    try: C.apply(C.load())
    except (subprocess.SubprocessError, OSError): pass            # not connected: the helper uses curve.json by itself
    (on if wanted() else off)()
def guard(app):
    """Runs beside the app. Whatever ends the app (closed, killed, crashed), the system's curve comes back."""
    try: fd = os.pidfd_open(app); select.select([fd], [], [])
    except ProcessLookupError: pass
    restore()

if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["run"]: sys.exit(run(float(a[1]) if len(a) > 1 else None))
    if a[:1] == ["guard"]: guard(int(a[1])); sys.exit()
    if a == ["on"]: want(True); on(); time.sleep(1)
    elif a == ["login"]: C.stop_trying(); on() if wanted() else None; time.sleep(1)
    elif a == ["off"]: want(False); off(); time.sleep(1)
    elif a != ["show"]: print(__doc__); sys.exit(2)
    print("smooth is", "on" if pid() else "off")
