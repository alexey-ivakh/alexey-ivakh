"""NEYVIO 002 — общие компоненты сцены Blender (bpy 5.3, Cycles CPU).
Единицы: 1 BU = 10 см (высота iPhone 16 = 1.476 BU). Поверхность воды z=0.
"""
import bpy, bmesh, math, os, random
from mathutils import Vector, Matrix, Euler, noise
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS = os.path.join(ROOT, 'fonts')
ASSETS = os.path.join(ROOT, 'assets')
FPS = 30


# ----------------------------------------------------------------- scene
def reset(samples=32, engine='EEVEE', taa=8):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    c = sc.cycles
    c.device = 'CPU'
    c.samples = samples
    c.use_adaptive_sampling = True
    c.adaptive_threshold = 0.04
    c.use_denoising = True
    try:
        c.denoiser = 'OPENIMAGEDENOISE'
    except Exception:
        pass
    c.max_bounces = 8; c.diffuse_bounces = 2; c.glossy_bounces = 3
    c.transmission_bounces = 8; c.transparent_max_bounces = 24; c.volume_bounces = 0
    c.caustics_reflective = False; c.caustics_refractive = False
    c.blur_glossy = 1.0
    c.sample_clamp_indirect = 4.0
    sc.render.resolution_x = 1080; sc.render.resolution_y = 1920
    sc.render.resolution_percentage = 100
    sc.render.fps = FPS
    sc.render.use_motion_blur = True
    sc.render.motion_blur_shutter = 0.35
    sc.render.image_settings.file_format = 'PNG'
    sc.render.image_settings.color_mode = 'RGB'
    sc.view_settings.view_transform = 'AgX'
    for look in ('AgX - Medium High Contrast', 'Medium High Contrast'):
        try:
            sc.view_settings.look = look; break
        except Exception:
            pass
    sc.render.film_transparent = False
    if engine == 'EEVEE':
        sc.render.engine = 'BLENDER_EEVEE'
        e = sc.eevee
        e.taa_render_samples = taa
        e.use_raytracing = True
        try:
            e.ray_tracing_method = 'SCREEN'
            e.ray_tracing_options.resolution_scale = '2'
        except Exception:
            pass
        e.shadow_ray_count = 1; e.shadow_step_count = 4
        sc.render.motion_blur_shutter = 0.4
    return sc


def link(ob, coll=None):
    (coll or bpy.context.scene.collection).objects.link(ob)
    return ob


def new_obj(name, me):
    return link(bpy.data.objects.new(name, me))


def empty(name, loc=(0, 0, 0)):
    e = bpy.data.objects.new(name, None)
    e.location = loc
    return link(e)


# ----------------------------------------------------------------- shader helpers
def _n(nt, typ, **kw):
    n = nt.nodes.new(typ)
    for k, v in kw.items():
        setattr(n, k, v)
    return n


