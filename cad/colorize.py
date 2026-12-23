# -*- coding: utf-8 -*-
"""Apply display colours to the mount parts (stored in the part files) and save."""
import os
import sys
import time
import pythoncom
import win32com.client as wc

SD = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SD)
import swlib as S

REF = os.path.join(SD, "ref")
PARTS = [
    (os.path.join(SD, "BOX3_MonitorMount_Body.SLDPRT"), (0.33, 0.45, 0.62)),
    (os.path.join(SD, "BOX3_MonitorMount_Jaw.SLDPRT"), (0.22, 0.50, 0.85)),
    (os.path.join(SD, "BOX3_MonitorMount_Thumbscrew.SLDPRT"), (0.95, 0.60, 0.20)),
    (os.path.join(REF, "REF_BOX3_65x48x16.SLDPRT"), (0.12, 0.13, 0.15)),
    (os.path.join(REF, "REF_MonitorBezel_18mm.SLDPRT"), (0.80, 0.83, 0.87)),
]


def colorize_doc(doc, rgb):
    vals = [float(rgb[0]), float(rgb[1]), float(rgb[2]), 0.45, 0.85, 0.25, 0.15, 0.0, 0.0]
    doc.MaterialPropertyValues = wc.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, vals)


def main():
    app = S.get_app()
    for path, rgb in PARTS:
        if not os.path.exists(path):
            print("missing", path)
            continue
        d = S.new_doc_from_template(path, 1)
        if d is None:
            print("open failed", path)
            continue
        colorize_doc(d, rgb)
        ok = d.SaveAs3(path, 0, 2)
        print("colored", os.path.basename(path), ok)
        S.close_doc(d)


if __name__ == "__main__":
    main()
