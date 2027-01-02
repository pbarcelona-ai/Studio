"""Blender's side of Step 13's 3D sets (set3d.py): measure a model the user imports, and build a set from its layout.

    measure(path)                                 {"w", "d", "h"} of a model file in its own units (Blender reads it)
    build(pd, slug, name, extra_cameras=())       room.glb, room.blend, plan.png and view.png in the set's folder,
                                                  and any other cameras asked for (Step 13's 3D angles)
    multi_angle(pd, slug, name, keys, w, h)       Step 13's 3D angles of a set that has a layout (blender_runner
                                                  .render_set_multi_angle sends a set here when it has one)
    open_svg(svg, width=, height=, blend=)        Blender's window with an SVG plan in it: scaled to its real width,
                                                  its lines standing as walls, seen from above, saved as a .blend
    python scripts/local_runners/blender_room.py --open plan.svg [--width "8 m"] [--height "2.6 m"]

Blender is given a job file (JSON), never code made from the user's text. Every size is in metres (set3d's format:
floor at z = 0, room centred on x = y = 0, back wall at +y).
"""
from __future__ import annotations

if __name__ == "__main__":                          # run as a command: Studio's scripts folder is where set3d is
    import os as _os
    import sys as _sys
    _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

import json
import logging
import tempfile
import threading
from pathlib import Path
from typing import Any

import set3d
from local_runners import blender_runner

log = logging.getLogger("studio.blender_room")

PLAN_SIZE = (1024, 768)
VIEW_SIZE = (1024, 576)

