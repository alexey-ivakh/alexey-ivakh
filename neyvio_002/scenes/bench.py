"""Сравнительный тест настроек рендера на одном кадре.
python bench.py SHOT FRAME OUTDIR [variant ...]
Строит план один раз, затем рендерит кадр в каждом варианте; печатает время (без построения сцены) и пишет PNG
для сравнения качества (PSNR/SSIM считает bench_cmp.py). Первый рендер = прогрев (компиляция шейдеров)."""
import sys, os, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
import shots
from common import reset

args = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:]
shot, frame, out = args[0], int(args[1]), args[2]
variants = args[3:] or ['base']
os.makedirs(out, exist_ok=True)

t = time.time()
sc = reset(32, 'EEVEE', 6)
info = shots.BUILDERS[shot]()
t_build = time.time() - t
t = time.time()
sc.frame_set(frame); info['update'](frame); bpy.context.view_layer.update()
t_update = time.time() - t
cam = info['cam']
inst = [o for o in sc.objects if any(m.type == 'NODES' for m in o.modifiers)]
base_dof = cam.data.dof.use_dof
mb_scene = sc.render.use_motion_blur
LSH = {o.name: o.data.use_shadow for o in sc.objects if o.type == 'LIGHT'}
WORLD = sc.world


def apply(v):
    """v — набор флагов через '+': taaN, pctN, nomb, nort, nodof, noparts, shadowQ, cycN"""
    sc.render.engine = 'BLENDER_EEVEE'
    e = sc.eevee
    e.taa_render_samples = 6; sc.render.resolution_percentage = 100
    sc.render.use_motion_blur = mb_scene; e.use_raytracing = True
    cam.data.dof.use_dof = base_dof
    e.shadow_resolution_scale = 1.0
    for o in sc.objects:
        if o.type == 'LIGHT': o.data.use_shadow = LSH[o.name]
    for o in inst:
        o.hide_render = False
    sc.world = WORLD
    e.shadow_pool_size = '512'; e.gi_cubemap_resolution = '512'
    for f in v.split('+'):
        if f.startswith('taa'): e.taa_render_samples = int(f[3:])
        elif f.startswith('pct'): sc.render.resolution_percentage = int(f[3:])
        elif f == 'nomb': sc.render.use_motion_blur = False
        elif f == 'nort': e.use_raytracing = False
        elif f == 'nodof': cam.data.dof.use_dof = False
        elif f == 'noparts':
            for o in inst: o.hide_render = True
        elif f.startswith('pool'): e.shadow_pool_size = f[4:]
        elif f.startswith('cube'): e.gi_cubemap_resolution = f[4:]
        elif f == 'noshadow':
            for o in sc.objects:
                if o.type == 'LIGHT': o.data.use_shadow = False
        elif f == 'noworld':
            sc.world = None
        elif f.startswith('hide:'):
            for o in inst:
                if o.name.startswith(f[5:]): o.hide_render = True
        elif f.startswith('shadow'): e.shadow_resolution_scale = float(f[6:])
        elif f.startswith('cyc'):
            sc.render.engine = 'CYCLES'; sc.cycles.samples = int(f[3:])


stats = dict(objects=len(sc.objects))
dg = bpy.context.evaluated_depsgraph_get()
ninst = 0; tris = 0
for d in dg.object_instances:
    if d.is_instance:
        ninst += 1
        try: tris += len(d.object.data.polygons)
        except Exception: pass
stats['instances'] = ninst; stats['instance_polys'] = tris
stats['inst_by_parent'] = {}
for d in dg.object_instances:
    if d.is_instance:
        k = d.parent.name if d.parent else '?'
        stats['inst_by_parent'][k] = stats['inst_by_parent'].get(k, 0) + 1
res = dict(stats=stats, shot=shot, frame=frame, build_s=round(t_build, 1), update_s=round(t_update, 2), runs={})
seq = []
for v in variants:
    seq += [('warmup:' + v, v + '+taa1'), (v, v)]
for name, v0 in seq:
    v = name
    apply(v0)
    sc.render.filepath = os.path.join(out, f'{shot}_{frame}_{v}.png')
    t = time.time(); c = time.process_time()
    bpy.ops.render.render(write_still=not v.startswith('warmup'))
    dt = time.time() - t
    if not v.startswith('warmup'): res['runs'][v] = round(dt, 2)
    print(f'[{shot}:{frame}] {v:28s} {dt:6.1f}s', flush=True)
json.dump(res, open(os.path.join(out, f'bench_{shot}_{frame}.json'), 'w'), indent=1)
print(json.dumps(res))