def fog_group():
    """Дистанционная подводная дымка: mix(surface, emission(fogcolor), 1-exp(-d*k))."""
    if 'UWFog' in bpy.data.node_groups:
        return bpy.data.node_groups['UWFog']
    g = bpy.data.node_groups.new('UWFog', 'ShaderNodeTree')
    g.interface.new_socket('Shader', in_out='INPUT', socket_type='NodeSocketShader')
    g.interface.new_socket('Shader', in_out='OUTPUT', socket_type='NodeSocketShader')
    gi = _n(g, 'NodeGroupInput'); go = _n(g, 'NodeGroupOutput')
    cam = _n(g, 'ShaderNodeCameraData')
    dens = _n(g, 'ShaderNodeValue', name='density'); dens.outputs[0].default_value = 0.0
    fmax = _n(g, 'ShaderNodeValue', name='fogmax'); fmax.outputs[0].default_value = 1.0
    m1 = _n(g, 'ShaderNodeMath', operation='MULTIPLY')
    g.links.new(cam.outputs['View Distance'], m1.inputs[0]); g.links.new(dens.outputs[0], m1.inputs[1])
    m2 = _n(g, 'ShaderNodeMath', operation='MULTIPLY'); m2.inputs[1].default_value = -1.0
    g.links.new(m1.outputs[0], m2.inputs[0])
    ex = _n(g, 'ShaderNodeMath', operation='EXPONENT'); g.links.new(m2.outputs[0], ex.inputs[0])
    inv = _n(g, 'ShaderNodeMath', operation='SUBTRACT'); inv.inputs[0].default_value = 1.0
    g.links.new(ex.outputs[0], inv.inputs[1])
    mn = _n(g, 'ShaderNodeMath', operation='MINIMUM')
    g.links.new(inv.outputs[0], mn.inputs[0]); g.links.new(fmax.outputs[0], mn.inputs[1])
    # цвет дымки зависит от направления луча (вверх светлее)
    geo = _n(g, 'ShaderNodeNewGeometry')
    sep = _n(g, 'ShaderNodeSeparateXYZ'); g.links.new(geo.outputs['Incoming'], sep.inputs[0])
    neg = _n(g, 'ShaderNodeMath', operation='MULTIPLY'); neg.inputs[1].default_value = -1.0
    g.links.new(sep.outputs['Z'], neg.inputs[0])
    mr = _n(g, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP')
    mr.inputs['From Min'].default_value = -0.35; mr.inputs['From Max'].default_value = 1.0
    g.links.new(neg.outputs[0], mr.inputs['Value'])
    cd = _n(g, 'ShaderNodeRGB', name='deep'); cu = _n(g, 'ShaderNodeRGB', name='up')
    mix = _n(g, 'ShaderNodeMix', data_type='RGBA')
    g.links.new(mr.outputs[0], mix.inputs['Factor'])
    g.links.new(cd.outputs[0], mix.inputs[6]); g.links.new(cu.outputs[0], mix.inputs[7])
    em = _n(g, 'ShaderNodeEmission'); g.links.new(mix.outputs[2], em.inputs['Color'])
    ms = _n(g, 'ShaderNodeMixShader')
    g.links.new(mn.outputs[0], ms.inputs[0]); g.links.new(gi.outputs[0], ms.inputs[1])
    g.links.new(em.outputs[0], ms.inputs[2]); g.links.new(ms.outputs[0], go.inputs[0])
    return g


def caustic_group():
    """Каустика от поверхности: эмиссия = base * паутина Вороного * сила * max(N.z,0)."""
    if 'Caustic' in bpy.data.node_groups:
        return bpy.data.node_groups['Caustic']
    g = bpy.data.node_groups.new('Caustic', 'ShaderNodeTree')
    g.interface.new_socket('Color', in_out='INPUT', socket_type='NodeSocketColor')
    g.interface.new_socket('Shader', in_out='OUTPUT', socket_type='NodeSocketShader')
    gi = _n(g, 'NodeGroupInput'); go = _n(g, 'NodeGroupOutput')
    tc = _n(g, 'ShaderNodeTexCoord')
    st = _n(g, 'ShaderNodeValue', name='strength'); st.outputs[0].default_value = 0.0
    tm = _n(g, 'ShaderNodeValue', name='time'); tm.outputs[0].default_value = 0.0
    scl = _n(g, 'ShaderNodeVectorMath', operation='SCALE'); scl.inputs['Scale'].default_value = 0.9
    g.links.new(tc.outputs['Object'] if False else _n(g, 'ShaderNodeNewGeometry').outputs['Position'], scl.inputs[0])
    vals = []
    for i, (s, sp) in enumerate(((1.0, 1.0), (1.7, 1.37))):
        v = _n(g, 'ShaderNodeTexVoronoi', voronoi_dimensions='4D', feature='DISTANCE_TO_EDGE')
        v.inputs['Scale'].default_value = s
        g.links.new(scl.outputs[0], v.inputs['Vector'])
        mt = _n(g, 'ShaderNodeMath', operation='MULTIPLY'); mt.inputs[1].default_value = sp
        g.links.new(tm.outputs[0], mt.inputs[0]); g.links.new(mt.outputs[0], v.inputs['W'])
        mr = _n(g, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP')
        mr.inputs['From Min'].default_value = 0.09; mr.inputs['From Max'].default_value = 0.0
        g.links.new(v.outputs['Distance'], mr.inputs['Value'])
        vals.append(mr)
    ad = _n(g, 'ShaderNodeMath', operation='ADD')
    g.links.new(vals[0].outputs[0], ad.inputs[0]); g.links.new(vals[1].outputs[0], ad.inputs[1])
    geo = _n(g, 'ShaderNodeNewGeometry'); sep = _n(g, 'ShaderNodeSeparateXYZ')
    g.links.new(geo.outputs['Normal'], sep.inputs[0])
    cl = _n(g, 'ShaderNodeClamp'); g.links.new(sep.outputs['Z'], cl.inputs[0])
    m1 = _n(g, 'ShaderNodeMath', operation='MULTIPLY'); g.links.new(ad.outputs[0], m1.inputs[0]); g.links.new(cl.outputs[0], m1.inputs[1])
    m2 = _n(g, 'ShaderNodeMath', operation='MULTIPLY'); g.links.new(m1.outputs[0], m2.inputs[0]); g.links.new(st.outputs[0], m2.inputs[1])
    em = _n(g, 'ShaderNodeEmission'); g.links.new(gi.outputs[0], em.inputs['Color']); g.links.new(m2.outputs[0], em.inputs['Strength'])
    g.links.new(em.outputs[0], go.inputs[0])
    return g


def make_mat(name, base=(0.8, 0.8, 0.8), metallic=0.0, rough=0.5, coat=0.0, coat_rough=0.03,
             transmission=0.0, ior=1.45, spec=0.5, caustic=True, fog=True, thin_film=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = _n(nt, 'ShaderNodeOutputMaterial')
    p = _n(nt, 'ShaderNodeBsdfPrincipled')
    p.inputs['Base Color'].default_value = (*base, 1)
    p.inputs['Metallic'].default_value = metallic
    p.inputs['Roughness'].default_value = rough
    p.inputs['IOR'].default_value = ior
    p.inputs['Coat Weight'].default_value = coat
    p.inputs['Coat Roughness'].default_value = coat_rough
    p.inputs['Transmission Weight'].default_value = transmission
    p.inputs['Specular IOR Level'].default_value = spec
    if thin_film:
        p.inputs['Thin Film Thickness'].default_value = thin_film
        p.inputs['Thin Film IOR'].default_value = 1.38
    sh = p.outputs[0]
    if caustic:
        cg = _n(nt, 'ShaderNodeGroup'); cg.node_tree = caustic_group(); cg.name = 'caustic'
        cg.inputs[0].default_value = (*base, 1)
        add = _n(nt, 'ShaderNodeAddShader')
        nt.links.new(sh, add.inputs[0]); nt.links.new(cg.outputs[0], add.inputs[1])
        sh = add.outputs[0]
    if fog:
        fg = _n(nt, 'ShaderNodeGroup'); fg.node_tree = fog_group(); fg.name = 'fog'
        nt.links.new(sh, fg.inputs[0]); sh = fg.outputs[0]
    nt.links.new(sh, out.inputs['Surface'])
    m['principled'] = p.name
    if transmission > 0:
        try:
            m.use_raytrace_refraction = True
            m.surface_render_method = 'DITHERED'
        except Exception:
            pass
    return m


def P(m):
    return m.node_tree.nodes[m['principled']]


def set_fog(density, deep, up, fogmax=1.0):
    g = fog_group()
    g.nodes['density'].outputs[0].default_value = density
    g.nodes['fogmax'].outputs[0].default_value = fogmax
    g.nodes['deep'].outputs[0].default_value = (*deep, 1)
    g.nodes['up'].outputs[0].default_value = (*up, 1)
    w = bpy.context.scene.world
    if w and 'uw_deep' in w.node_tree.nodes:
        w.node_tree.nodes['uw_deep'].outputs[0].default_value = (*deep, 1)
        w.node_tree.nodes['uw_up'].outputs[0].default_value = (*up, 1)


def set_above(flag):
    w = bpy.context.scene.world
    if w and 'above' in w.node_tree.nodes:
        w.node_tree.nodes['above'].outputs[0].default_value = 1.0 if flag else 0.0


def set_caustic(strength, t):
    g = caustic_group()
    g.nodes['strength'].outputs[0].default_value = strength
    g.nodes['time'].outputs[0].default_value = t


# ----------------------------------------------------------------- world
def world(kind='underwater', sun_elev=38.0, sun_rot=200.0, sky_strength=1.0):
    w = bpy.data.worlds.new('World'); bpy.context.scene.world = w
    w.use_nodes = True; nt = w.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = _n(nt, 'ShaderNodeOutputWorld')
    tc = _n(nt, 'ShaderNodeTexCoord')
    sep = _n(nt, 'ShaderNodeSeparateXYZ'); nt.links.new(tc.outputs['Generated'], sep.inputs[0])
    mr = _n(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP')
    mr.inputs['From Min'].default_value = -0.35; mr.inputs['From Max'].default_value = 1.0
    nt.links.new(sep.outputs['Z'], mr.inputs['Value'])
    cd = _n(nt, 'ShaderNodeRGB', name='uw_deep'); cu = _n(nt, 'ShaderNodeRGB', name='uw_up')
    cd.outputs[0].default_value = (0.0, 0.02, 0.04, 1); cu.outputs[0].default_value = (0.02, 0.1, 0.16, 1)
    mix = _n(nt, 'ShaderNodeMix', data_type='RGBA')
    nt.links.new(mr.outputs[0], mix.inputs['Factor'])
    nt.links.new(cd.outputs[0], mix.inputs[6]); nt.links.new(cu.outputs[0], mix.inputs[7])
    bg_uw = _n(nt, 'ShaderNodeBackground'); nt.links.new(mix.outputs[2], bg_uw.inputs['Color'])
    if kind == 'underwater':
        nt.links.new(bg_uw.outputs[0], out.inputs[0])
        return w
    sky = _n(nt, 'ShaderNodeTexSky', name='sky')
    sky.sky_type = 'MULTIPLE_SCATTERING'
    sky.sun_elevation = math.radians(sun_elev); sky.sun_rotation = math.radians(sun_rot)
    try:
        sky.altitude = 10; sky.air_density = 1.0; sky.aerosol_density = 0.5; sky.ozone_density = 1.0; sky.sun_disc = False
    except Exception:
        pass
    bgs = _n(nt, 'ShaderNodeBackground', name='skybg'); nt.links.new(sky.outputs[0], bgs.inputs['Color'])
    bgs.inputs['Strength'].default_value = sky_strength
    gt = _n(nt, 'ShaderNodeMath', operation='GREATER_THAN'); gt.inputs[1].default_value = -0.002
    nt.links.new(sep.outputs['Z'], gt.inputs[0])
    above = _n(nt, 'ShaderNodeValue', name='above'); above.outputs[0].default_value = 1.0
    gm = _n(nt, 'ShaderNodeMath', operation='MULTIPLY'); nt.links.new(gt.outputs[0], gm.inputs[0]); nt.links.new(above.outputs[0], gm.inputs[1])
    ms = _n(nt, 'ShaderNodeMixShader')
    nt.links.new(gm.outputs[0], ms.inputs[0]); nt.links.new(bg_uw.outputs[0], ms.inputs[1]); nt.links.new(bgs.outputs[0], ms.inputs[2])
    nt.links.new(ms.outputs[0], out.inputs[0])
    return w


# ----------------------------------------------------------------- geometry helpers
def rounded_box(name, w, h, d, r, seg=14, eb=0.0, eseg=3, mat=None, cuts=0):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= w; v.co.y *= h; v.co.z *= d
    ve = [e for e in bm.edges if abs((e.verts[0].co - e.verts[1].co).normalized().z) > 0.9]
    bmesh.ops.bevel(bm, geom=ve, offset=r, offset_type='OFFSET', segments=seg, profile=0.5,
                    affect='EDGES', clamp_overlap=True)
    if eb > 0:
        he = [e for e in bm.edges if all(abs(abs(v.co.z) - d / 2) < 1e-6 for v in e.verts)]
        bmesh.ops.bevel(bm, geom=he, offset=eb, offset_type='OFFSET', segments=eseg, profile=0.5,
                        affect='EDGES', clamp_overlap=True)
    for i in range(1, cuts):
        y = -h / 2 + r + (h - 2 * r) * i / cuts
        geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
        bmesh.ops.bisect_plane(bm, geom=geom, plane_co=(0, y, 0), plane_no=(0, 1, 0))
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    for p in me.polygons:
        p.use_smooth = True
    ob = new_obj(name, me)
    wn = ob.modifiers.new('wn', 'WEIGHTED_NORMAL'); wn.keep_sharp = True; wn.use_face_influence = True
    if mat:
        me.materials.append(mat)
    return ob


def cylinder(name, r, depth, seg=48, mat=None, bevel=0.0):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=seg, radius1=r, radius2=r, depth=depth)
    if bevel > 0:
        cap = [e for e in bm.edges if all(abs(abs(v.co.z) - depth / 2) < 1e-6 for v in e.verts)]
        bmesh.ops.bevel(bm, geom=cap, offset=bevel, segments=2, profile=0.5, affect='EDGES', clamp_overlap=True)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    for p in me.polygons:
        p.use_smooth = True
    ob = new_obj(name, me)
    wn = ob.modifiers.new('wn', 'WEIGHTED_NORMAL'); wn.keep_sharp = True; wn.use_face_influence = True
    if mat:
        me.materials.append(mat)
    return ob


def uv_sphere(name, r=1.0, u=16, v=10, mat=None):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=u, v_segments=v, radius=r)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    for p in me.polygons:
        p.use_smooth = True
    ob = new_obj(name, me)
    if mat:
        me.materials.append(mat)
    return ob


# ----------------------------------------------------------------- phone
PHONE_W, PHONE_H, PHONE_D = 0.716, 1.476, 0.078


def screen_material(name, wall_path, crack_path):
    m = make_mat(name, base=(0.004, 0.004, 0.005), rough=0.04, spec=0.6, coat=1.0, coat_rough=0.02, caustic=True)
    nt = m.node_tree; p = P(m)
    tc = _n(nt, 'ShaderNodeTexCoord')
    img = _n(nt, 'ShaderNodeTexImage'); img.image = bpy.data.images.load(wall_path)
    img.extension = 'CLIP'
    nt.links.new(tc.outputs['Generated'], img.inputs['Vector'])
    on = _n(nt, 'ShaderNodeValue', name='screen_on'); on.outputs[0].default_value = 1.0
    # трещины: карта времени появления (0 = нет трещины)
    cr = _n(nt, 'ShaderNodeTexImage'); cr.image = bpy.data.images.load(crack_path)
    cr.image.colorspace_settings.name = 'Non-Color'; cr.interpolation = 'Closest'; cr.extension = 'CLIP'
    nt.links.new(tc.outputs['Generated'], cr.inputs['Vector'])
    prog = _n(nt, 'ShaderNodeValue', name='crack'); prog.outputs[0].default_value = 0.0
    sepc = _n(nt, 'ShaderNodeSeparateColor'); nt.links.new(cr.outputs['Color'], sepc.inputs[0])
    gt0 = _n(nt, 'ShaderNodeMath', operation='GREATER_THAN'); gt0.inputs[1].default_value = 0.003
    nt.links.new(sepc.outputs[0], gt0.inputs[0])
    lt = _n(nt, 'ShaderNodeMath', operation='LESS_THAN'); nt.links.new(sepc.outputs[0], lt.inputs[0]); nt.links.new(prog.outputs[0], lt.inputs[1])
    cm = _n(nt, 'ShaderNodeMath', operation='MULTIPLY'); nt.links.new(gt0.outputs[0], cm.inputs[0]); nt.links.new(lt.outputs[0], cm.inputs[1])
    # G-канал: плотность сетки трещин (для оттенка)
    gain = _n(nt, 'ShaderNodeValue', name='gain'); gain.outputs[0].default_value = 3.0
    em_strength = _n(nt, 'ShaderNodeMath', operation='MULTIPLY')
    nt.links.new(gain.outputs[0], em_strength.inputs[1])
    nt.links.new(on.outputs[0], em_strength.inputs[0])
    darken = _n(nt, 'ShaderNodeMath', operation='SUBTRACT'); darken.inputs[0].default_value = 1.0
    nt.links.new(cm.outputs[0], darken.inputs[1])
    es2 = _n(nt, 'ShaderNodeMath', operation='MULTIPLY'); nt.links.new(em_strength.outputs[0], es2.inputs[0]); nt.links.new(darken.outputs[0], es2.inputs[1])
    nt.links.new(img.outputs['Color'], p.inputs['Emission Color'])
    nt.links.new(es2.outputs[0], p.inputs['Emission Strength'])
    mixc = _n(nt, 'ShaderNodeMix', data_type='RGBA'); nt.links.new(cm.outputs[0], mixc.inputs['Factor'])
    mixc.inputs[6].default_value = (0.004, 0.004, 0.005, 1); mixc.inputs[7].default_value = (0.55, 0.58, 0.6, 1)
    nt.links.new(mixc.outputs[2], p.inputs['Base Color'])
    mixr = _n(nt, 'ShaderNodeMapRange'); nt.links.new(cm.outputs[0], mixr.inputs['Value'])
    mixr.inputs['To Min'].default_value = 0.04; mixr.inputs['To Max'].default_value = 0.5
    nt.links.new(mixr.outputs[0], p.inputs['Roughness'])
    return m


def build_phone(color='pink'):
    """Детализированная модель смартфона в стиле iPhone 16 (без логотипов)."""
    cols = {
        'pink': dict(frame=(0.86, 0.50, 0.52), glass=(0.95, 0.56, 0.63), pill=(0.88, 0.50, 0.57)),
    }[color]
    root = empty('PHONE')
    bend = empty('PHONE_BEND'); bend.parent = root
    W, H, D = PHONE_W, PHONE_H, PHONE_D
    m_frame = make_mat('alu', base=cols['frame'], metallic=1.0, rough=0.26)
    m_back = make_mat('backglass', base=cols['glass'], rough=0.3, coat=1.0, coat_rough=0.03)
    m_plateau = make_mat('plateau', base=cols['glass'], rough=0.08, coat=1.0, coat_rough=0.02)
    m_pill = make_mat('pill', base=cols['pill'], rough=0.35, coat=1.0, coat_rough=0.05)
    m_ring = make_mat('lensring', base=cols['frame'], metallic=1.0, rough=0.18)
    m_lens = make_mat('lens', base=(0.004, 0.004, 0.006), rough=0.02, coat=1.0, coat_rough=0.0, thin_film=320)
    m_lens_in = make_mat('lens_in', base=(0.02, 0.02, 0.03), metallic=0.6, rough=0.15)
    m_dark = make_mat('darkhole', base=(0.01, 0.01, 0.012), rough=0.6)
    m_flash = make_mat('flash', base=(0.85, 0.80, 0.62), rough=0.4, coat=1.0)
    m_sapph = make_mat('sapphire', base=(0.05, 0.04, 0.045), metallic=0.3, rough=0.08, coat=1.0)
    m_screen = screen_material('screen', os.path.join(ASSETS, 'screen.png'), os.path.join(ASSETS, 'cracks.png'))
    parts = []

    body = rounded_box('body', W, H, D, r=0.105, seg=16, eb=0.016, eseg=4, mat=m_frame, cuts=28); parts.append(body)
    back = rounded_box('back', W - 0.03, H - 0.03, 0.006, r=0.09, seg=16, eb=0.002, eseg=2, mat=m_back, cuts=28)
    back.location.z = -D / 2 - 0.0005; parts.append(back)
    front = rounded_box('screen', W - 0.022, H - 0.022, 0.008, r=0.095, seg=16, eb=0.003, eseg=2, mat=m_screen, cuts=28)
    front.location.z = D / 2 - 0.001; parts.append(front)
    # блок камер (вид сзади: -Z). В локальных X/Y спины: камера в левом верхнем углу при взгляде сзади,
    # что соответствует +X при взгляде спереди.
    cx, cy = W / 2 - 0.175, H / 2 - 0.235
    plat = rounded_box('plateau', 0.26, 0.37, 0.012, r=0.075, seg=14, eb=0.004, eseg=3, mat=m_plateau)
    plat.location = (cx, cy, -D / 2 - 0.009); parts.append(plat)
    pill = rounded_box('pill', 0.125, 0.285, 0.010, r=0.0615, seg=16, eb=0.003, eseg=2, mat=m_pill)
    pill.location = (cx + 0.035, cy, -D / 2 - 0.019); parts.append(pill)
    for i, dy in enumerate((0.07, -0.07)):
        ring = cylinder(f'ring{i}', 0.053, 0.022, seg=48, mat=m_ring, bevel=0.004)
        ring.location = (cx + 0.035, cy + dy, -D / 2 - 0.026); parts.append(ring)
        lens = cylinder(f'lens{i}', 0.043, 0.006, seg=48, mat=m_lens)
        lens.location = (cx + 0.035, cy + dy, -D / 2 - 0.035); parts.append(lens)
        inner = cylinder(f'lensin{i}', 0.022, 0.004, seg=32, mat=m_lens_in)
        inner.location = (cx + 0.035, cy + dy, -D / 2 - 0.0365); parts.append(inner)
    fl = cylinder('flash', 0.02, 0.008, seg=32, mat=m_flash)
    fl.location = (cx - 0.07, cy + 0.09, -D / 2 - 0.016); parts.append(fl)
    mic = cylinder('mic', 0.007, 0.006, seg=16, mat=m_dark)
    mic.location = (cx - 0.07, cy - 0.02, -D / 2 - 0.0155); parts.append(mic)
    # кнопки: правая сторона (+X спереди) — боковая и Camera Control; левая — Action и громкость
    def side_button(name, side, y, length, mat, prot=0.007, thick=0.026):
        b = rounded_box(name, 0.02, length, thick, r=0.0099, seg=8, mat=mat)
        b.location = (side * (W / 2 - 0.01 + prot), y, 0.0); return b
    parts.append(side_button('btn_side', 1, 0.28, 0.17, m_frame))
    parts.append(side_button('btn_cam', 1, -0.22, 0.10, m_sapph, prot=0.002))
    parts.append(side_button('btn_action', -1, 0.46, 0.075, m_frame))
    parts.append(side_button('btn_vol_up', -1, 0.30, 0.11, m_frame))
    parts.append(side_button('btn_vol_dn', -1, 0.15, 0.11, m_frame))
    # низ: USB-C и решётки
    port = rounded_box('usbc', 0.09, 0.03, 0.026, r=0.012, seg=6, mat=m_dark)
    port.location = (0, -H / 2 + 0.008, 0); parts.append(port)
    for sgn in (-1, 1):
        for k in range(5):
            hole = cylinder(f'grill{sgn}{k}', 0.0065, 0.03, seg=12, mat=m_dark)
            hole.rotation_euler = (math.pi / 2, 0, 0)
            hole.location = (sgn * (0.09 + k * 0.024), -H / 2 + 0.004, 0); parts.append(hole)
    TH = math.radians(8.0)          # максимальный угол изгиба по всей длине
    Rb = H / TH
    for ob in parts:
        ob.parent = root
        ob.shape_key_add(name='Basis')
        sk = ob.shape_key_add(name='bend', from_mix=False)
        M = ob.matrix_basis.copy(); Mi = M.inverted()
        for i, v in enumerate(ob.data.vertices):
            q = M @ v.co
            phi = q.y / Rb
            r = Rb - q.z
            q2 = Vector((q.x, r * math.sin(phi), Rb - r * math.cos(phi)))
            sk.data[i].co = Mi @ q2
    root['parts'] = [o.name for o in parts]
    root['bend_max'] = 8.0
    return root


def set_bend(root, angle_deg):
    v = angle_deg / root['bend_max']
    for n in root['parts']:
        bpy.data.objects[n].data.shape_keys.key_blocks['bend'].value = v


def set_screen(on=1.0, crack=0.0, gain=None):
    nt = bpy.data.materials['screen'].node_tree
    if gain is not None:
        nt.nodes['gain'].outputs[0].default_value = gain
    nt.nodes['screen_on'].outputs[0].default_value = on
    nt.nodes['crack'].outputs[0].default_value = crack


# ----------------------------------------------------------------- instanced particles
def instancer(name, inst_obj):
    me = bpy.data.meshes.new(name); ob = new_obj(name, me)
    ng = bpy.data.node_groups.new(name + '_gn', 'GeometryNodeTree')
    ng.interface.new_socket('Geometry', in_out='INPUT', socket_type='NodeSocketGeometry')
    ng.interface.new_socket('Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')
    gi = _n(ng, 'NodeGroupInput'); go = _n(ng, 'NodeGroupOutput')
    oi = _n(ng, 'GeometryNodeObjectInfo'); oi.inputs['Object'].default_value = inst_obj
    oi.inputs['As Instance'].default_value = True
    iop = _n(ng, 'GeometryNodeInstanceOnPoints')
    sc = _n(ng, 'GeometryNodeInputNamedAttribute', data_type='FLOAT_VECTOR'); sc.inputs['Name'].default_value = 'scl'
    rt = _n(ng, 'GeometryNodeInputNamedAttribute', data_type='FLOAT_VECTOR'); rt.inputs['Name'].default_value = 'rot'
    e2r = _n(ng, 'FunctionNodeEulerToRotation')
    ng.links.new(rt.outputs['Attribute'], e2r.inputs[0])
    ng.links.new(gi.outputs[0], iop.inputs['Points'])
    ng.links.new(oi.outputs['Geometry'], iop.inputs['Instance'])
    ng.links.new(sc.outputs['Attribute'], iop.inputs['Scale'])
    ng.links.new(e2r.outputs[0], iop.inputs['Rotation'])
    ng.links.new(iop.outputs[0], go.inputs[0])
    mod = ob.modifiers.new('gn', 'NODES'); mod.node_group = ng
    inst_obj.hide_render = True; inst_obj.hide_viewport = True
    set_points(ob, np.zeros((0, 3)))
    return ob


def set_points(ob, Pts, S=None, R=None):
    me = ob.data
    n = len(Pts)
    me.clear_geometry()
    if n:
        me.vertices.add(n)
        me.vertices.foreach_set('co', np.asarray(Pts, dtype=np.float32).ravel())
    for nm in ('scl', 'rot'):
        if nm not in me.attributes:
            me.attributes.new(nm, 'FLOAT_VECTOR', 'POINT')
    if n:
        S = np.ones((n, 3)) if S is None else np.asarray(S)
        if S.ndim == 1:
            S = np.repeat(S[:, None], 3, axis=1)
        R = np.zeros((n, 3)) if R is None else np.asarray(R)
        me.attributes['scl'].data.foreach_set('vector', S.astype(np.float32).ravel())
        me.attributes['rot'].data.foreach_set('vector', R.astype(np.float32).ravel())
    me.update()


def vel_to_rot_scale(V, r, stretch_dt):
    """Капли/пузыри: ориентация по скорости и растяжение (имитация motion blur)."""
    V = np.asarray(V, dtype=np.float64); n = len(V)
    sp = np.linalg.norm(V, axis=1) + 1e-9
    d = V / sp[:, None]
    # Эйлер XYZ, переводящий ось Z в направление d
    rx = -np.arcsin(np.clip(d[:, 1], -1, 1))
    ry = np.arctan2(d[:, 0], d[:, 2])
    R = np.stack([rx, ry, np.zeros(n)], axis=1)
    S = np.stack([r, r, r + sp * stretch_dt * 0.5], axis=1)
    return R, S


# ----------------------------------------------------------------- terrain
def fbm(x, y, octaves=5, seed=0, lac=2.0, gain=0.5, ridged=False):
    tot = np.zeros_like(x); amp = 1.0; f = 1.0
    for o in range(octaves):
        vals = np.array([noise.noise(Vector((a * f + seed * 17.3, b * f - seed * 9.1, seed * 3.7 + o * 1.3)))
                         for a, b in zip(x.ravel(), y.ravel())]).reshape(x.shape)
        if ridged:
            vals = 1.0 - np.abs(vals)
            vals = vals * vals
        tot += vals * amp; amp *= gain; f *= lac
    return tot


def grid_mesh(name, xs, ys, Z, mat=None, axis='Z'):
    """Регулярная сетка; axis='Z' — высота по Z, 'Y' — стена (смещение по Y)."""
    nx, ny = len(xs), len(ys)
    X, Y = np.meshgrid(xs, ys)
    if axis == 'Z':
        V = np.stack([X, Y, Z], -1).reshape(-1, 3)
    else:
        V = np.stack([X, Z, Y], -1).reshape(-1, 3)
    faces = []
    idx = np.arange(nx * ny).reshape(ny, nx)
    a = idx[:-1, :-1].ravel(); b = idx[:-1, 1:].ravel(); c = idx[1:, 1:].ravel(); d = idx[1:, :-1].ravel()
    F = np.stack([a, b, c, d], 1)
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(V)); me.vertices.foreach_set('co', V.astype(np.float32).ravel())
    me.loops.add(F.size); me.loops.foreach_set('vertex_index', F.ravel().astype(np.int32))
    me.polygons.add(len(F)); me.polygons.foreach_set('loop_start', (np.arange(len(F)) * 4).astype(np.int32))
    me.polygons.foreach_set('loop_total', np.full(len(F), 4, np.int32))
    me.update(calc_edges=True); me.validate()
    me.polygons.foreach_set('use_smooth', np.ones(len(F), bool))
    ob = new_obj(name, me)
    if mat:
        me.materials.append(mat)
    return ob


def rock_mat(name, c1, c2, rough=0.85, scale=3.0, bump=0.6):
    m = make_mat(name, base=c1, rough=rough, spec=0.3)
    nt = m.node_tree; p = P(m)
    geo = _n(nt, 'ShaderNodeNewGeometry')
    nz = _n(nt, 'ShaderNodeTexNoise'); nz.inputs['Scale'].default_value = scale; nz.inputs['Detail'].default_value = 8
    nz.inputs['Roughness'].default_value = 0.6
    nt.links.new(geo.outputs['Position'], nz.inputs['Vector'])
    mix = _n(nt, 'ShaderNodeMix', data_type='RGBA'); nt.links.new(nz.outputs['Fac'], mix.inputs['Factor'])
    mix.inputs[6].default_value = (*c1, 1); mix.inputs[7].default_value = (*c2, 1)
    nt.links.new(mix.outputs[2], p.inputs['Base Color'])
    nz2 = _n(nt, 'ShaderNodeTexNoise'); nz2.inputs['Scale'].default_value = scale * 6; nz2.inputs['Detail'].default_value = 6
    nt.links.new(geo.outputs['Position'], nz2.inputs['Vector'])
    bp = _n(nt, 'ShaderNodeBump'); bp.inputs['Strength'].default_value = bump; bp.inputs['Distance'].default_value = 0.05
    nt.links.new(nz2.outputs['Fac'], bp.inputs['Height']); nt.links.new(bp.outputs['Normal'], p.inputs['Normal'])
    cg = nt.nodes.get('caustic')
    if cg:
        nt.links.new(mix.outputs[2], cg.inputs[0])
    return m


def shaft_mat(name, color=(0.75, 0.92, 1.0), strength=0.05):
    """Мягкие солнечные лучи в воде: аддитивная эмиссия, затухание по краям и по длине."""
    m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = _n(nt, 'ShaderNodeOutputMaterial')
    lw = _n(nt, 'ShaderNodeLayerWeight'); lw.inputs['Blend'].default_value = 0.5
    inv = _n(nt, 'ShaderNodeMath', operation='SUBTRACT'); inv.inputs[0].default_value = 1.0
    nt.links.new(lw.outputs['Facing'], inv.inputs[1])
    pw = _n(nt, 'ShaderNodeMath', operation='POWER'); pw.inputs[1].default_value = 6.0
    nt.links.new(inv.outputs[0], pw.inputs[0])
    tc = _n(nt, 'ShaderNodeTexCoord'); sep = _n(nt, 'ShaderNodeSeparateXYZ')
    nt.links.new(tc.outputs['Generated'], sep.inputs[0])
    # Generated Z: 0 внизу, 1 вверху
    mr = _n(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP')
    mr.inputs['From Min'].default_value = 0.0; mr.inputs['From Max'].default_value = 1.0
    nt.links.new(sep.outputs['Z'], mr.inputs['Value'])
    m1 = _n(nt, 'ShaderNodeMath', operation='MULTIPLY'); nt.links.new(pw.outputs[0], m1.inputs[0]); nt.links.new(mr.outputs[0], m1.inputs[1])
    st = _n(nt, 'ShaderNodeValue', name='strength'); st.outputs[0].default_value = strength
    cam = _n(nt, 'ShaderNodeCameraData')
    near = _n(nt, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP')
    near.inputs['From Min'].default_value = 1.5; near.inputs['From Max'].default_value = 9.0
    nt.links.new(cam.outputs['View Distance'], near.inputs['Value'])
    m0 = _n(nt, 'ShaderNodeMath', operation='MULTIPLY'); nt.links.new(m1.outputs[0], m0.inputs[0]); nt.links.new(near.outputs[0], m0.inputs[1])
    m2 = _n(nt, 'ShaderNodeMath', operation='MULTIPLY'); nt.links.new(m0.outputs[0], m2.inputs[0]); nt.links.new(st.outputs[0], m2.inputs[1])
    em = _n(nt, 'ShaderNodeEmission'); em.inputs['Color'].default_value = (*color, 1)
    nt.links.new(m2.outputs[0], em.inputs['Strength'])
    tr = _n(nt, 'ShaderNodeBsdfTransparent')
    add = _n(nt, 'ShaderNodeAddShader'); nt.links.new(tr.outputs[0], add.inputs[0]); nt.links.new(em.outputs[0], add.inputs[1])
    nt.links.new(add.outputs[0], out.inputs['Surface'])
    try:
        m.surface_render_method = 'BLENDED'
    except Exception:
        pass
    return m


def _rim_mat(name, rim_color, core_alpha, power, strength, fog=True):
    m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = _n(nt, 'ShaderNodeOutputMaterial')
    lw = _n(nt, 'ShaderNodeLayerWeight'); lw.inputs['Blend'].default_value = 0.35
    inv = _n(nt, 'ShaderNodeMath', operation='SUBTRACT'); inv.inputs[0].default_value = 1.0
    nt.links.new(lw.outputs['Facing'], inv.inputs[1])
    pw = _n(nt, 'ShaderNodeMath', operation='POWER'); pw.inputs[1].default_value = power
    nt.links.new(inv.outputs[0], pw.inputs[0])
    gl = _n(nt, 'ShaderNodeBsdfGlossy'); gl.inputs['Roughness'].default_value = 0.05
    gl.inputs['Color'].default_value = (*rim_color, 1)
    em = _n(nt, 'ShaderNodeEmission'); em.inputs['Color'].default_value = (*rim_color, 1); em.inputs['Strength'].default_value = strength
    ad = _n(nt, 'ShaderNodeAddShader'); nt.links.new(gl.outputs[0], ad.inputs[0]); nt.links.new(em.outputs[0], ad.inputs[1])
    tr = _n(nt, 'ShaderNodeBsdfTransparent')
    fac = _n(nt, 'ShaderNodeMapRange'); fac.inputs['To Min'].default_value = core_alpha
    nt.links.new(pw.outputs[0], fac.inputs['Value'])
    gl.inputs['Color'].default_value = (1, 1, 1, 1)
    sc_ = _n(nt, 'ShaderNodeMix', data_type='RGBA'); nt.links.new(fac.outputs[0], sc_.inputs['Factor'])
    sc_.inputs[6].default_value = (0, 0, 0, 1); sc_.inputs[7].default_value = (*rim_color, 1)
    nt.links.new(sc_.outputs[2], gl.inputs['Color']); nt.links.new(sc_.outputs[2], em.inputs['Color'])
    vis = ad.outputs[0]
    if fog:
        fg = _n(nt, 'ShaderNodeGroup'); fg.node_tree = fog_group(); nt.links.new(vis, fg.inputs[0]); vis = fg.outputs[0]
    ms = _n(nt, 'ShaderNodeAddShader')
    nt.links.new(tr.outputs[0], ms.inputs[0]); nt.links.new(vis, ms.inputs[1])
    sh = ms.outputs[0]
    nt.links.new(sh, out.inputs['Surface'])
    try:
        m.surface_render_method = 'BLENDED'
    except Exception:
        pass
    return m


def bubble_mat():
    if 'bubble' in bpy.data.materials:
        return bpy.data.materials['bubble']
    m = _rim_mat('bubble', (0.85, 0.93, 1.0), 0.0, 2.6, 0.12)
    m.use_backface_culling = True
    return m


def droplet_mat():
    if 'droplet' in bpy.data.materials:
        return bpy.data.materials['droplet']
    return _rim_mat('droplet', (0.95, 0.98, 1.0), 0.35, 1.2, 0.6, fog=False)


# ----------------------------------------------------------------- camera & keys
def camera(name='CAM', lens=50.0):
    cd = bpy.data.cameras.new(name); cd.lens = lens; cd.sensor_width = 36.0; cd.sensor_fit = 'AUTO'
    cd.clip_start = 0.02; cd.clip_end = 3000
    ob = new_obj(name, cd); bpy.context.scene.camera = ob
    return ob


def look_rot(eye, target, roll=0.0):
    eye = Vector(eye); target = Vector(target)
    d = (target - eye).normalized()
    q = d.to_track_quat('-Z', 'Y')
    e = q.to_euler('XYZ')
    if roll:
        m = q.to_matrix() @ Matrix.Rotation(math.radians(roll), 3, 'Z')
        e = m.to_euler('XYZ')
    return e


def key_obj(ob, frame, loc=None, rot=None, scale=None):
    if loc is not None:
        ob.location = loc; ob.keyframe_insert('location', frame=frame)
    if rot is not None:
        ob.rotation_euler = rot; ob.keyframe_insert('rotation_euler', frame=frame)
    if scale is not None:
        ob.scale = scale; ob.keyframe_insert('scale', frame=frame)


def linearize(ob):
    ad = ob.animation_data
    if not ad or not ad.action:
        return
    try:
        fcs = ad.action.fcurves
    except AttributeError:
        fcs = []
        for layer in ad.action.layers:
            for strip in layer.strips:
                for cb in strip.channelbags:
                    fcs.extend(cb.fcurves)
    for fc in fcs:
        for kp in fc.keyframe_points:
            kp.interpolation = 'LINEAR'
    # непрерывность эйлеров
    try:
        for fc in fcs:
            if fc.data_path == 'rotation_euler':
                pass
    except Exception:
        pass


def smoothstep(a, b, x):
    t = min(max((x - a) / (b - a), 0.0), 1.0)
    return t * t * (3 - 2 * t)


def ease_io(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def lerp(a, b, t):
    return a + (b - a) * t


def vlerp(a, b, t):
    return tuple(lerp(x, y, t) for x, y in zip(a, b))
