# -*- coding: utf-8 -*-
"""Export the three printable parts to STL and write print-oriented copies.

Run with SOLIDWORKS open (the part files are only read):
    python cad/export_stl.py

Output (box3-pc-monitor/print/):
  01_bracket_body.stl       upright as designed (Y up), bed = cradle bottom (y=-38)
                            -> needs tree supports under the clamp arm (see README)
  02_sliding_jaw.stl        front contact face down (z=0), no supports
  03_thumbscrew.stl         knob bottom face down (z=-9), shaft vertical, no supports
"""
import os
import shutil
import struct
import sys
import tempfile

SD = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(SD)
sys.path.insert(0, SD)

OUT_DIR = os.path.join(PROJ, "print")

BODY = os.path.join(SD, "BOX3_MonitorMount_Body.SLDPRT")
JAW = os.path.join(SD, "BOX3_MonitorMount_Jaw.SLDPRT")
SCREW = os.path.join(SD, "BOX3_MonitorMount_Thumbscrew.SLDPRT")

# print transforms: (name, part, out_file, fn(x,y,z)->(x,y,z), rotation?)
#   body : Z_print = y + 38 (bed on cradle bottom y=-38),  (X,Y,Z) = (x, -z, y+38)   [proper rotation]
#   jaw  : Z_print = -z    (bed on front contact face z=0), (X,Y,Z) = (x, -y, -z)   [proper rotation]
#   screw: Z_print = z + 9 (bed on knob bottom z=-9),       (X,Y,Z) = (x, y, z+9)   [identity]
TARGETS = [
    ("01_bracket_body.stl", BODY, lambda x, y, z: (x, -z, y + 38.0)),
    ("02_sliding_jaw.stl", JAW, lambda x, y, z: (x, -y, -z)),
    ("03_thumbscrew.stl", SCREW, lambda x, y, z: (x, y, z + 9.0)),
]


def export_raw_with_sw(raw_dir):
    import swlib as S
    import win32com.client as wc
    import pythoncom
    app = S.get_app()
    os.makedirs(raw_dir, exist_ok=True)
    out = {}
    for fname, part, _fn in TARGETS:
        raw = os.path.join(raw_dir, fname.replace(".stl", "_raw.stl"))
        if os.path.exists(raw):
            os.remove(raw)
        errs = wc.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
        warns = wc.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
        doc = app.OpenDoc6(part, 1, 0, "", errs, warns)
        if doc is None:
            raise RuntimeError("cannot open " + part)
        ok = doc.SaveAs3(raw, 0, 2)
        print("  STL %-28s -> %s (%d bytes)" % (os.path.basename(part), ok, os.path.getsize(raw) if os.path.exists(raw) else 0))
        if not os.path.exists(raw):
            raise RuntimeError("STL export failed for " + part)
        out[fname] = raw
        try:
            app.CloseDoc(doc.GetTitle)
        except Exception as e:
            print("  close warn", e)
    return out


def read_binary_stl(path):
    with open(path, "rb") as f:
        head = f.read(80)
        n = struct.unpack("<I", f.read(4))[0]
        data = f.read()
    tris = []
    off = 0
    for _ in range(n):
        vals = struct.unpack_from("<12fH", data, off)
        off += 50
        tris.append((vals[3:6], vals[6:9], vals[9:12]))
    return tris


def write_binary_stl(path, tris):
    with open(path, "wb") as f:
        f.write(b"BOX3 monitor mount - print oriented - units mm".ljust(80, b" "))
        f.write(struct.pack("<I", len(tris)))
        for a, b, c in tris:
            ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
            vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
            nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
            ln = (nx * nx + ny * ny + nz * nz) ** 0.5 or 1.0
            f.write(struct.pack("<12fH", nx / ln, ny / ln, nz / ln,
                                a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1], c[2], 0))


def stats(tris):
    xs = [p[0] for t in tris for p in t]
    ys = [p[1] for t in tris for p in t]
    zs = [p[2] for t in tris for p in t]
    vol = 0.0
    for a, b, c in tris:
        vol += (a[0] * (b[1] * c[2] - b[2] * c[1])
                - a[1] * (b[0] * c[2] - b[2] * c[0])
                + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6.0
    return (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)), vol


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    raw_dir = tempfile.mkdtemp(prefix="box3_stl_")
    raw = export_raw_with_sw(raw_dir)
    print("print-oriented copies:")
    for fname, _part, fn in TARGETS:
        tris = read_binary_stl(raw[fname])
        out = []
        for a, b, c in tris:
            out.append((fn(*a), fn(*b), fn(*c)))
        # SOLIDWORKS writes STL translated into the positive octant -> recentre X/Y and sit on Z=0
        (x0, x1, y0, y1, z0, z1), _v = stats(out)
        dx, dy, dz = -(x0 + x1) / 2.0, -(y0 + y1) / 2.0, -z0
        out = [tuple((p[0] + dx, p[1] + dy, p[2] + dz) for p in t) for t in out]
        (x0, x1, y0, y1, z0, z1), vol = stats(out)
        dst = os.path.join(OUT_DIR, fname)
        write_binary_stl(dst, out)
        print("  %-24s tris=%5d  X %6.1f..%6.1f  Y %6.1f..%6.1f  Z(build) %5.1f..%5.1f  vol %.0f mm3"
              % (fname, len(out), x0, x1, y0, y1, z0, z1, abs(vol)))
    shutil.rmtree(raw_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