_BPY = r'''
import json, math, sys
import bpy
import addon_utils
from mathutils import Vector

JOB = json.load(open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8"))
bpy.ops.wm.read_factory_settings(use_empty=True)
for mod in ("io_curve_svg", "io_scene_fbx", "io_scene_gltf2"):
    try:
        addon_utils.enable(mod, default_set=False)
    except Exception as e:
        print("add-on", mod, e)


def import_model(path, ext):
    before = set(bpy.data.objects)
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=path)
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=path)
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=path)
    elif ext == ".stl":
        bpy.ops.wm.stl_import(filepath=path)
    elif ext == ".ply":
        bpy.ops.wm.ply_import(filepath=path)
    elif ext == ".svg":
        bpy.ops.import_curve.svg(filepath=path)
    else:
        raise SystemExit("cannot read " + ext)
    new = [o for o in bpy.data.objects if o not in before]
    return new


def bbox(objs):
    bpy.context.view_layer.update()
    pts = [o.matrix_world @ Vector(c) for o in objs if o.type in ("MESH", "CURVE", "SURFACE", "FONT") for c in o.bound_box]
    if not pts:
        return None
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return lo, hi


if JOB["do"] == "measure":
    objs = import_model(JOB["model"], JOB["ext"])
    bb = bbox(objs)
    if bb is None:
        raise SystemExit("the file has nothing to see in it")
    lo, hi = bb
    json.dump({"w": hi.x - lo.x, "d": hi.y - lo.y, "h": hi.z - lo.z, "objects": len(objs)},
              open(JOB["out"], "w", encoding="utf-8"))
    raise SystemExit(0)


def mat(name, rgb, rough=0.8, emit=0.0, alpha=1.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = (*rgb, 1.0)
    b.inputs["Roughness"].default_value = rough
    if emit:
        b.inputs["Emission Color"].default_value = (*rgb, 1.0)
        b.inputs["Emission Strength"].default_value = emit
    return m


MATS = {k: mat(k, tuple(v)) for k, v in JOB["colours"].items()}
MATS.update({"floor": mat("floor", (0.55, 0.47, 0.38)), "wall": mat("wall", (0.80, 0.78, 0.74), 0.9),
             "ceiling": mat("ceiling", (0.86, 0.86, 0.84), 0.9), "glass": mat("glass", (0.62, 0.74, 0.86), 0.1, 0.8)})

MATS["soot"] = mat("soot", (0.05, 0.045, 0.04), 0.95)


def from_mesh(b):
    """A shape given by its corners and faces (a vaulted ceiling's slope, a gable), its faces turned outward."""
    import bmesh
    me = bpy.data.meshes.new(b["name"])
    me.from_pydata([tuple(v) for v in b["mesh"]["verts"]], [], [tuple(f) for f in b["mesh"]["faces"]])
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(b["name"], me)
    bpy.context.scene.collection.objects.link(o)
    return o


def cut_hole(o, b):
    """A fireplace's firebox: a box cut into the side it faces (the box's -y side before its turn), dark inside."""
    hole, (w, d, h) = b["hole"], b["size"]
    bpy.ops.mesh.primitive_cube_add(size=1.0)
    c = bpy.context.active_object
    c.name = b["name"] + "_firebox"
    c.data.materials.append(MATS["soot"])
    c.parent = o                                     # in the box's own (unit cube) space, so its turn comes along
    c.matrix_parent_inverse.identity()
    c.location = (0.0, (-d / 2 + (hole["d"] - 0.02) / 2) / d, (-h / 2 + hole["above"] + hole["h"] / 2) / h)
    c.scale = (hole["w"] / w, (hole["d"] + 0.02) / d, hole["h"] / h)   # 2 cm past the front, so the cut is clean
    m = o.modifiers.new("firebox", "BOOLEAN")
    m.operation, m.object = "DIFFERENCE", c
    if hasattr(m, "material_mode"):
        m.material_mode = "TRANSFER"                 # the cut faces take the soot
    bpy.context.view_layer.update()
    with bpy.context.temp_override(object=o, active_object=o, selected_objects=[o]):
        bpy.ops.object.modifier_apply(modifier=m.name)
    bpy.data.objects.remove(c, do_unlink=True)


for b in JOB["boxes"]:
    if b.get("mesh"):
        o = from_mesh(b)
        o.data.materials.append(MATS.get(b["mat"]) or MATS["wall"])
        if b.get("cutaway"):
            o["cutaway"] = True
        continue
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=b["at"])
    o = bpy.context.active_object
    o.name = b["name"]
    o.scale = b["size"]
    o.rotation_euler = (0.0, 0.0, math.radians(b.get("turn") or 0))
    o.data.materials.append(MATS.get(b["mat"]) or MATS["wall"])
    if b.get("hole"):
        cut_hole(o, b)
    if b.get("cutaway"):
        o["cutaway"] = True
    if b.get("figure"):                              # a character or prop of a shot (shot_setup.py): hidden for the empty set
        o["figure"] = True

model = JOB.get("model")
if model:
    objs = import_model(model["path"], model["ext"])
    root = bpy.data.objects.new("Model_Root", None)
    bpy.context.scene.collection.objects.link(root)
    for o in objs:
        if o.parent is None or o.parent not in objs:
            o.parent = root
    root.scale = (model["scale"],) * 3
    bpy.context.view_layer.update()
    if model["ext"] == ".svg":                      # a floor plan: its lines stand up as walls of the room's height
        for o in objs:
            if o.type == "CURVE":
                s = o.matrix_world.to_scale().z or 1.0
                o.data.extrude = JOB["room"]["h"] / 2 / s
                o.data.materials.clear()
                o.data.materials.append(MATS["wall"])
                if o.data.dimensions == "3D" or o.data.fill_mode == "NONE":      # lines (an unfilled SVG shape is read as 3D) get a wall's thickness; filled shapes have their own
                    sol = o.modifiers.new("Wall thickness", "SOLIDIFY")
                    sol.thickness, sol.offset = JOB["wall_t"] / (o.matrix_world.to_scale().x or 1.0), 0.0
        curves = [o for o in objs if o.type == "CURVE"]
        if curves:                                  # meshes, so room.glb has the walls
            bpy.ops.object.select_all(action="DESELECT")
            for o in curves:
                o.select_set(True)
            bpy.context.view_layer.objects.active = curves[0]
            bpy.ops.object.convert(target="MESH")
    bb = bbox(objs)
    if bb:
        lo, hi = bb
        root.location = (-(lo.x + hi.x) / 2, -(lo.y + hi.y) / 2, -lo.z)

world = bpy.data.worlds.new("World")
bpy.context.scene.world = world
world.use_nodes = True
bg = world.node_tree.nodes.get("Background")
bg.inputs["Color"].default_value = (0.62, 0.66, 0.72, 1.0)
bg.inputs["Strength"].default_value = 0.35
W, D, H = JOB["room"]["w"], JOB["room"]["d"], JOB["room"]["h"]
bpy.ops.object.light_add(type="AREA", location=(0.0, 0.0, H - 0.05))
lamp = bpy.context.active_object
lamp.data.shape = "RECTANGLE"
lamp.data.size, lamp.data.size_y = max(W * 0.9, 0.5), max(D * 0.9, 0.5)
lamp.data.energy = 5.0 * W * D                # 5 W a square metre over the whole ceiling: an evenly lit room

scene = bpy.context.scene
scene.render.engine = "BLENDER_EEVEE"
scene.render.image_settings.file_format = "PNG"
scene.view_settings.view_transform = "AgX"          # highlights roll off instead of burning white
if hasattr(scene, "eevee") and hasattr(scene.eevee, "taa_render_samples"):
    scene.eevee.taa_render_samples = 16

bpy.ops.object.camera_add()
cam = bpy.context.active_object
scene.camera = cam

bpy.ops.wm.save_as_mainfile(filepath=JOB["blend"])
for o in bpy.data.objects:
    o.select_set(o.type in ("MESH", "CURVE", "EMPTY"))
bpy.ops.export_scene.gltf(filepath=JOB["glb"], export_format="GLB", use_selection=True)


def flat(name, build):
    """A material that shows one thing as plain light, for the guide pictures (no lamp, no shading)."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    emit, out = nt.nodes.new("ShaderNodeEmission"), nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(build(nt), emit.inputs["Color"])
    nt.links.new(emit.outputs["Emission"], out.inputs["Surface"])
    return m


def _depth(nt):
    cd, mr = nt.nodes.new("ShaderNodeCameraData"), nt.nodes.new("ShaderNodeMapRange")
    mr.clamp = True
    mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = 1.0, 0.0      # near white, far black
    nt.links.new(cd.outputs["View Z Depth"], mr.inputs["Value"])
    return mr.outputs["Result"]


def _facing(nt):
    g, vt, vm = nt.nodes.new("ShaderNodeNewGeometry"), nt.nodes.new("ShaderNodeVectorTransform"), nt.nodes.new("ShaderNodeVectorMath")
    vt.vector_type, vt.convert_from, vt.convert_to = "NORMAL", "WORLD", "CAMERA"
    vm.operation = "MULTIPLY_ADD"
    vm.inputs[1].default_value, vm.inputs[2].default_value = (0.5, 0.5, 0.5), (0.5, 0.5, 0.5)
    nt.links.new(g.outputs["Normal"], vt.inputs["Vector"])
    nt.links.new(vt.outputs["Vector"], vm.inputs[0])
    return vm.outputs["Vector"]


DEPTH_MAT, FACING_MAT = flat("Guide_Depth", _depth), flat("Guide_Facing", _facing)


def guides(c):
    """Depth (near white, far black) and which way each surface faces, from the camera just used: the shape of the room
    for the picture drawn over it."""
    corners = [Vector((x, y, z)) for x in (-W / 2, W / 2) for y in (-D / 2, D / 2) for z in (0.0, H)]
    far = max((cam.location - p).length for p in corners) + 0.5
    mr = next(n for n in DEPTH_MAT.node_tree.nodes if n.type == "MAP_RANGE")
    mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = 0.3, far
    keep = (bg.inputs["Strength"].default_value, scene.view_settings.view_transform)
    bg.inputs["Strength"].default_value = 0.0
    scene.view_settings.view_transform = "Standard"
    try:
        for key, m in (("depth_out", DEPTH_MAT), ("facing_out", FACING_MAT)):
            if c.get(key):
                scene.view_layers[0].material_override = m
                scene.render.filepath = c[key]
                bpy.ops.render.render(write_still=True)
    finally:
        scene.view_layers[0].material_override = None
        bg.inputs["Strength"].default_value, scene.view_settings.view_transform = keep


def shoot(c):
    scene.render.resolution_x, scene.render.resolution_y = c["size"]
    for o in bpy.data.objects:
        if o.get("cutaway"):
            o.hide_render = bool(c.get("no_ceiling"))
        if o.get("figure"):
            o.hide_render = bool(c.get("no_figures"))
    roofed = bool(model) and model["ext"] != ".svg"    # an imported model may have a ceiling; a built one is hidden
    lamp.location.z = (H - 0.25 if roofed else H + 0.3) if c.get("no_ceiling") else H - 0.05
    if c.get("plan"):
        cam.data.type = "ORTHO"
        cam.location = (0.0, 0.0, H + 5.0)
        cam.rotation_euler = (0.0, 0.0, 0.0)
        cam.data.clip_start = 5.0 + (0.2 if roofed else 0.0)    # a model's top 0.2 m is cut away: its ceiling
        cam.data.clip_end = H + 10.0
        aspect = c["size"][0] / c["size"][1]
        cam.data.ortho_scale = max(W + 0.6, (D + 0.6) * aspect)
    else:
        cam.data.type = "PERSP"
        cam.data.clip_start, cam.data.clip_end = 0.05, 500.0
        cam.location = Vector(c["pos"])
        cam.data.sensor_fit, cam.data.sensor_width = "HORIZONTAL", 36.0
        cam.data.lens = c["lens"]
        if c.get("rot_matrix"):                         # a camera fitted to a picture: its exact turn
            from mathutils import Matrix
            cam.rotation_euler = Matrix(c["rot_matrix"]).to_euler()
        else:
            cam.rotation_euler = (Vector(c["tgt"]) - Vector(c["pos"])).to_track_quat("-Z", "Y").to_euler()
    if c.get("out"):
        scene.render.filepath = c["out"]
        bpy.ops.render.render(write_still=True)
    guides(c)


for c in JOB["cameras"]:
    shoot(c)
'''


