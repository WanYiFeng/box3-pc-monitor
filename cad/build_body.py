# -*- coding: utf-8 -*-
"""Part 1: main bracket (clamp frame + BOX3 cradle + threaded boss) for BOX3 65 x 48 x 16."""
import os
import sys
import time

SD = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SD)
import swlib as S

OUT_PART = os.path.join(SD, "BOX3_MonitorMount_Body.SLDPRT")

# ---------- parameters (mm) ----------
DEV_W, DEV_H, DEV_D = 65.0, 48.0, 16.0   # BOX3 envelope (nominal 65 x 48 x 16)
CLR = 0.4                                # clearance per side in the cradle
WALL = 3.0
BACK_T = 4.0
OUT_W = DEV_W + 2 * CLR + 2 * WALL       # 71.8
HALF_OUT = OUT_W / 2.0                   # 35.9
POCKET_HALF = (DEV_W + 2 * CLR) / 2.0    # 32.9
# Device top is flush with the clamp top (JAW_TOP = 14) so nothing sticks out above the
# device once it is seated; the device front then overlaps the monitor's bottom bezel by 14 mm.
Y_TOP = 14.0                             # device top = clamp jaw top (no exposed bracket above device)
Y_BOT = Y_TOP - DEV_H                    # -60.0
SHELF_T = 4.0
SHELF_BOT = Y_BOT - SHELF_T              # -64.0
Z_BACK = 8.0                             # device back plane
Z_PLATE_BACK = Z_BACK - BACK_T           # 4.0
Z_FRONT = Z_BACK + DEV_D                 # 24.0 device front
LIP_T = 2.4
LIP_H = 4.0
LIP_Z0 = Z_FRONT + 0.4                   # 24.4: 0.4 mm front clearance for the device (PETG/FFF tolerance)
Z_LIP_FRONT = LIP_Z0 + LIP_T             # 26.8
LIP_BOT = Y_BOT - 1.0                    # overlap into shelf
SIDE_Z0 = Z_PLATE_BACK                   # 4.0
SIDE_Z1 = 22.0                           # side walls up to 2 mm short of screen front
WALL_TOP = Y_TOP                         # flush with the device top (clean top line, nothing protruding)

# left-wall port slot: the three left-edge connectors sit within this window
# (measured from the official side view, origin = monitor bottom edge / device top at Y=-12)
#   UART PORT1 (blue PH2.0) : Y -29.2..-18.7 , Z 11.7..16.5  (4.8 deep)
#   USB-C (power)           : Y -40.7..-31.4 , Z 13.0..16.6
#   UART PORT2 (red PH2.0)  : Y -53.2..-43.0 , Z 11.7..16.5
# plain rectangle (no corner chamfer -> nothing clips the connector housings)
PORT_Y0, PORT_Y1 = Y_TOP - 41.6, Y_TOP - 4.4   # whole slot moved up 1.2 mm (rectangular, no chamfer)
PORT_Z0, PORT_Z1 = 10.0, 19.0             # depth span (9.0 deep, plug housings clear)

# window in the back plate for the 2x11 2.54 mm IO pin header on the device back
# (back-view measurement: header body X +25.6..+30.9, pins Y -22.7..-48.1, 2.54 pitch)
# generous margin for DuPont / IDC female housings to plug in from behind
PIN_X0, PIN_X1 = 22.8, 32.2              # across the right half (keeps 3.7 mm strip + right wall)
PIN_Y0, PIN_Y1 = Y_TOP - 40.0, Y_TOP - 6.0    # 34.0 long, device-relative (27.9 header body)

# back-plate sound hole for the onboard microphone MK1 (camera is NOT cut: back stays closed)
# (back-view measurement: mic can centre X -11.5 / Y -36.6 for device top -12 -> offset -24.6)
MIC_X, MIC_Y, MIC_R = -11.5, Y_TOP - 24.6, 2.0    # dia 4 sound hole

# through notch in the bottom shelf under the microSD (TF) slot on the device bottom edge
# (bottom-view measurement: slot opening 12.7 wide centred X -11.0, depth Z 14.8..16.6)
TF_X0, TF_X1 = -19.5, -2.5               # 17.0 wide access window (card 11 mm + fingers)
TF_Z0, TF_Z1 = 12.0, 20.0                # 8.0 deep, covers the slot depth band with margin

