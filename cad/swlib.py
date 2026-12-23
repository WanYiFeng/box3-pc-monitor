# -*- coding: utf-8 -*-
"""Build the BOX3 under-monitor mount in SOLIDWORKS 2024 (COM automation).

Coordinates (mm):
  X right, Y up, Z toward the viewer.  Origin = monitor bottom-edge, front face.
  BOX3: 64.3 (W) x 47.6 (H) x 15.4 (D), hangs 12 mm below the monitor edge.
"""
import os
import shutil
import sys
import time
import pythoncom
import win32com.client as wc

ROOT = os.path.dirname(os.path.abspath(__file__))
# The SolidWorks template is copied at runtime from the local installation and
# kept out of git (redistributing vendor templates is not permitted). Refreshing
# it on every new document also fixes the old "template got written dirty by a
# crashed run" problem.
SOLIDWORKS_TEMPLATES = r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 2024\templates"
TEMPLATE_SYSTEM = os.path.join(SOLIDWORKS_TEMPLATES, "gb_part.prtdot")
TEMPLATE_PART = os.path.join(ROOT, ".tmp", "gb_part.prtdot")
TEMPLATE_ASM = os.path.join(SOLIDWORKS_TEMPLATES, "gb_assembly.asmdot")
NONE = wc.VARIANT(pythoncom.VT_DISPATCH, None)
M = 0.001


def mm(v):
    return v * M


def get_app():
    raw = wc.GetActiveObject("SldWorks.Application")
    # Always force late binding: the scripts use property-style calls (app.RevisionNumber),
    # and an early-bound makepy cache (needed only for edge work) would change those to methods.
    return wc.dynamic.DumbDispatch(raw._oleobj_)


def _refresh_template(tpl):
    """Copy a clean empty part template from the SolidWorks installation."""
    if os.path.normcase(os.path.abspath(tpl)) != os.path.normcase(TEMPLATE_PART):
        return
    if not os.path.isfile(TEMPLATE_SYSTEM):
        raise SystemExit("找不到 SolidWorks 零件模板: %s" % TEMPLATE_SYSTEM)
    os.makedirs(os.path.dirname(TEMPLATE_PART), exist_ok=True)
    shutil.copyfile(TEMPLATE_SYSTEM, TEMPLATE_PART)


def new_doc_from_template(tpl, doc_type=1):
    _refresh_template(tpl)
    app = get_app()
    errs = wc.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    warns = wc.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    doc = app.OpenDoc6(tpl, doc_type, 0, "", errs, warns)
    time.sleep(0.8)
    if doc is None:
        doc = app.ActiveDoc
    return doc


def close_doc(doc):
    app = get_app()
    try:
        title = doc.GetTitle
        app.CloseDoc(title)
    except Exception as e:
        print("  (close_doc warn: %s)" % e)
    time.sleep(0.4)
    # A dirty document (left over from a crashed run) is not closed by CloseDoc; save it to a
    # scratch file (which clears the modified flag) and close that, so the next build starts clean.
    try:
        n = app.GetDocumentCount
        if n and app.ActiveDoc is not None and app.ActiveDoc.GetTitle == title:
            ext = ".SLDASM" if doc.GetType == 2 else ".SLDPRT"
            tmp = os.path.join(ROOT, "_scratch_close" + ext)
            doc.SaveAs3(tmp, 0, 2)
            app.CloseDoc(os.path.basename(tmp))
            time.sleep(0.4)
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass
    except Exception as e:
        print("  (close_doc retry warn: %s)" % e)


def sel(doc, name, typ, append=False, mark=0):
    return doc.Extension.SelectByID2(name, typ, 0, 0, 0, append, mark, NONE, 0)


def select_last_feature(doc, ftype="ProfileFeature"):
    """Return name of last feature of given type (e.g. current sketch)."""
    last = None
    f = doc.FirstFeature
    while f is not None:
        if f.GetTypeName2 == ftype:
            last = f.Name
        f = f.GetNextFeature
    return last


def last_feature_obj(doc, ftype):
    """Return last feature object of the given type (e.g. 'Helix')."""
    last = None
    f = doc.FirstFeature
    while f is not None:
        if f.GetTypeName2 == ftype:
            last = f
        f = f.GetNextFeature
    return last


