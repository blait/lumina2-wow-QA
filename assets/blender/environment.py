"""Dungeon kit: high-poly -> baked tiling textures (floor, arena, wall), stone detail, and props.glb."""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
from lib import *
import numpy as np

RES = 1024


# ------------------------------------------------------------- baked tiling panels
def stone_mat(name, base, var=.35, crack=None):
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree; N = nt.nodes; L = nt.links; b = N["Principled BSDF"]
    geo = N.new("ShaderNodeNewGeometry"); info = N.new("ShaderNodeObjectInfo")
    n1 = N.new("ShaderNodeTexNoise"); n1.inputs["Scale"].default_value = 2.2; n1.inputs["Detail"].default_value = 10; n1.inputs["Roughness"].default_value = .68
    n2 = N.new("ShaderNodeTexNoise"); n2.inputs["Scale"].default_value = 22; n2.inputs["Detail"].default_value = 6
    for n in (n1, n2):
        L.new(geo.outputs["Position"], n.inputs["Vector"])
    r = N.new("ShaderNodeValToRGB"); r.color_ramp.elements[0].position = .3; r.color_ramp.elements[1].position = .72
    r.color_ramp.elements[0].color = (*[c * (1 - var) for c in base], 1); r.color_ramp.elements[1].color = (*[min(1, c * (1 + var)) for c in base], 1)
    L.new(n1.outputs["Fac"], r.inputs["Fac"])
    hsv = N.new("ShaderNodeHueSaturation"); mth = N.new("ShaderNodeMapRange")
    mth.inputs["To Min"].default_value = .62; mth.inputs["To Max"].default_value = 1.3
    L.new(info.outputs["Random"], mth.inputs["Value"]); L.new(mth.outputs["Result"], hsv.inputs["Value"]); L.new(r.outputs["Color"], hsv.inputs["Color"])
    L.new(hsv.outputs["Color"], b.inputs["Base Color"])
    bmp = N.new("ShaderNodeBump"); bmp.inputs["Strength"].default_value = .55; bmp.inputs["Distance"].default_value = .02
    L.new(n2.outputs["Fac"], bmp.inputs["Height"]); L.new(bmp.outputs["Normal"], b.inputs["Normal"])
    b.inputs["Roughness"].default_value = .85
    return m


def slab(x0, y0, x1, y1, h, m, seed, gap=.028):
    w, d = x1 - x0 - gap, y1 - y0 - gap
    bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1)
    for v in bm.verts:
        v.co = Vector((v.co.x * w, v.co.y * d, v.co.z * .3))
    bmesh.ops.bevel(bm, geom=bm.edges[:], offset=.03, segments=2, affect="EDGES")
    bmesh.ops.subdivide_edges(bm, edges=[e for e in bm.edges if e.calc_length() > .15], cuts=9, use_grid_fill=True)
    tilt = Vector((random.uniform(-.018, .018), random.uniform(-.018, .018)))
    for v in bm.verts:
        p = v.co + Vector((seed * 3.7, seed * 1.3, 0))
        edge = min(w / 2 - abs(v.co.x), d / 2 - abs(v.co.y))
        v.co.z += noise.fractal(p * 2.2, 1, 2, 4) * .03 + v.co.x * tilt.x + v.co.y * tilt.y
        if edge < .09:
            v.co.z -= max(0, noise.noise(p * 5)) * .09 * (1 - edge / .09)
            v.co.x -= math.copysign(max(0, noise.noise(p * 6 + Vector((9, 0, 0)))) * .04, v.co.x)
            v.co.y -= math.copysign(max(0, noise.noise(p * 6 + Vector((0, 9, 0)))) * .04, v.co.y)
    return xf(obj_from_bm(bm, "slab", m), ((x0 + x1) / 2, (y0 + y1) / 2, h - .15))


