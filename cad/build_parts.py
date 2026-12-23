# -*- coding: utf-8 -*-
"""Part 2: sliding rear jaw (with pilot socket);  Part 3: hand thumbscrew.

v2 (2026-12-22): the thumbscrew is much shorter - threaded Ø8 x 28.7 mm rod
(P 1.75, 16.4 turns) followed by a smooth Ø6.5 pilot pin (8.5 mm, rounded tip)
that seats in a Ø7.0 x 6.5 mm blind socket in the jaw's Ø9 boss.  The pin is
the only part that touches the jaw, so the thread never chews the slider.
Clamp range with the fixed body thread: 12..31 mm bezel (full thread engagement),
screw assembly Z moves with BEZEL_T in build_asm.py.
"""
import math
import os
import sys

SD = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SD)
import swlib as S

OUT_JAW = os.path.join(SD, "BOX3_MonitorMount_Jaw.SLDPRT")
OUT_SCREW = os.path.join(SD, "BOX3_MonitorMount_Thumbscrew.SLDPRT")

# screw / thread parameters (mm)
KNOB_R, KNOB_Z0, KNOB_Z1 = 12.0, -9.0, 0.0
SHAFT_R = 4.0           # Ø8 thread major diameter
SHAFT_Z0 = -1.0
TH_PITCH = 1.75         # denser thread: 16.4 turns over 28.7 mm
TH_ROOT_R = 3.0         # Ø6.0 thread root
TH_START_Z = 0.82       # keeps the groove start clean of the knob face (no nick at z=0)
T1 = 29.5               # thread run-out (groove ends here)
SHAFT_Z1 = 30.0         # Ø8 blank ends -> shoulder face for the pilot pin
TH_LEN = T1 - TH_START_Z   # 28.68 mm = 16.39 turns (v1 was 43.6 mm / 24.9 turns)
TH_HELIX_R = 4.4        # sweep path radius (outer edge of groove profile)
TH_ROOT_HW = 0.34       # groove half width at r = 3.0 (root)
TH_OUT_HW = 0.82        # groove half width at r = 4.4 (above crest Ø8)
PIN_R = 3.25            # Ø6.5 smooth pilot pin (slides in the jaw socket)
PIN_Z1 = 38.5           # pin tip -> total rod 38.5 mm (v1 was 46 mm; screw 47.5 vs 55)
PIN_TIP_R = 0.6         # round on the pin tip (leaves a Ø5.3 flat that seats on the socket floor)

# jaw boss + pilot socket (jaw local z: contact face z=0, block back face z=-8)
JAW_BOSS_R = 4.5        # Ø9 snout (v1 was Ø8, 2 mm long)
JAW_BOSS_Z0, JAW_BOSS_Z1 = -16.0, -7.0   # 8 mm protrusion behind the block
SOCKET_R = 3.5          # Ø7.0 socket for the Ø6.5 pin -> 0.25 mm radial clearance
SOCKET_DEPTH = 6.5      # blind, floor at z = -9.5 (1.5 mm inside the block)
SOCKET_FLOOR_Z = JAW_BOSS_Z0 + SOCKET_DEPTH


def build_jaw():
    doc = S.new_doc_from_template(S.TEMPLATE_PART, 1)
    B = S.Builder(doc)
    # main block 25 x 11.75 x 8 (X x Y x Z), front contact face at z = 0
    # bottom raised 0.25 mm above the beam top (Y=0 in the assembly) -> PETG sliding clearance
    # (polyline instead of CreateCornerRectangle: the rectangle helper snaps sub-0.5 mm coords near the origin)
    B.start_sketch(-8.0)
    B.polyline([(-12.5, 0.25), (12.5, 0.25), (12.5, 12.0), (-12.5, 12.0)])
    B.end_sketch()
    f = B.fm.FeatureExtrusion2(True, False, False, 0, 0, S.mm(8.0), 0,
                               False, False, False, False, 0, 0,
                               False, False, False, False,
                               True, True, True, 0, 0, False)
    B.require(f, "jaw block")
    # pressure boss on the back where the screw pin pushes (centre at Y=6):
    # Ø9 x 8 mm snout carrying the Ø7 x 6.5 blind pilot socket
    B.cyl(0.0, 6.0, JAW_BOSS_R, JAW_BOSS_Z0, JAW_BOSS_Z1, "jaw boss")
    B.cyl_cut(0.0, 6.0, SOCKET_R, JAW_BOSS_Z0, SOCKET_DEPTH, True, "pilot socket")
    # contact face is one flat plane (the rubber-pad recess was removed on request)
    apply_jaw_fillets(B)
    print("JAW summary:", B.body_summary())
    B.save(OUT_JAW)
    B.shot(os.path.join(SD, "ref", "jaw_iso.png"), "*等轴测", 7, 900, 700)
    S.close_doc(doc)