def _run(job: dict[str, Any], work: Path, timeout: float) -> None:
    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="set3d-", dir=work) as t:
        jf = Path(t) / "job.json"
        jf.write_text(json.dumps(job), encoding="utf-8")
        exe = blender_runner.find_blender_executable()
        if exe is None:
            raise RuntimeError(f"Blender is not installed in {blender_runner.STANDALONE_BLENDER_DIR}")
        import subprocess
        sp = Path(t) / "set3d_job.py"
        sp.write_text(_BPY, encoding="utf-8")
        proc = subprocess.run([str(exe), "--background", "--factory-startup", "--python-exit-code", "1", "--python", str(sp),
                               "--", str(jf)], stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout, cwd=str(blender_runner.REPO_ROOT))
        if proc.returncode != 0:
            tail = ((proc.stderr or "") + "\n" + (proc.stdout or "")).strip()[-600:]
            raise RuntimeError(f"Blender could not do it: {tail}")


def measure(path: Path, *, timeout: float = 300.0) -> dict[str, float]:
    """The model's size in its own units, read by Blender."""
    path = Path(path)
    with tempfile.TemporaryDirectory(prefix="set3d-m-") as t:
        out = Path(t) / "size.json"
        _run({"do": "measure", "model": str(path), "ext": path.suffix.lower(), "out": str(out)}, Path(t), timeout)
        d = json.loads(out.read_text(encoding="utf-8"))
    return {a: round(float(d[a]), 6) for a in "wdh"}


