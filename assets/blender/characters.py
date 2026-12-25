"""Rigged + animated characters: hero, skeleton warrior, skeleton archer, ghoul, boss, merchant.

Every part is rigidly bound to one bone (plate armour and bare bones deform that way),
and every humanoid shares one rig + one clip library.   blender -b -P characters.py [-- only=hero]
"""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
from lib import *

ONLY = next((a.split("=")[1].split(",") for a in sys.argv if a.startswith("only=")), None)

# ---------------------------------------------------------------- rig
J = {  # joint -> (head, tail, parent); character faces -Y, L is +X
    "root": ((0, 0, 0), (0, 0, .2), None),
    "hips": ((0, 0, .98), (0, 0, 1.12), "root"),
    "spine": ((0, 0, 1.12), (0, 0, 1.3), "hips"),
    "chest": ((0, 0, 1.3), (0, 0, 1.56), "spine"),
    "head": ((0, 0, 1.6), (0, 0, 1.86), "chest"),
    "cape": ((0, .16, 1.5), (0, .2, .95), "chest"),
    "cape2": ((0, .2, .95), (0, .24, .4), "cape"),
}
for s, x in (("L", 1), ("R", -1)):
    J.update({
        f"uparm.{s}": ((x * .25, 0, 1.5), (x * .31, 0, 1.21), "chest"),
        f"loarm.{s}": ((x * .31, 0, 1.21), (x * .34, -.02, .94), f"uparm.{s}"),
        f"hand.{s}": ((x * .34, -.02, .94), (x * .35, -.03, .82), f"loarm.{s}"),
        f"thigh.{s}": ((x * .115, 0, .96), (x * .13, -.01, .52), "hips"),
        f"shin.{s}": ((x * .13, -.01, .52), (x * .135, .02, .1), f"thigh.{s}"),
        f"foot.{s}": ((x * .135, .02, .1), (x * .14, -.17, .03), f"shin.{s}"),
    })
ORDER = list(J)


def P(b, t=0):
    h, tl = Vector(J[b][0]), Vector(J[b][1])
    return h.lerp(tl, t)


def make_rig(name):
    a = bpy.data.armatures.new(name + "_rig"); o = bpy.data.objects.new(name + "_rig", a)
    bpy.context.collection.objects.link(o)
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.mode_set(mode="EDIT")
    for b in ORDER:
        e = a.edit_bones.new(b); e.head, e.tail = J[b][0], J[b][1]
        if J[b][2]:
            e.parent = a.edit_bones[J[b][2]]
    bpy.ops.object.mode_set(mode="OBJECT")
    for pb in o.pose.bones:
        pb.rotation_mode = "QUATERNION"
    return o


class Body:
    def __init__(self):
        self.parts = []

    def add(self, bone, *objs):
        for o in objs:
            g = o.vertex_groups.new(name=bone)
            g.add(list(range(len(o.data.vertices))), 1.0, "REPLACE")
            self.parts.append(o)

    def sym(self, bone, fn):
        """fn(x_sign, side) -> object(s) for both sides."""
        for s, x in (("L", 1), ("R", -1)):
            r = fn(x, s)
            self.add(f"{bone}.{s}", *(r if isinstance(r, (list, tuple)) else [r]))


# ---------------------------------------------------------------- clips (degrees, armature axes)
# arms/legs: -x swings forward; elbows: -x flexes; knees: +x flexes; spine: +x leans forward.
def pose(**k):
    return {b.replace("_", "."): v for b, v in k.items()}


GUARD = pose(spine=(6, 0, -8), chest=(4, 0, -10), head=(-6, 0, 16), uparm_R=(-22, 12, 0), loarm_R=(-58, 0, 0), hand_R=(-20, 0, 0),
             uparm_L=(-30, -14, 0), loarm_L=(-70, 0, 22), thigh_L=(-16, -4, 0), shin_L=(20, 0, 0), thigh_R=(12, 6, 0), shin_R=(16, 0, 0), foot_R=(-10, 0, 0), foot_L=(-2, 0, 0), _hips=(0, 0, -.03))


def mix(base, **k):
    d = dict(base); d.update(pose(**{a: b for a, b in k.items() if a != "_hips"}))
    if "_hips" in k:
        d["_hips"] = k["_hips"]
    d[".hips"] = k.get("_hips", base.get(".hips", (0, 0, 0)))
    return d


def runpose(ph, amp=1.0, lean=16):
    s = math.sin(ph); c = math.cos(ph)
    leg = lambda s, c: ((-s * 46 + 4) * amp, 0, 0)
    knee = lambda s, c: ((38 + 50 * max(0, c) - 26 * max(0, s)) * amp, 0, 0)
    return mix({}, spine=(lean * .6, 0, s * 8), chest=(lean * .4, 0, s * 10), head=(-lean * .7, 0, -s * 14),
               thigh_L=leg(s, c), shin_L=knee(s, c), foot_L=(-12 + 18 * s, 0, 0), thigh_R=leg(-s, -c), shin_R=knee(-s, -c), foot_R=(-12 - 18 * s, 0, 0),
               uparm_L=((s * 44 - 6) * amp, -10, 0), loarm_L=(-74, 0, 14), uparm_R=((-s * 34 - 8) * amp, 12, 0), loarm_R=(-66, 0, -6), hand_R=(-14, 0, 0),
               cape=(26 + 6 * abs(s), 0, s * 6), cape2=(16 + 8 * c, 0, 0), _hips=(0, 0, -.04 + .05 * abs(c)))