# clamp (10 mm shorter channel; accommodates bezel up to 30 mm; jaw block 8 thick stays on rails)
JAW_HALF = 20.0                          # front jaw width 40
JAW_BOT, JAW_TOP = -8.0, 14.0
Z_JAW_FRONT = 8.0
BEAM_HALF = 15.0
BEAM_BOT = -8.0                          # flush with jaw / rear-wall bottom (no step)
BEAM_Z0 = -41.5                        # 10 mm shorter guide channel
BEAM_Z1 = 4.0
WALL_Z0, WALL_Z1 = -46.0, -40.0          # fixed rear wall moved forward 10 mm (jaw reaches -38 at 30 mm bezel)
REAR_TOP = 14.0
REAR_BOT = -8.0
BOSS_OUT_Z = -48.0                       # rear wall boss outer face (protrudes 2)
BOSS_Z1 = -43.0
BOSS_R = 7.0
SCREW_Y = 6.0                            # clamp screw axis
RAIL_HALF_IN, RAIL_HALF_OUT = 12.8, 15.0   # 25.6 gap for the 25 jaw -> 0.3 mm per side (PETG sliding fit)
RAIL_TOP = 2.5
RAIL_Z0, RAIL_Z1 = -41.0, 2.0            # fused 1 mm into rear wall and 2 mm into front jaw (no gap)

# thread (internal, printed together with the body; matches thumbscrew) - denser P 1.75
TH_PITCH = 1.75
HOLE_DEPTH = 9.0                         # through boss + wall + 1 mm
HOLE_CORE_R = 3.4                        # core hole Ø6.8 = internal crest (screw root Ø6.0 -> 0.4 radial clearance)
TH_INT_RMAX = 4.45                       # helical groove out to r = 4.45 (root Ø8.9; screw crest Ø8.0 -> 0.45 clearance)
TH_START = -47.4
TH_LEN = 7.9                             # 4.5 turns -> thread ends at -49.5
TH_ROOT_HW = 0.66                        # groove half width at r = 3.4 (internal root)
TH_OUT_HW = 0.24                         # groove half width at r = 4.45 (internal crest side)


def cut_port_slot(B):
    """Cut one plain rectangular port slot (USB-C power + UART PORT1/PORT2) through the viewer-left wall."""
    # right plane sketch: u = -Z, v = Y ; cut toward -X from x = 0 (depth 37)
    ring = [(PORT_Y0, PORT_Z0), (PORT_Y1, PORT_Z0), (PORT_Y1, PORT_Z1), (PORT_Y0, PORT_Z1)]
    uv = [(-z, y) for (y, z) in ring]
    B.doc.ClearSelection2(True)
    if not S.sel(B.doc, "右视基准面", "PLANE"):
        raise RuntimeError("select right plane failed")
    B.sm.InsertSketch(True)
    B.polyline(uv)
    B.end_sketch()
    sk = S.select_last_feature(B.doc, "ProfileFeature")
    B.doc.ClearSelection2(True)
    if not S.sel(B.doc, sk, "SKETCH"):
        raise RuntimeError("select port slot sketch failed")
    f = B.fm.FeatureCut4(True, False, False, 0, 0, S.mm(37.0), 0,
                         False, False, False, False, 0, 0,
                         False, False, False, False, False,
                         True, True, False, False, False,
                         0, 0, False, False)
    return B.require(f, "port slot")


def cut_back_pin_window(B):
    """Through window in the back plate for the back-side IO pin header (pins + plugs access)."""
    return B.box_cut(PIN_X0, PIN_X1, PIN_Y0, PIN_Y1, Z_PLATE_BACK, 4.6, dir_plus=True,
                     what="back pin header window")


def cut_back_mic(B):
    """Round sound hole in the back plate for the back-side microphone (MK1)."""
    B.cyl_cut(MIC_X, MIC_Y, MIC_R, Z_PLATE_BACK, 4.6, True, "microphone sound hole")