def _job(pd: Path, name: str, cameras: list[dict[str, Any]]) -> dict[str, Any]:
    sp = set3d.space(pd, name)
    if sp["missing"]:
        raise ValueError(f"{name} is part of {sp['missing']}'s room, which has no room layout any more")
    lay = sp["layout"]
    if not set3d.has_build(pd, name):
        raise ValueError(f"{name} has no room layout yet")
    name = sp["host"]                                  # the room is built once, in the folder of the set holding it
    f = set3d.folder(pd, name)
    job = {"do": "build", "room": lay["room"], "wall_t": set3d.WALL_T, "boxes": set3d.boxes(pd, lay), "colours": set3d.COLOURS,
           "glb": str(f / "room.glb"), "blend": str(f / "room.blend"), "cameras": cameras}
    m = lay.get("model")
    if m:
        p = set3d.import_dir(pd, name) / m["file"]
        if not p.is_file():
            raise ValueError(f"the imported file {m['file']} is gone: import it again")
        job["model"] = {"path": str(p), "ext": m["ext"], "scale": float(m["scale"])}
    return job


_ROOM_LOCKS: dict[str, threading.Lock] = {}
_ROOM_LOCKS_LOCK = threading.Lock()


def _room_lock(pd: Path, name: str) -> threading.Lock:
    """One build at a time of a room: the sets of an open-plan room write the same room.glb and room.blend."""
    key = str(set3d.folder(pd, set3d.space(pd, name)["host"]))
    with _ROOM_LOCKS_LOCK:
        return _ROOM_LOCKS.setdefault(key, threading.Lock())