CLIPS = {  # name: [(frame, pose)], 30 fps
    "idle": [(0, GUARD), (24, mix(GUARD, chest=(7, 0, -10), uparm_R=(-19, 13, 0), uparm_L=(-27, -15, 0), cape=(3, 0, 1), cape2=(4, 0, 0), _hips=(0, 0, -.045))), (48, GUARD)],
    "run": [(i * 2.5, runpose(2 * math.pi * i / 8)) for i in range(9)],
    "attack1": [(0, GUARD),
                (5, mix(GUARD, spine=(-4, 0, -26), chest=(-8, 0, -34), head=(4, 0, 46), uparm_R=(-150, 34, 0), loarm_R=(-70, 0, 0), hand_R=(26, 0, 0), uparm_L=(-40, -20, 0), _hips=(0, .04, .0))),
                (9, mix(GUARD, spine=(18, 0, 22), chest=(16, 0, 34), head=(-18, 0, -40), uparm_R=(-62, -30, 0), loarm_R=(-14, 0, 0), hand_R=(-46, 0, 0), uparm_L=(22, -26, 0), thigh_L=(-42, 0, 0), shin_L=(40, 0, 0), thigh_R=(30, 0, 0), shin_R=(14, 0, 0), cape=(20, 0, 14), _hips=(0, -.16, -.1))),
                (12, mix(GUARD, spine=(22, 0, 30), chest=(18, 0, 38), head=(-20, 0, -50), uparm_R=(-22, -44, 0), loarm_R=(-20, 0, 0), hand_R=(-50, 0, 0), uparm_L=(26, -26, 0), thigh_L=(-42, 0, 0), shin_L=(42, 0, 0), thigh_R=(30, 0, 0), shin_R=(16, 0, 0), _hips=(0, -.17, -.11))),
                (20, GUARD)],
    "attack2": [(0, GUARD),
                (5, mix(GUARD, spine=(4, 0, 34), chest=(4, 0, 44), head=(-4, 0, -60), uparm_R=(-70, -52, 0), loarm_R=(-86, 0, 0), hand_R=(-30, 0, 0), _hips=(0, .03, -.03))),
                (9, mix(GUARD, spine=(12, 0, -26), chest=(8, 0, -44), head=(-12, 0, 56), uparm_R=(-78, 56, 0), loarm_R=(-10, 0, 0), hand_R=(-60, 0, 0), uparm_L=(16, -34, 0), thigh_R=(-36, 0, 0), shin_R=(38, 0, 0), thigh_L=(26, 0, 0), cape=(18, 0, -16), _hips=(0, -.15, -.09))),
                (12, mix(GUARD, spine=(12, 0, -34), chest=(8, 0, -50), head=(-12, 0, 64), uparm_R=(-60, 78, 0), loarm_R=(-16, 0, 0), hand_R=(-60, 0, 0), uparm_L=(16, -34, 0), thigh_R=(-36, 0, 0), shin_R=(38, 0, 0), thigh_L=(26, 0, 0), _hips=(0, -.15, -.09))),
                (20, GUARD)],
    "spin": [(0, mix(GUARD, uparm_R=(-84, 62, 0), loarm_R=(-6, 0, 0), hand_R=(-70, 0, 0), uparm_L=(-60, -70, 0), loarm_L=(-20, 0, 0), spine=(14, 0, 0), chest=(6, 0, -20), head=(-14, 0, 14), thigh_L=(-30, -14, 0), shin_L=(44, 0, 0), thigh_R=(8, 18, 0), shin_R=(30, 0, 0), cape=(60, 0, 0), cape2=(20, 0, 0), _hips=(0, 0, -.1))),
             (10, mix(GUARD, uparm_R=(-84, 66, 0), loarm_R=(-6, 0, 0), hand_R=(-70, 0, 0), uparm_L=(-66, -70, 0), loarm_L=(-20, 0, 0), spine=(18, 0, 0), chest=(6, 0, -14), head=(-16, 0, 10), thigh_L=(-10, -18, 0), shin_L=(36, 0, 0), thigh_R=(-14, 14, 0), shin_R=(42, 0, 0), cape=(66, 0, 0), cape2=(26, 0, 0), _hips=(0, 0, -.12)))],
    "slam": [(0, GUARD),
             (7, mix(GUARD, spine=(-14, 0, 0), chest=(-20, 0, 0), head=(16, 0, 0), uparm_R=(-172, 14, 0), loarm_R=(-50, 0, 0), hand_R=(30, 0, 0), uparm_L=(-172, -14, 0), loarm_L=(-50, 0, 0), thigh_L=(-60, 0, 0), shin_L=(90, 0, 0), thigh_R=(-20, 0, 0), shin_R=(80, 0, 0), cape=(-10, 0, 0), _hips=(0, 0, .3))),
             (12, mix(GUARD, spine=(40, 0, 0), chest=(30, 0, 0), head=(-40, 0, 0), uparm_R=(-64, -14, 0), loarm_R=(-10, 0, 0), hand_R=(-50, 0, 0), uparm_L=(-64, 14, 0), loarm_L=(-10, 0, 0), thigh_L=(-76, 0, 0), shin_L=(86, 0, 0), thigh_R=(10, 0, 0), shin_R=(76, 0, 0), cape=(50, 0, 0), _hips=(0, -.1, -.34))),
             (18, mix(GUARD, spine=(40, 0, 0), chest=(28, 0, 0), head=(-36, 0, 0), uparm_R=(-60, -14, 0), loarm_R=(-12, 0, 0), hand_R=(-50, 0, 0), uparm_L=(-60, 14, 0), loarm_L=(-12, 0, 0), thigh_L=(-76, 0, 0), shin_L=(86, 0, 0), thigh_R=(10, 0, 0), shin_R=(76, 0, 0), _hips=(0, -.1, -.34))),
             (28, GUARD)],
    "cast": [(0, GUARD),
             (6, mix(GUARD, spine=(-6, 0, 20), chest=(-6, 0, 24), head=(4, 0, -30), uparm_L=(-60, -40, 0), loarm_L=(-100, 0, 0), uparm_R=(10, 20, 0))),
             (10, mix(GUARD, spine=(14, 0, -20), chest=(10, 0, -26), head=(-14, 0, 36), uparm_L=(-92, 10, 0), loarm_L=(-6, 0, 0), hand_L=(50, 0, 0), uparm_R=(26, 26, 0), thigh_L=(-34, 0, 0), shin_L=(34, 0, 0), cape=(24, 0, 0), _hips=(0, -.1, -.06))),
             (20, GUARD)],
    "shoot": [(0, GUARD),
              (8, mix(GUARD, spine=(0, 0, -30), chest=(0, 0, -36), head=(0, 0, 60), uparm_L=(-88, 34, 0), loarm_L=(-4, 0, 0), uparm_R=(-84, 60, 0), loarm_R=(-130, 0, 0))),
              (16, mix(GUARD, spine=(-2, 0, -30), chest=(-2, 0, -36), head=(2, 0, 60), uparm_L=(-90, 34, 0), loarm_L=(-2, 0, 0), uparm_R=(-84, 78, 0), loarm_R=(-140, 0, 0))),
              (18, mix(GUARD, spine=(0, 0, -30), chest=(0, 0, -34), head=(0, 0, 58), uparm_L=(-84, 34, 0), loarm_L=(-8, 0, 0), uparm_R=(-60, 84, 0), loarm_R=(-80, 0, 0))),
              (26, GUARD)],
    "dodge": [(0, mix(GUARD, spine=(30, 0, 0), _hips=(0, 0, -.1))),
              (4, mix(GUARD, _roll=90, spine=(50, 0, 0), chest=(40, 0, 0), head=(40, 0, 0), thigh_L=(-120, 0, 0), shin_L=(120, 0, 0), thigh_R=(-116, 0, 0), shin_R=(120, 0, 0), uparm_R=(-60, 0, 0), loarm_R=(-100, 0, 0), uparm_L=(-60, 0, 0), loarm_L=(-100, 0, 0), _hips=(0, 0, -.55))),
              (8, mix(GUARD, _roll=220, spine=(50, 0, 0), chest=(40, 0, 0), head=(40, 0, 0), thigh_L=(-120, 0, 0), shin_L=(120, 0, 0), thigh_R=(-116, 0, 0), shin_R=(120, 0, 0), uparm_R=(-60, 0, 0), loarm_R=(-100, 0, 0), uparm_L=(-60, 0, 0), loarm_L=(-100, 0, 0), _hips=(0, 0, -.6))),
              (12, mix(GUARD, _roll=330, spine=(40, 0, 0), chest=(20, 0, 0), thigh_L=(-90, 0, 0), shin_L=(100, 0, 0), thigh_R=(-60, 0, 0), shin_R=(100, 0, 0), _hips=(0, 0, -.4))),
              (16, mix(GUARD, _roll=360))],
    "hit": [(0, GUARD), (3, mix(GUARD, spine=(-20, 0, 12), chest=(-18, 0, 14), head=(-20, 0, 0), uparm_R=(10, 30, 0), uparm_L=(0, -34, 0), _hips=(0, .08, -.05))), (11, GUARD)],
    "death": [(0, GUARD),
              (7, mix(GUARD, spine=(-26, 0, 10), chest=(-24, 0, 10), head=(-30, 0, 0), uparm_R=(-60, 60, 0), loarm_R=(-30, 0, 0), uparm_L=(-50, -60, 0), loarm_L=(-30, 0, 0), thigh_L=(-30, 0, 0), shin_L=(60, 0, 0), thigh_R=(-10, 0, 0), shin_R=(60, 0, 0), _hips=(0, .1, -.2))),
              (16, mix(GUARD, _roll=-62, spine=(-6, 0, 0), chest=(-8, 0, 0), head=(-10, 0, 20), uparm_R=(-40, 74, 0), loarm_R=(-20, 0, 0), uparm_L=(-30, -70, 0), loarm_L=(-20, 0, 0), thigh_L=(-40, -8, 0), shin_L=(60, 0, 0), thigh_R=(-14, 12, 0), shin_R=(30, 0, 0), _hips=(0, .3, -.62))),
              (22, mix(GUARD, _roll=-88, spine=(0, 0, 0), chest=(-2, 0, 0), head=(0, 0, 34), uparm_R=(-10, 78, 0), loarm_R=(-14, 0, 0), uparm_L=(-10, -72, 0), loarm_L=(-24, 0, 0), thigh_L=(-24, -10, 0), shin_L=(40, 0, 0), thigh_R=(-4, 14, 0), shin_R=(10, 0, 0), cape=(0, 0, 0), _hips=(0, .4, -.84))),
              (34, mix(GUARD, _roll=-88, spine=(0, 0, 0), chest=(-2, 0, 0), head=(0, 0, 34), uparm_R=(-10, 78, 0), loarm_R=(-14, 0, 0), uparm_L=(-10, -72, 0), loarm_L=(-24, 0, 0), thigh_L=(-22, -10, 0), shin_L=(38, 0, 0), thigh_R=(-4, 14, 0), shin_R=(10, 0, 0), cape=(0, 0, 0), _hips=(0, .4, -.85)))],
    "talk": [(0, mix({}, uparm_R=(-10, 8, 0), loarm_R=(-40, 0, 0), uparm_L=(-14, -8, 0), loarm_L=(-50, 0, 20))), (30, mix({}, chest=(4, 0, 6), head=(4, 0, -8), uparm_R=(-30, 14, 0), loarm_R=(-80, 0, 0), uparm_L=(-16, -8, 0), loarm_L=(-54, 0, 20))), (60, mix({}, uparm_R=(-10, 8, 0), loarm_R=(-40, 0, 0), uparm_L=(-14, -8, 0), loarm_L=(-50, 0, 20)))],
}


