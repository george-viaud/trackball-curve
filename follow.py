"""The smoothness test: 5 s countdown, then follow a slow, smoothly moving dot for 10 s. What counts is how evenly the POINTER moves on
screen, 60 times a second. How far it is from the dot is shown too, but does not change the smoothness."""
import bisect, json, math, os
from datetime import datetime
import challenge as G
RUNS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "follow")
WAIT, LONG, SLOW, FAST = 5000, 10000, 40, 160      # ms, ms, pixels per second at both ends, pixels per second in the middle

def gone(t, SLOW=SLOW, FAST=FAST):
    """Pixels the dot has traveled t ms after it starts: slow, gently faster, slow again."""
    t = min(max(t, 0), LONG) / 1000; T = LONG / 1000
    return SLOW * t + (FAST - SLOW) * (t / 2 - T / (4 * math.pi) * math.sin(2 * math.pi * t / T))
def speed(t, SLOW=SLOW, FAST=FAST): return SLOW + (FAST - SLOW) * math.sin(math.pi * t / LONG)**2

class Path:
    """A lying figure eight, measured along its length so the dot's speed is exactly what gone() says."""
    def __init__(s, w, h):
        s.p = [(w / 2 + w * .27 * math.sin(a), h * .54 + h * .2 * math.sin(2 * a)) for a in (i * math.pi / 1000 for i in range(2001))]
        s.d = [0]; [s.d.append(s.d[-1] + math.dist(a, b)) for a, b in zip(s.p, s.p[1:])]
    def at(s, px):
        px %= s.d[-1]; i = min(bisect.bisect_right(s.d, px), len(s.d) - 1); k = (px - s.d[i-1]) / (s.d[i] - s.d[i-1])
        (a, b), (c, e) = s.p[i-1], s.p[i]; return a + (c - a) * k, b + (e - b) * k

def uneven(p):
    """Average change from one frame's step to the next, as % of the average step. 0 = glides."""
    st = [(b[0] - a[0], b[1] - a[1]) for a, b in zip(p, p[1:])]; m = sum(math.hypot(*a) for a in st) / max(1, len(st))
    return 100 * sum(math.dist(a, b) for a, b in zip(st, st[1:])) / (len(st) - 1) / m if len(st) > 2 and m > .3 else None

class Follow:
    def __init__(s, size, curve, name, now):
        s.w, s.h = size; s.curve, s.name = curve, name; s.path = Path(*size); s.t0 = now + WAIT; s.stage = "wait"; s.raw, s.pos = [], []; s.result = None
    def dot(s, now): return s.path.at(gone(now - s.t0))
    def left(s, now): return math.ceil((s.t0 - now) / 1000)
    def report(s, t, rx, ry, ax, ay): s.raw.append((t, rx, ry, ax, ay))
    def motion(s, t, x, y): s.pos.append((t, round(x, 2), round(y, 2)))
    def click(s, *_): pass
    def tick(s, now):
        if s.stage == "wait" and now >= s.t0: s.stage = "go"
        if s.stage == "go" and now >= s.t0 + LONG + 60: s.stage = "done"; s.finish()
    def finish(s):
        d = dict(when=datetime.now().isoformat(timespec="seconds"), curve_on=s.name, curve=s.curve, size=[s.w, s.h], speed=[SLOW, FAST], t0=s.t0, raw=s.raw, pos=s.pos)
        s.result = d["result"] = analyze(d)
        if not s.result: return
        os.makedirs(RUNS, exist_ok=True)
        with open(os.path.join(RUNS, datetime.now().strftime("%Y-%m-%d-%H%M%S-") + s.name + ".json"), "w") as f: json.dump(d, f)

def analyze(d):
    """None when the pointer hardly moved."""
    t0, pos = d["t0"], sorted(d["pos"]); path = Path(*d["size"]); v = d.get("speed", (90, 450)); ts = [p[0] for p in pos]
    if len(pos) < 50: return None
    frames = [k * 1000 / 60 for k in range(30, int(LONG * .06))]                       # the first half second is for getting going
    at = [pos[max(0, bisect.bisect_right(ts, t0 + f) - 1)][1:] for f in frames]; dot = [path.at(gone(f, *v)) for f in frames]
    if sum(math.dist(a, b) for a, b in zip(at, at[1:])) < 150: return None
    cut = lambda p, want: [u for i in range(0, len(p) - 29, 30) if want(speed(frames[i + 15], *v)) and (u := uneven(p[i:i+30])) is not None]     # half seconds
    step = [math.dist(a, b) for a, b in zip(at, at[1:])]; mid = sum(v) / 2
    even = [(sum(q[0] for q in at[i-7:i+8]) / 15, sum(q[1] for q in at[i-7:i+8]) / 15) for i in range(7, len(at) - 7)]
    jump = [k for k in range(8, len(step) - 8) if step[k] > 4 + 2 * sum(step[k-8:k] + step[k+1:k+9]) / 16]
    e = [(t, math.hypot(a, b), math.hypot(x, y)) for t, a, b, x, y in d["raw"] if (a or b) and t0 <= t <= t0 + LONG]
    j = [max(a, b) / min(a, b) for (t, r, x), (u, q, y) in zip(e, e[1:]) if u - t <= 24 and (a := x / r) and (b := y / q)]
    all_, best = G.mam(cut(at, lambda v: 1), 0), G.mam(cut([(round(x), round(y)) for x, y in dot], lambda v: 1), 0)
    return dict(score=round(min(100, 100 * best[1] / all_[1])) if all_ and all_[1] else None, jerk=all_, slow=G.mam(cut(at, lambda v: v < mid), 0), fast=G.mam(cut(at, lambda v: v >= mid), 0),
                shake=G.mam([math.dist(a, b) for a, b in zip(at[7:], even)], 1), step=G.mam(step, 1), jumps=len(jump), away=G.mam([math.dist(a, b) for a, b in zip(at, dot)], 0),
                jitter=G.mam(j), best=best)
ROWS = [("score", "SMOOTHNESS, 100 = perfect"), ("jerk", "Unevenness, lower is better"), ("slow", "  while the dot is slow"), ("fast", "  while the dot is faster"), ("best", "  a perfect hand would get"), ("shake", "Shake around your own path, px"), ("step", "Pointer step per frame, px"),
        ("jumps", "Sudden jumps"), ("jitter", "Multiplier jitter (1.0 = none)"), ("away", "Distance from the dot, px")]
def past(n=3): return G.past(n, RUNS, analyze)
