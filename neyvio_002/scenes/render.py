"""Рендер плана: python render.py SHOT OUTDIR [--frames a:b[:step] | --list f1,f2] [--pct 100] [--samples 32]
Сохраняет PNG-кадры и track_SHOT.json (экранные координаты телефона для пост-обработки)."""
import sys, os, json, time, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector
import shots
from common import reset, FPS

ap = argparse.ArgumentParser()
ap.add_argument('shot'); ap.add_argument('out')
ap.add_argument('--frames'); ap.add_argument('--list')
ap.add_argument('--pct', type=int, default=100); ap.add_argument('--samples', type=int, default=32)
ap.add_argument('--nomb', action='store_true')
ap.add_argument('--taa', type=int, default=8); ap.add_argument('--engine', default='EEVEE')
ap.add_argument('--save-blend', action='store_true')
a = ap.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])

sc = reset(a.samples, a.engine, a.taa)
sc.render.resolution_percentage = a.pct
if a.nomb:
    sc.render.use_motion_blur = False
info = shots.BUILDERS[a.shot]()
f0, f1 = info['range']
if a.list:
    frames = [int(x) for x in a.list.split(',')]
elif a.frames:
    p = [int(x) for x in a.frames.split(':')]
    frames = list(range(p[0], p[1] + 1, p[2] if len(p) > 2 else 1))
else:
    frames = list(range(f0, f1 + 1))
os.makedirs(a.out, exist_ok=True)
if a.save_blend:
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(a.out, f'{a.shot}.blend'))
track_path = os.path.join(a.out, f'track_{a.shot}.json')
track = json.load(open(track_path)) if os.path.exists(track_path) else {}
cam = info['cam']; phone = info['phone']
for f in frames:
    t0 = time.time()
    sc.frame_set(f)
    info['update'](f)
    bpy.context.view_layer.update()
    co = world_to_camera_view(sc, cam, phone.matrix_world.translation)
    corners = []
    for dx, dy in ((-0.36, -0.74), (0.36, -0.74), (0.36, 0.74), (-0.36, 0.74)):
        c = world_to_camera_view(sc, cam, phone.matrix_world @ Vector((dx, dy, 0)))
        corners.append([round(c.x, 4), round(1 - c.y, 4)])
    track[str(f)] = dict(phone=[round(co.x, 4), round(1 - co.y, 4), round(co.z, 3)], corners=corners,
                         cam=[list(r) for r in cam.matrix_world], lens=cam.data.lens)
    sc.render.filepath = os.path.join(a.out, f'{f:04d}.png')
    bpy.ops.render.render(write_still=True)
    print(f'[{a.shot}] frame {f} {time.time() - t0:.1f}s', flush=True)
    json.dump(track, open(track_path, 'w'))