def animate(rig, clips, stoop=0, style=None):
    s = bpy.context.scene; s.render.fps = 30
    rest = {b.name: b.matrix_local.to_3x3().to_quaternion() for b in rig.data.bones}
    rig.animation_data_create()
    for name in clips:
        act = bpy.data.actions.new(name)
        rig.animation_data.action = act
        prev = {}
        for f, p in CLIPS[name]:
            p = dict(p)
            hips = p.pop(".hips", None) or p.pop("_hips", None) or (0, 0, 0)
            roll = p.pop(".roll", 0)
            p.pop("_hips", None); p.pop(".hips", None)
            if stoop and name not in ("death", "dodge"):
                for b, k in (("spine", 1), ("chest", .8), ("head", -1.4)):
                    x, y, z = p.get(b, (0, 0, 0)); p[b] = (x + stoop * k, y, z)
            if style and name in ("idle", "run"):
                for b, v in style.items():
                    if name == "run" and b.startswith(("thigh", "shin")):
                        continue
                    p[b] = v
            for b in ORDER:
                x, y, z = p.get(b, (0, 0, 0))
                if b == "root":
                    x, y, z = roll, 0, 0
                q = Quaternion((0, 0, 1), math.radians(z)) @ Quaternion((0, 1, 0), math.radians(y)) @ Quaternion((1, 0, 0), math.radians(x))
                ql = rest[b].inverted() @ q @ rest[b]
                if b in prev and prev[b].dot(ql) < 0:
                    ql = -ql
                prev[b] = ql
                pb = rig.pose.bones[b]
                pb.rotation_quaternion = ql
                pb.keyframe_insert("rotation_quaternion", frame=f)
                if b == "hips":
                    pb.location = rest[b].inverted() @ Vector(hips)
                    pb.keyframe_insert("location", frame=f)
        tr = rig.animation_data.nla_tracks.new(); tr.name = name
        st = tr.strips.new(name, 0, act); st.name = name
        rig.animation_data.action = None
        tr.mute = True
    for pb in rig.pose.bones:
        pb.rotation_quaternion = (1, 0, 0, 0); pb.location = (0, 0, 0)


def finish(name, body, clips, scale=1.0, stoop=0, style=None, shot=None, ao=.3):
    mesh = join(body.parts, name)
    bake_ao(mesh, ao)
    rig = make_rig(name)
    mesh.parent = rig
    mesh.modifiers.new("arm", "ARMATURE").object = rig
    animate(rig, clips, stoop, style)
    rig.scale = (scale,) * 3
    print("TRIS", name, sum(len(p.vertices) - 2 for p in mesh.data.polygons), "MATS", len(mesh.data.materials))
    export([rig, mesh], os.path.join(MODELS, name + ".glb"), anim=True)
    # preview: idle + a combat clip
    for clip, fr in (("idle", 0), (shot or ("attack1", 9))):
        for t in rig.animation_data.nla_tracks:
            t.mute = t.name != clip
        bpy.context.scene.frame_set(int(fr)); 
        preview(os.path.join(PREVIEW, f"{name}_{clip}.png"), (0, 0, .95 * scale), 4.6 * scale, az=-62, el=16, res=(620, 720), samples=32)


# ---------------------------------------------------------------- weapons (built in hand.R space, grip at hand)
def grip(objs, bone="hand.R", rot=(90, 0, 0), off=(0, -.04, -.06)):
    """Weapons are modelled pointing +Z with the grip at origin, then laid along -Y (forward)."""
    h = P(bone)
    for o in objs:
        xf(o, (0, 0, 0), rot); xf(o, h + Vector(off))
    return objs


def greatsword(steel, gold, leather, glow=None, L=1.15):
    o = [plate([(-.055, .1), (.055, .1), (.048, L * .8), (0, L), (-.048, L * .8)], .022, steel, (0, -.011, 0), bevel=.009)]
    o.append(box((.016, .03, L * .62), glow or gold, (0, 0, .1 + L * .33), bevel=.003))
    o.append(box((.34, .05, .045), gold, (0, 0, .09), bevel=.014))
    for x in (-1, 1):
        o.append(cone(.028, .09, gold, (x * .16, 0, .09), (0, x * 62, 0)))
    o.append(limb((0, 0, -.16), (0, 0, .08), .02, .022, leather))
    o.append(ball(.036, gold, (0, 0, -.19), sub=2))
    return o


