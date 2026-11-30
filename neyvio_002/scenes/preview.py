"""Контактный лист ключевых кадров: python preview.py OUTDIR f1 f2 ... -> sheet.png"""
import sys, os
from PIL import Image, ImageDraw
d = sys.argv[1]; fr = [int(x) for x in sys.argv[2:]]
ims = [Image.open(os.path.join(d, f'{f:04d}.png')).convert('RGB') for f in fr]
w, h = ims[0].size
cols = min(len(ims), 5); rows = (len(ims) + cols - 1) // cols
sh = Image.new('RGB', (w * cols, h * rows), (30, 30, 30))
for i, (im, f) in enumerate(zip(ims, fr)):
    sh.paste(im, ((i % cols) * w, (i // cols) * h))
    ImageDraw.Draw(sh).text(((i % cols) * w + 8, (i // cols) * h + 8), str(f), fill=(255, 255, 0))
sc = min(1.0, 1500 / sh.width)
sh.resize((int(sh.width * sc), int(sh.height * sc))).save(os.path.join(d, 'sheet.png'))