def find_feature(doc, name):
    f = doc.FirstFeature
    while f is not None:
        if f.Name == name:
            return f
        f = f.GetNextFeature
    return None


class Builder:
    def __init__(self, doc):
        self.doc = doc
        self.ext = doc.Extension
        self.sm = doc.SketchManager
        self.fm = doc.FeatureManager
        self.sm.AddToDB = True
        self._plane_cache = {}
        self.features = []

    # ---- reference planes parallel to Front Plane (offset along Z) ----
    def ref_plane(self, z_mm):
        z = round(float(z_mm), 4)
        if z in self._plane_cache:
            return self._plane_cache[z]
        self.doc.ClearSelection2(True)
        assert sel(self.doc, "前视基准面", "PLANE"), "cannot select Front Plane"
        if z >= 0:
            feat = self.fm.InsertRefPlane(8, mm(z), 0, 0, 0, 0)
        else:
            feat = self.fm.InsertRefPlane(8 | 256, mm(-z), 0, 0, 0, 0)
        if feat is None:
            raise RuntimeError("InsertRefPlane failed for z=%s" % z)
        self._plane_cache[z] = feat
        return feat

    def start_sketch(self, z_mm=0.0):
        self.doc.ClearSelection2(True)
        if abs(z_mm) < 1e-9:
            ok = sel(self.doc, "前视基准面", "PLANE")
        else:
            plane = self.ref_plane(z_mm)
            self.doc.ClearSelection2(True)
            ok = plane.Select2(False, 0)
        if not ok:
            raise RuntimeError("select sketch plane z=%s failed" % z_mm)
        self.sm.InsertSketch(True)

    def end_sketch(self):
        self.sm.InsertSketch(True)

    # ---- offset planes / sketches on other base planes ----
    def offset_plane(self, base_name, dist_mm, cache_key=None):
        """Plane parallel to base plane, offset dist_mm along its normal."""
        key = cache_key if cache_key is not None else ("off", base_name, round(dist_mm, 4))
        if key in self._plane_cache:
            return self._plane_cache[key]
        self.doc.ClearSelection2(True)
        if not sel(self.doc, base_name, "PLANE"):
            raise RuntimeError("cannot select base plane " + base_name)
        feat = self.fm.InsertRefPlane(8, mm(dist_mm), 0, 0, 0, 0)
        if feat is None:
            raise RuntimeError("offset plane failed: %s %s" % (base_name, dist_mm))
        self._plane_cache[key] = feat
        return feat

    def sketch_on(self, plane_feat):
        self.doc.ClearSelection2(True)
        if not plane_feat.Select2(False, 0):
            raise RuntimeError("cannot select plane for sketch")
        self.sm.InsertSketch(True)

    def polyline(self, pts_mm_uv):
        n = len(pts_mm_uv)
        for i in range(n):
            u1, v1 = pts_mm_uv[i]
            u2, v2 = pts_mm_uv[(i + 1) % n]
            self.sm.CreateLine(mm(u1), mm(v1), 0, mm(u2), mm(v2), 0)

    # ---- helical thread ----
    def helix(self, cx, cy, z_mm, radius_mm, height_mm, pitch_mm):
        """Create helix (axis +Z) from a circle sketched on plane z_mm."""
        self.start_sketch(z_mm)
        self.sm.CreateCircleByRadius(mm(cx), mm(cy), 0, mm(radius_mm))
        self.end_sketch()
        self.doc.InsertHelix(False, False, False, False, 2,
                             mm(height_mm), mm(pitch_mm), 0.0, 0.0, 0.0)
        hf = last_feature_obj(self.doc, "Helix")
        if hf is None:
            raise RuntimeError("InsertHelix failed")
        print("  helix %s  r=%.2f h=%.2f p=%.2f" % (hf.Name, radius_mm, height_mm, pitch_mm))
        return hf.Name

    def swept_cut(self, helix_name, plane_feat, pts_mm_uv, what=""):
        """Cut a helical groove: profile polyline on plane_feat swept along helix."""
        self.sketch_on(plane_feat)
        self.polyline(pts_mm_uv)
        self.end_sketch()
        sk = select_last_feature(self.doc, "ProfileFeature")
        if not sk:
            raise RuntimeError("no profile sketch for sweep")
        self.doc.ClearSelection2(True)
        if not sel(self.doc, sk, "SKETCH", False, 1):
            raise RuntimeError("select profile failed")
        if not sel(self.doc, helix_name, "REFERENCECURVES", True, 4):
            raise RuntimeError("select helix path failed")
        f = self.fm.InsertCutSwept4(
            False, False, 0, False, False, 0, 0, False, 0, 0, 0, 0,
            False, False, 0, False, False, False, False)
        return self.require(f, what or "swept cut")

    def require(self, feat, what):
        if feat is None:
            raise RuntimeError("feature failed: %s" % what)
        self.features.append(feat.Name)
        return feat

    # ---- primitives ----
    def box(self, x0, x1, y0, y1, z0, z1, what=""):
        """Additive box, sketched on plane z0 and extruded toward +Z."""
        self.start_sketch(z0)
        self.sm.CreateCornerRectangle(mm(x0), mm(y0), 0, mm(x1), mm(y1), 0)
        self.end_sketch()
        f = self.fm.FeatureExtrusion2(
            True, False, False, 0, 0, mm(z1 - z0), 0,
            False, False, False, False, 0, 0,
            False, False, False, False,
            True, True, True, 0, 0, False)
        return self.require(f, what or ("box %s" % ((x0, x1, y0, y1, z0, z1),)))

    def cyl(self, cx, cy, r, z0, z1, what=""):
        """Additive cylinder along Z from z0 to z1."""
        self.start_sketch(z0)
        self.sm.CreateCircleByRadius(mm(cx), mm(cy), 0, mm(r))
        self.end_sketch()
        f = self.fm.FeatureExtrusion2(
            True, False, False, 0, 0, mm(z1 - z0), 0,
            False, False, False, False, 0, 0,
            False, False, False, False,
            True, True, True, 0, 0, False)
        return self.require(f, what or ("cyl %s" % ((cx, cy, r, z0, z1),)))

    def cut(self, z0, depth, shapes, dir_plus=True, what=""):
        """Cut shapes on plane z0; dir_plus=True cuts toward +Z.

        shapes: list of ('rect', x0,x1,y0,y1) or ('circle', cx,cy,r)
        """
        self.start_sketch(z0)
        for s in shapes:
            if s[0] == "rect":
                _, x0, x1, y0, y1 = s
                self.sm.CreateCornerRectangle(mm(x0), mm(y0), 0, mm(x1), mm(y1), 0)
            elif s[0] == "circle":
                _, cx, cy, r = s
                self.sm.CreateCircleByRadius(mm(cx), mm(cy), 0, mm(r))
            else:
                raise ValueError(s)
        self.end_sketch()
        sk = select_last_feature(self.doc, "ProfileFeature")
        if not sk:
            raise RuntimeError("no sketch found for cut")
        self.doc.ClearSelection2(True)
        if not sel(self.doc, sk, "SKETCH"):
            raise RuntimeError("select sketch %s failed" % sk)
        f = self.fm.FeatureCut4(
            True, False, dir_plus, 0, 0, mm(depth), 0,
            False, False, False, False, 0, 0,
            False, False, False, False, False,
            True, True, False, False, False,
            0, 0, False, False)
        return self.require(f, what or "cut@z%s" % z0)

    def box_cut(self, x0, x1, y0, y1, z0, depth, dir_plus=True, what=""):
        return self.cut(z0, depth, [("rect", x0, x1, y0, y1)], dir_plus, what)

    def cyl_cut(self, cx, cy, r, z0, depth, dir_plus=True, what=""):
        return self.cut(z0, depth, [("circle", cx, cy, r)], dir_plus, what)

    # ---- inspection ----
    def bodies(self):
        b = self.doc.GetBodies2(0, True)
        return list(b) if b else []

    def body_summary(self):
        out = []
        for x in self.bodies():
            bb = [round(v * 1000, 2) for v in x.GetBodyBox()]
            mp = x.GetMassProperties(0.001)
            out.append({"box": bb, "vol_mm3": round(mp[3] * 1e9, 1)})
        return out

    def save(self, path):
        if os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass
        ok = self.doc.SaveAs3(path, 0, 2)
        print("  save %s -> %s (exists=%s)" % (os.path.basename(path), ok, os.path.exists(path)))
        if not os.path.exists(path):
            raise RuntimeError("save failed: %s" % path)

    def shot(self, path, view_name="*等轴测", view_id=7, w=1400, h=1000):
        try:
            self.doc.ShowNamedView2(view_name, view_id)
        except Exception:
            pass
        self.doc.ViewZoomtofit2()
        self.doc.SaveBMP(path, w, h)
        print("  shot", os.path.basename(path))