def build(pd: Path, slug: str, name: str, extra_cameras: list[dict[str, Any]] | tuple = (), *, timeout: float = 600.0) -> dict[str, Any]:
    """Build the set from its layout: room.glb, room.blend, plan.png (from above) and view.png (from the front wall)."""
    f = set3d.folder(pd, name)
    sp = set3d.space(pd, name)
    lay = sp["layout"]
    room = lay.get("room") or {}
    # a measured room is seen from the middle of its front wall; an imported one from its front-left corner, as walls
    # of a plan or a model may stand anywhere (one down the middle would fill the view); a set that is an area of an
    # open-plan room from the front of its area
    wide = set3d.angles(room, sp["area"])["corner" if lay.get("model") and not sp["area"] else "wide"] if room else None
    f.mkdir(parents=True, exist_ok=True)
    cams = [{"plan": True, "no_ceiling": True, "size": list(PLAN_SIZE), "out": str(f / "plan.png")}]
    if wide:
        cams.append({"pos": list(wide[0]), "tgt": list(wide[1]), "lens": wide[2], "size": list(VIEW_SIZE), "out": str(f / "view.png")})
    with _room_lock(pd, name):
        _run(_job(pd, name, cams + list(extra_cameras)), f, timeout)
    mark_areas(f / "plan.png", room, sp["parts"], name)
    return set3d.state(pd, slug, name)


def render_extra(pd: Path, name: str, boxes: list[dict[str, Any]], colours: dict[str, list[float]],
                 cameras: list[dict[str, Any]], out_dir: Path, *, timeout: float = 600.0) -> None:
    """The set's room with more boxes in it (a shot's characters and props, shot_setup.py), seen from `cameras`. Its .blend and
    .glb go to `out_dir` (shot.blend, shot.glb), never over the room's own."""
    job = _job(pd, name, cameras)
    job["boxes"] = job["boxes"] + list(boxes)
    job["colours"] = {**job["colours"], **colours}
    out_dir.mkdir(parents=True, exist_ok=True)
    job["glb"], job["blend"] = str(out_dir / "shot.glb"), str(out_dir / "shot.blend")
    _run(job, out_dir, timeout)