def greataxe(steel, gold, wood, L=1.5, k=1.0):
    o = [limb((0, 0, -.45), (0, 0, L * .72), .024 * k, .026 * k, wood)]
    z = L * .6
    blade = [(.03, z - .1), (.16, z - .2), (.34, z - .3), (.42, z - .1), (.44, z + .06), (.4, z + .22), (.3, z + .36), (.15, z + .2), (.03, z + .1)]
    for sx in (1, -1):
        o.append(plate([(x * sx * k, zz) for x, zz in (blade if sx > 0 else blade[::-1])], .03, steel, (0, -.015, 0), bevel=.012))
    o.append(box((.12 * k, .09, .24), gold, (0, 0, z), bevel=.02))
    o.append(cone(.035 * k, .2, steel, (0, 0, L * .72)))
    return o


def rusty_sword(steel, wood, L=.8):
    return [plate([(-.035, .05), (.035, .05), (.045, L * .5), (.028, L * .56), (.036, L * .8), (0, L), (-.03, L * .84), (-.026, L * .4)], .016, steel, (0, -.008, 0), bevel=.006),
            box((.18, .035, .03), steel, (0, 0, .05), bevel=.008), limb((0, 0, -.12), (0, 0, .05), .017, .018, wood)]


# ---------------------------------------------------------------- characters
def hero():
    steel = mat("h_steel", (.42, .44, .48), .95, .34); dark = mat("h_dark", (.075, .08, .095), .85, .42)
    gold = mat("h_gold", (.86, .56, .2), 1, .3); leather = mat("h_leather", (.17, .085, .045), 0, .75)
    cloth = mat("h_cloth", (.42, .025, .03), 0, .9); glow = mat("h_glow", (1, .45, .1), 0, .4, (1, .36, .06), 7)
    B = Body()
    # torso
    B.add("hips", lathe([(.0, .84), (.15, .85), (.175, .95), (.16, 1.08), (.0, 1.1)], dark, 18, scale=(1.05, .8, 1)),
          ring(.172, .026, leather, (0, 0, 1.06), scale=(1.05, .82, 1)), box((.1, .035, .085), gold, (0, -.15, 1.06), bevel=.014))
    for a in (-48, -16, 16, 48):  # tassets
        o = plate([(-.075, 0), (.075, 0), (.085, -.22), (0, -.29), (-.085, -.22)], .02, steel, curve=1.5)
        B.add("hips", xf(xf(o, (0, -.155, 1.03), (-12, 0, 0)), rot=(0, 0, a), scale=(1.05, .95, 1)))
    for a in (140, 180, 220):
        o = plate([(-.08, 0), (.08, 0), (.08, -.22), (-.08, -.22)], .018, dark, curve=1.2)
        B.add("hips", xf(xf(o, (0, -.15, 1.03), (-12, 0, 0)), rot=(0, 0, a)))
    B.add("hips", plate([(-.075, 0), (.075, 0), (.09, -.5), (.03, -.46), (0, -.54), (-.05, -.47), (-.09, -.5)], .012, cloth, (0, -.19, 1.02), (-4, 0, 0), bevel=.004))
    B.add("spine", lathe([(0, 1.06), (.145, 1.07), (.15, 1.2), (.175, 1.32), (0, 1.34)], dark, 18, scale=(1.08, .82, 1)))
    B.add("chest", lathe([(0, 1.24), (.165, 1.25), (.2, 1.36), (.205, 1.45), (.17, 1.55), (.09, 1.61), (0, 1.62)], steel, 22, scale=(1.13, .84, 1)))
    B.add("chest", plate([(-.13, 1.5), (0, 1.54), (.13, 1.5), (.15, 1.4), (.07, 1.27), (0, 1.22), (-.07, 1.27), (-.15, 1.4)], .03, steel, (0, -.2, 0), (-3, 0, 0), curve=1.8),
          plate([(-.012, 1.52), (.012, 1.52), (.02, 1.4), (0, 1.26), (-.02, 1.4)], .012, gold, (0, -.215, 0), (-3, 0, 0), bevel=.003),
          ball(.03, glow, (0, -.212, 1.43), (1, .5, 1.25), sub=2), ring(.036, .008, gold, (0, -.213, 1.43), (90, 0, 0), (1, 1, 1.25)),
          ring(.105, .026, gold, (0, 0, 1.585), scale=(1.1, 1, 1)))
    # pauldrons
    def pauld(x, s):
        o = [ball(.135, steel, (x * .27, 0, 1.515), (1.1, 1.05, .8), (0, x * 22, 0)), ring(.138, .014, gold, (x * .285, 0, 1.485), (0, x * 24, 0), (1.05, 1, 1)),
             ball(.12, dark, (x * .3, 0, 1.44), (1, 1, .75), (0, x * 26, 0))]
        for k in range(3):
            o.append(cone(.026, .13 - .02 * k, gold if k == 1 else steel, (x * (.24 + .05 * k), 0, 1.6 - .035 * k), (0, x * (14 + 26 * k), 0)))
        return o
    B.sym("uparm", pauld)
    B.sym("uparm", lambda x, s: limb(P(f"uparm.{s}", .1), P(f"uparm.{s}", 1), .068, .056, dark, bulge=.008))
    B.sym("loarm", lambda x, s: [limb(P(f"loarm.{s}"), P(f"loarm.{s}", 1), .058, .045, steel, bulge=.012), ball(.062, gold, P(f"loarm.{s}"), sub=2),
                                 plate([(-.045, -.02), (.045, -.02), (.055, .17), (0, .24), (-.055, .17)], .02, steel, P(f"loarm.{s}", 1) + Vector((x * .055, 0, .02)), (0, 0, x * 90), curve=3)])
    B.sym("hand", lambda x, s: [box((.075, .085, .11), dark, P(f"hand.{s}", .4), bevel=.025), box((.085, .09, .03), steel, P(f"hand.{s}", .05), bevel=.01)])
    # legs
    B.sym("thigh", lambda x, s: [limb(P(f"thigh.{s}"), P(f"thigh.{s}", 1), .095, .068, dark, bulge=.01),
                                 plate([(-.06, -.17), (.06, -.17), (.075, .1), (0, .15), (-.075, .1)], .025, steel, P(f"thigh.{s}", .5) + Vector((0, -.098, 0)), curve=2.6)])
    B.sym("shin", lambda x, s: [limb(P(f"shin.{s}"), P(f"shin.{s}", .95), .066, .052, steel, bulge=.012), ball(.075, gold, P(f"shin.{s}") + Vector((0, -.025, 0)), (1, .9, 1), sub=2),
                                cone(.03, .09, steel, P(f"shin.{s}") + Vector((0, -.07, .01)), (70, 0, 0)),
                                plate([(-.05, -.32), (.05, -.32), (.06, -.05), (0, .0), (-.06, -.05)], .022, steel, P(f"shin.{s}") + Vector((0, -.075, 0)), curve=3)])
    B.sym("foot", lambda x, s: [box((.11, .25, .09), steel, (x * .137, -.05, .055), bevel=.03, seg=3), box((.09, .1, .055), dark, (x * .137, -.17, .035), bevel=.02)])
    # helm with horns and glowing visor
    H = lambda o: B.add("head", o)
    H(limb((0, .01, 1.56), (0, 0, 1.66), .06, .06, dark))
    H(lathe([(0, 1.6), (.095, 1.61), (.118, 1.68), (.122, 1.76), (.105, 1.84), (.06, 1.895), (0, 1.91)], steel, 20, scale=(.95, 1.08, 1)))
    H(plate([(-.1, 1.8), (.1, 1.8), (.105, 1.7), (.05, 1.6), (0, 1.575), (-.05, 1.6), (-.105, 1.7)], .03, steel, (0, -.145, 0), (-2, 0, 0), curve=5))
    for x in (-1, 1):
        H(box((.066, .014, .017), glow, (x * .044, -.142, 1.745), (0, x * -14, x * 22), bevel=.003))
        H(horn(curve_pts((x * .1, 0, 1.82), (x * .23, .02, 1.84), (x * .27, -.02, 1.96), (x * .2, -.07, 2.09)), .036, gold))
    H(box((.018, .03, .2), gold, (0, -.138, 1.71), bevel=.005)); H(ring(.121, .012, gold, (0, 0, 1.79), scale=(.96, 1.08, 1)))
    H(box((.02, .23, .05), gold, (0, .01, 1.9), bevel=.008))
    # cape: two bone-driven sheets with folds and a torn hem
    def sheet(z0, z1, w0, w1, y0, y1, torn=False):
        bm = bmesh.new(); nx, nz = 16, 8; g = []
        for j in range(nz + 1):
            t = j / nz; row = []
            for i in range(nx + 1):
                u = i / nx * 2 - 1; w = w0 + (w1 - w0) * t
                z = z0 + (z1 - z0) * t
                if torn and j == nz:
                    z += random.uniform(-.09, .05)
                row.append(bm.verts.new((u * w, y0 + (y1 - y0) * t + .02 * math.sin(u * 11) * (.4 + t) - .07 * u * u, z)))
            g.append(row)
        for j in range(nz):
            for i in range(nx):
                bm.faces.new((g[j][i], g[j][i + 1], g[j + 1][i + 1], g[j + 1][i]))
        o = obj_from_bm(bm, "cape", cloth); o.modifiers.new("s", "SOLIDIFY").thickness = .012
        return apply_mods(o)
    B.add("cape", sheet(1.55, .93, .2, .29, .175, .235)); B.add("cape2", sheet(.955, .3, .287, .35, .232, .29, True))
    B.add("hand.R", *grip(greatsword(steel, gold, leather, glow)))
    finish("hero", B, ["idle", "run", "attack1", "attack2", "spin", "slam", "cast", "dodge", "hit", "death"])


