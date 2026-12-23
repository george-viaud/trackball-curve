"""The challenge: dots to click, a lane to stay in, a slow creep. Records every trackball report and pointer position."""
import json, math, os, statistics as st, time
import glide
from datetime import datetime
RUNS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "runs")
# dots as (x, y, radius): share of the drawing area, pixels. Far jumps to big dots, then short steps to small ones.
DOTS = [(.5, .5, 24), (.12, .25, 24), (.14, .30, 9), (.88, .75, 24), (.86, .71, 9), (.15, .8, 24), (.18, .8, 7), (.85, .22, 24), (.83, .26, 7),
        (.5, .85, 16), (.5, .2, 16), (.52, .2, 6), (.2, .5, 16), (.8, .5, 16)]
LANE, NEAR = 24, 26

def pace(e):
    """Milliseconds between reports while clearly rolling (3+ counts each), so a slow or stopped hand is not counted as delay."""
    g = [q[0] - p[0] for p, q in zip(e, e[1:]) if p[1] >= 3 and q[1] >= 3 and 0 <= q[0] - p[0] <= 100]
    some = [x for x in g if x > 0]
    return (min(some), sum(g) / len(g), max(g)) if len(some) >= 20 else None

def lifts(raw):
    """Pauses that look like a finger lift: 0.1-0.7 s of silence, real rolling (10+ counts) just before and after, same direction.
    The trackball cannot say whether a finger is on the ball, so this is a guess from the movement."""
    e = [r for r in raw if r[1] or r[2]]; out = []
    for k in range(1, len(e)):
        a, b = e[k - 1][0], e[k][0]
        if not 100 <= b - a <= 700: continue
        u = [sum(r[c] for r in e[max(0, k - 60):k] if r[0] >= a - 150) for c in (1, 2)]; v = [sum(r[c] for r in e[k:k + 60] if r[0] <= b + 150) for c in (1, 2)]
        m, n = math.hypot(*u), math.hypot(*v)
        if m >= 10 and n >= 10 and u[0] * v[0] + u[1] * v[1] > .5 * m * n: out.append((a, b))
    return out

def rolls(e):
    """Split (t, x, y) into stretches of unbroken rolling: 10+ reports, never more than 24 ms apart."""
    out = [[]]
    for r in e:
        if out[-1] and r[0] - out[-1][-1][0] > 24: out.append([])
        out[-1].append(r)
    return [s for s in out if len(s) >= 10]

def jerk(s):
    """How uneven the movement looks on a 60 Hz screen: average change from one frame's step to the next, as % of the average step.
    0 = glides. The part-filled first and last frames are left out."""
    f = {}
    for t, x, y in s: k = int((t - s[0][0]) * .06); a = f.get(k, (0, 0)); f[k] = (a[0] + x, a[1] + y)
    f = [f.get(k, (0, 0)) for k in range(1, max(f))]; m = sum(math.hypot(*a) for a in f)
    return 100 * sum(math.dist(a, b) for a, b in zip(f, f[1:])) / (len(f) - 1) / (m / len(f)) if len(f) >= 4 and m else None

def jerks(e): return [j for j in map(jerk, rolls(e)) if j is not None]

def mam(v, n=2):
    """(min, average, max), or None when there is nothing to measure."""
    return tuple(round(x, n) for x in (min(v), sum(v) / len(v), max(v))) if v else None

class Challenge:
    def __init__(s, size, curve, name):
        s.w, s.h = size; s.curve, s.name = curve, name; s.stage, s.i, s.going = "dots", 0, False
        s.raw, s.pos, s.marks, s.trail = [], [], [], []; s.last = None; s.result = None
    def dot(s, i=None): x, y, r = DOTS[s.i if i is None else i]; return x * s.w, 90 + y * (s.h - 130), r
    def lane_y(s, x): return s.h * .55 + s.h * .2 * math.sin((x / s.w - .1) / .8 * 2 * math.pi)
    def track(s): return (s.w * .1, s.w * .9) if s.stage == "lane" else (s.w * .4, s.w * .4 + 300)
    def track_y(s, x): return s.lane_y(x) if s.stage == "lane" else s.h * .5
    def mark(s, t, kind, **k): s.marks.append(dict(t=t, kind=kind, stage=s.stage, **k))
    def report(s, t, rx, ry, ax, ay): s.raw.append((t, rx, ry, ax, ay))
    def motion(s, t, x, y):
        s.pos.append((t, round(x, 2), round(y, 2), s.stage if s.going or s.stage == "dots" else "wait")); s.last = (x, y)
        if s.stage in ("lane", "creep"):
            a, b = s.track()
            if not s.going and math.hypot(x - a, y - s.track_y(a)) < NEAR: s.going = True; s.trail = []; s.mark(t, "start")
            if s.going:
                s.trail.append((x, y))
                if x >= b and abs(y - s.track_y(b)) < 80:
                    s.mark(t, "end"); s.going = False; s.trail = []; s.stage = "creep" if s.stage == "lane" else "done"
                    if s.stage == "done": s.finish()
    def click(s, t, x, y):
        if s.stage != "dots": return
        dx, dy, r = s.dot(); hit = math.hypot(x - dx, y - dy) <= r
        s.mark(t, "hit" if hit else "miss", i=s.i, x=round(x, 1), y=round(y, 1), dot=[round(dx, 1), round(dy, 1), r])
        if hit:
            s.i += 1
            if s.i == len(DOTS): s.stage = "lane"
    def finish(s):
        d = dict(when=datetime.now().isoformat(timespec="seconds"), curve_on=s.name, curve=s.curve, size=[s.w, s.h], raw=s.raw, pos=s.pos, marks=s.marks)
        s.result = d["result"] = analyze(d)
        os.makedirs(RUNS, exist_ok=True); s.file = os.path.join(RUNS, datetime.now().strftime("%Y-%m-%d-%H%M%S-") + s.name + ".json")
        with open(s.file, "w") as f: json.dump(d, f)

