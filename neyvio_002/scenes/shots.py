"""NEYVIO 002 — окружения и планы. Глобальное время t = frame / 30.
Каждый план: build() -> dict(range=(f0,f1), update=fn(frame), phone=root, cam=cam, track={name: fn(t)->xyz})
"""
import bpy, bmesh, math, random
import numpy as np
from mathutils import Vector, Euler, Matrix
from common import *

R = math.radians
SHOTS = {
    'S1': (0, 104), 'S2': (105, 252), 'S3': (253, 301), 'S4': (302, 446), 'S5': (447, 497),
    'S6': (498, 551), 'S7': (552, 640), 'S8': (641, 776), 'S9': (777, 1064),
}
HANDLE = 4  # дополнительные кадры в конце плана для переходов


# ================================================================= environments
def add_sun(elev=55, azim=-35, strength=4.0, angle=0.6):
    ld = bpy.data.lights.new('SUN', 'SUN'); ld.energy = strength; ld.angle = R(angle)
    ld.color = (1.0, 0.97, 0.92)
    ob = new_obj('SUN', ld)
    d = Vector((math.cos(R(elev)) * math.sin(R(azim)), -math.cos(R(elev)) * math.cos(R(azim)), math.sin(R(elev))))
    ob.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()
    return ob


def water_surface_mat():
    """Сверху: тёмная отражающая вода. Снизу: окно Снеллиуса (критический угол 48.6°) + полное внутреннее отражение."""
    m = bpy.data.materials.new('water_surface'); m.use_nodes = True; nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    from common import _n
    out = _n(nt, 'ShaderNodeOutputMaterial')
    top = _n(nt, 'ShaderNodeBsdfPrincipled')
    top.inputs['Base Color'].default_value = (0.0, 0.035, 0.06, 1); top.inputs['Roughness'].default_value = 0.035
    top.inputs['Specular IOR Level'].default_value = 0.6; top.inputs['IOR'].default_value = 1.333
    geo = _n(nt, 'ShaderNodeNewGeometry')
    dp = _n(nt, 'ShaderNodeVectorMath', operation='DOT_PRODUCT')
    nt.links.new(geo.outputs['Incoming'], dp.inputs[0]); nt.links.new(geo.outputs['Normal'], dp.inputs[1])
    win = _n(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP')
    win.inputs['From Min'].default_value = 0.62; win.inputs['From Max'].default_value = 0.70
    nt.links.new(dp.outputs['Value'], win.inputs['Value'])
    # яркость окна растёт к зениту
    zen = _n(nt, 'ShaderNodeMapRange'); zen.inputs['From Min'].default_value = 0.66; zen.inputs['From Max'].default_value = 1.0
    zen.inputs['To Min'].default_value = 0.6; zen.inputs['To Max'].default_value = 1.4
    nt.links.new(dp.outputs['Value'], zen.inputs['Value'])
    sky = _n(nt, 'ShaderNodeRGB', name='win_col'); sky.outputs[0].default_value = (0.5, 0.8, 0.88, 1)
    tir = _n(nt, 'ShaderNodeRGB', name='tir_col'); tir.outputs[0].default_value = (0.03, 0.2, 0.25, 1)
    mixc = _n(nt, 'ShaderNodeMix', data_type='RGBA'); nt.links.new(win.outputs[0], mixc.inputs['Factor'])
    nt.links.new(tir.outputs[0], mixc.inputs[6]); nt.links.new(sky.outputs[0], mixc.inputs[7])
    st = _n(nt, 'ShaderNodeMath', operation='MULTIPLY'); st.inputs[1].default_value = 1.1
    nt.links.new(zen.outputs[0], st.inputs[0])
    st2 = _n(nt, 'ShaderNodeMath', operation='MULTIPLY'); nt.links.new(st.outputs[0], st2.inputs[0]); nt.links.new(win.outputs[0], st2.inputs[1])
    st3 = _n(nt, 'ShaderNodeMath', operation='ADD'); st3.inputs[1].default_value = 0.7
    nt.links.new(st2.outputs[0], st3.inputs[0])
    em = _n(nt, 'ShaderNodeEmission'); nt.links.new(mixc.outputs[2], em.inputs['Color']); nt.links.new(st3.outputs[0], em.inputs['Strength'])
    ms = _n(nt, 'ShaderNodeMixShader'); nt.links.new(geo.outputs['Backfacing'], ms.inputs[0])
    nt.links.new(top.outputs[0], ms.inputs[1]); nt.links.new(em.outputs[0], ms.inputs[2])
    fg = _n(nt, 'ShaderNodeGroup'); fg.node_tree = fog_group(); nt.links.new(ms.outputs[0], fg.inputs[0])
    nt.links.new(fg.outputs[0], out.inputs['Surface'])
    return m


def ocean_surface(half=40.0, res=300, seed=3, far_ring=True):
    """Волновая поверхность: сумма волн Герстнера (обновляется каждый кадр) + кольцо до горизонта."""
    m = water_surface_mat()
    xs = np.linspace(-half, half, res); ys = np.linspace(-half, half, res) + 30.0
    X, Y = np.meshgrid(xs, ys)
    oc = grid_mesh('OCEAN', xs, ys, np.zeros_like(X), m)
    oc.visible_shadow = False
    rng = np.random.default_rng(seed)
    nw = 14
    lam = np.exp(rng.uniform(np.log(1.2), np.log(16.0), nw))
    kdir = rng.normal(0.35, 0.55, nw)                      # преобладающее направление ветра
    amp = 0.012 * lam ** 0.85 * rng.uniform(0.6, 1.0, nw)
    kk = 2 * np.pi / lam
    om = np.sqrt(98.1 * kk) * 0.55                          # дисперсия (BU), немного замедлено
    ph = rng.uniform(0, 6.283, nw)
    rr = np.sqrt(X ** 2 + (Y - 30.0) ** 2)
    fade = np.clip((half - 2.0 - np.maximum(np.abs(X), np.abs(Y - 30.0))) / 8.0, 0, 1)
    me = oc.data
    def upd(t, chop=0.9):
        Z = np.zeros_like(X); DX = np.zeros_like(X); DY = np.zeros_like(X)
        for i in range(nw):
            dx, dy = math.cos(kdir[i]), math.sin(kdir[i])
            th = kk[i] * (dx * X + dy * Y) - om[i] * t + ph[i]
            Z += amp[i] * np.cos(th)
            DX -= chop * amp[i] * dx * np.sin(th); DY -= chop * amp[i] * dy * np.sin(th)
        V = np.stack([X + DX * fade, Y + DY * fade, Z * fade], -1).reshape(-1, 3)
        me.vertices.foreach_set('co', V.astype(np.float32).ravel()); me.update()
    upd(0)
    # кольцо до горизонта
    bm = bmesh.new()
    n = 96
    inner = [bm.verts.new((math.cos(2 * math.pi * i / n) * half * 0.97, math.sin(2 * math.pi * i / n) * half * 0.97 + 30, -0.04)) for i in range(n)]
    outer = [bm.verts.new((math.cos(2 * math.pi * i / n) * 8000, math.sin(2 * math.pi * i / n) * 8000 + 30, -0.04)) for i in range(n)]
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((inner[i], outer[i], outer[j], inner[j]))
    fme = bpy.data.meshes.new('far'); bm.to_mesh(fme); bm.free()
    far = new_obj('OCEAN_FAR', fme); far.data.materials.append(m); far.visible_shadow = False
    far.hide_render = not far_ring
    return oc, upd


def marine_snow(n=2500, box=((-20, 20), (-20, 30), (-40, 10)), size=(0.006, 0.022), seed=1, color=(0.75, 0.8, 0.8)):
    rng = np.random.default_rng(seed)
    sm = make_mat('snow', base=color, rough=0.9, caustic=False)
    P(sm).inputs['Emission Color'].default_value = (*color, 1); P(sm).inputs['Emission Strength'].default_value = 0.25
    src = uv_sphere('snow_src', 1.0, 8, 5, sm)
    ob = instancer('SNOW', src)
    P0 = np.stack([rng.uniform(*box[0], n), rng.uniform(*box[1], n), rng.uniform(*box[2], n)], 1)
    S = rng.uniform(*size, n)
    ph = rng.uniform(0, 6.28, (n, 3))
    def upd(t, drift=(0.0, 0.0, -0.05)):
        Pt = P0 + np.array(drift) * t + 0.15 * np.sin(ph + t * 0.6)
        cam = bpy.context.scene.camera
        Ss = S
        if cam is not None:
            d = np.linalg.norm(Pt - np.array(cam.matrix_world.translation), axis=1)
            Ss = S * np.clip((d - 0.8) / 1.5, 0, 1)
        set_points(ob, Pt, Ss)
    upd(0)
    return upd


def shafts(n=26, area=((-30, 30), (-5, 50)), z0=0.0, length=110, elev=62, azim=-30, strength=0.05, seed=2):
    rng = random.Random(seed)
    m = shaft_mat('shaft', strength=strength)
    obs = []
    d = Vector((math.cos(R(elev)) * math.sin(R(azim)), -math.cos(R(elev)) * math.cos(R(azim)), math.sin(R(elev))))
    q = d.to_track_quat('Z', 'Y')
    for i in range(n):
        r = rng.uniform(0.15, 0.9)
        bpy.ops.mesh.primitive_cone_add(vertices=24, radius1=r * 1.6, radius2=r, depth=length, end_fill_type='NOTHING')
        c = bpy.context.object; c.name = f'shaft{i}'
        c.data.materials.append(m)
        top = Vector((rng.uniform(*area[0]), rng.uniform(*area[1]), z0))
        c.rotation_euler = q.to_euler()
        c.location = top - d * (length / 2)
        c.visible_shadow = False; c.visible_diffuse = False; c.visible_glossy = False
        c['phase'] = rng.uniform(0, 6.28)
        obs.append(c)
    def upd(t, s):
        m.node_tree.nodes['strength'].outputs[0].default_value = s
        for c in obs:
            c.scale = (1, 1, 1)
            c.rotation_euler.z = q.to_euler().z + 0.02 * math.sin(t * 0.7 + c['phase'])
    return upd


def bubbles_system(name='BUB'):
    src = uv_sphere(name + '_src', 1.0, 16, 10, bubble_mat())
    return instancer(name, src)


def droplets_system():
    src = uv_sphere('drop_src', 1.0, 12, 8, droplet_mat())
    return instancer('DROPS', src)


def seabed(size=60, res=260, seed=4):
    xs = np.linspace(-size / 2, size / 2, res); ys = np.linspace(-size / 2, size, int(res * 1.5))
    X, Y = np.meshgrid(xs, ys)
    Z = 0.35 * fbm(X * 0.08, Y * 0.08, 4, seed) + 0.05 * fbm(X * 0.6, Y * 0.6, 3, seed + 1)
    # плоская мягкая площадка в центре (место падения)
    rr = np.sqrt(X ** 2 + Y ** 2)
    Z = Z * np.clip((rr - 1.0) / 4.0, 0.15, 1.0)
    m = rock_mat('silt', (0.21, 0.20, 0.19), (0.31, 0.29, 0.26), rough=0.95, scale=1.2, bump=0.3)
    return grid_mesh('SEABED', xs, ys, Z, m)


def trench_walls(seed=5):
    m = rock_mat('rock', (0.12, 0.12, 0.13), (0.26, 0.25, 0.24), rough=0.9, scale=0.25, bump=1.0)
    walls = []
    for side in (-1, 1):
        ys = np.linspace(-80, 260, 240); hs = np.linspace(-2, 130, 120)
        Yg, Hg = np.meshgrid(ys, hs)
        base = 14 + Hg * 0.42  # стены расходятся кверху
        off = (7.0 * fbm(Yg * 0.02, Hg * 0.03, 5, seed + side, ridged=True)
               + 1.8 * np.sin(Hg * 0.35 + fbm(Yg * 0.05, Hg * 0.05, 2, seed + 7) * 3))  # слоистость
        Xw = side * (base + off)
        V = np.stack([Xw, Yg, Hg], -1)
        nx, ny = len(ys), len(hs)
        me = bpy.data.meshes.new('wall')
        Vf = V.reshape(-1, 3)
        idx = np.arange(nx * ny).reshape(ny, nx)
        a = idx[:-1, :-1].ravel(); b = idx[:-1, 1:].ravel(); c = idx[1:, 1:].ravel(); d = idx[1:, :-1].ravel()
        F = np.stack([a, b, c, d], 1) if side < 0 else np.stack([a, d, c, b], 1)
        me.vertices.add(len(Vf)); me.vertices.foreach_set('co', Vf.astype(np.float32).ravel())
        me.loops.add(F.size); me.loops.foreach_set('vertex_index', F.ravel().astype(np.int32))
        me.polygons.add(len(F)); me.polygons.foreach_set('loop_start', (np.arange(len(F)) * 4).astype(np.int32))
        me.polygons.foreach_set('loop_total', np.full(len(F), 4, np.int32))
        me.update(calc_edges=True); me.polygons.foreach_set('use_smooth', np.ones(len(F), bool))
        me.materials.append(m)
        walls.append(new_obj(f'WALL{side}', me))
    return walls


def rocks(n=26, seed=6, spread=18):
    rng = random.Random(seed)
    m = rock_mat('rock_s', (0.16, 0.15, 0.15), (0.3, 0.28, 0.26), rough=0.9, scale=2.0, bump=0.8)
    for i in range(n):
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3, radius=1)
        r = bpy.context.object; r.name = f'rock{i}'
        for v in r.data.vertices:
            p = v.co
            v.co = p * (1 + 0.45 * noise.noise(p * 1.1 + Vector((i * 3.1, 0, 0))) + 0.15 * noise.noise(p * 4.0 + Vector((0, i * 1.7, 0))))
        for p in r.data.polygons:
            p.use_smooth = True
        while True:
            a = rng.uniform(0, 6.28); d = rng.uniform(3.5, spread)
            x, y = math.cos(a) * d, math.sin(a) * d + 4
            if not (y < 2.5 and abs(x) < 7) and math.hypot(x, y) > 6.5:
                break
        s = rng.uniform(0.15, 1.1) * (d / spread + 0.4)
        r.location = (x, y, -0.2 * s)
        r.scale = (s * rng.uniform(0.8, 1.6), s * rng.uniform(0.8, 1.4), s * rng.uniform(0.5, 0.9))
        r.rotation_euler = (rng.uniform(0, 3), rng.uniform(0, 3), rng.uniform(0, 3))
        r.data.materials.append(m)