def skull(B, bone_m, dark, eye, z=1.73, k=1.0, jaw=True):
    c = Vector((0, -.01, z))
    bm = bmesh.new(); bmesh.ops.create_icosphere(bm, subdivisions=4, radius=.115 * k)
    for v in bm.verts:
        p = v.co / k
        p.y *= 1.12
        if p.z < -.02:
            p.x *= .8; p.y *= .9
        for sx in (-1, 1):
            d = (p - Vector((sx * .044, -.112, -.012))).length
            if d < .044:
                p.y += (1 - (d / .044) ** 2) * .06
            d2 = (p - Vector((sx * .06, -.08, -.055))).length
            if d2 < .035:
                p.y -= (1 - d2 / .035) * .02
        d = (p - Vector((0, -.12, -.05))).length
        if d < .022:
            p.y += (1 - d / .022) * .04
        v.co = p * k
    B.add("head", xf(obj_from_bm(bm, "skull", bone_m), c))
    for sx in (-1, 1):
        B.add("head", ball(.017 * k, eye, c + Vector((sx * .044, -.083, -.01)) * k, sub=2))
    B.add("head", box((.1 * k, .07 * k, .045 * k), bone_m, c + Vector((0, -.075, -.1)) * k, bevel=.014))
    for i in range(6):
        B.add("head", box((.012 * k, .012 * k, .024 * k), bone_m, c + Vector(((i - 2.5) * .0155, -.113, -.128)) * k, bevel=.003))
    if jaw:
        B.add("head", box((.095 * k, .075 * k, .03 * k), bone_m, c + Vector((0, -.065, -.158)) * k, (12, 0, 0), bevel=.012))


def skeleton_base(B, bone_m, dark, eye):
    B.add("hips", ball(.1, bone_m, (0, 0, .98), (1.35, .7, .7), sub=2), ring(.1, .03, bone_m, (0, 0, .96), (70, 0, 0), (1.25, 1, .8)))
    for i in range(3):
        B.add("spine", ball(.038, bone_m, (0, .025, 1.1 + i * .07), (1.2, 1, .75), sub=2))
    for i in range(5):
        z = 1.29 + i * .056; w = (.135, .155, .162, .15, .115)[i]
        B.add("chest", ring(w, .014, bone_m, (0, .0, z), (14, 0, 0), (1.08, .78, 1), seg=18, sides=5))
    B.add("chest", limb((0, .1, 1.26), (0, .06, 1.6), .03, .03, bone_m), box((.045, .02, .24), bone_m, (0, -.122, 1.42), (6, 0, 0), bevel=.008),
          limb((-.24, 0, 1.53), (.24, 0, 1.53), .02, .02, bone_m, knob=.012))
    B.add("head", limb((0, .02, 1.56), (0, .01, 1.66), .028, .028, bone_m))
    B.sym("uparm", lambda x, s: limb(P(f"uparm.{s}"), P(f"uparm.{s}", 1), .024, .022, bone_m, knob=.014))
    B.sym("loarm", lambda x, s: [limb(P(f"loarm.{s}") + Vector((d, 0, 0)), P(f"loarm.{s}", 1) + Vector((d, 0, 0)), .015, .014, bone_m, knob=.008) for d in (-.014, .016)])
    B.sym("hand", lambda x, s: [box((.055, .05, .06), bone_m, P(f"hand.{s}", .25), bevel=.014)] + [limb(P(f"hand.{s}", .4) + Vector(((i - 1.5) * .014, -.01, 0)), P(f"hand.{s}", 1) + Vector(((i - 1.5) * .02, -.04, .02)), .008, .005, bone_m, seg=6) for i in range(4)])
    B.sym("thigh", lambda x, s: limb(P(f"thigh.{s}"), P(f"thigh.{s}", 1), .032, .028, bone_m, knob=.018))
    B.sym("shin", lambda x, s: [limb(P(f"shin.{s}"), P(f"shin.{s}", 1), .026, .02, bone_m, knob=.014), limb(P(f"shin.{s}", .1) + Vector((x * .03, .01, 0)), P(f"shin.{s}", .95) + Vector((x * .02, 0, 0)), .01, .009, bone_m, seg=6)])
    B.sym("foot", lambda x, s: [box((.07, .2, .04), bone_m, (x * .137, -.06, .03), bevel=.014)])


