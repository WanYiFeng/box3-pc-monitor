# -*- coding: utf-8 -*-
"""Reference parts (BOX3 dummy, monitor bezel), assemblies, STL exports, preview images."""
import os
import sys
import time
import pythoncom
import win32com.client as wc

SD = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SD)
import swlib as S
import build_parts as P

REF_DIR = os.path.join(SD, "ref")
os.makedirs(REF_DIR, exist_ok=True)

BODY = os.path.join(SD, "BOX3_MonitorMount_Body.SLDPRT")
JAW = os.path.join(SD, "BOX3_MonitorMount_Jaw.SLDPRT")
SCREW = os.path.join(SD, "BOX3_MonitorMount_Thumbscrew.SLDPRT")
PRT_BOX3 = os.path.join(REF_DIR, "REF_BOX3_65x48x16.SLDPRT")
PRT_BEZEL = os.path.join(REF_DIR, "REF_MonitorBezel_18mm.SLDPRT")
ASM_MAIN = os.path.join(SD, "BOX3_MonitorMount.SLDASM")
ASM_PREVIEW = os.path.join(SD, "BOX3_MonitorMount_Preview.SLDASM")

BEZEL_T = 18.0
SCREW_Y = 6.0                          # clamp screw axis = boss / jaw-boss centre
JAW_Z = -BEZEL_T                       # contact face at z = -18
# pin tip (screw local z = PIN_Z1) seats on the jaw socket floor (jaw local SOCKET_FLOOR_Z)
SCREW_Z = JAW_Z + P.SOCKET_FLOOR_Z - P.PIN_Z1   # -18 - 9.5 - 38.5 = -66.0


def close_all():
    app = S.get_app()
    n = 0
    while app.GetDocumentCount and n < 20:
        try:
            d = app.ActiveDoc
        except Exception:
            d = None
        if d is None:
            break
        S.close_doc(d)
        n += 1
        time.sleep(0.2)


def build_ref_parts():
    # --- BOX3 dummy 64.3 x 47.6 x 15.4 at its mounted position ---
    doc = S.new_doc_from_template(S.TEMPLATE_PART, 1)
    B = S.Builder(doc)
    # device sits with its top at Y=+14 (flush with the clamp top), bottom at Y=-34
    B.box(-32.5, 32.5, -34.0, 14.0, 8.0, 24.0, "box3 dummy")
    # shallow screen window on the front face (approx. 2.4" 4:3 active area)
    B.box_cut(-24.4, 24.4, -28.3, 8.3, 24.2, 1.0, dir_plus=False, what="screen window")
    # connector stubs on the left edge so the port slot can be checked in preview
    B.box(-34.4, -32.5, -3.2, 7.3, 11.7, 16.5, "uart port1 stub")   # blue PH2.0
    B.box(-33.3, -32.5, -14.7, -5.4, 13.0, 16.6, "usb-c stub")       # USB-C power
    B.box(-34.4, -32.5, -27.2, -17.0, 11.7, 16.5, "uart port2 stub")  # red PH2.0
    # 2x11 2.54 mm IO pin header on the back (viewer-right half), visible through the back pin window
    B.box(25.6, 30.9, -23.4, 4.7, 6.8, 8.2, "io header shroud")
    for i in range(11):
        yc = 3.35 - 2.54 * i
        B.box(26.63, 27.27, yc - 0.32, yc + 0.32, 5.2, 8.2, "io pin L%d" % i)
        B.box(29.23, 29.87, yc - 0.32, yc + 0.32, 5.2, 8.2, "io pin R%d" % i)
    # MK1 microphone can on the back face (protrudes 1.1 mm; Y = 14 - 24.6 = -10.6)
    B.cyl(-11.5, -10.6, 1.3, 6.9, 8.2, "mic can")
    print("REF BOX3:", B.body_summary())
    doc.BlankRefGeom()
    B.save(PRT_BOX3)
    S.close_doc(doc)

    # --- monitor bottom bezel reference slab: 18 mm thick, bottom edge at y=0 ---
    doc = S.new_doc_from_template(S.TEMPLATE_PART, 1)
    B = S.Builder(doc)
    B.box(-90.0, 90.0, 0.0, 70.0, -BEZEL_T, 0.0, "bezel ref")
    print("REF BEZEL:", B.body_summary())
    doc.BlankRefGeom()
    B.save(PRT_BEZEL)
    S.close_doc(doc)


