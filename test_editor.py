#!/usr/bin/env python3
"""Checks for the curve and the editor. Never touches the trackball: live=False, own save file, hidden window."""
import os, sys, tempfile, types, unittest
import curve as C
C.SAVE = os.path.join(tempfile.mkdtemp(), "curve.json"); C.NAMED = os.path.join(os.path.dirname(C.SAVE), "curves.json")
import editor as E, challenge as G, follow as F, glide as S
import cairo, math, random
def hands_off(*a, **k): raise AssertionError("a check tried to change the real trackball")
C.x = S.on = S.off = S.pid = hands_off          # a check must never switch the real helper off
G.RUNS = tempfile.mkdtemp(); F.RUNS = tempfile.mkdtemp()
from gi.repository import Gdk, Gtk
def ev(x, y, b=1, t=Gdk.EventType.BUTTON_PRESS): return types.SimpleNamespace(x=x, y=y, button=b, type=t)
def kev(name, st=0): return types.SimpleNamespace(keyval=Gdk.keyval_from_name(name), state=Gdk.ModifierType(st))
class Curve(unittest.TestCase):
    def test_default_close_to_the_first_curve(s):
        p = C.points(C.DEFAULT)
        for v, want in ((.5, 1.23), (1, 2.12), (2, 3.72), (4, 5.40), (10, 6.57)): s.assertAlmostEqual(C.effective(p, v), want, delta=.12)
    def test_never_moves_less_when_faster(s):
        p = C.points([[0, 9], [1, 9], [2, .2], [10, .2]]); s.assertTrue(all(a <= b for a, b in zip(p, p[1:]))); s.assertEqual(len(p), 64)
    def test_smooth_hits_dots_no_overshoot(s):
        c = [[0, 1], [1, 1], [2, 8], [10, 8]]; f = C.smooth(c)
        for v, y in c: s.assertAlmostEqual(f(v), y, places=6)
        s.assertTrue(all(1 - 1e-9 <= f(i / 50) <= 8 + 1e-9 for i in range(501)))
    def test_damaged_save_falls_back(s):
        for bad in ("", "{}", "[[0,1]]", "[[0,99],[10,1]]", '[["a",1],[10,1]]', "null"):
            
            with open(C.SAVE, "w") as f: f.write(bad)
            s.assertEqual(C.load(), C.DEFAULT, bad)
        os.remove(C.SAVE)
    def test_only_the_chosen_pointer(s):
        real = C.x, C.DEV; C.x = lambda *a: """\u23a1 Virtual core pointer                    \tid=2\t[master pointer  (3)]
\u239c   \u21b3 Virtual core XTEST pointer              \tid=4\t[slave  pointer  (2)]
\u239c   \u21b3 Acme Mouse                              \tid=11\t[slave  pointer  (2)]
\u239c   \u21b3 Big Acme Mouse                          \tid=12\t[slave  pointer  (2)]
    \u21b3 Acme Mouse                              \tid=13\t[slave  keyboard (3)]"""
        try:
            s.assertEqual(C.pointers(), [("Acme Mouse", "11"), ("Big Acme Mouse", "12")])
            for name, want in (("Acme Mouse", ["11"]), ("Mouse", []), ("", [])): C.DEV = "pointer:" + name; s.assertEqual(S.ids(), want)      # nothing chosen: nothing is touched
            s.assertEqual(E.likely(["Touchpad", "Mouse B", "Trackball", "Mouse B"]), ["Trackball", "Mouse B", "Touchpad"])
        finally: C.x, C.DEV = real
class Smooth(unittest.TestCase):
    STEEP = [[0, .5], [.5, 1], [2, 7], [10, 8]]
    def test_nothing_lost_and_even_when_bunched(s):
        flat = [[0, 1], [10, 1]]; e = [(1000 + 8 * (i - i % 2), 3, -1) for i in range(100)]; ms, out = S.play(e, flat)
        s.assertAlmostEqual(sum(o[1] for o in out), 300, delta=.05); s.assertAlmostEqual(sum(o[2] for o in out), -100, delta=.05)
        ms, _ = S.play(e, s.STEEP); s.assertLess(max(ms[40:]) / min(ms[40:]), 1.05)      # two reports at one moment are not a flick
    def test_same_speed_as_drawn(s):
        f = C.smooth(s.STEEP)
        for n in (1, 8, 24): s.assertAlmostEqual(S.play([(8 * i, n, 0) for i in range(100)], s.STEEP)[0][-1], f(n / 8), delta=.05)
    def test_starts_gently_after_a_rest(s):
        ms, _ = S.play([(i, 1, 0) for i in (0, 5000, 5001)], s.STEEP); s.assertLess(max(ms), .8)
    def test_reads_xinput_text_in_any_pieces(s):
        t = "EVENT type 17 (RawMotion)\n    device: 18 (18)\n    time: 77\n    detail: 0\n    valuators:\n          0: 6.50 (-1.00)\n          1: 0.00 (2.00)\n\n"
        for k in (1, 7, 999): p = S.Parser(); s.assertEqual([r for i in range(0, 2 * len(t), k) for r in p.feed((t + t)[i:i+k])], [(77, -1, 2)] * 2)