def skeleton():
    bone_m = mat("s_bone", (.62, .53, .38), 0, .8); dark = mat("s_dark", (.05, .04, .035), 0, .9); eye = mat("s_eye", (.2, .9, 1), 0, .4, (.12, .75, 1), 9)
    rust = mat("s_rust", (.26, .13, .075), .7, .62); cloth = mat("s_cloth", (.1, .075, .09), 0, .95); wood = mat("s_wood", (.13, .075, .04), 0, .85)
    B = Body(); skull(B, bone_m, dark, eye); skeleton_base(B, bone_m, dark, eye)
    B.add("head", lathe([(.125, 0), (.13, .03), (.115, .09), (.06, .14), (0, .15)], rust, 16, (0, 0, 1.765), scale=(.98, 1.12, 1)), cone(.02, .12, rust, (0, 0, 1.9)))
    B.add("uparm.L", ball(.115, rust, (.275, 0, 1.51), (1.05, 1, .72), (0, 24, 0)), cone(.022, .11, rust, (.32, 0, 1.58), (0, 34, 0)))
    B.add("chest", plate([(-.13, 1.5), (.12, 1.5), (.13, 1.36), (.02, 1.3), (-.12, 1.38)], .018, rust, (0, -.165, 0), curve=2))
    B.add("hips", ring(.135, .024, wood, (0, 0, 1.03), scale=(1.1, .8, 1)), plate([(-.12, 0), (.12, 0), (.13, -.34), (.06, -.26), (.02, -.42), (-.05, -.3), (-.12, -.4)], .012, cloth, (0, -.125, 1.03), bevel=.003),
          plate([(-.12, 0), (.12, 0), (.12, -.4), (.04, -.3), (-.05, -.44), (-.12, -.3)], .012, cloth, (0, .11, 1.03), bevel=.003))
    # round shield on the left forearm
    sh = [lathe([(0, .0), (.09, .012), (.24, .0), (.255, -.012), (.24, -.03), (0, -.02)], wood, 22), ring(.245, .018, rust, seg=24), lathe([(.075, 0), (.06, .04), (0, .055)], rust, 14)]
    for a in range(0, 180, 60):
        sh.append(box((.47, .03, .012), rust, (0, 0, .012), (0, 0, a), bevel=.004))
    for o in sh:
        xf(o, rot=(0, 90, 0)); xf(o, P("loarm.L", .6) + Vector((.075, 0, 0)), (0, 0, 0))
    B.add("loarm.L", *sh)
    B.add("hand.R", *grip(rusty_sword(rust, wood)))
    finish("skeleton", B, ["idle", "run", "attack1", "attack2", "hit", "death"], stoop=8)


def archer():
    bone_m = mat("a_bone", (.5, .47, .4), 0, .82); dark = mat("a_dark", (.05, .04, .035), 0, .9); eye = mat("a_eye", (.6, 1, .2), 0, .4, (.45, 1, .1), 9)
    cloth = mat("a_cloth", (.045, .1, .06), 0, .95); leather = mat("a_leather", (.15, .08, .04), 0, .8); wood = mat("a_wood", (.2, .11, .05), 0, .7); str_ = mat("a_str", (.8, .8, .7), 0, .8)
    B = Body(); skull(B, bone_m, dark, eye); skeleton_base(B, bone_m, dark, eye)
    # hood + mantle
    hood = lathe([(.165, -.13), (.15, -.04), (.145, .04), (.115, .12), (.05, .17), (0, .185)], cloth, 20, scale=(1, 1.12, 1))
    bm = bmesh.new(); bm.from_mesh(hood.data)
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.calc_center_median().y < -.07 and f.calc_center_median().z < .07], context="FACES")
    bm.to_mesh(hood.data); bm.free(); hood.modifiers.new("s", "SOLIDIFY").thickness = .014; apply_mods(hood)
    B.add("head", xf(hood, (0, .01, 1.74)))
    B.add("chest", lathe([(.1, 1.63), (.2, 1.55), (.27, 1.44), (.28, 1.38), (.255, 1.4), (.1, 1.58)], cloth, 20, scale=(1.05, .8, 1)))
    B.add("cape", plate([(-.18, 0), (.18, 0), (.24, -.6), (-.24, -.6)], .014, cloth, (0, .17, 1.5), (-4, 0, 0), bevel=.004))
    B.add("cape2", plate([(-.24, 0), (.24, 0), (.28, -.4), (.14, -.32), (.06, -.5), (-.08, -.34), (-.2, -.48), (-.28, -.36)], .014, cloth, (0, .215, .91), (-4, 0, 0), bevel=.004))
    B.add("hips", ring(.135, .024, leather, (0, 0, 1.03), scale=(1.1, .8, 1)), plate([(-.13, 0), (.13, 0), (.14, -.3), (0, -.42), (-.14, -.3)], .012, cloth, (0, -.125, 1.03), bevel=.003))
    q = [limb((0, 0, -.22), (0, 0, .22), .05, .06, leather)] + [limb((x * .02, y * .02, .2), (x * .024, y * .024, .36), .006, .006, wood, seg=5) for x, y in ((1, 0), (-1, 0), (0, 1), (0, -1))]
    q += [ball(.018, str_, (x * .024, y * .024, .36), (1, .3, 1.6), sub=1) for x, y in ((1, 0), (-1, 0), (0, 1), (0, -1))]
    for o in q:
        xf(o, (-.06, .24, 1.38), (0, -24, 0))
    B.add("chest", *q)
    bow = [horn(curve_pts((0, .0, s * .04), (0, -.05, s * .3), (0, .02, s * .5), (0, .2, s * .62)), .022, wood) for s in (1, -1)] + [limb((0, 0, -.07), (0, 0, .07), .024, .024, leather), limb((0, .19, -.61), (0, .19, .61), .004, .004, str_, seg=5)]
    for o in bow:  # vertical when the arm points forward
        xf(o, rot=(90, 0, 0)); xf(o, P("hand.L", .5))
    B.add("hand.L", *bow)
    finish("archer", B, ["idle", "run", "shoot", "hit", "death"], stoop=4, shot=("shoot", 15))