def cut_internal_thread(B):
    """Helical groove for the internal thread in the rear boss (axis at (0, SCREW_Y))."""
    hname = B.helix(0.0, SCREW_Y, TH_START, TH_INT_RMAX, TH_LEN, TH_PITCH)
    # trapezoid groove: half width 0.66 at r = 3.4 (core) -> 0.24 at r = 4.45 (pitch 1.75)
    # profile plane Y = 6: (u, v) = (X, -Z), origin (0, 6, 0)
    pts = [(HOLE_CORE_R, -TH_START - TH_ROOT_HW), (TH_INT_RMAX, -TH_START - TH_OUT_HW),
           (TH_INT_RMAX, -TH_START + TH_OUT_HW), (HOLE_CORE_R, -TH_START + TH_ROOT_HW)]
    pl6 = B.offset_plane("上视基准面", SCREW_Y, cache_key="y_screw")
    return B.swept_cut(hname, pl6, pts, "internal thread (helical groove)")



def apply_fillets(B):
    """PETG/handling polish: small rounds on external sharp edges (edge selection by geometry).

    R1.5 main outer frame (cradle + clamp) -> R1.0 top inner edges / lip inner corners
    -> R0.8 boss rim -> R0.5 window / hole rims + rail tops -> R0.4 thread lead-in.
    """
    import math
    doc = B.doc

    cache = {"rows": None}

    def rows():
        if cache["rows"] is None:
            cache["rows"] = S.list_edges(doc)
        return cache["rows"]

    def L(a, b, d):
        r = S.pick_line(rows(), a, b)
        return (r["mid"], d)

    def C(cx, cy, z, rad, theta_deg, dirf):
        S.pick_circle(rows(), [cx, cy, z], rad)
        t = math.radians(theta_deg)
        p = [cx + rad * math.cos(t), cy + rad * math.sin(t), z]
        return (p, dirf(math.cos(t), math.sin(t)))

    def run(radius, specs, what):
        S.apply_fillet(doc, radius, specs, what)
        cache["rows"] = None

    def soft(radius, specs, what):
        try:
            run(radius, specs, what)
            return True
        except Exception as ex:
            cache["rows"] = None
            print("  !! fillet skipped (%s): %s" % (what, ex))
            return False

    # ---------------- R1.5 : main outer frame (cradle + clamp) ----------------
    s15 = [
        # cradle outer vertical corners (rear at z=4, front of the side walls at z=22)
        L((-35.9, -38, 4), (-35.9, 14, 4), (-1, 0, 1)),
        L((35.9, -38, 4), (35.9, 14, 4), (1, 0, 1)),
        L((-35.9, 14, 22), (-35.9, -34, 22), (-1, 0, 1)),
        L((35.9, -34, 22), (35.9, 14, 22), (1, 0, 1)),
        # front-lip vertical corners (x = +-35.9, z = 26.8)
        L((-35.9, -30, Z_LIP_FRONT), (-35.9, -38, Z_LIP_FRONT), (-1, 0, 1)),
        L((35.9, -38, Z_LIP_FRONT), (35.9, -30, Z_LIP_FRONT), (1, 0, 1)),
        # cradle bottom perimeter (print-bed contact edge)
        L((-35.9, -38, Z_LIP_FRONT), (-35.9, -38, 4), (-1, -1, 0)),
        L((35.9, -38, Z_LIP_FRONT), (35.9, -38, 4), (1, -1, 0)),
        L((-35.9, -38, 4), (35.9, -38, 4), (0, -1, -1)),
        L((-35.9, -38, Z_LIP_FRONT), (35.9, -38, Z_LIP_FRONT), (0, -1, 1)),
        # front lip top outer edge
        L((35.9, -30, Z_LIP_FRONT), (-35.9, -30, Z_LIP_FRONT), (0, 1, 1)),
        # top face outer perimeter at Y = Y_TOP (walls + back plate + fixed front jaw, all flush)
        L((35.9, 14, 22), (35.9, 14, 4), (1, 1, 0)),
        L((-35.9, 14, 22), (-35.9, 14, 4), (-1, 1, 0)),
        L((35.9, 14, 22), (32.9, 14, 22), (0, 1, 1)),
        L((-32.9, 14, 22), (-35.9, 14, 22), (0, 1, 1)),
        L((35.9, 14, 4), (20, 14, 4), (0, 1, -1)),
        L((-20, 14, 4), (-35.9, 14, 4), (0, 1, -1)),
        L((20, 14, 4), (20, 14, 0), (1, 1, 0)),
        L((-20, 14, 4), (-20, 14, 0), (-1, 1, 0)),
        L((20, 14, 0), (-20, 14, 0), (0, 1, 1)),
        # clamp front jaw
        L((20, 14, 0), (20, -8, 0), (1, 0, -1)),
        L((-20, 14, 0), (-20, -8, 0), (-1, 0, -1)),
        L((-20, -8, 4), (-20, -8, 0), (-1, -1, 0)),
        L((20, -8, 4), (20, -8, 0), (1, -1, 0)),
        L((-20, -8, 0), (-15, -8, 0), (0, -1, -1)),
        L((15, -8, 0), (20, -8, 0), (1, -1, 0)),
        L((-15, 2.5, 0), (-15, -8, 0), (-1, 0, -1)),
        L((15, -8, 0), (15, 2.5, 0), (1, 0, -1)),
        # beam + rear wall
        L((-15, -8, 0), (-15, -8, -46), (-1, -1, 0)),
        L((15, -8, 0), (15, -8, -46), (1, -1, 0)),
        L((15, 14, -40), (15, 14, -46), (1, 1, 0)),
        L((-15, 14, -40), (-15, 14, -46), (-1, 1, 0)),
        L((15, 14, -40), (-15, 14, -40), (0, 1, -1)),
        L((15, 14, -46), (-15, 14, -46), (0, 1, -1)),
        L((15, -8, -46), (15, 14, -46), (1, 0, -1)),
        L((-15, 14, -46), (-15, -8, -46), (-1, 0, -1)),
        L((-15, -8, -46), (15, -8, -46), (0, -1, -1)),
        L((15, 2.5, -40), (15, 14, -40), (1, 0, 1)),
        L((-15, 14, -40), (-15, 2.5, -40), (-1, 0, 1)),    ]
    run(1.5, s15, "main outer frame")

    # ---------------- R1.0 : top inner edges + wall inner front corners + lip inner corners ----------------
    s10 = [
        # top inner edges of the pocket (wall inner tops at x=+-32.9, pocket-back top at z=8)
        L((32.9, 14, 22), (32.9, 14, 8), (-1, 1, 0)),
        L((-32.9, 14, 22), (-32.9, 14, 8), (1, 1, 0)),
        L((32.9, 14, 8), (-32.9, 14, 8), (0, 1, 1)),
        # wall inner-front vertical corners (device pocket mouth)
        L((32.9, 14, 22), (32.9, -34, 22), (-1, 0, 1)),
        L((-32.9, -34, 22), (-32.9, 14, 22), (1, 0, 1)),
        # front lip inner-face vertical corners
        L((35.9, -34, LIP_Z0), (35.9, -30, LIP_Z0), (1, 0, -1)),
        L((-35.9, -30, LIP_Z0), (-35.9, -34, LIP_Z0), (-1, 0, -1)),
    ]
    run(1.0, s10, "top inner + wall inner + lip inner")

    # ---------------- R0.8 : threaded boss outer rim + boss / rear-wall junction ----------------
    s08 = [C(0.0, SCREW_Y, BOSS_OUT_Z, BOSS_R, 90.0, lambda c, s: (c, s, -1.0))]
    run(0.8, s08, "boss rim")
    s08b = [C(0.0, SCREW_Y, WALL_Z0, BOSS_R, 90.0, lambda c, s: (c, s, -1.0))]
    soft(0.8, s08b, "boss root")

    # ---------------- R0.5 : hole / window rims + rail tops (sub-groups, soft) ----------------
    s05_port = [
        # port slot rim on the outer face of the left wall (x = -35.9)
        L((-35.9, PORT_Y0, 19.0), (-35.9, PORT_Y0, 10.0), (-1, 1, 0)),
        L((-35.9, PORT_Y1, 19.0), (-35.9, PORT_Y0, 19.0), (-1, 0, 1)),
        L((-35.9, PORT_Y1, 10.0), (-35.9, PORT_Y1, 19.0), (-1, -1, 0)),
        L((-35.9, PORT_Y0, 10.0), (-35.9, PORT_Y1, 10.0), (-1, 0, -1)),
    ]
    s05_pin = [
        # back pin-header window rims, back face z=4
        L((PIN_X0, PIN_Y1, 4.0), (PIN_X0, PIN_Y0, 4.0), (1, 0, -1)),
        L((PIN_X1, PIN_Y0, 4.0), (PIN_X1, PIN_Y1, 4.0), (-1, 0, -1)),
        L((PIN_X1, PIN_Y0, 4.0), (PIN_X0, PIN_Y0, 4.0), (0, 1, -1)),
        L((PIN_X1, PIN_Y1, 4.0), (PIN_X0, PIN_Y1, 4.0), (0, -1, -1)),
        # back pin-header window rims, pocket face z=8
        L((PIN_X0, PIN_Y1, 8.0), (PIN_X0, PIN_Y0, 8.0), (1, 0, 1)),
        L((PIN_X1, PIN_Y0, 8.0), (PIN_X1, PIN_Y1, 8.0), (-1, 0, 1)),
        L((PIN_X1, PIN_Y0, 8.0), (PIN_X0, PIN_Y0, 8.0), (0, 1, 1)),
        L((PIN_X1, PIN_Y1, 8.0), (PIN_X0, PIN_Y1, 8.0), (0, -1, 1)),
    ]
    s05_mic = [
        # microphone sound hole rims (dia 4)
        C(MIC_X, MIC_Y, 4.0, MIC_R, 90.0, lambda c, s: (0.0, -1.0, -1.0)),
        C(MIC_X, MIC_Y, 8.0, MIC_R, 90.0, lambda c, s: (0.0, -1.0, 1.0)),
    ]
    s05_rail = [
        # guide-rail top edges, slot side only (the outer rail corners meet the R1.5 jaw-corner
        # rounds at z=0 and cannot take a separate R0.5; inner edges ease the sliding jaw entry)
        L((-RAIL_HALF_IN, RAIL_TOP, 0), (-RAIL_HALF_IN, RAIL_TOP, -40), (1, 1, 0)),
        L((RAIL_HALF_IN, RAIL_TOP, 0), (RAIL_HALF_IN, RAIL_TOP, -40), (-1, 1, 0)),
    ]
    soft_ok = True
    for specs, what in ((s05_port, "port slot rim"), (s05_pin, "pin window rims"),
                        (s05_mic, "mic hole rims"), (s05_rail, "rail tops")):
        ok = soft(0.5, specs, what)
        soft_ok = soft_ok and ok

    # ---------------- R0.4 : thread lead-in rim (boss outer face only) ----------------
    # (the rim at the rear-wall face z=-40 is interrupted by the helical thread exit, so it is left sharp)
    s04 = [
        C(0.0, SCREW_Y, BOSS_OUT_Z, HOLE_CORE_R, 90.0, lambda c, s: (0.0, -1.0, -1.0)),
    ]
    run(0.4, s04, "thread lead-in")
    if not soft_ok:
        print("  !! some R0.5 sub-groups were skipped")