def area_light(name, loc, target, size=2.0, energy=200, color=(1, 1, 1), spread=180):
    ld = bpy.data.lights.new(name, 'AREA'); ld.size = size; ld.energy = energy; ld.color = color
    try:
        ld.spread = R(spread)
    except Exception:
        pass
    ob = new_obj(name, ld); ob.location = loc
    ob.rotation_euler = look_rot(loc, target)
    return ob


def spot_light(name, loc, target, energy=3000, size_deg=40, blend=0.6, radius=0.4, color=(1, 1, 1)):
    ld = bpy.data.lights.new(name, 'SPOT'); ld.energy = energy; ld.spot_size = R(size_deg)
    ld.spot_blend = blend; ld.shadow_soft_size = radius; ld.color = color
    ob = new_obj(name, ld); ob.location = loc; ob.rotation_euler = look_rot(loc, target)
    return ob


# ================================================================= phone motion helpers
def phone_set(root, pos, rot_deg):
    root.location = pos
    root.rotation_euler = Euler((R(rot_deg[0]), R(rot_deg[1]), R(rot_deg[2])), 'XYZ')


def bake(objs_fn, f0, f1):
    """Ключи камеры и телефона на каждый кадр (для motion blur)."""
    sc = bpy.context.scene
    for f in range(f0 - 1, f1 + 2):
        t = f / FPS
        for ob, fn in objs_fn:
            loc, rot = fn(t)
            key_obj(ob, f, loc=loc, rot=rot)
    for ob, _ in objs_fn:
        linearize(ob)