def follow(off=lambda t: (0, 0), name="mine", save=False):
    """Someone who follows the dot 40 px behind, off by off(t) pixels."""
    f = F.Follow((1900, 1000), [[0, 1], [10, 1]], name, 1000)
    for t in range(1000, 16100, 4):
        f.tick(t); x, y = f.path.at(F.gone(t - f.t0) - 40); a, b = off(t); f.motion(t, round(x + a), round(y + b)); f.report(t, 1, 0, 1, 0)
        if f.stage == "done": break
    return f
class JerkTest(unittest.TestCase):
    def test_countdown_and_ten_seconds(s):
        f = F.Follow((1900, 1000), [], "old", 0); s.assertEqual([f.left(t) for t in (0, 999, 1001, 4999)], [5, 5, 4, 1]); s.assertEqual(f.dot(0), f.dot(4999)); f.tick(4999); s.assertEqual(f.stage, "wait")
        f.tick(5000); s.assertEqual(f.stage, "go"); f.tick(14999); s.assertEqual(f.stage, "go"); f.tick(15100); s.assertEqual(f.stage, "done"); s.assertIsNone(f.result); s.assertEqual(F.past(), [])
    def test_dot_moves_smoothly_and_stays_on_screen(s):
        p = [F.Path(1900, 1000).at(F.gone(t)) for t in range(0, 10001, 10)]; v = [math.dist(a, b) * 100 for a, b in zip(p, p[1:])]
        s.assertAlmostEqual(v[0], F.SLOW, delta=3); s.assertAlmostEqual(max(v), F.FAST, delta=5); s.assertLess(max(abs(a - b) for a, b in zip(v, v[1:])), 4)
        s.assertTrue(all(100 < x < 1800 and 120 < y < 900 for x, y in p))
    def test_trailing_behind_is_not_jerk(s):
        r = follow().result; s.assertAlmostEqual(r["jerk"][1], r["best"][1], delta=6); s.assertAlmostEqual(r["away"][1], 40, delta=2); s.assertEqual(r["jumps"], 0)
    def test_shaky_and_jumpy_pointers_score_worse(s):
        r0 = follow().result; q = random.Random(1); r = follow(lambda t: (q.choice((-4, 4)), 0)).result; s.assertGreater(r["jerk"][1], 2 * r0["jerk"][1]); s.assertGreater(r0["score"], 75); s.assertLess(r["score"], 50); s.assertGreater(r["shake"][1], r0["shake"][1] + 2)
        r = follow(lambda t: (30 * (t > 9000) + 30 * (t > 11000), 0)).result; s.assertEqual(r["jumps"], 2)