# ---------------------------------------------------------------------------
# edge enumeration / selection / fillet helpers (early binding for IEdge only)
# ---------------------------------------------------------------------------
import math as _math

_M = None


def _edge_mod():
    global _M
    if _M is None:
        _M = wc.gencache.GetModuleForTypelib('{83A33D31-27C5-11CE-BFD4-00400513BB57}', 0, 32, 0)
    return _M


def list_edges(doc):
    """Return geometry info of every edge of the (first) solid body, in mm."""
    mod = _edge_mod()
    body = doc.GetBodies2(0, True)[0]
    out = []
    for idx, er in enumerate(body.GetEdges()):
        e = mod.IEdge(er._oleobj_)
        sv = e.GetStartVertex()
        ev = e.GetEndVertex()
        sp = [v * 1000.0 for v in sv.GetPoint] if sv is not None else None
        ep = [v * 1000.0 for v in ev.GetPoint] if ev is not None else None
        cv = e.GetCurve()
        c = wc.dynamic.DumbDispatch(cv._oleobj_)
        if c.IsCircle:
            kind = "circle"
        elif c.IsLine:
            kind = "line"
        else:
            kind = "other"
        info = {"idx": idx, "kind": kind, "sp": sp, "ep": ep}
        if kind == "line":
            info["mid"] = [(sp[i] + ep[i]) / 2.0 for i in range(3)]
        elif kind == "circle":
            cp = c.CircleParams
            info["center"] = [cp[0] * 1000.0, cp[1] * 1000.0, cp[2] * 1000.0]
            info["r"] = cp[6] * 1000.0
            info["axis"] = [cp[3], cp[4], cp[5]]
        out.append(info)
    return out