def cam_fn(path):
    """path(t) -> (eye, target, lens, roll)"""
    def fn(t):
        eye, tgt, lens, roll = path(t)
        return eye, look_rot(eye, tgt, roll)
    return fn


def lens_driver(cam, path, f0, f1):
    for f in range(f0 - 1, f1 + 2):
        cam.data.lens = path(f / FPS)[2]
        cam.data.keyframe_insert('lens', frame=f)


def dof(cam, focus_obj=None, fstop=2.8, dist=None):
    cam.data.dof.use_dof = True
    cam.data.dof.aperture_fstop = fstop
    if focus_obj:
        cam.data.dof.focus_object = focus_obj
    if dist:
        cam.data.dof.focus_distance = dist


# ================================================================= S1: cover → fall → plunge
G_EFF = 7.92
SUN_AZ = -35.0
SKY_ROT = 145.0
T_COVER, T_IMPACT = 0.40, 1.43


def s1_phone(t):
    if t <= T_COVER:
        k = t / T_COVER
        return (0.0, 0.0, 4.3), (90 - 2 * k, -16, 212 + 3 * k)
    if t <= T_IMPACT:
        u = t - T_COVER; k = u / (T_IMPACT - T_COVER)
        z = 4.3 - 0.5 * G_EFF * u * u
        e = ease_io(k)
        return (0.25 * k, 0.15 * k, z), (88 - 52 * e, -16 - 16 * e, 215 + 30 * e)
    u = t - T_IMPACT
    v0, vt, tau = G_EFF * (T_IMPACT - T_COVER), 3.2, 0.35
    z = 0.06 - (vt * u + (v0 - vt) * tau * (1 - math.exp(-u / tau)))
    x = 0.25 + 0.7 * math.sin(1.5 * u)
    return (x, 0.15 + 0.3 * u, z), (36 - 38 * u + 14 * math.sin(3.0 * u), -32 + 10 * math.sin(2.1 * u), 245 + 28 * u)