def mark_areas(plan: Path, room: dict[str, float], parts: dict[str, Any], mine: str) -> None:
    """Outline each set's area of an open-plan room on the plan, with its name; this set's area stands out."""
    if not plan.is_file() or not room or not any(parts.values()):
        return
    from PIL import Image, ImageDraw, ImageFont
    im = Image.open(plan).convert("RGB")
    W, H = im.size
    mpp = max(room["w"] + 0.6, (room["d"] + 0.6) * W / H) / W         # metres a pixel: the plan camera's ortho_scale
    px = lambda x, y: (W / 2 + x / mpp, H / 2 - y / mpp)             # noqa: E731
    dr = ImageDraw.Draw(im)
    try:
        font = ImageFont.load_default(size=16)
    except TypeError:                                                  # an old Pillow
        font = ImageFont.load_default()
    for n, a in sorted(parts.items(), key=lambda kv: kv[0] == mine):
        if not a:
            continue
        x0, x1, y0, y1 = set3d.area_box(room, a)
        (l, t), (r, b) = px(x0, y1), px(x1, y0)
        colour = (230, 60, 40) if n == mine else (40, 110, 220)
        dr.rectangle([l, t, r, b], outline=colour, width=4 if n == mine else 2)
        dr.text((l + 6, t + 4), n, fill=colour, font=font)
    im.save(plan)


def multi_angle(pd: Path, slug: str, name: str, keys: tuple[str, ...], width: int, height: int) -> dict[str, Any]:
    """Step 13's 3D angles of a set built from its layout, in the same files and views as the stock room's."""
    sp = set3d.space(pd, name)
    lay = sp["layout"]
    out_dir = pd / "assets" / "sets" / "blender_3d"
    out_dir.mkdir(parents=True, exist_ok=True)
    safe = blender_runner._safe_slug(name, "set")
    places = set3d.angles(lay["room"], sp["area"])
    cams, views = [], []
    for k in keys:
        if k not in places:
            continue
        pos, tgt, lens, label = places[k]
        png = out_dir / f"{safe}_{k}.png"
        cams.append({"pos": list(pos), "tgt": list(tgt), "lens": lens, "size": [int(width), int(height)], "out": str(png),
                     "no_ceiling": k == "top_down"})
        views.append({"angle": k, "label": label, "path": str(png), "rel": f"assets/sets/blender_3d/{png.name}",
                      "image_url": f"/file/{slug}/assets/sets/blender_3d/{png.name}"})
    if not cams:
        raise ValueError("No valid set angles requested")
    st = build(pd, slug, name, cams)
    views = [v for v in views if Path(v["path"]).is_file()]
    blender_runner._register_set_views(pd, name, views)
    return {"ok": True, "set_name": name, "views_rendered": len(views), "views": views,
            "built": f"Built from the room layout: {lay['room']['w']} x {lay['room']['d']} x {lay['room']['h']} m"
                     f"{', ' + str(len(lay.get('items') or [])) + ' pieces of furniture' if lay.get('items') else ''}.",
            "glb_url": st["built"].get("glb", ""), "blend_url": ""}


# ---- Blender's window with an SVG in it ------------------------------------------------------------------------------

