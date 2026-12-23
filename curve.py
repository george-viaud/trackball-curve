#!/usr/bin/env python3
"""Pointer curve for a trackball or mouse (X11, libinput custom profile).
  curve.py on               apply the saved curve (curve.json, drawn in editor.py)
  curve.py on LO HI MID     make a curve from numbers, save it, apply it:
                            LO = multiplier when slow, HI = on flicks, MID = speed where it is halfway
  curve.py off              back to the normal adaptive curve
  curve.py show             what is set now
  curve.py device [NAME]    list the pointers, or choose the one this is for
Lasts until reboot or reconnect. Speeds are trackball counts per millisecond."""
import json, math, os, re, subprocess, sys
from bisect import bisect_right

HERE = os.path.dirname(os.path.abspath(__file__))
DEVICE = os.path.join(HERE, "device.txt")       # the pointer this is for, as xinput calls it
def device():
    try:
        with open(DEVICE) as f: return f.read().strip()
    except OSError: return ""
DEV = "pointer:" + device()
STEP, N = 0.16, 64            # libinput takes evenly spaced points, 64 at most
VMAX, FMIN, FMAX = 10.0, 0.2, 30.0   # FMIN keeps the pointer usable whatever is drawn
SAVE = os.path.join(HERE, "curve.json")
NAMED = os.path.join(os.path.dirname(SAVE), "curves.json")   # curves saved by name: {name: {"curve": points, "smooth": true/false}}
P = "libinput Accel "

def from_numbers(lo, hi, mid):
    f = lambda v: lo + (hi - lo) * v**1.67 / (v**1.67 + mid**1.67)
    return [[v, round(min(FMAX, max(FMIN, f(max(v, .25)))), 3)] for v in (0, .4, 1, 2, 4, VMAX)]
DEFAULT = from_numbers(0.7, 7.0, 2.1)

def valid(c):
    try:
        return (len(c) >= 2 and c[0][0] == 0 and c[-1][0] == VMAX and all(a[0] < b[0] for a, b in zip(c, c[1:]))
                and all(FMIN <= y <= FMAX for _, y in c))
    except (TypeError, IndexError, KeyError): return False

def load():
    try:
        with open(SAVE) as f: c = json.load(f)
        if valid(c): return c
    except (OSError, ValueError): pass
    return [list(p) for p in DEFAULT]

def write(path, data):
    with open(path + ".tmp", "w") as f: json.dump(data, f)
    os.replace(path + ".tmp", path)
def save(c): assert valid(c); write(SAVE, c)

# A curve being TRIED in the app: used only while the app that wrote it is running. curve.json stays the system's curve.
def trypath(): return os.path.join(os.path.dirname(SAVE), "trying.json")
def trying():
    """(points, smooth) being tried, or None. A closed or crashed app does not count."""
    try:
        with open(trypath()) as f: d = json.load(f)
        with open(f"/proc/{int(d['pid'])}/cmdline") as f: alive = "editor.py" in f.read()
        if alive and valid(d["curve"]): return d["curve"], bool(d["smooth"])
    except (OSError, ValueError, KeyError, TypeError): pass
    return None
def try_out(c, smooth): assert valid(c); write(trypath(), {"pid": os.getpid(), "curve": c, "smooth": smooth})
def stop_trying():
    try: os.remove(trypath())
    except OSError: pass
def current(): t = trying(); return t[0] if t else load()

def named():
    """The curves saved by name, as {name: (points, smooth)}. Damaged ones are left out; bare points (the first version) count as smooth."""
    try:
        with open(NAMED) as f: d = {n: (e["curve"], e.get("smooth") is not False) if isinstance(e, dict) and "curve" in e else (e, True) for n, e in json.load(f).items()}
        return {n: e for n, e in d.items() if valid(e[0])}
    except (OSError, ValueError, AttributeError): return {}
def keep(name, c, smooth=True):
    """Save a curve under a name; None deletes that name."""
    d = named(); d.pop(name, None)
    if c is not None: assert valid(c); d[name] = (c, smooth)
    write(NAMED, {n: {"curve": c, "smooth": k} for n, (c, k) in d.items()})

# Drafts: curves that were drawn but have no name yet, newest last, so that picking or closing never loses one.
def draftpath(): return os.path.join(os.path.dirname(SAVE), "unsaved.json")
def drafts():
    """[{"id", "when", "curve", "smooth"}]. Damaged ones are left out."""
    try:
        with open(draftpath()) as f: d = json.load(f)
        return [e for e in d if valid(e["curve"]) and isinstance(e["smooth"], bool) and isinstance(e["id"], int) and 0 < e["when"] < 1e11]
    except (OSError, ValueError, TypeError, KeyError): return []