def s1_cam(t):
    ph = Vector(s1_phone(t)[0])
    if t <= T_COVER:
        k = t / T_COVER
        return (0.0, -5.15 + 0.05 * k, 3.35), (0.0, 0.0, 4.5), 50.0, 0.0
    if t < 1.533:
        k = (t - T_COVER) / (1.533 - T_COVER); e = ease_io(k)
        eye = (0.25 * e, lerp(-5.1, -3.3, e), lerp(3.35, 0.45, k ** 1.25))
        tgt = Vector((0, 0, 4.5)).lerp(ph + Vector((0, 0, -0.5)), ease_io(min(k * 1.25, 1)))
        return eye, tgt[:], lerp(50, 40, e), lerp(0, -5, e)
    u = min((t - 1.533) / (3.47 - 1.533), 1.0); e = ease_io(u)
    eye = (lerp(0.7, 2.3, e), lerp(-3.1, -2.5, e), lerp(-2.0, -11.4, e ** 1.1))
    tgt = ph + Vector((0, 0, lerp(-0.1, 0.5, e)))
    return eye, tgt[:], lerp(36, 30, e), lerp(-5, 8, e)


def ss_(a, b, x):
    return smoothstep(a, b, x)


def build_S1():
    sc = bpy.context.scene
    world('surface', sun_elev=13, sun_rot=SKY_ROT, sky_strength=0.2)
    sun = add_sun(elev=13, azim=SUN_AZ, strength=5.2, angle=0.5)
    kick = area_light('KICK', (3.2, 3.5, 5.6), (0, 0, 4.3), size=2.5, energy=260, color=(1.0, 0.85, 0.7))
    kick.data.use_shadow = False
    sun.data.color = (1.0, 0.78, 0.55)
    oc, wave = ocean_surface()
    phone = build_phone()
    cam = camera(lens=50)
    dof(cam, fstop=4.0)
    focus = empty('FOCUS'); cam.data.dof.focus_object = focus
    f0, f1 = SHOTS['S1']; f1 += HANDLE
    bake([(phone, lambda t: (s1_phone(t)[0], Euler([R(a) for a in s1_phone(t)[1]]))), (cam, cam_fn(s1_cam))], f0, f1)
    lens_driver(cam, s1_cam, f0, f1)
    for f in range(f0 - 1, f1 + 2):   # сдвиг объектива: на обложке телефон ниже заголовка
        cam.data.shift_y = 0.075 * (1 - ss_(0.40, 1.35, f / FPS))
        cam.data.keyframe_insert('shift_y', frame=f)
    snow = marine_snow(1800, box=((-12, 14), (-8, 20), (-30, -0.6)), size=(0.004, 0.014), seed=11, color=(0.8, 0.9, 0.9))
    sh = shafts(n=22, area=((-14, 16), (-2, 30)), z0=0.0, length=60, elev=62, azim=-40, strength=0.035)
    drops = droplets_system(); bubs = bubbles_system()
    rng = np.random.default_rng(5)
    # брызги
    nd = 420
    ang = rng.uniform(0, 6.283, nd); vr = rng.uniform(1.5, 7.0, nd) * rng.choice([1, 1, 1, 0.6], nd)
    vz = rng.uniform(2.0, 8.5, nd) * np.clip(1.3 - vr / 6, 0.3, 1.3)
    rd = rng.uniform(0.006, 0.028, nd); rd[rng.random(nd) < 0.15] *= 1.8
    dl = rng.uniform(0.0, 0.08, nd)
    # пузыри: облако при входе + шлейф
    nb = 650
    bt = T_IMPACT + np.concatenate([rng.uniform(0, 0.25, 380), rng.uniform(0.25, 2.1, nb - 380)])
    br = np.concatenate([rng.uniform(0.008, 0.035, 380), rng.uniform(0.004, 0.018, nb - 380)])
    boff = rng.normal(0, 1, (nb, 3)) * np.array([0.25, 0.25, 0.12])
    brise = rng.uniform(0.8, 2.4, nb) * (br / 0.03) ** 0.5
    bph = rng.uniform(0, 6.28, nb)
    bsrc = np.array([s1_phone(x)[0] for x in bt])

    def update(f):
        t = f / FPS
        wave(t * 0.6 + 3.0)
        under = s1_cam(t)[0][2] < 0
        set_fog(0.03 if under else 0.0, (0.0, 0.07, 0.10), (0.06, 0.34, 0.40))
        bpy.data.objects['OCEAN_FAR'].hide_render = under
        set_above(not under)
        set_caustic(1.1 if under else 0.0, t * 0.5)
        sun.data.energy = 2.4 if under else 5.2
        kick.data.energy = 0.0 if under else 260
        sc.render.use_motion_blur = not (40 <= f <= 52)
        sh(t, 0.035 if under else 0.0)
        snow(t, drift=(0.02, 0.0, 0.03))
        focus.location = s1_phone(t)[0]
        # брызги
        u = t - T_IMPACT - dl
        live = u > 0
        x = np.cos(ang) * (0.35 + vr * u); y = np.sin(ang) * (0.35 + vr * u); z = vz * u - 0.5 * G_EFF * u * u
        live &= (z > -0.05) & (u < 1.6)
        c = np.array(s1_phone(T_IMPACT)[0])
        Pd = np.stack([x + c[0], y + c[1], z], 1)[live]
        V = np.stack([np.cos(ang) * vr, np.sin(ang) * vr, vz - G_EFF * np.maximum(u, 0)], 1)[live]
        if len(Pd):
            Rr, Ss = vel_to_rot_scale(V, rd[live], 0.25 / FPS)
            set_points(drops, Pd, Ss, Rr)
        else:
            set_points(drops, np.zeros((0, 3)))
        # пузыри
        ub = t - bt
        lb = ub > 0
        rise = np.minimum(ub, 3.0)
        Pb = bsrc + boff * (1 + ub[:, None] * 1.5) + np.stack([0.06 * np.sin(bph + ub * 7), 0.06 * np.cos(bph + ub * 6), brise * rise], 1)
        lb &= Pb[:, 2] < -0.03
        if lb.any():
            Vb = np.stack([0.4 * np.cos(bph + ub * 7), -0.4 * np.sin(bph + ub * 6), brise], 1)[lb]
            Rb, Sb = vel_to_rot_scale(Vb, br[lb] * np.minimum(1, ub[lb] * 12 + 0.2), 1 / FPS)
            set_points(bubs, Pb[lb], Sb, Rb)
        else:
            set_points(bubs, np.zeros((0, 3)))
    return dict(range=(f0, f1), update=update, phone=phone, cam=cam)