_OPEN_SVG = r'''
import json, sys
import bpy
import addon_utils
from mathutils import Quaternion, Vector

JOB = json.loads(sys.argv[sys.argv.index("--") + 1])
addon_utils.enable("io_curve_svg", default_set=False)
for o in list(bpy.data.objects):                    # the start-up cube, light and camera
    bpy.data.objects.remove(o, do_unlink=True)
before = set(bpy.data.objects)
bpy.ops.import_curve.svg(filepath=JOB["svg"])
objs = [o for o in bpy.data.objects if o not in before]
bpy.context.view_layer.update()
pts = [o.matrix_world @ Vector(c) for o in objs if o.type == "CURVE" for c in o.bound_box]
if pts:
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), 0.0))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), 0.0))
    k = JOB["width"] / (hi.x - lo.x) if JOB.get("width") and hi.x > lo.x else 1.0
    root = bpy.data.objects.new("Plan", None)
    bpy.context.scene.collection.objects.link(root)
    for o in objs:
        if o.parent is None:
            o.parent = root
    root.scale = (k, k, k)
    root.location = (-(lo.x + hi.x) / 2 * k, -(lo.y + hi.y) / 2 * k, 0.0)
    bpy.context.view_layer.update()
    for o in objs:
        if o.type == "CURVE" and JOB.get("height"):
            s = o.matrix_world.to_scale()
            o.data.extrude = JOB["height"] / 2 / (s.z or 1.0)
            if o.data.dimensions == "3D" or o.data.fill_mode == "NONE":          # bare lines get a wall's thickness (a modifier: still editable)
                sol = o.modifiers.new("Wall thickness", "SOLIDIFY")
                sol.thickness, sol.offset = JOB["wall_t"] / (s.x or 1.0), 0.0
    if JOB.get("height"):
        root.location.z = JOB["height"] / 2           # the walls stand on the floor (an extrusion is centred)
    bpy.context.scene.unit_settings.system = "METRIC"
if JOB.get("blend"):
    bpy.ops.wm.save_as_mainfile(filepath=JOB["blend"])


def look():
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                r3d = area.spaces[0].region_3d
                r3d.view_perspective = "ORTHO"
                r3d.view_rotation = Quaternion((1.0, 0.0, 0.0, 0.0))     # looking straight down
                region = next((rg for rg in area.regions if rg.type == "WINDOW"), None)
                if region:
                    with bpy.context.temp_override(window=win, area=area, region=region):
                        bpy.ops.view3d.view_all(center=False)
    return None


bpy.app.timers.register(look, first_interval=0.5)
'''


def open_svg(svg: Path, *, width: Any = None, height: Any = None, blend: Path | None = None) -> dict[str, Any]:
    """Open Blender's window with the SVG plan in it. width (its real width) scales it to metres; height stands its
    lines up as walls (0.12 m thick, as a modifier that stays editable); blend is where it is saved (beside the SVG
    when not given). Lengths in any unit, exact (sizes_table.parse_length). Returns the process id and the .blend."""
    import os
    import subprocess
    import sys
    svg = Path(svg).resolve()
    if svg.suffix.lower() != ".svg" or not svg.is_file():
        raise ValueError(f"{svg.name} is not an SVG file here")
    w = set3d._len(width, "The plan's real width") if width not in (None, "") else None
    h = set3d._len(height, "How tall the walls stand") if height not in (None, "") else None
    exe = blender_runner.find_blender_executable()
    if exe is None:
        raise RuntimeError(f"Blender is not installed in {blender_runner.STANDALONE_BLENDER_DIR}")
    blend = Path(blend) if blend else svg.with_suffix(".blend")
    job = {"svg": str(svg), "width": w, "height": h, "wall_t": set3d.WALL_T, "blend": str(blend)}
    import tempfile
    script = Path(tempfile.gettempdir()) / "studio_open_svg.py"       # read by Blender as it starts
    script.write_text(_OPEN_SVG, encoding="utf-8")
    addon = Path(blender_runner.__file__).resolve().parent / "blender_live_addon.py"
    argv = [str(exe), "--python", str(script)] + (["--python", str(addon)] if addon.is_file() else []) + ["--", json.dumps(job)]
    kw: dict[str, Any] = {}
    if sys.platform == "win32":
        kw["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200) | getattr(subprocess, "DETACHED_PROCESS", 0x008)
    proc = subprocess.Popen(argv, env=dict(os.environ), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, **kw)
    return {"ok": True, "pid": proc.pid, "blend": str(blend), "width": w, "height": h}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Open Blender's window with an SVG floor plan in it.")
    ap.add_argument("--open", required=True, help="the SVG file")
    ap.add_argument("--width", default="", help='its real width, such as "8 m" (scales it to true size)')
    ap.add_argument("--height", default="", help='how tall its walls stand, such as "2.6 m"')
    a = ap.parse_args()
    print(json.dumps(open_svg(Path(a.open), width=a.width, height=a.height)))
