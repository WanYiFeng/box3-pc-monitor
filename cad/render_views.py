# -*- coding: utf-8 -*-
"""Render preview PNGs of the mount parts / assemblies with reference planes hidden.

Run with SOLIDWORKS 2024 open:  python cad/render_views.py [asm|parts|all]
"""
import os
import sys
import time
import pythoncom
import win32com.client as wc

SD = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SD)
import swlib as S

REF = os.path.join(SD, "ref")
os.makedirs(REF, exist_ok=True)

VIEWS = {
    "iso": ("*等轴测", 7, 1400, 1000),
    "front": ("*前视", 1, 1400, 1000),
    "back": ("*后视", 2, 1400, 1000),
    "left": ("*左视", 3, 1400, 1000),
    "right": ("*右视", 4, 1400, 1000),
    "top": ("*上视", 5, 1400, 1000),
    "bottom": ("*下视", 6, 1400, 1000),
}


def open_doc(path, doc_type):
    app = S.get_app()
    errs = wc.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    warns = wc.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    d = app.OpenDoc6(path, doc_type, 0, "", errs, warns)
    time.sleep(0.8)
    return d if d is not None else app.ActiveDoc


def render(path, doc_type, keys, prefix, hidden_ok=True):
    doc = open_doc(path, doc_type)
    if doc is None:
        print("cannot open", path)
        return
    if hidden_ok:
        try:
            doc.BlankRefGeom()
        except Exception as e:
            print("  blank warn:", e)
        # view toggles: hide planes(5), origins(6), curves(195), sketches(196)
        for code in (5, 6, 195, 196):
            try:
                doc.SetUserPreferenceToggle(code, False)
            except Exception as e:
                print("  toggle warn", code, e)
    for k in keys:
        name, vid, w, h = VIEWS[k]
        try:
            doc.ShowNamedView2(name, vid)
            doc.ViewZoomtofit2()
            out = os.path.join(REF, "%s_%s.png" % (prefix, k))
            doc.SaveBMP(out, w, h)
            print("  ->", os.path.basename(out), os.path.getsize(out) // 1024, "KB")
        except Exception as e:
            print("  view err", k, e)
    S.close_doc(doc)


def dump_positions(path):
    doc = open_doc(path, 2)
    if doc is None:
        return
    comps = doc.GetComponents(True)
    if comps:
        for c in comps:
            tr = c.Transform2
            a = tr.ArrayData
            print("  %-40s pos(mm)=(%.2f, %.2f, %.2f)" % (
                os.path.basename(c.GetPathName), a[9] * 1000, a[10] * 1000, a[11] * 1000))
    S.close_doc(doc)


def main():
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    app = S.get_app()
    if what in ("asm", "all"):
        asm = os.path.join(SD, "BOX3_MonitorMount_Preview.SLDASM")
        print("positions", asm)
        dump_positions(asm)
        render(asm, 2, ["iso", "left", "right", "front", "bottom", "back"], "mount_preview")
        render(os.path.join(SD, "BOX3_MonitorMount.SLDASM"), 2, ["iso", "left"], "mount_asm")
    if what in ("parts", "all"):
        render(os.path.join(SD, "BOX3_MonitorMount_Body.SLDPRT"), 1,
               ["iso", "front", "back", "left", "right", "top"], "body")
        render(os.path.join(SD, "BOX3_MonitorMount_Jaw.SLDPRT"), 1, ["iso"], "jaw")
        render(os.path.join(SD, "BOX3_MonitorMount_Thumbscrew.SLDPRT"), 1, ["iso"], "screw")
    print("done")


if __name__ == "__main__":
    main()