# ================================================================= S2: 6 метров
def s2_phone(t):
    u = t - 3.5
    return (0.2 * math.sin(0.6 * u), 0.0, -50.5 - 2.0 * u), (78 + 16 * math.sin(1.25 * u), 9 * math.sin(0.9 * u + 0.5), 18 + 7 * u)


def s2_cam(t):
    u = t - 3.5; k = u / 4.9; e = ease_io(k)
    ph = Vector(s2_phone(t)[0])
    th = R(lerp(-28, 22, e)); dist = lerp(4.9, 3.7, e)
    eye = ph + Vector((math.sin(th) * dist, -math.cos(th) * dist, lerp(-1.3, -0.5, e)))
    return eye[:], (ph + Vector((0, 0, lerp(0.55, 0.25, e))))[:], 40.0, lerp(-4, 3, e)


def build_S2():
    world('surface', sun_elev=55, sun_rot=200, sky_strength=0.2)
    sun = add_sun(elev=62, azim=-40, strength=3.0)
    oc, wave = ocean_surface(far_ring=False)
    set_above(False)
    phone = build_phone(); cam = camera(lens=40); dof(cam, phone, fstop=2.8)
    f0, f1 = SHOTS['S2']; f1 += HANDLE
    bake([(phone, lambda t: (s2_phone(t)[0], Euler([R(a) for a in s2_phone(t)[1]]))), (cam, cam_fn(s2_cam))], f0, f1)
    snow = marine_snow(2600, box=((-12, 12), (-10, 14), (-68, -44)), size=(0.004, 0.016), seed=21, color=(0.82, 0.9, 0.9))
    sh = shafts(n=30, area=((-25, 25), (-10, 45)), z0=0.0, length=120, elev=62, azim=-40, strength=0.05, seed=3)
    bubs = bubbles_system()
    rng = np.random.default_rng(9); nb = 60
    bt = 3.5 + rng.uniform(-1.5, 5.0, nb); br = rng.uniform(0.005, 0.02, nb); bph = rng.uniform(0, 6.28, nb)
    loc_off = rng.normal(0, 1, (nb, 3)) * np.array([0.25, 0.08, 0.5])

    def update(f):
        t = f / FPS
        wave(t * 0.6 + 3.0)
        set_fog(0.022, (0.0, 0.06, 0.10), (0.07, 0.36, 0.44), fogmax=0.93)
        set_caustic(0.9, t * 0.5)
        sh(t, 0.05)
        snow(t, drift=(0.02, 0.0, 0.05))
        ub = t - bt; lb = ub > 0
        src = np.array([s2_phone(x)[0] for x in bt])
        Pb = src + loc_off + np.stack([0.05 * np.sin(bph + ub * 6), 0.05 * np.cos(bph + ub * 5), 1.6 * ub], 1)
        if lb.any():
            V = np.stack([np.zeros(nb), np.zeros(nb), np.full(nb, 1.6)], 1)[lb]
            Rb, Sb = vel_to_rot_scale(V, br[lb], 1 / FPS); Sb[:, 2] = Sb[:, 0] * 0.85
            set_points(bubs, Pb[lb], Sb, Rb)
        else:
            set_points(bubs, np.zeros((0, 3)))
    return dict(range=(f0, f1), update=update, phone=phone, cam=cam)


# ================================================================= S3: взгляд в бездну (сверху)
def s3_phone(t):
    u = t - 8.43
    return (0.15 * u, -0.1 * u, -63.4 - 6.5 * u - 4.2 * u * u), (8 * math.sin(2 * u), 6 * math.sin(1.6 * u), 30 + 40 * u)


def s3_cam(t):
    u = t - 8.43
    eye = (0.0, 0.0, -61.6 - 1.4 * u)
    ph = s3_phone(t)[0]
    tgt = (ph[0] * 0.6 + 0.0, ph[1] * 0.6 + 0.001, eye[2] - 10)
    return eye, tgt, 32.0, 10 * u + 5


def build_S3():
    world('underwater')
    sun = add_sun(elev=70, azim=-30, strength=2.2)
    phone = build_phone(); cam = camera(lens=32); dof(cam, phone, fstop=5.6)
    f0, f1 = SHOTS['S3']; f1 += HANDLE
    bake([(phone, lambda t: (s3_phone(t)[0], Euler([R(a) for a in s3_phone(t)[1]]))), (cam, cam_fn(s3_cam))], f0, f1)
    snow = marine_snow(3500, box=((-10, 10), (-10, 10), (-110, -60)), size=(0.006, 0.02), seed=31, color=(0.75, 0.85, 0.9))
    sh = shafts(n=40, area=((-14, 14), (-14, 14)), z0=-55, length=90, elev=78, azim=-30, strength=0.14, seed=4)

    def update(f):
        t = f / FPS; u = t - 8.43
        k = u / 1.6
        set_fog(lerp(0.028, 0.034, k), (0.0, lerp(0.035, 0.022, k), lerp(0.075, 0.055, k)), (0.03, 0.2, 0.3))
        set_caustic(lerp(0.5, 0.2, k), t * 0.5)
        sun.data.energy = lerp(2.2, 1.6, k)
        sh(t, lerp(0.14, 0.08, k))
        snow(t, drift=(0.0, 0.0, 0.08))
    return dict(range=(f0, f1), update=update, phone=phone, cam=cam)


