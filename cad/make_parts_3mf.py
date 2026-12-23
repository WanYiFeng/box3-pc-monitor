# -*- coding: utf-8 -*-
"""Export one generic 3MF per printed part (each file = one object).

Bambu Studio merges a multi-object generic 3MF into a single object on import,
which turns per-part Brim into one huge outline around everything.  Separate
files keep every part independent so Brim / supports stay per part.

    python cad/make_parts_3mf.py
"""
import os
import struct
import zipfile
from xml.sax.saxutils import escape

SD = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(SD)
PRINT = os.path.join(PROJ, "print")

# (stl file, object name) - meshes stay centred on their own origin
PARTS = [
    ("01_bracket_body.stl", "bracket_body"),
    ("02_sliding_jaw.stl", "sliding_jaw"),
    ("03_thumbscrew.stl", "thumbscrew"),
]


def read_binary_stl(path):
    with open(path, "rb") as f:
        f.read(80)
        n = struct.unpack("<I", f.read(4))[0]
        data = f.read()
    tris = []
    off = 0
    for _ in range(n):
        v = struct.unpack_from("<12fH", data, off)
        off += 50
        tris.append((v[3:6], v[6:9], v[9:12]))
    return tris


def mesh_from_stl(path):
    tris = read_binary_stl(path)
    idx = {}
    verts = []
    faces = []
    for t in tris:
        f = []
        for p in t:
            key = (round(p[0], 4), round(p[1], 4), round(p[2], 4))
            j = idx.get(key)
            if j is None:
                j = len(verts)
                idx[key] = j
                verts.append(key)
            f.append(j)
        if len(set(f)) == 3:
            faces.append(tuple(f))
    return verts, faces


CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
 <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
 <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
</Types>
"""

RELS = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
 <Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>
</Relationships>
"""


def write_part_3mf(out_path, name, verts, faces):
    parts = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">',
             ' <metadata name="Title">BOX3 monitor mount - %s</metadata>' % escape(name),
             ' <metadata name="Application">box3-pc-monitor/cad/make_parts_3mf.py</metadata>',
             ' <resources>',
             '  <object id="1" type="model" name="%s">' % escape(name),
             '   <mesh>',
             '    <vertices>']
    for (x, y, z) in verts:
        parts.append('     <vertex x="%.4f" y="%.4f" z="%.4f"/>' % (x, y, z))
    parts.append('    </vertices>')
    parts.append('    <triangles>')
    for (a, b, c) in faces:
        parts.append('     <triangle v1="%d" v2="%d" v3="%d"/>' % (a, b, c))
    parts.append('    </triangles>')
    parts.append('   </mesh>')
    parts.append('  </object>')
    parts.append(' </resources>')
    parts.append(' <build>')
    parts.append('  <item objectid="1" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>')
    parts.append(' </build>')
    parts.append('</model>')
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", CONTENT_TYPES)
        zf.writestr("_rels/.rels", RELS)
        zf.writestr("3D/3dmodel.model", "\n".join(parts))


def main():
    for fname, name in PARTS:
        verts, faces = mesh_from_stl(os.path.join(PRINT, fname))
        out = os.path.join(PRINT, os.path.splitext(fname)[0] + ".3mf")
        write_part_3mf(out, name, verts, faces)
        print("  %-22s -> %-24s verts=%5d tris=%5d %d bytes" %
              (fname, os.path.basename(out), len(verts), len(faces), os.path.getsize(out)))


if __name__ == "__main__":
    main()