def build_screw():
    doc = S.new_doc_from_template(S.TEMPLATE_PART, 1)
    B = S.Builder(doc)
    # knob Ø24 x 9 mm, z -9..0
    B.cyl(0.0, 0.0, KNOB_R, KNOB_Z0, KNOB_Z1, "knob")
    # threaded shaft blank Ø8, z -1..30 (starts inside the knob -> merged)
    B.cyl(0.0, 0.0, SHAFT_R, SHAFT_Z0, SHAFT_Z1, "shaft blank")
    # smooth pilot pin Ø6.5, z 29..38.5 (overlaps the blank by 1 mm -> shoulder at z=30)
    B.cyl(0.0, 0.0, PIN_R, SHAFT_Z1 - 1.0, PIN_Z1, "pilot pin")
    # grip flutes: 8 x Ø6.4 shallow scallops around the knob rim
    circles = []
    for i in range(8):
        a = 2.0 * math.pi * i / 8.0
        circles.append(("circle", 11.5 * math.cos(a), 11.5 * math.sin(a), 3.2))
    B.cut(KNOB_Z0 - 0.6, 10.0, circles, dir_plus=True, what="knob flutes")

    # ---- external thread: helical groove cut, P 1.75, major Ø8, root Ø6 ----
    # groove runs from TH_START_Z to T1 (28.68 mm / 16.4 turns); the 0.5 mm Ø8 land
    # (29.5..30.0) keeps the groove exit clear of the shoulder face for the pin.
    hname = B.helix(0.0, 0.0, TH_START_Z, TH_HELIX_R, TH_LEN, TH_PITCH)
    # trapezoid groove: half width 0.34 at r = 3.0 -> 0.82 at r = 4.4
    # crest flat at r 4.0: 1.75 - 2*(0.34 + 0.48*1.0/1.4) = 0.38 mm
    top_pts = S.find_feature(doc, "上视基准面")
    # profile plane Y = 0 (Top plane): (u, v) = (X, -Z)
    pts = [(TH_ROOT_R, -(TH_START_Z + TH_ROOT_HW)), (TH_HELIX_R, -(TH_START_Z + TH_OUT_HW)),
           (TH_HELIX_R, -(TH_START_Z - TH_OUT_HW)), (TH_ROOT_R, -(TH_START_Z - TH_ROOT_HW))]
    B.swept_cut(hname, top_pts, pts, "external thread (helical groove)")

    apply_screw_fillets(B)
    print("SCREW summary:", B.body_summary())
    B.save(OUT_SCREW)
    B.shot(os.path.join(SD, "ref", "screw_iso.png"), "*等轴测", 7, 900, 700)
    S.close_doc(doc)