# ================================================================= S4: 1000 метров
def s4_phone(t):
    u = t - 10.07
    return (0.0, 0.0, -1.7 * u), (64 + 10 * math.sin(0.8 * u), -12 + 6 * math.sin(0.6 * u), -20 + 7 * u)


def s4_cam(t):
    u = t - 10.07
    ph = Vector(s4_phone(t)[0])
    k = ease_io(min(u / 3.1, 1.0))
    th = R(lerp(-55, -18, k) + 6 * max(u - 3.1, 0))
    dist = lerp(15.0, 2.05, k) - 0.12 * max(u - 3.1, 0)
    eye = ph + Vector((math.sin(th) * dist, -math.cos(th) * dist, lerp(4.5, 0.35, k)))
    tgt = ph + Vector((lerp(-1.6, 0.1, k), 0, lerp(-1.4, 0.05, k)))
    return eye[:], tgt[:], lerp(30, 42, k), lerp(-8, 2, k)


def build_S4():
    world('underwater')
    phone = build_phone(); cam = camera(); dof(cam, phone, fstop=2.4)
    f0, f1 = SHOTS['S4']; f1 += HANDLE
    bake([(phone, lambda t: (s4_phone(t)[0], Euler([R(a) for a in s4_phone(t)[1]]))), (cam, cam_fn(s4_cam))], f0, f1)
    lens_driver(cam, s4_cam, f0, f1)
    # склон слева
    xs = np.linspace(-30, 30, 160); ys = np.linspace(-40, 30, 160)
    X, Y = np.meshgrid(xs, ys)
    Zw = 4.0 * fbm(X * 0.05, Y * 0.05, 5, 41, ridged=True) + 0.8 * fbm(X * 0.3, Y * 0.3, 3, 42)
    wall = grid_mesh('SLOPE', xs, ys, Zw, rock_mat('rock4', (0.2, 0.21, 0.22), (0.38, 0.37, 0.35), scale=0.3, bump=0.9))
    wall.rotation_euler = (0, R(-72), 0); wall.location = (7.5, 8, -8)
    key = area_light('KEY', (2.2, -2.4, 2.4), (0, 0, 0), size=3.5, energy=110, color=(1.0, 0.95, 0.88))
    key.data.shape = 'DISK'
    moon = add_sun(elev=55, azim=-120, strength=0.5); moon.data.color = (0.55, 0.7, 1.0)
    moon.data.use_shadow = False
    set_screen(gain=1.6)
    rim = area_light('RIM', (-2.0, 3.0, 1.2), (0, 0, 0), size=2.0, energy=60, color=(0.55, 0.75, 1.0))
    fill = area_light('FILL', (0, 0, 40), (0, 0, 0), size=40, energy=1600, color=(0.35, 0.55, 0.9))
    for L in (key, rim):
        L.parent = None
    snow = marine_snow(4500, box=((-14, 14), (-14, 14), (-16, 8)), size=(0.005, 0.02), seed=41, color=(0.8, 0.82, 0.85))
    rng = np.random.default_rng(44)
    nsh = 900  # «оболочка» частиц, сжимающаяся к телефону (визуализация давления со всех сторон)
    dirs = rng.normal(0, 1, (nsh, 3)); dirs /= np.linalg.norm(dirs, axis=1)[:, None]
    rad0 = rng.uniform(1.4, 3.2, nsh); ssz = rng.uniform(0.004, 0.011, nsh)
    shm = make_mat('shellp', base=(0.85, 0.9, 0.95), rough=0.8, caustic=False)
    P(shm).inputs['Emission Color'].default_value = (0.8, 0.9, 1.0, 1); P(shm).inputs['Emission Strength'].default_value = 0.6
    src = uv_sphere('shell_src', 1.0, 8, 5, shm)
    shell = instancer('SHELL', src)

    def update(f):
        t = f / FPS; u = t - 10.07
        ph = Vector(s4_phone(t)[0])
        set_fog(0.045, (0.0, 0.006, 0.016), (0.004, 0.034, 0.07))
        set_caustic(0.0, t)
        snow(t, drift=(0.0, 0.0, 0.1))
        key.location = ph + Vector((3.2, 1.2, 2.6)); key.rotation_euler = look_rot(key.location, ph)
        rim.location = ph + Vector((-2.0, 3.0, 1.2)); rim.rotation_euler = look_rot(rim.location, ph)
        fill.location = ph + Vector((0, 0, 40))
        # сжатие частиц к телефону 11.9..14.8 с
        k = smoothstep(11.9, 14.8, t)
        a = smoothstep(11.6, 12.3, t) * (1 - smoothstep(14.6, 14.9, t))
        if a > 0.01:
            rr = rad0 * (1 - 0.62 * k) + 0.05 * np.sin(rad0 * 9 + t * 3)
            Pp = np.array(ph) + dirs * rr[:, None] * np.array([0.75, 0.75, 1.3])
            set_points(shell, Pp, ssz * a)
        else:
            set_points(shell, np.zeros((0, 3)))
    return dict(range=(f0, f1), update=update, phone=phone, cam=cam)


# ================================================================= S5..S9: Марианская впадина
REST_POS = (0.0, 0.0, 0.052)
REST_ROT = (1.5, -2.0, 28.0)
T_LAND = 16.97


