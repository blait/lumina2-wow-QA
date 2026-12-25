"""Shared modelling helpers for the Emberfall asset pipeline (Blender 5.x, headless)."""
import bpy, bmesh, math, random, os
from mathutils import Vector, Matrix, Quaternion, noise

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS = os.path.join(ROOT, "game", "public", "models")
TEX = os.path.join(ROOT, "game", "public", "tex")
PREVIEW = os.path.join(ROOT, "assets", "preview")


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.engine = "CYCLES"
    try:
        p = bpy.context.preferences.addons["cycles"].preferences
        p.compute_device_type = "METAL"
        p.get_devices()
        for d in p.devices:
            d.use = True
        s.cycles.device = "GPU"
    except Exception as e:  # CPU fallback keeps the pipeline portable
        print("GPU unavailable, using CPU:", e)
    return s


_mats = {}


def mat(name, color, metal=0.0, rough=0.7, emit=None, emit_s=0.0):
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Metallic"].default_value = metal
    b.inputs["Roughness"].default_value = rough
    if emit:
        b.inputs["Emission Color"].default_value = (*emit, 1)
        b.inputs["Emission Strength"].default_value = emit_s
    return m


def obj_from_bm(bm, name, material, smooth=True):
    me = bpy.data.meshes.new(name)
    bm.normal_update()
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    if material:
        me.materials.append(material)
    if smooth:
        for p in me.polygons:
            p.use_smooth = True
    return o


def apply_mods(o):
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(o.evaluated_get(dg))
    o.modifiers.clear()
    o.data = me
    return o


def sharp(o, angle=35):
    """Split normals at hard edges so plates read as metal, not putty."""
    bpy.context.view_layer.objects.active = o
    for x in bpy.context.selected_objects:
        x.select_set(False)
    o.select_set(True)
    bpy.ops.object.shade_smooth_by_angle(angle=math.radians(angle))
    return apply_mods(o)


def xf(o, loc=(0, 0, 0), rot=(0, 0, 0), scale=(1, 1, 1)):
    m = Matrix.Translation(loc) @ (Matrix.Rotation(math.radians(rot[2]), 4, "Z") @ Matrix.Rotation(math.radians(rot[1]), 4, "Y") @ Matrix.Rotation(math.radians(rot[0]), 4, "X")) @ Matrix.Diagonal((*scale, 1))
    o.data.transform(m)
    if m.determinant() < 0:
        o.data.flip_normals()
    return o


def box(size, m, loc=(0, 0, 0), rot=(0, 0, 0), bevel=0.02, seg=2, taper=1.0, jitter=0.0):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1)
    for v in bm.verts:
        t = taper if v.co.z > 0 else 1.0
        v.co = Vector((v.co.x * size[0] * t, v.co.y * size[1] * t, v.co.z * size[2]))
        if jitter:
            v.co += Vector((random.uniform(-1, 1), random.uniform(-1, 1), random.uniform(-1, 1))) * jitter
    if bevel:
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=bevel, segments=seg, affect="EDGES", profile=0.6)
    return xf(sharp(obj_from_bm(bm, "box", m)), loc, rot)


def lathe(profile, m, seg=16, loc=(0, 0, 0), rot=(0, 0, 0), scale=(1, 1, 1), angle=40):
    """Spin [(radius, z), ...] around Z."""
    bm = bmesh.new()
    rings = []
    for r, z in profile:
        if r < 1e-4:
            rings.append([bm.verts.new((0, 0, z))])
        else:
            rings.append([bm.verts.new((r * math.cos(2 * math.pi * i / seg), r * math.sin(2 * math.pi * i / seg), z)) for i in range(seg)])
    for a, b in zip(rings, rings[1:]):
        for i in range(seg):
            j = (i + 1) % seg
            if len(a) == 1 and len(b) == 1:
                continue
            if len(a) == 1:
                bm.faces.new((a[0], b[j], b[i]))
            elif len(b) == 1:
                bm.faces.new((a[i], a[j], b[0]))
            else:
                bm.faces.new((a[i], a[j], b[j], b[i]))
    if len(rings[0]) > 1:
        bm.faces.new(list(reversed(rings[0])))
    if len(rings[-1]) > 1:
        bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return xf(sharp(obj_from_bm(bm, "lathe", m), angle), loc, rot, scale)