def split(x0, y0, x1, y1, mn, out):
    w, d = x1 - x0, y1 - y0
    if (w > mn * 1.7 or d > mn * 1.7) and (max(w, d) > mn * 2.2 or random.random() < .75):
        t = random.uniform(.38, .62)
        if w > d:
            split(x0, y0, x0 + w * t, y1, mn, out); split(x0 + w * t, y0, x1, y1, mn, out)
        else:
            split(x0, y0, x1, y0 + d * t, mn, out); split(x0, y0 + d * t, x1, y1, mn, out)
    else:
        out.append((x0, y0, x1, y1))


def bake_panel(name, build, bg):
    random.seed(11); s = reset()
    his = build()
    grout = stone_mat("grout", bg, .4)
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=120, y_subdivisions=120, size=4.6); g = bpy.context.object
    for v in g.data.vertices:
        v.co.z = -.055 + noise.fractal(v.co * 5, 1, 2, 4) * .02
    g.data.materials.append(grout); his.append(g)
    bpy.ops.mesh.primitive_plane_add(size=4); lo = bpy.context.object; lo.location.z = .0
    m = bpy.data.materials.new("bake"); m.use_nodes = True; lo.data.materials.append(m)
    tn = m.node_tree.nodes.new("ShaderNodeTexImage"); m.node_tree.nodes.active = tn
    s.render.bake.use_selected_to_active = True; s.render.bake.cage_extrusion = .3; s.render.bake.max_ray_distance = .8; s.render.bake.margin = 0
    for o in his: o.select_set(True)
    lo.select_set(True); bpy.context.view_layer.objects.active = lo
    out = {}
    for kind, smp in (("DIFFUSE", 8), ("NORMAL", 8), ("AO", 96)):
        img = bpy.data.images.new(f"{name}_{kind}", RES, RES, float_buffer=True); 
        img.colorspace_settings.name = "Non-Color"
        tn.image = img; s.cycles.samples = smp
        kw = dict(pass_filter={"COLOR"}) if kind == "DIFFUSE" else {}
        bpy.ops.object.bake(type=kind, **kw)
        a = np.empty(RES * RES * 4, dtype=np.float32); img.pixels.foreach_get(a); out[kind] = a.reshape(RES, RES, 4)[..., :3]
    ao = np.clip(out["AO"], 0, 1) ** 1.35
    save(f"{name}_c", np.clip(out["DIFFUSE"] * ao, 0, 1), srgb=True); save(f"{name}_n", out["NORMAL"])


def save(name, a, srgb=False):
    a = np.clip(a, 0, 1)
    if srgb:
        a = np.where(a <= .0031308, a * 12.92, 1.055 * np.power(np.maximum(a, 1e-6), 1 / 2.4) - .055)
    h, w = a.shape[:2]
    img = bpy.data.images.new(name, w, h); img.colorspace_settings.name = "sRGB"
    px = np.ones((h, w, 4), np.float32); px[..., :3] = a
    img.pixels.foreach_set(px.ravel()); img.filepath_raw = os.path.join(TEX, name + ".jpg"); img.file_format = "JPEG"
    bpy.context.scene.render.image_settings.quality = 90
    img.save(); print("TEX", name)


def floor():
    m = stone_mat("fl", (.2, .185, .175)); r = []
    split(-2, -2, 2, 2, .78, r)
    return [slab(*q, random.uniform(-.018, .018), m, i) for i, q in enumerate(r)]


def arena():
    m = stone_mat("ar", (.115, .085, .085)); r = []
    split(-2, -2, 2, 2, 1.1, r)
    return [slab(*q, random.uniform(-.012, .012), m, i + 40) for i, q in enumerate(r)]


def wall():
    m = stone_mat("wl", (.17, .16, .165)); o = []; n = 7; hh = 4 / n
    for j in range(n):
        k = 4; off = .5 if j % 2 else 0; y = -2 + j * hh
        for i in range(-1, k + 1):
            x = -2 + (i + off) * (4 / k)
            seed = (i % k) + j * 10
            random.seed(seed); o.append(slab(x, y, x + 4 / k, y + hh, random.uniform(-.03, .03), m, seed, .035))
    return o