def main():
    app = S.get_app()
    # close every open document so the part files are rebuilt from scratch
    # (a stale in-memory copy would otherwise be re-saved over the new model)
    n = 0
    while app.GetDocumentCount and n < 20:
        try:
            d = app.ActiveDoc
            if d is None:
                break
            S.close_doc(d)
        except Exception as e:
            print("close warn", e)
            break
        n += 1
    doc = S.new_doc_from_template(S.TEMPLATE_PART, 1)
    print("doc:", doc.GetTitle if doc else None)
    B = S.Builder(doc)

    # 1. cradle back plate - full height up to the frame top (flush with device top and clamp jaw;
    #    the old plate top at Y=-4 was the piece that stuck out above the device)
    B.box(-HALF_OUT, HALF_OUT, SHELF_BOT, WALL_TOP, Z_PLATE_BACK, Z_BACK, "back plate")
    # 2. bottom shelf - split around a through notch under the TF card slot
    B.box(-HALF_OUT, TF_X0, SHELF_BOT, Y_BOT, Z_PLATE_BACK, Z_LIP_FRONT, "shelf left")
    B.box(TF_X1, HALF_OUT, SHELF_BOT, Y_BOT, Z_PLATE_BACK, Z_LIP_FRONT, "shelf right")
    B.box(TF_X0, TF_X1, SHELF_BOT, Y_BOT, Z_PLATE_BACK, TF_Z0, "shelf back strip")
    B.box(TF_X0, TF_X1, SHELF_BOT, Y_BOT, TF_Z1, Z_LIP_FRONT, "shelf front strip")
    # 3. front lip (inner face 0.4 mm ahead of the device front for FDM/PETG clearance)
    B.box(-HALF_OUT, HALF_OUT, LIP_BOT, Y_BOT + LIP_H, LIP_Z0, Z_LIP_FRONT, "front lip")
    # 4. left side wall (viewer-left, all connectors: USB-C + UART PORT1/PORT2)
    B.box(-HALF_OUT, -POCKET_HALF, SHELF_BOT, WALL_TOP, SIDE_Z0, SIDE_Z1, "left wall")
    # 5. right side wall - full height (no opening needed)
    B.box(POCKET_HALF, HALF_OUT, SHELF_BOT, WALL_TOP, SIDE_Z0, SIDE_Z1, "right wall")
    # 6. clamp front jaw
    B.box(-JAW_HALF, JAW_HALF, JAW_BOT, JAW_TOP, 0.0, Z_JAW_FRONT, "front jaw")
    # 7. clamp bottom beam
    B.box(-BEAM_HALF, BEAM_HALF, BEAM_BOT, 0.0, BEAM_Z0, BEAM_Z1, "beam")
    # 8. fixed rear wall
    B.box(-BEAM_HALF, BEAM_HALF, REAR_BOT, REAR_TOP, WALL_Z0, WALL_Z1, "rear wall")
    # 9. threaded boss on the rear wall
    B.cyl(0.0, SCREW_Y, BOSS_R, BOSS_OUT_Z, BOSS_Z1, "rear boss")
    # 10. guide rails on the beam for the sliding jaw (10 mm shorter channel, max 30 mm bezel)
    B.box(-RAIL_HALF_OUT, -RAIL_HALF_IN, -0.5, RAIL_TOP, RAIL_Z0, RAIL_Z1, "left rail")
    B.box(RAIL_HALF_IN, RAIL_HALF_OUT, -0.5, RAIL_TOP, RAIL_Z0, RAIL_Z1, "right rail")

    # 11. port slot in the left wall (USB-C power + UART PORT1/PORT2)
    cut_port_slot(B)
    # 11b. through window in the back plate for the back 2x11 IO pin header
    cut_back_pin_window(B)
    # 11c. round sound hole in the back plate for the microphone (camera hole removed)
    cut_back_mic(B)
    # 12. core hole for the internal thread (Ø6.2, through boss + wall)
    B.cyl_cut(0.0, SCREW_Y, HOLE_CORE_R, BOSS_OUT_Z, HOLE_DEPTH, True, "thread core hole")
    # 13. internal thread (helical groove cut)
    cut_internal_thread(B)
    # 14. small rounds on external sharp edges (safety + stress relief + print-bed edges)
    if not os.environ.get("SKIP_FILLETS"):
        apply_fillets(B)

    print("features:", len(B.features))
    print("summary:", B.body_summary())
    B.save(OUT_PART)
    B.shot(os.path.join(SD, "ref", "body_iso.png"))
    for nm, vid, fn in (("*前视", 1, "body_front.png"), ("*后视", 2, "body_back.png"),
                        ("*左视", 3, "body_left.png"), ("*右视", 4, "body_right.png"),
                        ("*上视", 5, "body_top.png")):
        try:
            B.shot(os.path.join(SD, "ref", fn), nm, vid, 1000, 800)
        except Exception as e:
            print("view err", nm, e)
    S.close_doc(doc)


if __name__ == "__main__":
    main()