def limb(p0, p1, r0, r1, m, seg=12, bulge=0.0, knob=0.0):
    """Tapered limb between two points; `knob` adds bone-like ends."""
    p0, p1 = Vector(p0), Vector(p1)
    L = (p1 - p0).length
    prof = [(0, -r0 * .8), (r0 * .75, -r0 * .5), (r0 + knob, 0)]
    if knob:
        prof += [(r0 * .9, L * .12), (min(r0, r1) * .8, L * .3), (min(r0, r1) * .75, L * .6), (r1 * .9, L * .88)]
    else:
        prof += [((r0 + r1) / 2 + bulge, L * .4), ((r0 + r1) / 2 + bulge * .6, L * .65)]
    prof += [(r1 + knob, L), (r1 * .75, L + r1 * .5), (0, L + r1 * .8)]
    o = lathe(prof, m, seg, angle=60)
    q = Vector((0, 0, 1)).rotation_difference(p1 - p0)
    o.data.transform(Matrix.Translation(p0) @ q.to_matrix().to_4x4())
    return o


def ball(r, m, loc=(0, 0, 0), scale=(1, 1, 1), rot=(0, 0, 0), sub=3):
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=sub, radius=r)
    return xf(obj_from_bm(bm, "ball", m), loc, rot, scale)


def cone(r, h, m, loc=(0, 0, 0), rot=(0, 0, 0), seg=8, r2=0.0):
    return lathe([(r, 0), (r * .62 + r2 * .38, h * .4), (max(r2, 0), h)], m, seg, loc, rot)


def horn(points, r0, m, seg=10):
    """Curved tapering tube through points."""
    pts = [Vector(p) for p in points]
    bm = bmesh.new()
    prev = None
    for i, p in enumerate(pts):
        d = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized()
        q = Vector((0, 0, 1)).rotation_difference(d)
        r = r0 * (1 - i / (len(pts) - 1)) + .004
        r *= 1.0 + (.12 if i % 2 else 0)
        ring = [bm.verts.new(p + q @ Vector((math.cos(2 * math.pi * k / seg) * r, math.sin(2 * math.pi * k / seg) * r, 0))) for k in range(seg)]
        if prev:
            for k in range(seg):
                bm.faces.new((prev[k], prev[(k + 1) % seg], ring[(k + 1) % seg], ring[k]))
        else:
            bm.faces.new(list(reversed(ring)))
        prev = ring
    bm.faces.new(prev)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return obj_from_bm(bm, "horn", m)


def curve_pts(p0, p1, p2, p3, n=9):
    p0, p1, p2, p3 = map(Vector, (p0, p1, p2, p3))
    return [p0 * (1 - t) ** 3 + p1 * 3 * t * (1 - t) ** 2 + p2 * 3 * t * t * (1 - t) + p3 * t ** 3 for t in [i / (n - 1) for i in range(n)]]


def ring(R, r, m, loc=(0, 0, 0), rot=(0, 0, 0), scale=(1, 1, 1), seg=20, sides=6, arc=1.0):
    bm = bmesh.new()
    n = seg if arc >= 1 else seg + 1
    rows = []
    for i in range(n):
        a = 2 * math.pi * arc * i / seg
        c = Vector((math.cos(a), math.sin(a), 0))
        rows.append([bm.verts.new(c * (R + r * math.cos(2 * math.pi * k / sides)) + Vector((0, 0, r * math.sin(2 * math.pi * k / sides)))) for k in range(sides)])
    for i in range(seg):
        a, b = rows[i], rows[(i + 1) % n]
        for k in range(sides):
            bm.faces.new((a[k], b[k], b[(k + 1) % sides], a[(k + 1) % sides]))
    if arc < 1:
        bm.faces.new(rows[0]); bm.faces.new(rows[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return xf(obj_from_bm(bm, "ring", m), loc, rot, scale)


def plate(outline, thick, m, loc=(0, 0, 0), rot=(0, 0, 0), bevel=.012, curve=0.0):
    """Extruded 2D outline in XZ (front faces -Y), optionally curved around Z."""
    bm = bmesh.new()
    f = bm.faces.new([bm.verts.new((x, 0, z)) for x, z in outline])
    r = bmesh.ops.extrude_face_region(bm, geom=[f])
    for v in [g for g in r["geom"] if isinstance(g, bmesh.types.BMVert)]:
        v.co.y += thick
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    if bevel:
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=bevel, segments=2, affect="EDGES")
    if curve:
        bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
        bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=2, use_grid_fill=True)
        for v in bm.verts:
            v.co.y += curve * v.co.x ** 2
    return xf(sharp(obj_from_bm(bm, "plate", m)), loc, rot)


def rough_up(o, amt=.02, freq=3.0, seed=0):
    for v in o.data.vertices:
        v.co += noise.noise_vector(v.co * freq + Vector((seed, seed * 2.3, 0))) * amt
    return o