def ghoul():
    flesh = mat("g_flesh", (.2, .235, .17), 0, .6); dark = mat("g_dark", (.07, .05, .05), 0, .8); eye = mat("g_eye", (1, .2, .1), 0, .4, (1, .12, .04), 9); claw = mat("g_claw", (.55, .48, .36), 0, .45); gore = mat("g_gore", (.24, .02, .02), 0, .4)
    B = Body()
    R = lambda o, s=0: rough_up(o, .014, 9, s)
    B.add("hips", R(ball(.15, flesh, (0, 0, .97), (1.1, .85, .8))), plate([(-.15, 0), (.15, 0), (.14, -.24), (.04, -.18), (-.03, -.3), (-.14, -.2)], .012, dark, (0, -.13, 1), bevel=.003))
    B.add("spine", R(ball(.13, flesh, (0, .01, 1.17), (1, .8, 1.2))))
    B.add("chest", R(ball(.2, flesh, (0, .02, 1.4), (1.2, .88, .95)), 2), R(ball(.13, flesh, (0, .12, 1.53), (1.4, .9, .8)), 3))
    for i in range(4):
        B.add("chest", ring(.17, .012, flesh, (0, -.01, 1.29 + i * .05), (16, 0, 0), (1.12, .9, 1)), )
        B.add("chest", cone(.028, .13 - i * .015, claw, (0, .2 - i * .008, 1.58 - i * .1), (-58 - i * 12, 0, 0)))
    B.add("chest", ball(.05, gore, (.09, -.15, 1.36), (1.2, .5, .9), sub=2))
    B.add("head", R(ball(.105, flesh, (0, -.05, 1.7), (.9, 1.2, .95)), 4), R(limb((0, .03, 1.55), (0, -.02, 1.66), .07, .06, flesh)), R(ball(.07, flesh, (0, -.13, 1.645), (1, 1, .55)), 5), ball(.055, gore, (0, -.165, 1.62), (1, .7, .5), sub=2))
    for x in (-1, 1):
        B.add("head", ball(.018, eye, (x * .042, -.158, 1.715), sub=2), cone(.03, .15, flesh, (x * .085, -.02, 1.72), (20, x * 74, 0)), ball(.026, dark, (x * .042, -.148, 1.716), (1.2, .5, 1), sub=2))
        for i in range(3):
            B.add("head", cone(.007, .035, claw, (x * (.012 + i * .015), -.185 + i * .006, 1.645), (180, 0, 0), 5))
    B.sym("uparm", lambda x, s: [R(limb(P(f"uparm.{s}"), P(f"uparm.{s}", 1), .066, .046, flesh, bulge=.008)), R(ball(.085, flesh, P(f"uparm.{s}")), 6)])
    B.sym("loarm", lambda x, s: [R(limb(P(f"loarm.{s}"), P(f"loarm.{s}", 1), .05, .04, flesh, bulge=.014)), cone(.02, .1, claw, P(f"loarm.{s}", .1), (-100, 0, 0))])
    B.sym("hand", lambda x, s: [R(ball(.052, flesh, P(f"hand.{s}", .3), (1, .8, 1.1), sub=2))] + [horn(curve_pts(P(f"hand.{s}", .5) + Vector(((i - 1.5) * .024, 0, 0)), P(f"hand.{s}", 1) + Vector(((i - 1.5) * .034, -.03, -.03)), P(f"hand.{s}", 1.5) + Vector(((i - 1.5) * .04, -.05, -.05)), P(f"hand.{s}", 1.7) + Vector(((i - 1.5) * .04, -.12, -.05)), 6), .014, claw, 6) for i in range(4)])
    B.sym("thigh", lambda x, s: R(limb(P(f"thigh.{s}"), P(f"thigh.{s}", 1), .088, .058, flesh, bulge=.012)))
    B.sym("shin", lambda x, s: R(limb(P(f"shin.{s}"), P(f"shin.{s}", 1), .058, .038, flesh, bulge=.012)))
    B.sym("foot", lambda x, s: [R(box((.095, .2, .06), flesh, (x * .137, -.05, .04), bevel=.02))] + [cone(.012, .06, claw, (x * .137 + (i - 1) * .03, -.14, .03), (95, 0, 0), 5) for i in range(3)])
    finish("ghoul", B, ["idle", "run", "attack1", "attack2", "hit", "death"], scale=.95, stoop=24,
           style={"uparm.R": (-46, 16, 0), "loarm.R": (-60, 0, 0), "uparm.L": (-52, -16, 0), "loarm.L": (-52, 0, 0)})


def boss():
    skin = mat("b_skin", (.115, .035, .03), .1, .55); plate_m = mat("b_plate", (.05, .045, .055), .9, .38); trim = mat("b_trim", (.5, .24, .08), 1, .36)
    lava = mat("b_lava", (1, .3, .04), 0, .5, (1, .22, .02), 10); hornm = mat("b_horn", (.1, .075, .065), .1, .4); cloth = mat("b_cloth", (.09, .012, .016), 0, .9); steel = mat("b_steel", (.2, .19, .2), .95, .34)
    B = Body(); R = lambda o, s=0: rough_up(o, .012, 7, s)
    B.add("hips", R(ball(.19, skin, (0, 0, .98), (1.15, .88, .75))), ring(.205, .034, plate_m, (0, 0, 1.06), scale=(1.1, .86, 1)), ball(.06, trim, (0, -.19, 1.05), (1, .5, 1), sub=2), ball(.032, lava, (0, -.215, 1.05), (1, .5, 1), sub=2))
    for a in (-56, -20, 20, 56, 130, 180, 230):
        o = plate([(-.09, 0), (.09, 0), (.1, -.26), (0, -.37), (-.1, -.26)], .026, plate_m, curve=1.4)
        B.add("hips", xf(xf(o, (0, -.19, 1.03), (-14, 0, 0)), rot=(0, 0, a), scale=(1.08, 1, 1)))
    B.add("hips", plate([(-.1, 0), (.1, 0), (.13, -.62), (.05, -.54), (0, -.7), (-.06, -.55), (-.12, -.64)], .014, cloth, (0, -.235, 1), (-4, 0, 0), bevel=.004))
    B.add("spine", R(ball(.19, skin, (0, 0, 1.2), (1.05, .82, .95)), 1))
    for i in range(3):
        for x in (-1, 1):
            B.add("spine", R(ball(.062, skin, (x * .06, -.135, 1.12 + i * .075), (1, .5, .7), sub=2), 2))
    B.add("chest", R(ball(.27, skin, (0, .01, 1.43), (1.22, .82, .82)), 2), R(ball(.17, skin, (0, .11, 1.56), (1.75, .9, .8)), 3))
    for x in (-1, 1):
        B.add("chest", R(ball(.135, skin, (x * .125, -.14, 1.46), (1.1, .6, .85)), 4), horn(curve_pts((x * .16, .14, 1.62), (x * .3, .34, 1.7), (x * .34, .42, 1.9), (x * .28, .4, 2.1)), .05, hornm))
    for pts in (((0, -.215, 1.52), (.012, -.23, 1.44), (-.012, -.228, 1.38), (0, -.2, 1.28)), ((.05, -.222, 1.5), (.12, -.225, 1.44), (.16, -.21, 1.4), (.2, -.17, 1.33)), ((-.05, -.222, 1.5), (-.12, -.225, 1.44), (-.16, -.21, 1.4), (-.2, -.17, 1.33))):
        B.add("chest", horn(curve_pts(*pts), .017, lava, 6))
    def pauld(x, s):
        o = [ball(.2, plate_m, (x * .31, 0, 1.56), (1.1, 1.05, .78), (0, x * 24, 0)), ring(.2, .02, trim, (x * .335, 0, 1.51), (0, x * 26, 0), (1.05, 1, 1)), ball(.17, plate_m, (x * .36, 0, 1.45), (1, 1, .7), (0, x * 30, 0))]
        for k in range(4):
            o.append(horn(curve_pts((x * (.24 + .06 * k), 0, 1.7 - .04 * k), (x * (.27 + .08 * k), 0, 1.78 - .03 * k), (x * (.3 + .1 * k), .01, 1.84 - .04 * k), (x * (.31 + .115 * k), .03, 1.92 - .05 * k), 6), .036, hornm))
        return o
    B.sym("uparm", pauld)
    B.sym("uparm", lambda x, s: R(limb(P(f"uparm.{s}"), P(f"uparm.{s}", 1), .1, .078, skin, bulge=.02)))
    B.sym("loarm", lambda x, s: [R(limb(P(f"loarm.{s}"), P(f"loarm.{s}", 1), .08, .066, skin, bulge=.02)), limb(P(f"loarm.{s}", .35), P(f"loarm.{s}", .95), .086, .08, plate_m), ring(.088, .013, trim, P(f"loarm.{s}", .38)), ring(.082, .013, lava, P(f"loarm.{s}", .7)), cone(.034, .17, hornm, P(f"loarm.{s}", .2) + Vector((x * .05, .04, 0)), (-60, x * 40, 0))])
    B.sym("hand", lambda x, s: [box((.1, .1, .12), plate_m, P(f"hand.{s}", .4), bevel=.03)] + [cone(.017, .09, hornm, P(f"hand.{s}", .9) + Vector(((i - 1) * .032, -.03, 0)), (150, 0, 0), 6) for i in range(3)])
    B.sym("thigh", lambda x, s: [R(limb(P(f"thigh.{s}"), P(f"thigh.{s}", 1), .13, .088, skin, bulge=.02)), plate([(-.08, -.17), (.08, -.17), (.1, .1), (0, .16), (-.1, .1)], .03, plate_m, P(f"thigh.{s}", .5) + Vector((0, -.14, 0)), curve=2)])
    B.sym("shin", lambda x, s: [R(limb(P(f"shin.{s}"), P(f"shin.{s}", .95), .09, .066, skin, bulge=.02)), ball(.1, plate_m, P(f"shin.{s}") + Vector((0, -.03, 0)), sub=2), cone(.04, .16, hornm, P(f"shin.{s}") + Vector((0, -.09, .02)), (60, 0, 0)), plate([(-.07, -.34), (.07, -.34), (.085, -.06), (0, .02), (-.085, -.06)], .03, plate_m, P(f"shin.{s}") + Vector((0, -.1, 0)), curve=2.4), ring(.082, .012, lava, P(f"shin.{s}", .8))])
    B.sym("foot", lambda x, s: [box((.15, .28, .1), plate_m, (x * .137, -.05, .06), bevel=.034)] + [cone(.022, .1, hornm, (x * .137 + (i - 1) * .045, -.17, .035), (92, 0, 0), 6) for i in range(3)])
    # head: skull-like demon with crown of horns
    B.add("head", R(limb((0, .02, 1.56), (0, -.02, 1.68), .1, .085, skin)), R(ball(.12, skin, (0, -.05, 1.74), (.95, 1.1, 1.05)), 5), box((.13, .1, .065), skin, (0, -.13, 1.665), (8, 0, 0), bevel=.02), plate([(-.09, 1.83), (0, 1.8), (.09, 1.83), (.11, 1.92), (0, 1.88), (-.11, 1.92)], .03, plate_m, (0, -.17, 0), curve=4), box((.09, .02, .02), lava, (0, -.18, 1.675), bevel=.004))
    for x in (-1, 1):
        B.add("head", ball(.021, lava, (x * .046, -.165, 1.755), (1.4, .7, .7), (0, x * -20, 0), 2), horn(curve_pts((x * .085, -.03, 1.82), (x * .3, .02, 1.86), (x * .42, -.06, 2.02), (x * .34, -.2, 2.24), 13), .062, hornm), horn(curve_pts((x * .05, -.02, 1.86), (x * .1, .06, 1.98), (x * .13, .1, 2.08), (x * .12, .06, 2.2), 8), .034, hornm), cone(.022, .11, hornm, (x * .075, -.12, 1.665), (100, x * 40, 0)))
        for i in range(3):
            B.add("head", cone(.009, .045, hornm, (x * (.015 + i * .02), -.182 + i * .008, 1.69), (180, 0, 0), 5))
    B.add("cape", plate([(-.26, 0), (.26, 0), (.36, -.6), (-.36, -.6)], .016, cloth, (0, .25, 1.54), (-4, 0, 0), bevel=.004))
    B.add("cape2", plate([(-.36, 0), (.36, 0), (.42, -.44), (.26, -.34), (.14, -.56), (0, -.4), (-.16, -.58), (-.28, -.36), (-.42, -.48)], .016, cloth, (0, .295, .95), (-4, 0, 0), bevel=.004))
    ax = greataxe(steel, trim, hornm, 1.55, 1.15); ax += [box((.02, .036, .34), lava, (x * .2, 0, .93), (0, x * -8, 0), bevel=.004) for x in (-1, 1)]
    B.add("hand.R", *grip(ax))
    finish("boss", B, ["idle", "run", "attack1", "attack2", "slam", "cast", "hit", "death"], scale=1.75, stoop=6, shot=("slam", 8))