def trench_phone(t):
    if t < 16.6:  # широкий план — далеко вверху
        u = t - 14.9
        q = Vector((-0.55, -0.72, 0.42)).to_track_quat('Z', 'Y') @ Euler((R(14 * math.sin(1.6 * u)), R(10 * math.sin(1.1 * u)), R(-15 + 18 * u))).to_quaternion()
        e = q.to_euler('XYZ')
        return (0.6 - 0.2 * u, 3.0, 24.0 - 2.4 * u), (math.degrees(e.x), math.degrees(e.y), math.degrees(e.z))
    if t < T_LAND:
        u = (T_LAND - t)
        z = REST_POS[2] + 3.6 * u + 6.0 * u * u
        return (REST_POS[0] - 0.4 * u, REST_POS[1] + 0.25 * u, z), (REST_ROT[0] + 26 * u, REST_ROT[1] - 18 * u, REST_ROT[2] - 30 * u)
    u = t - T_LAND
    s = math.exp(-u * 7) * math.sin(u * 22) * 1.2   # лёгкое оседание в ил
    return (REST_POS[0], REST_POS[1], REST_POS[2] - 0.004 * min(u * 4, 1)), (REST_ROT[0] + s, REST_ROT[1] - s * 0.6, REST_ROT[2])


def s5_cam(t):
    u = (t - 14.9) / 1.67; e = ease_io(u)
    ph = Vector(trench_phone(t)[0])
    eye = ph + Vector((lerp(-3.4, -2.6, e), lerp(-4.6, -3.9, e), lerp(2.4, 2.0, e)))
    tgt = ph + Vector((0, 0, -0.35))
    return eye[:], tgt[:], 30.0, lerp(-6, -2, e)


def s6_cam(t):
    u = (t - 16.6) / 1.77; e = ease_io(u)
    eye = (lerp(1.8, 1.4, e), lerp(-3.1, -2.4, e), lerp(1.35, 1.25, e))
    tgt = (0.0, 0.15, lerp(0.7, 0.05, ease_io(min(u * 2.2, 1))))
    return eye, tgt, 40.0, lerp(-3, 0, e)


def s7_cam(t):
    u = (t - 18.4) / 2.93; e = ease_io(u)
    th = R(lerp(8, 38, e)); dist = lerp(2.5, 1.95, e)
    eye = (math.sin(th) * dist, -math.cos(th) * dist, lerp(1.15, 1.0, e))
    return eye, (0.05, -0.1, 0.05), 45.0, lerp(3, 0, e)


def s8_cam(t):
    u = (t - 21.37) / 4.5; e = ease_io(u)
    th = R(lerp(14, 30, e)); dist = lerp(0.95, 0.75, e)
    eye = (math.sin(th) * dist, -math.cos(th) * dist, lerp(2.05, 1.62, e))
    return eye, (0.04, -0.08, 0.04), 45.0, lerp(-8, -3, e)


def s9_cam(t):
    u = (t - 25.9) / 9.57; e = ease_io(min(u * 1.2, 1.0))
    th = R(lerp(30, 8, e)); dist = lerp(0.75, 4.8, e)
    eye = (math.sin(th) * dist, -math.cos(th) * dist, lerp(1.62, 2.5, e))
    tgt = (lerp(0.04, 0.0, e), lerp(-0.08, 0.9, e), lerp(0.04, 0.35, e))
    return eye, tgt, lerp(45, 32, e), lerp(-3, 0, e)


CAMS = {'S5': s5_cam, 'S6': s6_cam, 'S7': s7_cam, 'S8': s8_cam, 'S9': s9_cam}


def soft_mat(name, color, opacity=0.3):
    m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    from common import _n
    out = _n(nt, 'ShaderNodeOutputMaterial')
    lw = _n(nt, 'ShaderNodeLayerWeight'); lw.inputs['Blend'].default_value = 0.5
    inv = _n(nt, 'ShaderNodeMath', operation='SUBTRACT'); inv.inputs[0].default_value = 1.0
    nt.links.new(lw.outputs['Facing'], inv.inputs[1])
    pw = _n(nt, 'ShaderNodeMath', operation='POWER'); pw.inputs[1].default_value = 3.5
    nt.links.new(inv.outputs[0], pw.inputs[0])
    op = _n(nt, 'ShaderNodeValue', name='opacity'); op.outputs[0].default_value = opacity
    mu = _n(nt, 'ShaderNodeMath', operation='MULTIPLY'); nt.links.new(pw.outputs[0], mu.inputs[0]); nt.links.new(op.outputs[0], mu.inputs[1])
    df = _n(nt, 'ShaderNodeBsdfDiffuse'); df.inputs['Color'].default_value = (*color, 1)
    tr = _n(nt, 'ShaderNodeBsdfTransparent')
    fg = _n(nt, 'ShaderNodeGroup'); fg.node_tree = fog_group(); nt.links.new(df.outputs[0], fg.inputs[0])
    ms = _n(nt, 'ShaderNodeMixShader'); nt.links.new(mu.outputs[0], ms.inputs[0])
    nt.links.new(tr.outputs[0], ms.inputs[1]); nt.links.new(fg.outputs[0], ms.inputs[2])
    nt.links.new(ms.outputs[0], out.inputs['Surface'])
    try:
        m.surface_render_method = 'BLENDED'
    except Exception:
        pass
    return m


EXPO = {'S1': 0.0, 'S2': 0.0, 'S3': 0.3, 'S4': 0.7, 'S5': 1.7, 'S6': 1.0, 'S7': 0.9, 'S8': 0.9, 'S9': 1.1}