def analyze(d):
    hits = [m for m in d["marks"] if m["kind"] == "hit"]; times, extra = {"far": [], "near": []}, []
    for a, b in zip(hits, hits[1:]):
        dist = math.hypot(b["dot"][0] - a["dot"][0], b["dot"][1] - a["dot"][1]); kind = "near" if b["dot"][2] < 10 else "far"
        times[kind].append((b["t"] - a["t"]) / 1000); p = [q for q in d["pos"] if a["t"] <= q[0] <= b["t"]]
        if dist and len(p) > 1: extra.append(sum(math.hypot(v[1] - u[1], v[2] - u[2]) for u, v in zip(p, p[1:])) / dist)
    w, h = d["size"]; lane = [q for q in d["pos"] if q[3] == "lane"]
    off = [abs(q[2] - (h * .55 + h * .2 * math.sin((q[1] / w - .1) / .8 * 2 * math.pi))) for q in lane]
    creep = [q for q in d["pos"] if q[3] == "creep"]; hop = list(math.hypot(v[1] - u[1], v[2] - u[2]) for u, v in zip(creep, creep[1:]) if v[1:3] != u[1:3])
    e = [(t, math.hypot(a, b), math.hypot(x, y)) for t, a, b, x, y in d["raw"] if a or b]
    f = [(q[0] - p[0], p[2] / p[1], q[2] / q[1]) for p, q in zip(e, e[1:]) if 0 < q[0] - p[0] <= 24]; j = [max(a, b) / min(a, b) for _, a, b in f if a and b]
    L = lifts(d["raw"]); per = [[y - x for x, y in L if a["t"] <= x and y <= b["t"]] for a, b in zip(hits, hits[1:])]
    moves = [(t, x, y) for t, a, b, x, y in d["raw"] if a or b]
    if d.get("curve_on") == "smooth": moves = glide.play([r[:3] for r in d["raw"] if r[1] or r[2]], d["curve"])[1]      # the helper pays movement out per ms
    p = pace(e); hops = [q[0] - p[0] for p, q in zip(e, e[1:])]
    return dict(lifts=mam([len(x) for x in per], 1), lift_ms=mam([x for y in per for x in y], 0), lift_s=mam([sum(x) / 1000 for x in per]), far_s=mam(times["far"]), near_s=mam(times["near"]), path=mam(extra), lane=mam(off, 1), creep=mam(hop, 1), mult=mam([q[2] / q[1] for q in e]),
                jitter=mam(j), jerk=mam(jerks(moves), 0), ball=mam(jerks([(t, a, b) for t, a, b, _, _ in d["raw"] if a or b]), 0), gap=tuple(round(x, 1) for x in p) if p else None, misses=sum(m["kind"] == "miss" for m in d["marks"]),
                out=round(100 * sum(o > LANE for o in off) / len(off)) if off else None, bunched=round(100 * sum(g == 0 for g in hops) / len(hops), 1) if hops else None)
ROWS = [("far_s", "Seconds per far dot"), ("near_s", "Seconds per tiny dot"), ("lifts", "Finger lifts per dot (guess)"), ("lift_ms", "Length of a lift, ms"), ("lift_s", "Seconds lost to lifts, per dot"), ("path", "Path taken (1.0 = straight)"), ("lane", "Drift from lane center, px"),
        ("creep", "Hop size while creeping, px"), ("mult", "Pointer multiplier"), ("jerk", "Jerk of the pointer (0 = glides)"), ("ball", "Jerk of the ball alone"), ("jitter", "Multiplier jitter (1.0 = none)"), ("gap", "Ms between reports, rolling"),
        ("misses", "Missed clicks"), ("out", "Time outside the lane, %"), ("bunched", "Reports arriving together, %")]
def past(n=2, folder=None, read=None):
    out = []; folder = folder or RUNS
    for f in sorted(os.listdir(folder))[-n:] if os.path.isdir(folder) else []:
        try:
            with open(os.path.join(folder, f)) as h: r = json.load(h)
            out.append((r["when"][11:16], r["curve_on"], (read or analyze)(r)))
        except (OSError, ValueError, KeyError): pass
    return out
