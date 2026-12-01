"""Сравнение: N кадров отдельными вызовами render() против одного render(animation=True).
python bench_anim.py SHOT F0 F1 OUTDIR PCT TAA [noparts]"""
import sys, os, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
import shots
from common import reset

a = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:]
shot, f0, f1, out, pct, taa = a[0], int(a[1]), int(a[2]), a[3], int(a[4]), int(a[5])
os.makedirs(out, exist_ok=True)
sc = reset(32, 'EEVEE', taa)
sc.render.resolution_percentage = pct
info = shots.BUILDERS[shot]()
if 'noparts' in a:
    for o in sc.objects:
        if any(m.type == 'NODES' for m in o.modifiers):
            o.hide_render = True
# прогрев
sc.frame_set(f0); info['update'](f0); bpy.ops.render.render()

t = time.time()
for f in range(f0, f1 + 1):
    sc.frame_set(f); info['update'](f)
    sc.render.filepath = os.path.join(out, f'single_{f:04d}.png')
    bpy.ops.render.render(write_still=True)
t_single = time.time() - t


def pre(scene, *args):
    info['update'](scene.frame_current)


bpy.app.handlers.frame_change_pre.append(pre)
sc.frame_start, sc.frame_end = f0, f1
sc.render.filepath = os.path.join(out, 'anim_####')
t = time.time()
bpy.ops.render.render(animation=True)
t_anim = time.time() - t
n = f1 - f0 + 1
print(f'RESULT {shot} {n} frames pct{pct} taa{taa} {"noparts" if "noparts" in a else ""}: '
      f'single {t_single:.1f}s ({t_single / n:.2f}/f)  animation {t_anim:.1f}s ({t_anim / n:.2f}/f)', flush=True)