def merchant():
    robe = mat("m_robe", (.1, .06, .16), 0, .9); trim = mat("m_trim", (.75, .5, .18), 1, .35); skin = mat("m_skin", (.52, .32, .22), 0, .6); beard = mat("m_beard", (.6, .58, .54), 0, .9); leather = mat("m_leather", (.17, .085, .045), 0, .75); lamp = mat("m_lamp", (1, .8, .4), 0, .4, (1, .6, .2), 9)
    B = Body()
    B.add("hips", lathe([(0, .02), (.33, .03), (.3, .3), (.23, .7), (.19, 1.05), (0, 1.08)], robe, 24, scale=(1, .86, 1)), ring(.325, .02, trim, (0, 0, .06), scale=(1, .86, 1)), ring(.2, .026, leather, (0, 0, 1.03), scale=(1.02, .86, 1)), ball(.06, leather, (.2, -.06, .95), (1, .8, 1.2), sub=2))
    B.add("spine", lathe([(0, 1), (.19, 1.02), (.185, 1.3), (0, 1.34)], robe, 20, scale=(1.05, .84, 1)))
    B.add("chest", lathe([(0, 1.25), (.19, 1.26), (.22, 1.42), (.17, 1.56), (.09, 1.62), (0, 1.62)], robe, 20, scale=(1.12, .84, 1)), box((.03, .02, .34), trim, (0, -.178, 1.4), (4, 0, 0), bevel=.005))
    B.sym("uparm", lambda x, s: limb(P(f"uparm.{s}"), P(f"uparm.{s}", 1), .085, .075, robe)); B.sym("loarm", lambda x, s: [limb(P(f"loarm.{s}"), P(f"loarm.{s}", .85), .07, .095, robe), ring(.095, .012, trim, P(f"loarm.{s}", .86))]); B.sym("hand", lambda x, s: ball(.05, skin, P(f"hand.{s}", .4), (.9, .8, 1.2), sub=2))
    B.add("head", limb((0, 0, 1.56), (0, 0, 1.66), .05, .05, skin), ball(.105, skin, (0, -.02, 1.73), (.92, 1.02, 1.12)), cone(.022, .06, skin, (0, -.11, 1.74), (110, 0, 0)), lathe([(0, -.24), (.045, -.18), (.085, -.06), (.08, 0), (0, .02)], beard, 14, (0, -.06, 1.7), scale=(1, .8, 1)))
    B.add("head", lathe([(.24, -.01), (.25, .0), (.13, .03), (.12, .06), (.09, .18), (.04, .32), (0, .38)], robe, 20, (0, 0, 1.8), (-8, 0, 0)), ring(.128, .014, trim, (0, 0, 1.835), (-8, 0, 0)))
    st = [limb((0, 0, -.9), (0, 0, .85), .02, .024, leather), ring(.09, .012, trim, (0, 0, .95), (90, 0, 0)), ball(.05, lamp, (0, 0, .95), sub=2)]
    for o in st: xf(o, P("hand.R", .5) + Vector((-.02, -.06, 0)))
    B.add("root", *st)
    finish("merchant", B, ["talk"], shot=("talk", 30))


for f in (hero, skeleton, archer, ghoul, boss, merchant):
    if ONLY and f.__name__ not in ONLY:
        continue
    random.seed(7); reset(); f()