def smooth(c):
    """Smooth line through the drawn points that never overshoots them (monotone cubic, on a sqrt speed axis)."""
    x, y = [math.sqrt(p[0]) for p in c], [p[1] for p in c]
    h = [b - a for a, b in zip(x, x[1:])]; d = [(b - a) / w for a, b, w in zip(y, y[1:], h)]
    m = [d[0]] + [0 if a * b <= 0 else 3 * (g + k) / ((2*k + g) / a + (k + 2*g) / b)
                  for a, b, g, k in zip(d, d[1:], h, h[1:])] + [d[-1]]
    def f(v):
        s = math.sqrt(min(max(v, 0), VMAX)); i = min(max(bisect_right(x, s) - 1, 0), len(h) - 1)
        t = (s - x[i]) / h[i]
        r = ((1 + 2*t) * (1-t)**2 * y[i] + t * (1-t)**2 * h[i] * m[i] + t*t * (3 - 2*t) * y[i+1] + t*t * (t-1) * h[i] * m[i+1])
        return min(FMAX, max(FMIN, r))
    return f

def points(c):
    """What the driver gets: pointer speed at each step. Never falls, so rolling faster never moves the pointer less."""
    f, out = smooth(c), [0.0, round(STEP * c[0][1], 4)]   # below one step the driver uses one multiplier: the first dot
    for i in range(2, N): out.append(round(max(out[-1], i * STEP * f(i * STEP)), 4))
    return out

def effective(pts, v):
    """The multiplier the driver really gives at speed v."""
    if v <= STEP: return pts[1] / STEP
    i = min(int(v / STEP), N - 2)
    return (pts[i] + (pts[i+1] - pts[i]) * (v / STEP - i)) / v

def x(*a): return subprocess.run(["xinput", *a], check=True, capture_output=True, text=True, timeout=5).stdout
def pointers():
    """[(name, id)] of the connected mice, trackballs and touchpads."""
    found = (re.match(r"[^\w]*(.+?)\s+id=(\d+)\s+\[slave\s+pointer", l) for l in x("list", "--short").splitlines())
    return [(m[1], m[2]) for m in found if m and "XTEST" not in m[1]]
def off(): x("set-prop", DEV, P + "Profile Enabled", "1", "0", "0")
def apply(c):
    off()
    x("set-prop", "--type=float", "--format=32", DEV, P + "Custom Motion Step", str(STEP))
    x("set-prop", "--type=float", "--format=32", DEV, P + "Custom Motion Points", *map(str, points(c)))
    x("set-prop", DEV, P + "Profile Enabled", "0", "0", "1")
def state():
    """'on', 'off', 'lost' (reconnected: the driver forgot the curve) or 'gone' (not connected)."""
    try: t = x("list-props", DEV)
    except (subprocess.SubprocessError, OSError): return "gone"
    if "Profile Enabled (" not in t: return "gone"
    if "0, 0, 1" in t.split("Profile Enabled (")[1].splitlines()[0]: return "on"
    return "lost" if "<no items>" in t.split("Custom Motion Points")[1].splitlines()[0] else "off"

def driver_has(c):
    """The driver holds exactly this curve (and not one that another program put there)."""
    try: t = x("list-props", DEV).split(P + "Custom Motion Points (")[1].splitlines()[0].split(":")[1]; got = [float(n) for n in t.split(",")]
    except (subprocess.SubprocessError, OSError, IndexError, ValueError): return False
    want = points(c); return len(got) == len(want) and all(abs(a - b) < .002 for a, b in zip(got, want))

def main(a):
    if a[:1] == ["device"] and len(a) < 3:
        if a[1:]:
            with open(DEVICE, "w") as f: f.write(a[1] + "\n")
        print("chosen:", device() or "none"); print(*sorted({n for n, _ in pointers()}), sep="\n"); return 0
    if not device(): print('Choose your trackball first: start editor.py, or curve.py device "NAME".'); return 2
    if a[:1] == ["on"] and len(a) in (1, 4):
        c = from_numbers(*map(float, a[1:])) if len(a) == 4 else load()
        if len(a) == 4: save(c)
        apply(c); p = points(c)
        for v in (.25, .5, 1, 1.5, 2, 3, 4, 6, 10): print(f"speed {v:>4}: x{effective(p, v):.2f}")
    elif a == ["off"]: off()
    elif a != ["show"]: print(__doc__); return 2
    print("curve is", state())
if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