def open_doc(path, doc_type):
    app = S.get_app()
    errs = wc.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    warns = wc.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    d = app.OpenDoc6(path, doc_type, 0, "", errs, warns)
    time.sleep(0.8)
    return d if d is not None else app.ActiveDoc


def colorize(comp, rgb, transparency=0.0):
    try:
        vals = (float(rgb[0]), float(rgb[1]), float(rgb[2]), 0.25, 0.55, 0.35, 0.35,
                float(transparency), 0.0)
        comp.SetMaterialPropertyValues2(vals, 1, None)
    except Exception as e:
        print("  (color warn: %s)" % e)


def make_assembly(components, out_path, shot_path, w=1400, h=1000):
    """components: list of (path, x, y, z[, rgb[, transparency]])"""
    close_all()
    # open all parts first (AddComponent5 needs them loaded); remember each part's
    # bounding-box centre relative to its origin, because AddComponent5 centres it.
    centers = {}
    for item in components:
        pd = open_doc(item[0], 1)
        bb = pd.GetPartBox(True)
        centers[item[0]] = ((bb[0] + bb[3]) / 2.0, (bb[1] + bb[4]) / 2.0, (bb[2] + bb[5]) / 2.0)
    asm = open_doc(S.TEMPLATE_ASM, 2)
    app = S.get_app()
    errs = wc.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    title = asm.GetTitle
    app.ActivateDoc3(title, False, 0, errs)
    time.sleep(0.4)
    asm = app.ActiveDoc
    print("assembly:", asm.GetTitle, asm.GetType)
    for item in components:
        path, x, y, z = item[0], item[1], item[2], item[3]
        cx, cy, cz = centers[path]
        comp = asm.AddComponent5(path, 0, "", False, "",
                                 x * S.M + cx, y * S.M + cy, z * S.M + cz)
        print("  add", os.path.basename(path), "->", comp is not None)
        if comp is not None and len(item) >= 5 and item[4] is not None:
            trans = item[5] if len(item) >= 6 else 0.0
            colorize(comp, item[4], trans)
    # hide reference geometry in the assembly window
    try:
        asm.BlankRefGeom()
    except Exception as e:
        print("blank err", e)
    try:
        asm.ForceRebuild3(False)
    except Exception as e:
        print("  (rebuild warn: %s)" % e)
    if os.path.exists(out_path):
        os.remove(out_path)
    ok = asm.SaveAs3(out_path, 0, 2)
    print("  save", os.path.basename(out_path), "->", ok, os.path.exists(out_path))
    try:
        asm.ShowNamedView2("*等轴测", 7)
        asm.ViewZoomtofit2()
        asm.SaveBMP(shot_path, w, h)
        print("  shot", os.path.basename(shot_path))
    except Exception as e:
        print("  shot err", e)
    return asm


def main():
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    if what in ("all", "ref"):
        close_all()
        build_ref_parts()
    if what in ("all", "asm"):
        main_comps = [
            (BODY, 0, 0, 0),
            (JAW, 0, 0, JAW_Z),
            (SCREW, 0, SCREW_Y, SCREW_Z),
        ]
        make_assembly(main_comps, ASM_MAIN, os.path.join(REF_DIR, "asm_main.png"))
        preview_comps = [
            (BODY, 0, 0, 0, (0.33, 0.45, 0.62), 0.0),
            (JAW, 0, 0, JAW_Z, (0.45, 0.62, 0.82), 0.0),
            (SCREW, 0, SCREW_Y, SCREW_Z, (0.95, 0.60, 0.20), 0.0),
            (PRT_BOX3, 0, 0, 0, (0.12, 0.13, 0.15), 0.0),
            (PRT_BEZEL, 0, 0, 0, (0.80, 0.83, 0.87), 0.55),
        ]
        make_assembly(preview_comps, ASM_PREVIEW, os.path.join(REF_DIR, "asm_preview.png"))
    close_all()


if __name__ == "__main__":
    main()