class Window(unittest.TestCase):
    def setUp(s):
        for p in (C.SAVE, C.NAMED, S.flag(), C.trypath(), C.draftpath(), E.viewpath()):
            if os.path.exists(p): os.remove(p)
        s.w = Gtk.OffscreenWindow(); s.e = E.Editor(s.w, live=False); s.w.show_all()
        while Gtk.events_pending(): Gtk.main_iteration()
    def xy(s, i): return s.e.px(s.e.c[i][0]), s.e.py(s.e.c[i][1])
    def test_drag_saves_and_undo(s):
        a = s.e.copy(); x, y = s.xy(3); s.e.press(None, ev(x, y)); s.e.motion(None, ev(x + 10, y - 60)); s.assertIsNone(C.trying())
        s.e.release(None, ev(x + 10, y - 60)); s.assertGreater(s.e.c[3][1], a[3][1] + .5); s.assertEqual((C.current(), C.load()), (s.e.c, a))      # tried, the system keeps its own
        s.e.do_undo(); s.assertEqual(s.e.c, a); s.assertEqual((C.current(), C.trying()), (a, None))
    def test_drag_stays_between_neighbours_and_in_range(s):
        x, y = s.xy(2); s.e.press(None, ev(x, y)); s.e.motion(None, ev(5000, -5000)); s.assertTrue(C.valid(s.e.c)); s.e.motion(None, ev(-5000, 5000)); s.assertTrue(C.valid(s.e.c)); s.assertEqual(s.e.c[2][1], C.FMIN)
    def test_ends_only_move_up_and_down(s):
        for i, v in ((0, 0), (-1, 10)):
            i %= len(s.e.c); x, y = s.xy(i); s.e.press(None, ev(x, y)); s.e.motion(None, ev(400, y - 30)); s.e.release(None, ev(400, y - 30)); s.assertEqual(s.e.c[i][0], v)
    def test_add_and_remove(s):
        n = len(s.e.c); x, y = s.e.px(6.5), s.e.py(2); s.e.press(None, ev(x, y, 1, Gdk.EventType._2BUTTON_PRESS)); s.assertEqual(len(s.e.c), n + 1); s.assertTrue(C.valid(s.e.c))
        s.e.press(None, ev(*s.xy(s.e.sel), 3)); s.assertEqual(len(s.e.c), n)
        for i in (0, n - 1): s.e.press(None, ev(*s.xy(i), 3)); s.assertEqual(len(s.e.c), n)
    def test_keys(s):
        s.e.key(None, kev("Tab")); f = s.e.c[0][1]; s.e.key(None, kev("Up")); s.assertAlmostEqual(s.e.c[0][1], f + .1); s.e.key(None, kev("z", 4)); s.assertEqual(s.e.c[0][1], f)
    def test_scale_and_toggle(s):
        for _ in range(60): s.e.scale(1.1)
        s.assertTrue(C.valid(s.e.c)); s.e.toggle(); s.assertEqual(s.e.state, "off"); s.e.toggle(); s.assertEqual(s.e.state, "on")
    def play(s, wobble=0):
        s.e.begin(); g = s.e.game; t = 1000; x, y = 0, 0
        def go(X, Y, n=20):
            nonlocal t, x, y
            a, b = x, y
            for i in range(1, n + 1):
                t += 8; x = a + (X - a) * i / n; y = b + (Y - b) * i / n + (wobble if i % 2 and i < n else 0); g.report(t, 2, 0, 3, 0); s.e.motion(None, types.SimpleNamespace(x=x, y=y, time=t))
        def click(): s.e.press(None, types.SimpleNamespace(x=x, y=y, time=t, button=1, type=Gdk.EventType.BUTTON_PRESS))
        go(5, 5); click()
        while g.stage == "dots": go(*g.dot()[:2]); click()
        for st in ("lane", "creep"):
            s.assertEqual(g.stage, st); a, b = g.track(); go(a, g.track_y(a))
            for i in range(1, 101): X = a + (b - a) * i / 100; go(X, g.track_y(X), 2)
        return g
    def test_challenge_clean_run(s):
        g = s.play(); r = g.result; s.assertEqual(g.stage, "done"); s.assertEqual(r["misses"], 1); s.assertAlmostEqual(r["path"][1], 1, places=1)
        s.assertEqual((r["out"], r["jitter"], r["mult"]), (0, (1, 1, 1), (1.5, 1.5, 1.5))); s.assertLess(r["lane"][2], 2); s.assertEqual(len(G.past()), 1)
        s.e.press(None, ev(5, 5)); s.assertIsNone(s.e.game)
    def test_challenge_sees_a_shaky_hand(s): r = s.play(40).result; s.assertGreater(r["path"][1], 1.3); s.assertGreater(r["out"], 20); s.assertGreater(r["creep"][2], 30)
    def test_escape_saves_nothing(s): n = len(G.past(99)); s.e.begin(); s.e.key(None, kev("Escape")); s.assertIsNone(s.e.game); s.assertEqual(len(G.past(99)), n)
    def test_first_dot_is_the_slow_multiplier(s):
        s.assertAlmostEqual(C.effective(C.points(s.e.c), .1), s.e.c[0][1], places=3)
    def test_reconnect_puts_the_curve_back_only_if_it_was_on(s):
        keep = C.state, C.apply, C.off, S.on, S.off, S.pid, C.driver_has; calls = []; S.on = S.off = lambda: None; C.driver_has = lambda c: True; S.pid = lambda: s.e.sm
        try:
            C.apply = lambda c: calls.append("apply"); C.off = lambda: calls.append("off"); s.e.live = True
            C.state = lambda: "gone"; s.e.poll(); s.assertEqual(s.e.state, "gone"); C.state = lambda: "lost"; s.e.poll()
            s.assertEqual((calls, s.e.state), (["apply"], "on")); s.e.toggle(); calls.clear(); s.e.poll(); s.assertEqual((calls, s.e.state), ([], "lost"))
        finally: C.state, C.apply, C.off, S.on, S.off, S.pid, C.driver_has = keep
    def test_report_times(s):
        t, e = 0, []
        for i in range(60): t += (8, 8, 12, 0)[i % 4]; e.append((t, 5))
        s.assertIsNone(G.pace(e[:10])); a, b, c = G.pace(e); s.assertEqual((a, c), (8, 12)); s.assertAlmostEqual(b, 7, delta=.2)
        e += [(t + 90, 1), (t + 170, 5), (t + 600, 5)]; s.assertEqual(G.pace(e)[2], 12)   # slow hand and a pause are not delay
        e += [(t + 660, 5)]; s.assertEqual(G.pace(e)[2], 60)                                 # a real stall is
    def test_min_average_max(s): s.assertEqual(G.mam([1, 2, 6]), (1, 3, 6)); s.assertIsNone(G.mam([]))
    def test_reports_arriving_together_are_counted(s):
        d = dict(size=[100, 100], pos=[], marks=[], raw=[(t, 1, 0, m, 0) for t, m in ((0, 1), (8, 1), (8, 6), (16, 1), (24, 1))])
        r = G.analyze(d); s.assertEqual(r["bunched"], 25); s.assertEqual(r["mult"], (1, 2, 6))
    def test_finger_lifts(s):
        roll = lambda t, x: [(t + 8 * i, x, 0, x, 0) for i in range(10)]                     # 10 reports, 72 ms
        n = lambda *w: len(G.lifts([r for t, x in w for r in roll(t, x)]))
        s.assertEqual(n((0, 5), (272, 5)), 1)                                                # roll, 200 ms, roll on
        s.assertEqual(n((0, 5), (272, -5)), 0); s.assertEqual(n((0, 5), (132, 5)), 0)        # turned back; too short
        s.assertEqual(n((0, 5), (1500, 5)), 0); s.assertEqual(n((0, 5), (272, .5)), 0)       # stopped; only creeping after
    def test_jerk(s):
        even = [(t, 2, 0) for t in range(600)]; s.assertLess(G.jerk(even), 5)                    # gliding
        s.assertAlmostEqual(G.jerk([(t, 2 if int(t * .06) % 2 else 6, 0) for t in range(600)]), 100, delta=8)  # steps of 1, 3, 1, 3: average 2, change 2
        s.assertAlmostEqual(G.jerk([(t, 7 * x, 0) for t, x, _ in even]), G.jerk(even))               # speed itself does not count
        s.assertEqual(len(G.rolls([(t, 1, 0) for t in [*range(0, 200, 8), *range(400, 600, 8), 900]])), 2)
    def test_smooth_button(s):
        e = s.e; s.assertTrue(e.sm); e.b["smooth"].clicked(); s.assertFalse(e.sm); s.assertEqual(s.play().name, "mine"); e.leave(); e.b["smooth"].clicked(); s.assertTrue(e.sm); s.assertIn("ON", e.b["smooth"].get_label()); s.assertIsNotNone(e.reader.glide)
        e.toggle(); s.assertFalse(e.sm); s.assertEqual(e.state, "off"); e.toggle(); s.assertTrue(e.sm)      # comparing brings it back
        s.assertEqual(s.play().name, "smooth"); s.assertEqual(G.past()[-1][1], "smooth")
    def test_flat_is_the_same_at_every_speed(s):
        e = s.e; e.b["flat"].clicked(); p = C.points(e.c)
        for v in (.05, .16, .3, 1, 2.2, 5, 9.9): s.assertAlmostEqual(C.effective(p, v), 1, places=3)
        s.assertEqual(C.current(), e.c); e.do_undo(); s.assertNotEqual(C.effective(C.points(e.c), 5), 1)
    def test_save_pick_replace_delete(s):
        e = s.e; a = e.copy(); s.assertFalse(e.b["save"].get_sensitive()); e.entry.set_text("  Fine   work "); e.b["save"].clicked(); s.assertEqual(C.named(), {"Fine work": (a, True)})
        e.scale(2); b = e.copy(); s.assertEqual(e.called(), ": Fine work (changed)"); s.assertEqual(C.named(), {"Fine work": (a, True)})           # drawing never changes a saved one
        e.entry.set_text("Fast"); s.assertEqual(e.c, b); e.b["save"].clicked(); s.assertEqual(C.named(), {"Fine work": (a, True), "Fast": (b, True)})
        e.pick.set_active(1); s.assertEqual((e.c, C.current(), e.called()), (a, a, ": Fine work")); e.do_undo(); s.assertEqual((e.c, e.typed()), (b, "Fast"))       # picking applies it, Undo goes back and selects the curve that matches
        e.entry.set_text("Fine work"); e.b["save"].clicked(); s.assertEqual(C.named()["Fine work"], (a, True)); e.b["save"].clicked(); s.assertEqual(C.named()["Fine work"], (b, True))   # replacing takes two clicks
        e.b["delete"].clicked(); s.assertIn("Fine work", C.named()); e.b["delete"].clicked(); s.assertEqual(list(C.named()), ["Fast"]); s.assertEqual(e.c, b)
    def test_picking_asks_before_it_replaces_unsaved_changes(s):
        e = s.e; asked = []; a = [[0, 1], [10, 2]]; C.keep("A", a); C.keep("B", E.FLAT); e.fill(); names = lambda: [r[0] for r in e.pick.get_model()]
        def says(r): e.which = lambda n: (asked.append(n), r)[1]
        says(None); e.pick.set_active(0); e.pick.set_active(1); s.assertEqual((asked, e.c, names()), ([], E.FLAT, ["A", "B"]))      # nothing to lose: no question
        e.scale(1.5); mine = e.copy(); says(Gtk.ResponseType.CANCEL); e.pick.set_active(0); s.assertEqual((asked, e.c, e.typed(), C.named()["A"]), (["A"], mine, "B", (a, True)))   # cancel: as if nothing was picked
        says(Gtk.ResponseType.OK); e.pick.set_active(0); s.assertEqual((e.c, e.typed(), e.called()), (a, "A", ": A")); d = names()[-1]; s.assertTrue(d.startswith("Unsaved, ")); s.assertEqual(len(names()), 3)
        n = len(asked); e.pick.set_active(2); s.assertEqual((e.c, e.typed(), e.called(), len(asked)), (mine, d, ": not saved yet", n)); s.assertFalse(e.b["save"].get_sensitive())      # the draft comes back from the list
        says(Gtk.ResponseType.APPLY); e.pick.set_active(0); s.assertEqual((e.c, C.named()["A"], e.typed(), names(), C.drafts()), (mine, (mine, True), "A", ["A", "B"], []))      # saved over it: no draft left
    def test_drafts_survive_and_stay_few(s):
        e = s.e; names = lambda e: [n for n in e.all() if n.startswith("Unsaved")]; a = e.copy(); s.assertEqual(names(e), [])
        e.scale(1.1); e.scale(1.1); e.scale(1.1); b = e.copy(); s.assertEqual(len(names(e)), 1)                                            # one draft, however many changes
        f = E.Editor(Gtk.OffscreenWindow(), live=False); s.assertEqual((f.c, len(names(f))), (a, 1)); f.pick.set_active(0); s.assertEqual(f.c, b)   # after closing; the system's curve is what opens
        f.do_undo(); s.assertEqual(len(names(f)), 1); f.scale(.9); f.scale(.9); s.assertEqual(len(names(f)), 2); f.do_undo(); f.do_undo(); s.assertEqual((f.c, len(names(f))), (a, 1))   # all undone: nothing to keep, the older draft stays
        f.scale(1.3); f.b["apply"].clicked(); x = f.copy(); s.assertEqual((f.called(), f.typed() in names(f)), (": not saved yet", True)); s.assertFalse(f.b["delete"].get_sensitive())   # the system's own cannot be deleted
        for k in (1.02, 1.03, 1.04, 1.05): f.scale(k); f.b["flat"].clicked(); f.b["back"].clicked()
        s.assertEqual(len(names(f)), 3); s.assertIn(x, [d["curve"] for d in C.drafts()]); s.assertEqual(f.label(f.sys), f'"{f.typed()}"')
        C.keep("A", E.FLAT); f.fill(); f.match(); f.which = lambda n: Gtk.ResponseType.APPLY; f.pick.set_active(0); s.assertEqual(C.named()["A"], (x, True)); s.assertNotIn(x, [d["curve"] for d in C.drafts()])
        f.pick.set_active(1); y = f.copy(); f.b["delete"].clicked(); f.b["delete"].clicked(); s.assertEqual((f.c, f.typed()), (x, "A")); s.assertNotIn(y, [d["curve"] for d in C.drafts()]); f.do_undo(); s.assertEqual(f.c, y)
        for bad in ("", "{}", "null", '[1]', '[{"id": 1}]', '[{"id": 1, "when": "x", "curve": [[0,1],[10,1]], "smooth": true}]', '[{"id": 1, "when": 5, "curve": [[0,99],[10,1]], "smooth": true}]'):
            with open(C.draftpath(), "w") as g: g.write(bad)
            s.assertEqual(C.drafts(), [], bad); f.remember()
    def test_what_the_question_answers(s):
        from gi.repository import GLib
        C.keep("A & <B>", E.FLAT); s.e.fill(); s.e.scale(1.1)
        for r in (Gtk.ResponseType.OK, Gtk.ResponseType.APPLY, Gtk.ResponseType.CANCEL, Gtk.ResponseType.DELETE_EVENT): GLib.idle_add(lambda: s.e.dialog.response(r) and False); s.assertEqual(s.e.which("A & <B>"), r)
    def test_a_typed_name_loads_nothing_and_a_change_of_mind_is_safe(s):
        e = s.e; C.keep("A", [[0, 1], [10, 1]]); e.fill(); c = e.copy(); e.entry.set_text("A"); s.assertEqual(e.c, c)
        e.b["delete"].clicked(); e.entry.set_text("AB"); e.entry.set_text("A"); e.b["delete"].clicked(); s.assertIn("A", C.named())
    def test_a_matching_saved_curve_is_selected(s):
        e = s.e; now = lambda: (e.name, e.typed(), e.pick.get_active_text(), e.pick.get_active()); a = e.copy()
        C.keep("Flat", E.FLAT); C.keep("b", a); e.fill(); e.b["flat"].clicked(); s.assertEqual(now(), ("Flat", "Flat", "Flat", 1))       # reached by a button
        e.do_undo(); s.assertEqual(now(), ("b", "b", "b", 0)); e.scale(1.1); s.assertEqual((e.name, e.called()), ("b", ": b (changed)")); e.do_undo(); s.assertEqual(now(), ("b", "b", "b", 0))
        w = Gtk.OffscreenWindow(); s.assertEqual(E.Editor(w, live=False).pick.get_active_text(), "b")                                 # also when the app opens
        C.keep("a twin", a); e.fill(); e.scale(1.1); e.do_undo(); s.assertEqual(e.name, "b")                                        # two names, one curve: stay on the one in use
    def test_smooth_is_part_of_a_saved_curve(s):
        e = s.e; a = e.copy(); e.entry.set_text("A"); e.b["save"].clicked(); s.assertFalse(e.unsaved())
        e.b["smooth"].clicked(); s.assertEqual(e.called(), ": A (changed)"); e.entry.set_text("B"); e.b["save"].clicked(); s.assertEqual(C.named(), {"A": (a, True), "B": (a, False)})
        e.b["smooth"].clicked(); s.assertEqual((e.name, e.pick.get_active_text()), ("A", "A"))                    # same points, told apart by Smooth
        e.pick.set_active(1); s.assertEqual((e.sm, C.trying(), S.wanted(), e.called()), (False, (a, False), True, ": B")); e.do_undo(); s.assertEqual((e.sm, C.trying(), e.name), (True, None, "A"))
        e.toggle(); s.assertEqual((e.sm, S.wanted(), e.unsaved()), (False, True, False)); e.toggle(); s.assertTrue(e.sm)   # comparing with the old curve is not a change
        e.pick.set_active(1); e.b["apply"].clicked(); s.assertFalse(S.wanted()); w = Gtk.OffscreenWindow(); f = E.Editor(w, live=False); s.assertEqual((f.sm, f.name), (False, "B"))      # remembered when the app opens
    def test_first_saved_format_still_loads(s): C.write(C.NAMED, {"old": E.FLAT}); s.assertEqual(C.named(), {"old": (E.FLAT, True)})
    def test_outside_changes_warn(s):
        keep = C.state, C.apply, C.off, S.on, S.off, S.pid, C.driver_has; e = s.e; w = dict(run=True, drv="on", has=True); did = []
        shown = lambda: e.alarm.get_text() if e.row0.get_visible() else ""
        def later(): e.asked = -99; e.poll()
        try:
            C.state = lambda: w["drv"]; C.driver_has = lambda c: w["has"]; S.pid = lambda: w["run"]; C.apply = lambda c: (did.append("apply"), w.update(drv="on", has=True)); C.off = lambda: w.update(drv="off")
            S.on = lambda: (did.append("on"), w.update(run=True)); S.off = lambda: (did.append("off"), w.update(run=False)); E.subprocess = types.SimpleNamespace(Popen=lambda *a, **k: did.append("note"), DEVNULL=0, SubprocessError=OSError); e.live = True
            later(); s.assertEqual(shown(), ""); e.b["smooth"].clicked(); later(); e.b["smooth"].clicked(); later(); e.toggle(); later(); e.toggle(); later(); e.scale(1.1); later(); e.b["back"].clicked(); later(); e.scale(1.1); e.b["apply"].clicked(); later(); s.assertEqual(shown(), "")     # what the app does itself is never reported
            w["run"] = False; later(); s.assertIn("Smooth was turned off", shown()); s.assertFalse(e.sm); s.assertIn("note", did); e.b0["back"].clicked(); s.assertEqual((e.sm, w["run"], shown()), (True, True, ""))
            w["run"] = False; later(); s.assertTrue(S.wanted()); e.b0["ok"].clicked(); s.assertEqual((e.sm, S.wanted(), shown()), (False, False, "")); later(); s.assertEqual(shown(), "")
            a = e.copy(); C.save([[0, 3], [10, 3]]); later(); s.assertIn("curve was replaced", shown()); s.assertEqual(e.c, [[0, 3], [10, 3]]); e.b0["back"].clicked(); s.assertEqual((e.c, C.load()), (a, a))
            e.scale(1.1); b = e.copy(); C.save([[0, 3], [10, 3]]); later(); s.assertIn("system's curve was replaced", shown()); s.assertEqual((e.c, C.current()), (b, b)); e.b0["back"].clicked(); s.assertEqual((e.c, C.load()), (b, a)); e.b["back"].clicked()   # while trying: the try goes on
            w["has"] = False; later(); s.assertIn("different curve", shown()); e.b0["ok"].clicked(); later(); s.assertEqual(shown(), "")
            w["drv"] = "off"; later(); s.assertIn("switched off", shown()); s.assertEqual(e.state, "off"); e.b0["back"].clicked(); s.assertEqual((e.state, w["drv"]), ("on", "on"))
        finally: C.state, C.apply, C.off, S.on, S.off, S.pid, C.driver_has = keep; import subprocess as sp; E.subprocess = sp
    def test_chart_height(s):
        e = s.e; a = e.copy(); s.assertEqual((e.top, e.zl.get_text()), (10, "Chart height: 10x")); y = e.py(5); e.z[1].clicked(); s.assertEqual(e.top, 15); s.assertGreater(e.py(5), y); s.assertEqual((e.c, e.trying(), C.trying()), (a, False, None))   # only the picture
        for _ in range(9): e.z[1].clicked()
        s.assertEqual(e.top, 30); s.assertFalse(e.z[1].get_sensitive()); x, y = s.xy(5); e.press(None, ev(x, y)); e.motion(None, ev(x, e.py(25))); e.release(None, ev(x, y)); s.assertAlmostEqual(e.c[5][1], 25, delta=.2); s.assertTrue(C.valid(e.c)); s.assertAlmostEqual(C.effective(C.points(e.c), 9.9), 25, delta=.5)
        for _ in range(9): e.scroll(None, types.SimpleNamespace(direction=Gdk.ScrollDirection.UP))
        s.assertEqual(e.top, 2); b = e.copy(); s.assertIsNone(e.hit(*s.xy(5))); e.press(None, ev(*s.xy(5))); e.motion(None, ev(400, 300)); e.release(None, ev(400, 300)); s.assertEqual(e.c, b)      # a dot above the chart cannot be grabbed by accident
        x, y = s.xy(0); e.press(None, ev(x, y)); e.motion(None, ev(x, -500)); e.release(None, ev(x, -500)); s.assertEqual(e.c[0][1], 2)
        e.draw(None, cairo.Context(cairo.ImageSurface(cairo.FORMAT_RGB24, 1240, 880))); s.assertEqual(E.Editor(Gtk.OffscreenWindow(), live=False).top, 2)                           # remembered
        for bad in ("", "[]", '{"top": 7}', '{"top": "x"}'):
            with open(E.viewpath(), "w") as f: f.write(bad)
            s.assertEqual(e.saved_top(), 10, bad)
    def test_reload_brings_the_saved_version_back(s):
        e = s.e; a = e.copy(); on = lambda: e.b["reload"].get_sensitive(); s.assertFalse(on()); e.entry.set_text("A"); s.assertFalse(on()); e.b["save"].clicked(); s.assertFalse(on())
        e.scale(1.2); e.b["smooth"].clicked(); b = e.copy(); s.assertTrue(on()); e.b["reload"].clicked(); s.assertEqual((e.c, e.sm, e.called(), on()), (a, True, ": A", False)); s.assertEqual(C.named(), {"A": (a, True)})
        e.do_undo(); s.assertEqual((e.c, e.sm), (b, False)); C.keep("B", E.FLAT); e.fill(); e.entry.set_text("B"); s.assertEqual(e.c, b); e.b["reload"].clicked(); s.assertEqual((e.c, e.called()), (E.FLAT, ": B"))   # a typed name too
    def test_try_apply_and_go_back(s):
        e = s.e; a = e.copy(); C.keep("Mine", a); note = lambda: e.note.get_text(); on = lambda: (e.b["apply"].get_sensitive(), e.b["back"].get_sensitive())
        s.assertIn("This is your system's curve", note()); s.assertEqual(on(), (False, False)); e.scale(1.1); b = e.copy()
        s.assertIn("TRYING", note()); s.assertIn('goes back to "Mine"', note()); s.assertEqual(on(), (True, True)); s.assertFalse(os.path.exists(C.SAVE)); s.assertEqual(C.current(), b)
        e.b["back"].clicked(); s.assertEqual((e.c, C.current(), on()), (a, a, (False, False))); e.do_undo(); s.assertEqual(C.current(), b)
        e.b["apply"].clicked(); s.assertEqual((C.load(), C.trying(), on()), (b, None, (False, False))); s.assertIn("This is your system's curve", note())
        x, y = s.xy(3); e.press(None, ev(x, y)); e.motion(None, ev(x, y - 60)); e.release(None, ev(x, y - 60)); s.assertTrue(e.trying()); s.assertEqual(C.load(), b); e.b["back"].clicked(); s.assertEqual(e.c, b)   # dragging moves the dots of the try only
        e.b["smooth"].clicked(); s.assertTrue(S.wanted()); s.assertEqual(C.trying(), (b, False)); e.b["apply"].clicked(); s.assertFalse(S.wanted())
    def test_a_try_ends_with_the_app(s):
        import subprocess, threading, json
        keep = C.apply, S.on, S.off; did = []; a = [[0, 2], [10, 2]]; C.save(a)
        app = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "editor.py"])                   # stands in for the app
        try:
            C.write(C.trypath(), {"pid": app.pid, "curve": E.FLAT, "smooth": False}); s.assertEqual((C.current(), C.trying()), (E.FLAT, (E.FLAT, False)))
            C.apply = lambda c: did.append(c); S.on = lambda: did.append("on"); S.off = lambda: did.append("off"); t = threading.Thread(target=S.guard, args=(app.pid,)); t.start(); t.join(.3); s.assertEqual(did, [])
            app.kill(); app.wait(); s.assertEqual(C.current(), a); t.join(3); s.assertEqual(did, [a, "on"]); s.assertFalse(os.path.exists(C.trypath()))
            did.clear(); S.want(False); S.guard(app.pid); s.assertEqual(did, [a, "off"])                              # already gone
        finally: app.kill(); C.apply, S.on, S.off = keep
        for bad in ("", "[]", '{"pid": 1}', '{"pid": "x", "curve": 1}', '{"pid": %d, "curve": [[0, 99], [10, 1]], "smooth": true}' % os.getpid()):
            with open(C.trypath(), "w") as f: f.write(bad)
            s.assertEqual((C.trying(), C.current()), (None, a), bad)
    def test_closing_warns_only_when_unsaved(s):
        e = s.e; asked = []; answer = [False]; e.ask = lambda: (asked.append(1), answer[0])[1]
        s.assertFalse(e.closing()); e.b["flat"].clicked(); e.b["apply"].clicked(); s.assertFalse(e.closing()); s.assertEqual(asked, [])      # nothing drawn, or applied and a button brings it back
        e.b["reset"].clicked(); s.assertTrue(e.closing()); asked.clear(); e.scale(1.3); e.b["apply"].clicked(); s.assertTrue(e.closing()); answer[0] = True; s.assertFalse(e.closing()); s.assertEqual(len(asked), 2)
        e.entry.set_text("A"); e.b["save"].clicked(); s.assertFalse(e.closing()); e.scale(1.1); s.assertTrue(e.unsaved()); e.do_undo(); s.assertFalse(e.closing()); s.assertEqual(len(asked), 2)
    def test_the_warning_answers(s):
        from gi.repository import GLib
        s.e.scale(1.1)
        for r, want in ((Gtk.ResponseType.CLOSE, True), (Gtk.ResponseType.CANCEL, False), (Gtk.ResponseType.DELETE_EVENT, False)):
            GLib.idle_add(lambda: s.e.dialog.response(r) and False); s.assertEqual(s.e.ask(), want); s.assertTrue(s.e.trying())
        GLib.idle_add(lambda: s.e.dialog.response(Gtk.ResponseType.APPLY) and False); s.assertTrue(s.e.ask()); s.assertEqual(C.load(), s.e.c); s.assertFalse(s.e.trying())
    def test_damaged_named_file(s):
        for bad in ("", "[]", "null", '{"x": [[0,99],[10,1]]}'):
            with open(C.NAMED, "w") as f: f.write(bad)
            s.assertEqual(C.named(), {}, bad)
        C.keep("A", [[0, 1], [10, 1]]); s.assertEqual(list(C.named()), ["A"])
    def test_speed_reading(s):
        for i in range(20): s.e.reader.feed(1000 + i * 8, 16)
        s.assertAlmostEqual(s.e.reader.speed, 2, places=2)