def _dist(a, b):
    return _math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


def pick_line(edges, a, b, tol=0.15, seg_tol=0.3, ext=2.0):
    """Find the straight edge lying on the segment a-b (exact match first, then trimmed/collinear)."""
    a = list(a)
    b = list(b)
    for r in edges:
        if r["kind"] != "line":
            continue
        sp, ep = r["sp"], r["ep"]
        if (_dist(sp, a) < tol and _dist(ep, b) < tol) or (_dist(sp, b) < tol and _dist(ep, a) < tol):
            return r
    # second pass: edge is a (possibly shortened) piece of a-b
    ab = [b[i] - a[i] for i in range(3)]
    lab = _math.sqrt(sum(v * v for v in ab))
    u = [v / lab for v in ab]
    for r in edges:
        if r["kind"] != "line":
            continue
        ok = True
        for p in (r["sp"], r["ep"]):
            rel = [p[i] - a[i] for i in range(3)]
            t = sum(rel[i] * u[i] for i in range(3))
            perp = _math.sqrt(max(0.0, sum(v * v for v in rel) - t * t))
            if perp > seg_tol or t < -ext or t > lab + ext:
                ok = False
                break
        if ok:
            return r
    raise KeyError("edge %s -> %s not found" % (a, b))


def pick_circle(edges, center, r, tol=0.1):
    for e in edges:
        if e["kind"] != "circle":
            continue
        if _dist(e["center"], center) < tol and abs(e["r"] - r) < tol:
            return e
    raise KeyError("circle %s r=%.2f not found" % (center, r))


def sel_ray(doc, point, outward, dist=6.0, radius=0.25):
    """Select one edge by casting a ray from outside (point + outward*dist) to point."""
    n = _math.sqrt(sum(v * v for v in outward))
    d = [v / n for v in outward]
    o = [point[i] + d[i] * dist for i in range(3)]
    return bool(doc.Extension.SelectByRay(mm(o[0]), mm(o[1]), mm(o[2]),
                                          -d[0], -d[1], -d[2], mm(radius), 1, True, 0, 0))