def build_trench(shot):
    world('underwater')
    phone = build_phone(); cam = camera()
    set_screen(gain=0.45 if shot != 'S5' else 0.9)
    f0, f1 = SHOTS[shot]; f1 += HANDLE
    path = CAMS[shot]
    bake([(phone, lambda t: (trench_phone(t)[0], Euler([R(a) for a in trench_phone(t)[1]]))), (cam, cam_fn(path))], f0, f1)
    lens_driver(cam, path, f0, f1)
    dof(cam, phone, fstop={'S5': 5.6, 'S6': 3.2, 'S7': 2.8, 'S8': 4.0, 'S9': 4.5}[shot])
    seabed(); trench_walls(); rocks()
    key = spot_light('KEY', (2.8, -4.2, 7.5), (0, 0.3, 0), energy=650, size_deg=62, blend=1.0, radius=0.25, color=(1.0, 0.95, 0.88))
    rim = area_light('RIM', (-2.5, 3.5, 1.4), (0, 0, 0.1), size=2.0, energy=45, color=(0.55, 0.72, 1.0))
    rim.data.shape = 'DISK'; rim.data.size = 3.0
    rim.data.specular_factor = 0.08   # no hard square glare on the glass
    rim.data.use_shadow = False
    moon = add_sun(elev=38, azim=115, strength=0.5 if shot == 'S5' else 0.22); moon.data.color = (0.5, 0.66, 1.0)
    moon.data.use_shadow = False
    if shot == 'S5':
        follow = spot_light('FOLLOW', (3, -3, 40), (0, 3, 28), energy=700, size_deg=34, blend=0.9, radius=0.5, color=(1, 0.95, 0.9))
    snow = marine_snow(2600 if shot != 'S5' else 3600, box=((-10, 10), (-8, 26), (-0.3, 36 if shot == 'S5' else 7)),
                       size=(0.003, 0.012), seed=51, color=(0.8, 0.8, 0.78))
    rng = np.random.default_rng(55)
    # облако ила: мягкие объёмные клубы + мелкая взвесь
    nbl = 90
    ba = rng.uniform(0, 6.283, nbl); bv = rng.uniform(0.4, 1.6, nbl); bz = rng.uniform(0.04, 0.35, nbl); brr = rng.uniform(0.08, 0.28, nbl)
    smat = soft_mat('siltcloud', (0.42, 0.40, 0.36), 0.0)
    bsrc = uv_sphere('blob_src', 1.0, 16, 10, smat)
    blobs = instancer('SILTBLOBS', bsrc)
    nf = 500
    fa = rng.uniform(0, 6.283, nf); fv = rng.uniform(0.3, 1.9, nf); fz = rng.uniform(0.02, 0.5, nf); fs = rng.uniform(0.003, 0.007, nf)
    fsrc = uv_sphere('fine_src', 1.0, 6, 4, make_mat('siltp', base=(0.5, 0.48, 0.44), rough=1.0, caustic=False))
    fine = instancer('SILTFINE', fsrc)
    bubs = bubbles_system()
    nb = 150
    b_local = np.array([[rng.uniform(-0.2, 0.2), -0.73, 0.0] for _ in range(nb // 2)] +
                       [[0.21 + rng.normal(0, 0.1), -0.24 + rng.normal(0, 0.12), 0.05] for _ in range(nb - nb // 2)])
    b_t0 = np.concatenate([rng.uniform(19.6, 26.0, nb // 2), rng.uniform(22.4, 27.0, nb - nb // 2)])
    b_r = rng.uniform(0.004, 0.014, nb); b_ph = rng.uniform(0, 6.28, nb)

    def update(f):
        t = f / FPS
        set_fog(0.06 if shot != 'S5' else 0.022, (0.0, 0.006, 0.015), (0.005, 0.03, 0.058))
        set_caustic(0.0, t)
        snow(t, drift=(0.03, 0.02, -0.04))
        if shot == 'S5':
            ph = Vector(trench_phone(t)[0])
            follow.location = ph + Vector((2.5, -2.5, 9)); follow.rotation_euler = look_rot(follow.location, ph)
        set_bend(phone, 2.0 * smoothstep(19.0, 21.2, t) + 2.0 * smoothstep(22.3, 24.5, t))
        crack = smoothstep(22.3, 23.95, t) ** 0.8
        on = 1.0
        if t > 23.45:
            fl = 0.5 + 0.5 * math.sin(t * 61.0) * math.sin(t * 23.0)
            on = (1 - smoothstep(23.45, 24.3, t)) * (0.35 + 0.65 * fl)
        set_screen(on, crack)
        u = t - T_LAND
        if 0 < u < 20:
            k = 1 - math.exp(-u * 1.8)
            r = 0.45 + bv * k * 0.9
            Pb = np.stack([np.cos(ba) * r, np.sin(ba) * r * 1.3, bz * (0.4 + 0.8 * k)], 1)
            set_points(blobs, Pb, brr * (0.5 + 1.2 * k))
            smat.node_tree.nodes['opacity'].outputs[0].default_value = 0.2 * math.exp(-u * 0.45) * min(u * 8, 1)
            rf = 0.4 + fv * k
            Pf = np.stack([np.cos(fa) * rf, np.sin(fa) * rf * 1.3, np.maximum(0.004, fz * (0.3 + 0.9 * k) - 0.015 * u)], 1)
            set_points(fine, Pf, fs)
        else:
            set_points(blobs, np.zeros((0, 3))); set_points(fine, np.zeros((0, 3)))
        ub = t - b_t0; lb = ub > 0
        if lb.any():
            M = phone.matrix_world
            P0 = np.array([(M @ Vector(p))[:] for p in b_local])
            Pb2 = P0 + np.stack([0.03 * np.sin(b_ph + ub * 6), 0.03 * np.cos(b_ph + ub * 5), 0.9 * ub], 1)
            V = np.zeros((nb, 3)); V[:, 2] = 0.9
            Rb, Sb = vel_to_rot_scale(V[lb], b_r[lb], 1 / FPS)
            set_points(bubs, Pb2[lb], Sb, Rb)
        else:
            set_points(bubs, np.zeros((0, 3)))
    return dict(range=(f0, f1), update=update, phone=phone, cam=cam)


def _expo(fn, shot):
    def w():
        r = fn(); bpy.context.scene.view_settings.exposure = EXPO[shot]; return r
    return w


BUILDERS = {'S1': build_S1, 'S2': build_S2, 'S3': build_S3, 'S4': build_S4,
            'S5': lambda: build_trench('S5'), 'S6': lambda: build_trench('S6'), 'S7': lambda: build_trench('S7'),
            'S8': lambda: build_trench('S8'), 'S9': lambda: build_trench('S9')}
BUILDERS = {k: _expo(v, k) for k, v in BUILDERS.items()}