def apply_jaw_fillets(B):
    """Small rounds on the sliding jaw: block edges R1.0, boss rim R0.6, boss root R0.5."""
    doc = B.doc
    rows = S.list_edges(doc)

    def L(a, b, d):
        r = S.pick_line(rows, a, b)
        return (r["mid"], d)

    # all 12 outer edges of the 25 x 11.75 x 8 block (front/back perimeters + 4 corners)
    s10 = [
        # front face (z=0) perimeter
        L((-12.5, 0.25, 0), (12.5, 0.25, 0), (0, -1, 1)),
        L((12.5, 12.0, 0), (-12.5, 12.0, 0), (0, 1, 1)),
        L((12.5, 0.25, 0), (12.5, 12.0, 0), (1, 0, 1)),
        L((-12.5, 12.0, 0), (-12.5, 0.25, 0), (-1, 0, 1)),
        # back face (z=-8) perimeter
        L((-12.5, 0.25, -8), (12.5, 0.25, -8), (0, -1, -1)),
        L((12.5, 12.0, -8), (-12.5, 12.0, -8), (0, 1, -1)),
        L((12.5, 0.25, -8), (12.5, 12.0, -8), (1, 0, -1)),
        L((-12.5, 12.0, -8), (-12.5, 0.25, -8), (-1, 0, -1)),
        # four edges along Z (corners)
        L((-12.5, 0.25, 0), (-12.5, 0.25, -8), (-1, -1, 0)),
        L((12.5, 0.25, 0), (12.5, 0.25, -8), (1, -1, 0)),
        L((12.5, 12.0, 0), (12.5, 12.0, -8), (1, 1, 0)),
        L((-12.5, 12.0, 0), (-12.5, 12.0, -8), (-1, 1, 0)),
    ]
    S.apply_fillet(doc, 1.0, s10, "jaw block edges")
    # boss outer rim (z=-16, dia 9), R0.4 (ring face is only 1 mm wide: r 3.5..4.5)
    S.pick_circle(rows, [0.0, 6.0, JAW_BOSS_Z0], JAW_BOSS_R)
    S.apply_fillet(doc, 0.4, [([0.0, 6.0 + JAW_BOSS_R, JAW_BOSS_Z0], (0, 1, -1))], "jaw boss rim")
    # pilot socket mouth (z=-16, dia 7), R0.35 lead-in so the pin finds the hole;
    # ray starts behind the boss, inside the socket radius, aimed out at the mouth circle
    try:
        S.pick_circle(rows, [0.0, 6.0, JAW_BOSS_Z0], SOCKET_R)
        S.apply_fillet(doc, 0.35, [([0.0, 6.0 + SOCKET_R, JAW_BOSS_Z0], (0, -0.4, -1))],
                       "jaw socket mouth")
    except Exception as ex:
        print("  (jaw socket mouth fillet skipped: %s)" % ex)
    # boss root: the r=4.5 circle at z=-8 sits only 0.25 mm above the block's R1.0
    # back-face fillet zone, so a root fillet cannot be applied cleanly - left sharp
    # (the boss is loaded in compression through the socket floor, root fillet not needed)


def _knob_rim_specs(z, zsign, outer=True, flute=True):
    sp = []
    for k in range(8):
        phi = math.radians(22.5 + 45.0 * k)
        c, s = math.cos(phi), math.sin(phi)
        if outer:
            sp.append(([12.0 * c, 12.0 * s, z], (c, s, zsign)))
        phf = math.radians(45.0 * k)
        cf, sf = math.cos(phf), math.sin(phf)
        if flute:
            # deepest point of the flute scallop (centre radius 11.5, flute r 3.2 -> 8.3)
            sp.append(([8.3 * cf, 8.3 * sf, z], (-cf, -sf, zsign)))
    return sp


def apply_screw_fillets(B):
    """Rounded knob rims (hand comfort), tip chamfer and shaft root relief."""
    doc = B.doc
    rows = S.list_edges(doc)
    # knob bottom rim (z=-9): all 8 outer arcs + 8 scallop arcs, R1.0
    S.apply_fillet(doc, 1.0, _knob_rim_specs(-9.0, -1.0, True, True), "knob bottom rim")
    # knob top outer arcs (z=0), R1.0 (the scallop arcs at the top face cannot be filleted cleanly)
    S.apply_fillet(doc, 1.0, _knob_rim_specs(0.0, 1.0, True, False), "knob top rim")
    # pilot pin tip (z=38.5, dia 6.5), R0.6 -> Ø5.3 flat seats on the socket floor
    S.pick_circle(rows, [0.0, 0.0, PIN_Z1], PIN_R)
    S.apply_fillet(doc, PIN_TIP_R, [([0.0, PIN_R, PIN_Z1], (0, 1, 1))], "pin tip")
    # concave shaft/knob root (z=0, dia 8), R1.0 for stress relief (if the edge is one clean circle)
    try:
        S.pick_circle(rows, [0.0, 0.0, 0.0], 4.0)
        S.apply_fillet(doc, 1.0, [([0.0, 4.0, 0.0], (0, 1, 1))], "shaft root")
    except Exception as ex:
        print("  (shaft root fillet skipped: %s)" % ex)


if __name__ == "__main__":
    app = S.get_app()
    if app.GetDocumentCount:
        try:
            S.close_doc(app.ActiveDoc)
        except Exception as e:
            print("close warn", e)
    build_jaw()
    build_screw()