def edge_dist(point, info):
    """Distance (mm) from a point to an enumerated edge record."""
    if info["kind"] == "line":
        a, b = info["sp"], info["ep"]
        ab = [b[i] - a[i] for i in range(3)]
        lab2 = sum(v * v for v in ab)
        t = 0.0 if lab2 == 0 else sum((point[i] - a[i]) * ab[i] for i in range(3)) / lab2
        t = max(0.0, min(1.0, t))
        return _dist(point, [a[i] + t * ab[i] for i in range(3)])
    if info["kind"] == "circle":
        c, ax, r = info["center"], info["axis"], info["r"]
        n = _math.sqrt(sum(v * v for v in ax)) or 1.0
        ax = [v / n for v in ax]
        v = [point[i] - c[i] for i in range(3)]
        t = sum(v[i] * ax[i] for i in range(3))
        rad = _math.sqrt(max(0.0, sum(x * x for x in v) - t * t))
        return _math.sqrt(t * t + (rad - r) ** 2)
    return 1e9


def selected_edge_info(doc, i):
    """Geometry of the i-th selected entity (1-based) if it is an edge, else None."""
    try:
        obj = doc.SelectionManager.GetSelectedObject6(i, -1)
        if obj is None:
            return None
        e = _edge_mod().IEdge(obj._oleobj_)
        sv = e.GetStartVertex()
        ev = e.GetEndVertex()
        sp = [v * 1000.0 for v in sv.GetPoint] if sv is not None else None
        ep = [v * 1000.0 for v in ev.GetPoint] if ev is not None else None
        c = wc.dynamic.DumbDispatch(e.GetCurve()._oleobj_)
        if c.IsCircle:
            cp = c.CircleParams
            return {"kind": "circle", "center": [cp[0] * 1000.0, cp[1] * 1000.0, cp[2] * 1000.0],
                    "r": cp[6] * 1000.0, "axis": [cp[3], cp[4], cp[5]]}
        if c.IsLine:
            return {"kind": "line", "sp": sp, "ep": ep}
        return {"kind": "other", "sp": sp, "ep": ep}
    except Exception:
        return None


def apply_fillet(doc, radius, specs, what="", verify=True):
    """specs: list of (point_mm, outward_dir). All edges get one uniform-radius fillet feature."""
    doc.ClearSelection2(True)
    missed = 0
    for (p, d) in specs:
        if not sel_ray(doc, p, d):
            missed += 1
            print("    ray miss at %s dir %s" % (p, d))
    cnt = doc.SelectionManager.GetSelectedObjectCount2(-1)
    print("  fillet R%.2f %s: specs=%d selected=%d missed=%d" % (radius, what, len(specs), cnt, missed))
    if cnt != len(specs):
        doc.ClearSelection2(True)
        raise RuntimeError("selection mismatch for fillet %s (%d/%d)" % (what, cnt, len(specs)))
    if verify:
        # make sure every ray hit the edge it was aimed at (a ray can slip onto a nearby edge)
        infos = [selected_edge_info(doc, i) for i in range(1, cnt + 1)]
        bad = []
        for k, (p, d) in enumerate(specs):
            dists = [edge_dist(p, inf) if inf else 1e9 for inf in infos]
            j = min(range(len(dists)), key=lambda q: dists[q])
            if dists[j] > 0.35:
                bad.append((k, p, dists[j], infos[j]))
        if bad:
            doc.ClearSelection2(True)
            for k, p, dd, inf in bad[:8]:
                print("    MISMATCH spec[%d] %s -> nearest selected edge %s dist=%.2f" % (k, p, inf, dd))
            raise RuntimeError("ray selected wrong edge for fillet %s" % what)
    f = doc.FeatureManager.FeatureFillet(2, mm(radius), 0, 0, None, None, None)
    doc.ClearSelection2(True)
    if f is None:
        raise RuntimeError("feature fillet failed: %s" % what)
    print("    -> feature:", f.Name)
    return f