if __name__ == "__main__":
    if sys.argv[1:2] == ["shot"]:
        w = Gtk.OffscreenWindow(); e = E.Editor(w, live=False); w.set_size_request(int(sys.argv[3]) if sys.argv[3:] else 1100, 820); w.show_all(); e.sel = 3
        import math, random, time
        random.seed(1)
        for i in range(3000): e.reader.bins[min(39, max(0, int(random.gauss(13, 5))))] += 1
        t = 0
        for i in range(400): t += random.choice((8, 8, 8, 12, 16)); e.reader.all.append((t, 5, random.uniform(4, 20))); e.reader.speeds.append(random.uniform(.1, 6))
        e.reader.speed = 1.3; e.reader.seen = time.monotonic() + 5
        for _ in range(50): Gtk.main_iteration_do(False)
        w.get_pixbuf().savev(sys.argv[2], "png", [], [])
        t = Window(); t.e = e; e.row.hide()
        def snap(n):
            e.area.queue_draw()
            for _ in range(50): Gtk.main_iteration_do(False)
            w.get_pixbuf().savev(sys.argv[2].replace(".png", n + ".png"), "png", [], [])
        t.play(); t.play(6); e.begin(True); snap("-count"); e.game = follow(); follow(name="smooth"); follow(lambda t: (t % 5, 0), "old"); snap("-jerk"); e.begin(); snap("-dots"); e.game.stage = "lane"; a, b = e.game.track(); [e.game.motion(i, a + i * 4, e.game.track_y(a + i * 4) + i % 5) for i in range(90)]; snap("-lane")
        t.play(12); snap("-done"); sys.exit()
    unittest.main()