def join(objs, name):
    objs = [o for o in objs if o]
    for o in bpy.context.selected_objects:
        o.select_set(False)
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    if len(objs) > 1:
        bpy.ops.object.join()
    o = bpy.context.view_layer.objects.active
    o.name = o.data.name = name
    return o


def bake_ao(o, dist=.35, lo=.25, samples=24):
    """Ambient occlusion baked to vertex colour (COLOR_0 multiplies base colour in glTF)."""
    me = o.data
    if "Col" not in me.color_attributes:
        me.color_attributes.new("Col", "BYTE_COLOR", "CORNER")
    me.color_attributes.active_color = me.color_attributes["Col"]
    me.color_attributes.render_color_index = me.color_attributes.find("Col")
    from mathutils.bvhtree import BVHTree
    bm = bmesh.new(); bm.from_mesh(me)
    tree = BVHTree.FromBMesh(bm); bm.free()
    rng = random.Random(1)
    dirs = []
    while len(dirs) < samples:
        d = Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-1, 1)))
        if .1 < d.length < 1:
            dirs.append(d.normalized())
    ao = []
    for v in me.vertices:
        n = v.normal; hit = 0.0
        for d in dirs:
            dd = d if d.dot(n) > 0 else -d
            loc, _, _, L = tree.ray_cast(v.co + n * .006, dd, dist)
            if loc is not None:
                hit += (1 - L / dist)
        ao.append(max(lo, 1 - 1.25 * hit / samples))
    data = me.color_attributes["Col"].data
    for l in me.loops:
        a = ao[l.vertex_index]
        data[l.index].color = (a, a, a, 1)
    return o


def box_uv(o, scale=.5):
    me = o.data
    uv = me.uv_layers.get("UVMap") or me.uv_layers.new(name="UVMap")
    for p in me.polygons:
        n = p.normal
        ax = max(range(3), key=lambda i: abs(n[i]))
        for li in p.loop_indices:
            c = me.vertices[me.loops[li].vertex_index].co
            uv.data[li].uv = ((c.y, c.z) if ax == 0 else (c.x, c.z) if ax == 1 else (c.x, c.y))
            uv.data[li].uv *= scale
    return o


def export(objs, path, anim=False):
    for o in bpy.context.scene.objects:
        o.select_set(o in objs)
    bpy.ops.export_scene.gltf(
        filepath=path, export_format="GLB", use_selection=True, export_yup=True,
        export_animations=anim, export_animation_mode="NLA_TRACKS" if anim else "ACTIONS",
        export_force_sampling=anim, export_vertex_color="ACTIVE", export_all_vertex_colors=False,
        export_skins=True, export_morph=False, export_apply=False, export_optimize_animation_size=True,
    )
    print("EXPORTED", path, os.path.getsize(path) // 1024, "KB")


def preview(path, target=(0, 0, 1), dist=5, az=-60, el=20, res=(900, 700), samples=48, light=1.0):
    s = bpy.context.scene
    for n in ("pcam", "pkey", "prim", "pfill"):
        if n in bpy.data.objects:
            bpy.data.objects.remove(bpy.data.objects[n])
    t = Vector(target); a, e = math.radians(az), math.radians(el)
    cam = bpy.data.objects.new("pcam", bpy.data.cameras.new("pcam")); s.collection.objects.link(cam)
    cam.location = t + Vector((math.cos(a) * math.cos(e), math.sin(a) * math.cos(e), math.sin(e))) * dist
    cam.rotation_euler = (t - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = 60
    s.camera = cam
    for n, loc, en, col, sz in (("pkey", (3, -4, 5), 420, (1, .82, .62), 1.5), ("prim", (-3, 4, 4), 500, (.45, .6, 1), 1.5), ("pfill", (-4, -3, 2), 90, (.8, .85, 1), 3)):
        L = bpy.data.lights.new(n, "AREA"); L.energy = en * light * (dist / 5) ** 2; L.color = col; L.size = sz
        lo = bpy.data.objects.new(n, L); s.collection.objects.link(lo)
        lo.location = t + Vector(loc) * dist / 5
        lo.rotation_euler = (t - lo.location).to_track_quat("-Z", "Y").to_euler()
    if not s.world:
        s.world = bpy.data.worlds.new("w")
    s.world.use_nodes = True
    s.world.node_tree.nodes["Background"].inputs[0].default_value = (.03, .03, .045, 1)
    s.render.resolution_x, s.render.resolution_y = res
    s.cycles.samples = samples
    s.cycles.use_denoising = True
    s.view_settings.view_transform = "AgX"
    s.render.filepath = path
    bpy.ops.render.render(write_still=True)