def detail():
    """Periodic rock surface (spectral noise) for props."""
    n = 512; rng = np.random.default_rng(3); f = np.fft.fftfreq(n) * n; k = np.hypot(*np.meshgrid(f, f)); k[0, 0] = 1
    def field(beta, lo):
        amp = np.where(k < lo, 0, k ** -beta); z = np.fft.ifft2(amp * np.exp(2j * np.pi * rng.random((n, n)))).real
        return (z - z.min()) / (z.max() - z.min())
    h = field(1.7, 3); c = field(1.35, 2); gx = np.roll(h, 1, 1) - np.roll(h, -1, 1); gy = np.roll(h, 1, 0) - np.roll(h, -1, 0)
    nm = np.dstack([gx * 9, gy * 9, np.ones_like(h)]); nm /= np.linalg.norm(nm, axis=2, keepdims=True)
    save("rock_n", nm * .5 + .5); v = .5 + .5 * c + .25 * (h - .5); save("rock_c", np.dstack([v, v * .985, v * .96]))


# ------------------------------------------------------------- props
def props():
    random.seed(5); reset()
    st = mat("p_stone", (.3, .285, .27), 0, .88); dk = mat("p_darkstone", (.13, .12, .125), 0, .85); iron = mat("p_iron", (.09, .09, .1), .9, .5); wood = mat("p_wood", (.17, .095, .05), 0, .82)
    gold = mat("p_gold", (.95, .62, .2), 1, .28); bone = mat("p_bone", (.62, .55, .42), 0, .8); red = mat("p_red", (.4, .02, .03), 0, .85); wax = mat("p_wax", (.8, .7, .5), 0, .5)
    fire = mat("p_fire", (1, .5, .1), 0, .5, (1, .42, .08), 9); steel = mat("p_steel", (.55, .57, .62), .95, .3); leather = mat("p_leather", (.2, .1, .05), 0, .7)
    hp = mat("p_hp", (.8, .02, .02), 0, .12, (1, .03, .02), 1.6); mp = mat("p_mp", (.03, .12, .9), 0, .12, (.05, .2, 1), 1.8); glass = mat("p_glass", (.7, .75, .8), .1, .1); rune = mat("p_rune", (.2, .8, 1), 0, .4, (.15, .7, 1), 7); lava = mat("p_lava", (1, .3, .05), 0, .4, (1, .24, .03), 8)
    out = []
    def done(name, *o, uv=.6, ao=.5):
        j = join(list(o), name); box_uv(j, uv); bake_ao(j, ao); out.append(j)
    R = lambda o, a=.02, f=3, s=0: rough_up(o, a, f, s)
    # column
    done("pillar", box((1.15, 1.15, .28), st, (0, 0, .14), bevel=.05), box((.96, .96, .2), st, (0, 0, .36), bevel=.05), lathe([(.42, .44), (.36, .56), (.345, 1.2), (.335, 3), (.36, 3.3), (.44, 3.42)], st, 12, angle=25),
         ring(.37, .05, st, (0, 0, .6)), ring(.36, .045, st, (0, 0, 3.24)), box((.98, .98, .22), st, (0, 0, 3.52), bevel=.05), box((1.16, 1.16, .2), st, (0, 0, 3.72), bevel=.05), ring(.35, .02, gold, (0, 0, 2.95)), ring(.355, .02, gold, (0, 0, .85)))
    done("pillar_broken", box((1.15, 1.15, .28), st, (0, 0, .14), bevel=.05), box((.96, .96, .2), st, (0, 0, .36), bevel=.05), R(lathe([(.42, .44), (.36, .56), (.345, 1.2), (.34, 1.45), (.2, 1.62), (0, 1.5)], st, 14, angle=25), .06, 3), ring(.37, .05, st, (0, 0, .6)),
         R(lathe([(.33, 0), (.34, 1), (.2, 1.12), (0, 1.05)], st, 14, (.9, .3, .32), (90, 0, 35)), .05, 3, 2), *[R(box((.25, .22, .2), st, (random.uniform(-.9, 1), random.uniform(-.9, .9), .1), (random.uniform(0, 40), 0, random.uniform(0, 90)), bevel=.05), .03, 4, i) for i in range(6)])
    # light sources
    done("torch", box((.18, .05, .34), iron, (0, .02, 0), bevel=.02), limb((0, .02, -.06), (0, -.24, .1), .024, .024, iron), limb((0, -.26, -.12), (0, -.26, .34), .03, .05, wood), lathe([(.05, 0), (.1, .08), (.115, .16), (.09, .15), (0, .06)], iron, 10, (0, -.26, .3)), R(ball(.075, fire, (0, -.26, .44), (1, 1, 1.3), sub=2), .02, 9))
    done("brazier", *[limb((math.cos(a) * .34, math.sin(a) * .34, 0), (math.cos(a) * .2, math.sin(a) * .2, .85), .032, .026, iron) for a in (0.5, 2.6, 4.7)], lathe([(.1, .78), (.3, .85), (.42, 1.02), (.46, 1.12), (.41, 1.11), (.28, .95), (0, .92)], iron, 16), ring(.45, .03, gold, (0, 0, 1.11)), ring(.24, .02, iron, (0, 0, .5)),
         *[R(ball(.12, fire, (random.uniform(-.2, .2), random.uniform(-.2, .2), 1.08), (1, 1, .7), sub=2), .04, 7, i) for i in range(6)])
    done("candles", *[x for i in range(6) for x in (lambda px, py, h: (lathe([(.05, 0), (.045, h), (.03, h + .01), (0, h - .01)], wax, 9, (px, py, 0)), ball(.022, fire, (px, py, h + .05), (1, 1, 1.9), sub=1)))(random.uniform(-.26, .26), random.uniform(-.2, .2), random.uniform(.12, .42))], R(lathe([(.36, 0), (.3, .03), (0, .035)], wax, 14), .02, 6))
    # graves
    done("grave", R(plate([(-.34, 0), (.34, 0), (.34, .8), (.24, 1.02), (0, 1.14), (-.24, 1.02), (-.34, .8)], .17, st, (0, -.08, .05), (-5, 3, 0), bevel=.03), .015, 4), box((.9, .4, .16), st, (0, 0, .06), (0, 0, 2), bevel=.04), box((.07, .03, .42), dk, (0, -.1, .68), (-5, 0, 0), bevel=.008), box((.26, .03, .07), dk, (0, -.105, .76), (-5, 0, 0), bevel=.008), R(box((.8, 1.5, .1), dk, (0, -1, .03), bevel=.05), .04, 3))
    sar = [box((1.2, 2.5, .22), st, (0, 0, .11), bevel=.04), box((1, 2.25, .62), st, (0, 0, .5), bevel=.04), box((1.16, 2.42, .16), dk, (.0, .0, .88), (0, 0, 3), bevel=.045), box((.7, 1.9, .1), st, (0, 0, 1), (0, 0, 3), bevel=.045), ball(.15, st, (-.03, .72, 1.08), (1, 1.1, .7), sub=2), box((.42, .75, .14), st, (0, .2, 1.07), (0, 0, 3), bevel=.06), box((.09, 1.2, .05), steel, (0, -.15, 1.17), (0, 0, 3), bevel=.015), box((.34, .07, .05), gold, (-.01, .2, 1.17), (0, 0, 3), bevel=.015)]
    for y in (-.8, -.27, .27, .8):
        for x in (-1, 1): sar.append(box((.05, .34, .4), dk, (x * .505, y, .5), bevel=.02))
    done("sarcophagus", *sar)
    # containers
    def barrel():
        o = [lathe([(.27, 0), (.33, .2), (.35, .43), (.33, .66), (.27, .86), (.24, .86), (.24, .82), (0, .82)], wood, 14, angle=20)]
        return o + [ring(r, .018, iron, (0, 0, z), seg=14) for r, z in ((.3, .1), (.345, .32), (.345, .54), (.3, .76))]
    done("barrel", *barrel())
    c = [box((.8, .8, .76), wood, (0, 0, .4), bevel=.015)]
    for sx in (-1, 1):
        for sy in (-1, 1): c.append(box((.11, .11, .82), wood, (sx * .38, sy * .38, .41), bevel=.015))
        for z in (.05, .77): c += [box((.86, .1, .1), wood, (0, sx * .385, z), bevel=.015), box((.1, .86, .1), wood, (sx * .385, 0, z), bevel=.015)]
        c.append(box((.9, .04, .1), wood, (0, sx * .41, .41), (0, 42, 0), bevel=.01))
    done("crate", *c)
    done("urn", lathe([(.12, 0), (.16, .03), (.13, .08), (.25, .3), (.27, .42), (.2, .58), (.11, .66), (.15, .73), (.12, .73), (.08, .66), (0, .6)], dk, 16), ring(.262, .012, gold, (0, 0, .42)))
    done("chest_base", box((1, .64, .42), wood, (0, 0, .25), bevel=.02), *[box((.09, .68, .46), iron, (x, 0, .25), bevel=.015) for x in (-.42, 0, .42)], box((1.04, .68, .06), gold, (0, 0, .46), bevel=.015), box((.96, .56, .02), gold, (0, 0, .475), bevel=.004), *[ball(.05, gold, (random.uniform(-.4, .4), random.uniform(-.2, .2), .49), (1, 1, .4), sub=1) for _ in range(26)])
    lid = lathe([(.32, -.5), (.32, .5)], wood, 20, rot=(0, 90, 0)); bm = bmesh.new(); bm.from_mesh(lid.data); bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=(0, 0, 0), plane_no=(0, 0, -1), clear_outer=True); bmesh.ops.holes_fill(bm, edges=bm.edges[:]); bm.to_mesh(lid.data); bm.free()
    bands = [ring(.325, .022, iron, (x, 0, 0), (0, 90, 0), seg=24, arc=.5) for x in (-.42, 0, .42)]
    for b in bands: xf(b, rot=(0, 0, 0))
    for b in bands:
        if sum(v.co.z for v in b.data.vertices) < 0: xf(b, rot=(180, 0, 0))
    lo = [lid, *bands, box((.16, .05, .2), gold, (0, -.33, .02), bevel=.02)]
    for o in lo: xf(o, (0, -.32, 0))   # hinge at origin
    done("chest_lid", *lo)
    # altar shrine with rune
    done("shrine", lathe([(1.0, 0), (1.0, .14), (.86, .16), (.86, .3), (.7, .32), (0, .32)], st, 8, angle=20), lathe([(.42, .3), (.3, .45), (.26, .95), (.42, 1.1), (.55, 1.16), (.55, 1.25), (.44, 1.25), (.38, 1.17), (0, 1.14)], st, 12, angle=25), ring(.5, .025, gold, (0, 0, 1.24)), lathe([(.43, 1.2), (0, 1.2)], rune, 16), ring(.78, .02, rune, (0, 0, .33)), *[box((.09, .02, .2), rune, (math.cos(a) * .285, math.sin(a) * .285, .7), (0, 0, math.degrees(a) + 90), bevel=.004) for a in (0, 1.57, 3.14, 4.71)])
    # portcullis gate 4m wide
    g = [limb((x, 0, .1), (x, 0, 3.1), .055, .055, iron, 8) for x in [-1.75 + i * .5 for i in range(8)]] + [cone(.075, .24, iron, (x, 0, .14), (180, 0, 0)) for x in [-1.75 + i * .5 for i in range(8)]] + [box((3.9, .12, .12), iron, (0, 0, z), bevel=.02) for z in (.6, 1.4, 2.2, 3)]
    g += [ball(.075, gold, (-1.75 + i * .5, -.06, z), (1, .6, 1), sub=2) for i in range(8) for z in (.6, 1.4, 2.2)] + [lathe([(.42, 0), (.42, .05), (0, .06)], iron, 20, (0, -.03, 1.8), (90, 0, 0)), ring(.4, .035, gold, (0, -.09, 1.8), (90, 0, 0)), ball(.13, lava, (0, -.1, 1.8), (1, .5, 1.4))]
    done("gate", *g)
    done("gate_arch", *[box((.75, 1.2, 3.5), st, (x * 2.4, 0, 1.75), bevel=.06) for x in (-1, 1)], *[box((.9, 1.35, .3), dk, (x * 2.4, 0, z), bevel=.05) for x in (-1, 1) for z in (.15, 3.4)], box((5.9, 1.25, .6), st, (0, 0, 3.85), bevel=.07), box((1.1, 1.4, .8), dk, (0, 0, 3.9), bevel=.08), *[cone(.12, .7, iron, (x, 0, 4.1)) for x in (-2.4, -1.4, 1.4, 2.4)], ball(.2, lava, (0, -.68, 3.9), (1, .5, 1.3)))
    # statue: hooded knight leaning on a sword
    done("statue", box((1.2, 1.2, .3), dk, (0, 0, .15), bevel=.05), box((.95, .95, .5), st, (0, 0, .52), bevel=.05), *[R(o, .012, 5) for o in (lathe([(.42, .75), (.38, 1.1), (.27, 1.7), (.33, 2.15), (.2, 2.42), (0, 2.46)], st, 16, scale=(1, .8, 1)), ball(.17, st, (0, -.02, 2.58), (.95, 1.1, 1.2)), lathe([(.24, 2.35), (.23, 2.6), (.15, 2.8), (0, 2.88)], st, 14, scale=(1, 1.1, 1)), limb((.32, 0, 2.2), (.36, -.16, 1.8), .11, .09, st), limb((.36, -.16, 1.8), (.06, -.42, 1.82), .09, .07, st), limb((-.32, 0, 2.2), (-.36, -.16, 1.8), .11, .09, st), limb((-.36, -.16, 1.8), (-.06, -.42, 1.82), .09, .07, st))], box((.13, .04, 1), st, (0, -.44, 1.25), bevel=.015), box((.42, .07, .08), st, (0, -.44, 1.74), bevel=.02), ball(.055, st, (0, -.44, 1.96), sub=2), *[ball(.026, rune, (x * .06, -.2, 2.6), sub=1) for x in (-1, 1)])
    done("bones", *[limb((a := Vector((random.uniform(-.4, .4), random.uniform(-.4, .4), .035))), a + Vector((random.uniform(-.35, .35), random.uniform(-.35, .35), .02)), .022, .02, bone, 8, knob=.013) for _ in range(9)], ball(.12, bone, (.1, .08, .11), (.9, 1.15, 1)), box((.09, .07, .05), bone, (.1, -.05, .05), bevel=.015), *[ball(.03, dk, (.1 + x * .045, -.045, .12), sub=2) for x in (-1, 1)], *[ring(.13, .012, bone, (-.2, .1 + i * .06, .02), (90, 0, 0), seg=14, sides=5, arc=.5) for i in range(4)])
    done("rubble", *[R(ball(random.uniform(.08, .28), st if i % 3 else dk, (random.gauss(0, .38), random.gauss(0, .38), .06), (1, random.uniform(.7, 1.2), .7), (0, 0, random.uniform(0, 90)), 2), .09, 4, i) for i in range(13)])
    b = [limb((-.62, 0, 2.7), (.62, 0, 2.7), .03, .03, iron), *[ball(.05, gold, (x * .64, 0, 2.7), sub=2) for x in (-1, 1)], plate([(-.5, 2.68), (.5, 2.68), (.5, 1.1), (.25, .82), (0, 1.02), (-.25, .82), (-.5, 1.1)], .02, red, (0, -.03, 0), bevel=.004)]
    b += [ring(.22, .022, gold, (0, -.05, 2), (90, 0, 0)), plate([(0, 2.35), (.07, 2), (0, 1.5), (-.07, 2)], .014, gold, (0, -.06, 0), bevel=.003)] + [box((.02, .012, 1.5), gold, (x * .46, -.035, 1.9), bevel=.002) for x in (-1, 1)]
    done("banner", *b)
    # items (dropped loot), roughly 0.8 m so they read from the camera
    done("it_weapon", *[xf(o, rot=(0, 90, 0)) for o in (plate([(-.05, 0), (.05, 0), (.045, .75), (0, .92), (-.045, .75)], .024, steel, bevel=.008), box((.3, .06, .05), gold, (0, .01, 0), bevel=.012), limb((0, .01, -.2), (0, .01, 0), .022, .022, leather), ball(.035, gold, (0, .01, -.23), sub=2))])
    done("it_armor", lathe([(.0, 0), (.2, .02), (.24, .2), (.27, .4), (.2, .52), (.1, .55), (.0, .54)], steel, 18, scale=(1.1, .7, 1)), *[ball(.14, steel, (x * .29, 0, .44), (1, 1, .75)) for x in (-1, 1)], plate([(-.02, .08), (.02, .08), (.025, .44), (-.025, .44)], .02, gold, (0, -.19, 0), curve=0), ring(.19, .02, gold, (0, 0, .03), scale=(1.1, .7, 1)))
    done("it_helm", lathe([(.17, 0), (.19, .1), (.18, .22), (.1, .33), (0, .36)], steel, 18), box((.24, .05, .035), dk, (0, -.17, .13), bevel=.01), box((.03, .4, .06), gold, (0, 0, .33), bevel=.01), *[horn(curve_pts((x * .16, 0, .2), (x * .32, 0, .2), (x * .36, 0, .34), (x * .28, 0, .48)), .045, bone) for x in (-1, 1)])
    done("it_ring", ring(.15, .032, gold, (0, 0, .2), (90, 0, 0), seg=26, sides=8), ball(.07, rune, (0, 0, .37), (1, 1, .8), sub=1))
    for nm, liq in (("it_hp", hp), ("it_mp", mp)):
        done(nm, lathe([(0, 0), (.13, .01), (.17, .1), (.17, .18), (.1, .28), (.055, .32), (0, .32)], liq, 16), lathe([(.056, .31), (.056, .4), (.075, .41), (.075, .44), (0, .44)], glass, 12), lathe([(.05, .43), (.045, .5), (0, .5)], leather, 10), ring(.06, .012, gold, (0, 0, .325)))
    done("it_gold", *[lathe([(.055, 0), (.055, .018), (0, .02)], gold, 12, (random.gauss(0, .1), random.gauss(0, .1), max(0, .09 - i * .003)), (random.uniform(-35, 35), random.uniform(-35, 35), 0)) for i in range(26)])
    done("arrow", limb((0, .4, 0), (0, -.35, 0), .012, .012, wood, 6), cone(.035, .12, steel, (0, -.35, 0), (90, 0, 0), 6), *[plate([(0, 0), (.05, .02), (.05, .16), (0, .14)], .004, red, (0, .4, 0), (90, 0, a), bevel=0) for a in ()])
    export(out, os.path.join(MODELS, "props.glb"))
    print("PROPS", len(out), "TRIS", sum(sum(len(p.vertices) - 2 for p in o.data.polygons) for o in out))
    for i, o in enumerate(out):
        o.location = ((i % 8) * 3 - 10, (i // 8) * -3.4, 0)
    preview(os.path.join(PREVIEW, "props.png"), (.6, -4.5, .8), 27, az=-90, el=38, res=(1500, 800), samples=48, light=2.2)


if "props" not in sys.argv:
    for n, b, bg in (("floor", floor, (.045, .04, .036)), ("arena", arena, (.03, .014, .012)), ("wall", wall, (.04, .038, .04))):
        bake_panel(n, b, bg)
    detail()
props()
