"""NEYVIO 002 — сборка кадров: переходы, цветокоррекция, типографика, субтитры, брендинг.
python compose.py FRAMES_ROOT OUT.mp4 AUDIO.wav [--frames a:b] [--stills f1,f2 OUTDIR]
"""
import os, sys, json, math, subprocess, argparse
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT = lambda n, s: ImageFont.truetype(os.path.join(ROOT, 'fonts', n), s)
W, H, FPS = 1080, 1920, 30
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from facts import pressure_display, pressure_atm  # noqa: E402
NF = 1065
SHOTS = {'S1': (0, 104), 'S2': (105, 252), 'S3': (253, 301), 'S4': (302, 446), 'S5': (447, 497),
         'S6': (498, 551), 'S7': (552, 640), 'S8': (641, 776), 'S9': (777, 1064)}
ORDER = ['S1', 'S2', 'S3', 'S4', 'S5', 'S6', 'S7', 'S8', 'S9']
# переход в начале плана: тип, длительность (кадры; ограничена запасом HANDLE=4)
TRANS = {'S2': ('zoom', 4), 'S3': ('whip', 4), 'S4': ('dip', 4), 'S5': ('whip', 4),
         'S6': ('zoom', 3), 'S8': ('zoom', 4)}
WHITE = (255, 248, 240)
ACCENT = (255, 197, 110)


def ss(a, b, x):
    t = min(max((x - a) / (b - a), 0.0), 1.0)
    return t * t * (3 - 2 * t)


def shot_of(f):
    for s in ORDER:
        a, b = SHOTS[s]
        if a <= f <= b:
            return s


# ------------------------------------------------------------------ text layers
_cache = {}


_CMAP = {}
FALLBACK = '/usr/share/fonts/opentype/inter/Inter-ExtraBold.otf'


def has_glyph(font, ch):
    if font not in _CMAP:
        from fontTools.ttLib import TTFont
        _CMAP[font] = set(TTFont(os.path.join(ROOT, 'fonts', font)).getBestCmap().keys())
    return ord(ch) in _CMAP[font]


def text_img(text, font, size, fill=WHITE, tracking=0, shadow=0.55, blur=10, stroke=0):
    key = (text, font, size, fill, tracking, shadow, blur, stroke)
    if key in _cache:
        return _cache[key]
    f = FONT(font, size)
    fb = ImageFont.truetype(FALLBACK, size)
    chars = list(text)
    fonts = [f if (c == ' ' or has_glyph(font, c)) else fb for c in chars]
    widths = [size * 0.3 if c == ' ' else fo.getlength(c) for c, fo in zip(chars, fonts)]
    tw = int(sum(widths) + tracking * (len(chars) - 1)) + 2
    asc, desc = f.getmetrics()
    pad = blur * 3 + 8
    img = Image.new('RGBA', (tw + 2 * pad, asc + desc + 2 * pad), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    x = pad
    for c, w, fo in zip(chars, widths, fonts):
        oy = 0 if fo is f else (f.getmetrics()[0] - fo.getmetrics()[0])
        d.text((x, pad + oy), c, font=fo, fill=fill + (255,), stroke_width=stroke, stroke_fill=(0, 0, 0, 160))
        x += w + tracking
    if shadow > 0:
        a = img.split()[3].filter(ImageFilter.GaussianBlur(blur))
        sh = Image.new('RGBA', img.size, (0, 8, 18, 0)); sh.putalpha(a.point(lambda v: int(v * shadow)))
        base = Image.new('RGBA', img.size, (0, 0, 0, 0))
        base.alpha_composite(sh, (0, 4)); base.alpha_composite(img)
        img = base
    _cache[key] = (img, pad)
    return _cache[key]


def paste(canvas, layer, x, y, alpha=1.0, scale=1.0, anchor='lt'):
    """canvas: PIL RGBA. x,y — позиция ink-точки (без учёта pad)."""
    img, pad = layer
    if scale != 1.0:
        img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))), Image.LANCZOS)
        pad = pad * scale
    if alpha < 1.0:
        img = img.copy(); img.putalpha(img.split()[3].point(lambda v: int(v * alpha)))
    w, h = img.size
    if anchor == 'ct':
        x = x - (w - 2 * pad) / 2
    canvas.alpha_composite(img, (int(round(x - pad)), int(round(y - pad))))


# ------------------------------------------------------------------ camera projection
TRACK = {}


def load_tracks(root):
    for s in ORDER:
        p = os.path.join(root, s, f'track_{s}.json')
        if os.path.exists(p):
            TRACK.update(json.load(open(p)))


def project(f, P):
    tr = TRACK.get(str(f))
    if not tr:
        return None
    M = np.array(tr['cam']); Mi = np.linalg.inv(M)
    pc = Mi @ np.array([*P, 1.0])
    if pc[2] >= -1e-4:
        return None
    fpx = tr['lens'] / 36.0 * H
    return (W / 2 + fpx * pc[0] / -pc[2], H / 2 - fpx * pc[1] / -pc[2])


# ------------------------------------------------------------------ image ops
def load_frame(root, s, f):
    p = os.path.join(root, s, f'{f:04d}.png')
    if not os.path.exists(p):
        return None
    return np.asarray(Image.open(p).convert('RGB'), dtype=np.float32) / 255.0


def vblur(a, r):
    r = int(r)
    if r < 1:
        return a
    c = np.cumsum(np.pad(a, ((r + 1, r), (0, 0), (0, 0)), mode='edge'), axis=0)
    return (c[2 * r + 1:] - c[:-2 * r - 1]) / (2 * r + 1)


def zoom(a, s):
    if abs(s - 1) < 1e-3:
        return a
    im = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8))
    w, h = int(W * s), int(H * s)
    im = im.resize((w, h), Image.BILINEAR)
    l, t = (w - W) // 2, (h - H) // 2
    return np.asarray(im.crop((l, t, l + W, t + H)), dtype=np.float32) / 255.0


def blur(a, r):
    if r < 0.5:
        return a
    im = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(r))
    return np.asarray(im, dtype=np.float32) / 255.0


def shift_v(a, dy):
    dy = int(dy)
    if dy == 0:
        return a
    out = np.empty_like(a)
    if dy > 0:
        out[dy:] = a[:-dy]; out[:dy] = a[:1]
    else:
        out[:dy] = a[-dy:]; out[dy:] = a[-1:]
    return out


GRADE = {  # насыщенность, контраст, подъём теней, тон (RGB множители)
    'S1': (1.2, 1.07, 0.0, (1.02, 1.0, 0.98)), 'S2': (1.06, 1.05, 0.0, (1.0, 1.0, 1.0)),
    'S3': (1.04, 1.06, 0.004, (0.98, 1.0, 1.02)), 'S4': (1.05, 1.08, 0.006, (0.98, 1.0, 1.03)),
    'S5': (1.0, 1.1, 0.006, (0.97, 1.0, 1.04)), 'S6': (1.0, 1.08, 0.006, (1.0, 1.0, 1.02)),
    'S7': (1.02, 1.08, 0.006, (1.0, 1.0, 1.02)), 'S8': (1.02, 1.08, 0.006, (1.0, 1.0, 1.02)),
    'S9': (1.0, 1.08, 0.006, (1.0, 1.0, 1.03)),
}
_yy, _xx = np.mgrid[0:H, 0:W].astype(np.float32)
VIG = 1 - 0.28 * np.clip((((_xx - W / 2) / (W * 0.62)) ** 2 + ((_yy - H / 2) / (H * 0.62)) ** 2), 0, 1.4) ** 1.6
VIG = VIG[..., None]
_tk = np.clip(1 - _yy / 1000, 0, 1)[..., None] ** 1.4
TOPSHADE = 1 - _tk * np.array([0.30, 0.22, 0.10], dtype=np.float32)


def grade(a, s, f, rng):
    sat, con, lift, tone = GRADE[s]
    lum = (a * np.array([0.2126, 0.7152, 0.0722])).sum(-1, keepdims=True)
    a = lum + (a - lum) * sat
    a = (a - 0.5) * con + 0.5 + lift
    a = a * np.array(tone)
    hi = np.maximum(a - 0.72, 0)                       # мягкая компрессия светов
    a = a - hi + 0.28 * (1 - np.exp(-hi / 0.28))
    a = a * VIG
    g = rng.normal(0, 0.011, (H // 2, W // 2, 1)).astype(np.float32)
    g = np.repeat(np.repeat(g, 2, 0), 2, 1)
    a = a + g * (0.6 + 0.4 * (1 - np.clip(lum, 0, 1)))
    return np.clip(a, 0, 1)


# ------------------------------------------------------------------ subtitles
WORDS = json.load(open(os.path.join(ROOT, 'words.json')))
# смысловые блоки: (начало, конец, текст; *слово* — выделение)
SUBS = [
    (0.45, 1.88, 'Что будет, если\nуронить *айфон*'),
    (1.88, 3.40, 'в *Марианскую\nвпадину?*'),
    (3.58, 5.10, 'Айфон 16\nвыдерживает'),
    (5.10, 7.00, 'лабораторное\nпогружение на глубину'),
    (7.00, 8.42, 'до *6 метров.*'),
    (8.50, 10.00, 'Но это только\n*начало.*'),
    (10.10, 11.72, 'На глубине\n*1 километра*'),
    (11.72, 12.92, 'давление воды\nпримерно'),
    (12.92, 14.95, 'в *100 раз* выше\nатмосферного.'),
    (15.04, 16.42, 'А на самом дне —'),
    (16.42, 18.32, 'почти\nв *1100 раз!*'),
    (18.44, 21.20, 'Обычный смартфон\nне рассчитан на такие нагрузки.'),
    (21.36, 22.84, 'Вода и огромное\nдавление'),
    (22.84, 24.34, 'могут *разрушить*\nего корпус'),
    (24.34, 25.88, 'и внутренние\nкомпоненты.'),
    (25.98, 28.18, 'Так что *водостойкость*\nи способность пережить'),
    (28.18, 31.20, 'глубины океана —\n*совершенно разные вещи.*'),
    (31.44, 35.50, 'Больше удивительного —\nв Telegram *NEYVIO*'),
]
SUB_SIZE = 64
SUB_Y = 1250        # верх блока субтитров (безопасная зона Shorts/Reels/TikTok)


def sub_layer(text):
    key = ('sub', text)
    if key in _cache:
        return _cache[key]
    f = FONT('Manrope-800.ttf', SUB_SIZE)
    lines = text.split('\n')
    lh = int(SUB_SIZE * 1.18)
    pad = 30
    # разметка выделений
    runs_per_line = []
    hl = False
    for ln in lines:
        runs = []
        buf = ''
        for ch in ln:
            if ch == '*':
                if buf:
                    runs.append((buf, hl)); buf = ''
                hl = not hl
            else:
                buf += ch
        if buf:
            runs.append((buf, hl))
        runs_per_line.append(runs)
    widths = [sum(f.getlength(r[0]) for r in runs) for runs in runs_per_line]
    wmax = int(max(widths)) + 2
    img = Image.new('RGBA', (wmax + 2 * pad, lh * len(lines) + 2 * pad), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, runs in enumerate(runs_per_line):
        x = pad + (wmax - widths[i]) / 2
        for txt, h in runs:
            d.text((x, pad + i * lh), txt, font=f, fill=(ACCENT if h else WHITE) + (255,),
                   stroke_width=3, stroke_fill=(5, 12, 22, 150))
            x += f.getlength(txt)
    a = img.split()[3].filter(ImageFilter.GaussianBlur(9))
    sh = Image.new('RGBA', img.size, (0, 6, 14, 0)); sh.putalpha(a.point(lambda v: int(v * 0.7)))
    # мягкая подложка под строками (читаемость на светлом корпусе и экране)
    plate = Image.new('L', img.size, 0); pd = ImageDraw.Draw(plate)
    for i, wv in enumerate(widths):
        x0 = pad + (wmax - wv) / 2 - 18; x1 = x0 + wv + 36
        pd.rounded_rectangle([x0, pad + i * lh - 4, x1, pad + i * lh + lh + 2], radius=18, fill=105)
    plate = plate.filter(ImageFilter.GaussianBlur(12))
    pl = Image.new('RGBA', img.size, (4, 12, 24, 0)); pl.putalpha(plate)
    base = Image.new('RGBA', img.size, (0, 0, 0, 0)); base.alpha_composite(pl); base.alpha_composite(sh, (0, 3)); base.alpha_composite(img)
    _cache[key] = (base, pad, wmax)
    return _cache[key]


def draw_subs(cv, t):
    for a, b, txt in SUBS:
        if a - 0.01 <= t < b:
            img, pad, wmax = sub_layer(txt)
            k = ss(a, a + 0.14, t)
            out = 1 - ss(b - 0.07, b, t) if b < 35.4 else 1.0
            al = k * out
            dy = (1 - k) * 22
            sc = 0.94 + 0.06 * k
            im = img
            if sc != 1:
                im = img.resize((int(img.width * sc), int(img.height * sc)), Image.LANCZOS)
            if al < 1:
                im = im.copy(); im.putalpha(im.split()[3].point(lambda v: int(v * al)))
            cv.alpha_composite(im, (int(W / 2 - im.width / 2), int(SUB_Y + dy - pad * sc)))


# ------------------------------------------------------------------ titles & labels
def count(a, b, t0, t1, t):
    v = a + (b - a) * ss(t0, t1, t)
    return int(round(v))


def fmt(n):
    s = f'{n:,}'.replace(',', ' ')   # тонкий пробел между разрядами
    return s if n >= 1000 else str(n)


def fmt_sp(n):
    return f'{n:,}'.replace(',', ' ')


def depth_label(cv, t, t_in, t_out, num_text, unit, lines2=(), x=84, y=250, accent_line=None):
    k = ss(t_in, t_in + 0.35, t); o = 1 - ss(t_out - 0.3, t_out, t)
    al = k * o
    if al <= 0.01:
        return
    dy = (1 - k) * 40
    # мягкая подложка под блок (читаемость на светлом экране телефона)
    hgt = 300 + sum(int(sz * 1.3) for _, _, sz in lines2) + 30
    pk = ('plate', hgt)
    if pk not in _cache:
        m = Image.new('L', (980, hgt + 120), 0)
        ImageDraw.Draw(m).rounded_rectangle([40, 40, 900, hgt + 60], radius=40, fill=120)
        m = m.filter(ImageFilter.GaussianBlur(34))
        pl = Image.new('RGBA', m.size, (2, 10, 22, 0)); pl.putalpha(m)
        _cache[pk] = pl
    pl = _cache[pk]
    if al < 1:
        pl = pl.copy(); pl.putalpha(pl.split()[3].point(lambda v: int(v * al)))
    cv.alpha_composite(pl, (int(x - 80), int(y - 70 + dy)))
    big = text_img(num_text, 'Unbounded-900.ttf', 168, WHITE, tracking=-2, shadow=0.6, blur=14)
    paste(cv, big, x, y + dy, al)
    un = text_img(unit, 'Unbounded-700.ttf', 66, WHITE, tracking=6, shadow=0.6, blur=10)
    paste(cv, un, x + 4, y + 200 + dy * 1.2, al)
    yy = y + 300
    for i, (ln, col, size) in enumerate(lines2):
        k2 = ss(t_in + 0.25 + 0.12 * i, t_in + 0.6 + 0.12 * i, t) * o
        lay = text_img(ln, 'Manrope-800.ttf', size, col, tracking=2, shadow=0.7, blur=8)
        paste(cv, lay, x + 4, yy + (1 - k2) * 20, k2)
        yy += int(size * 1.3)


def tg_icon(d=92):
    key = ('tg', d)
    if key in _cache:
        return _cache[key]
    s = 4
    im = Image.new('RGBA', (d * s, d * s), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    dr.ellipse([0, 0, d * s - 1, d * s - 1], fill=(42, 171, 238, 255))
    c = d * s
    plane = [(0.22, 0.50), (0.75, 0.29), (0.66, 0.73), (0.50, 0.62), (0.43, 0.70), (0.42, 0.58), (0.62, 0.40), (0.38, 0.555)]
    dr.polygon([(x * c, y * c) for x, y in plane], fill=(255, 255, 255, 255))
    im = im.resize((d, d), Image.LANCZOS)
    _cache[key] = im
    return im


DEPTH_CARDS = [  # (видимость, счёт глубины, появление строки давления — по словам озвучки)
    dict(t_vis=(10.3, 14.9), t_in=10.35, t_out=14.9, d=(6, 1000), t_count=(10.35, 11.3), t_atm=12.75),
    dict(t_vis=(15.2, 18.4), t_in=15.25, t_out=18.4, d=(1000, 10935), t_count=(15.25, 16.1), t_atm=16.8),
]


def overlay_values(t):
    """Числа, которые видны на экране в момент t. Давление — функция показанной глубины."""
    out = []
    for c in DEPTH_CARDS:
        if c['t_vis'][0] <= t < c['t_vis'][1]:
            n = count(c['d'][0], c['d'][1], c['t_count'][0], c['t_count'][1], t)
            atm = pressure_display(n) if t > c['t_atm'] else None
            out.append(dict(depth=n, atm=atm, t_in=c['t_in'], t_out=c['t_out']))
    return out


def draw_overlays(cv, f, t):
    # ---------- обложка: «11 КМ ПОД ВОДОЙ» → буквы падают вслед за телефоном
    if t < 1.4:
        title_drop(cv, t)
    # ---------- 6 метров (S2)
    if 4.9 <= t < 8.46:
        depth_label(cv, t, 6.85, 8.46, '6', 'МЕТРОВ',
                    [('IP68 · ЛАБОРАТОРНЫЙ ТЕСТ', WHITE, 40), ('ДО 6 М · ДО 30 МИНУТ', ACCENT, 40)])
        test_line(cv, f, t)
    # ---------- глубина и давление: давление выводится только из показанной глубины (post/facts.py)
    for o in overlay_values(t):
        lines = [('ДАВЛЕНИЕ ≈ ' + fmt_sp(o['atm']) + ' АТМОСФЕР', ACCENT, 50)] if o['atm'] is not None else []
        depth_label(cv, t, o['t_in'], o['t_out'], fmt_sp(o['depth']), 'МЕТРОВ', lines)
    # ---------- условная визуализация
    if 18.5 <= t < 26.2:
        al = ss(18.5, 18.9, t) * (1 - ss(25.8, 26.2, t))
        lay = text_img('УСЛОВНАЯ ВИЗУАЛИЗАЦИЯ', 'Manrope-700.ttf', 30, (235, 238, 242), tracking=4, shadow=0.7, blur=6)
        tw = lay[0].width - 2 * lay[1]; th = lay[0].height - 2 * lay[1]
        tag = Image.new('RGBA', cv.size, (0, 0, 0, 0)); td = ImageDraw.Draw(tag)
        td.rounded_rectangle([88 - 18, 262 - 12, 88 + tw + 18, 262 + th + 12], radius=24,
                             fill=(8, 12, 18, int(150 * al)))
        cv.alpha_composite(tag)
        paste(cv, lay, 88, 262, al * 0.92)
    # ---------- финал: NEYVIO + Telegram
    if t >= 31.3:
        k = ss(31.35, 31.9, t)
        dy = (1 - k) * 36
        nm = text_img('NEYVIO', 'Unbounded-700.ttf', 118, WHITE, tracking=18, shadow=0.6, blur=14)
        paste(cv, nm, W / 2, 470 + dy, k, anchor='ct')
        k2 = ss(31.6, 32.15, t)
        url = text_img('t.me/neyvio_news', 'Manrope-800.ttf', 62, WHITE, tracking=1, shadow=0.7, blur=10)
        img, pad = url
        uw = img.width - 2 * pad
        ic = tg_icon(92)
        total = 92 + 22 + uw
        x0 = W / 2 - total / 2
        y0 = 650 + (1 - k2) * 26
        icon = ic.copy(); icon.putalpha(icon.split()[3].point(lambda v: int(v * k2)))
        cv.alpha_composite(icon, (int(x0), int(y0)))
        paste(cv, url, x0 + 92 + 22, y0 + 46 - 40, k2)


TITLE_Y = 300


def title_drop(cv, t):
    """Заголовок обложки. До 0.40 с неподвижен; затем буквы с задержкой «падают» вниз и тонут."""
    rows = [('11 КМ', 'Unbounded-900.ttf', 250, -6, TITLE_Y + 60), ('ПОД ВОДОЙ', 'Unbounded-700.ttf', 104, 10, TITLE_Y + 345)]
    nm = text_img('NEYVIO', 'Unbounded-700.ttf', 34, WHITE, tracking=12, shadow=0.55, blur=6)
    k_brand = 1 - ss(0.4, 0.8, t)
    if k_brand > 0:
        paste(cv, nm, W / 2, TITLE_Y - 30, k_brand, anchor='ct')
    idx = 0
    for text, font, size, tr, y in rows:
        f = FONT(font, size)
        widths = [f.getlength(c) for c in text]
        tw = sum(widths) + tr * (len(text) - 1)
        x = W / 2 - tw / 2
        for c, w in zip(text, widths):
            if c != ' ':
                lay = text_img(c, font, size, WHITE, shadow=0.55, blur=16)
                d = 0.40 + 0.035 * idx
                u = max(0.0, t - d)
                dy = 0.5 * 3600 * u * u
                al = 1 - ss(0.25, 0.55, u)
                if al > 0.01:
                    paste(cv, lay, x, y + dy, al)
                idx += 1
            x += w + tr


def test_line(cv, f, t):
    """Тонкая граница лабораторного теста на глубине 6 м (z = -60 BU), привязана к 3D-камере."""
    al = ss(6.3, 6.9, t) * (1 - ss(8.3, 8.46, t))
    if al <= 0.01:
        return
    tr = TRACK.get(str(f))
    if not tr:
        return
    M = np.array(tr['cam'])
    right = M[:3, 0].copy(); right[2] = 0; right /= np.linalg.norm(right) + 1e-9
    fwd = -M[:3, 2].copy(); fwd[2] = 0; fwd /= np.linalg.norm(fwd) + 1e-9
    c = M[:3, 3] + fwd * 14.0
    pa = project(f, (c - right * 30)[:2].tolist() + [-60.0])
    pb = project(f, (c + right * 30)[:2].tolist() + [-60.0])
    if not pa or not pb:
        return
    ov = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
    (x0, y0), (x1, y1) = pa, pb
    n = 260
    for i in range(n):
        if i % 2 == 0:
            ax = x0 + (x1 - x0) * i / n; ay = y0 + (y1 - y0) * i / n
            bx = x0 + (x1 - x0) * (i + 1) / n; by = y0 + (y1 - y0) * (i + 1) / n
            d.line([(ax, ay), (bx, by)], fill=(255, 248, 240, int(170 * al)), width=3)
    cv.alpha_composite(ov)
    ym = y0 + (y1 - y0) * 0.78
    lab = text_img('ГРАНИЦА ТЕСТА', 'Manrope-800.ttf', 30, WHITE, tracking=3, shadow=0.7, blur=6)
    paste(cv, lab, 700, ym - 46, al)


# ------------------------------------------------------------------ main
def compose_frame(root, f, rng):
    s = shot_of(f)
    a = load_frame(root, s, f)
    t = f / FPS
    if s in TRANS:
        typ, n = TRANS[s]
        c = SHOTS[s][0]
        if c <= f < c + n:
            prev = ORDER[ORDER.index(s) - 1]
            b = load_frame(root, prev, f)
            if b is not None:
                p = (f - c + 1) / (n + 1)
                e = p * p * (3 - 2 * p)
                if typ == 'dip':   # растворение через темноту, без двойного изображения
                    a = b * (1 - ss(0.0, 0.6, p)) + a * ss(0.4, 1.0, p)
                elif typ == 'dissolve':
                    a = b * (1 - e) + a * e
                elif typ == 'zoom':
                    bb = blur(zoom(b, 1 + 0.10 * e), 6 * e); aa = blur(zoom(a, 1.10 - 0.10 * e), 6 * (1 - e))
                    a = bb * (1 - e) + aa * e
                elif typ == 'whip':
                    bb = vblur(shift_v(b, -H * 0.30 * e), 60 * math.sin(math.pi * min(e + 0.2, 1)))
                    aa = vblur(shift_v(a, H * 0.30 * (1 - e)), 60 * math.sin(math.pi * max(e - 0.2, 0)) + 20 * (1 - e))
                    a = bb * (1 - e) + aa * e
    # всплеск на пересечении поверхности: короткая волна искажения
    if 44 <= f <= 49:
        k = 1 - abs(f - 46.5) / 3.0
        a = blur(a, 4 * k)
    a = grade(a, s, f, rng)
    if t < 1.4:   # притенение неба под заголовком обложки
        a = a * (TOPSHADE * (1 - ss(0.5, 1.2, t)) + (1 - (1 - ss(0.5, 1.2, t))))
    cv = Image.fromarray((a * 255 + 0.5).astype(np.uint8)).convert('RGBA')
    draw_overlays(cv, f, t)
    draw_subs(cv, t)
    return cv.convert('RGB')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('root'); ap.add_argument('out'); ap.add_argument('audio', nargs='?')
    ap.add_argument('--frames'); ap.add_argument('--stills')
    a = ap.parse_args()
    load_tracks(a.root)
    rng = np.random.default_rng(2)
    if a.stills:
        os.makedirs(a.out, exist_ok=True)
        for f in [int(x) for x in a.stills.split(',')]:
            compose_frame(a.root, f, rng).save(os.path.join(a.out, f'c{f:04d}.png'))
        return
    f0, f1 = (0, NF - 1)
    if a.frames:
        f0, f1 = [int(x) for x in a.frames.split(':')]
    cmd = ['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-']
    if a.audio:
        cmd += ['-ss', f'{f0 / FPS:.4f}', '-t', f'{(f1 - f0 + 1) / FPS:.4f}', '-i', a.audio]
    cmd += ['-c:v', 'libx264', '-profile:v', 'high', '-preset', 'slow', '-crf', '17', '-maxrate', '19M', '-bufsize', '38M', '-pix_fmt', 'yuv420p',
            '-r', str(FPS), '-g', '60', '-bf', '2', '-movflags', '+faststart',
            '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709']
    if a.audio:
        cmd += ['-c:a', 'aac', '-b:a', '256k', '-ar', '48000', '-ac', '2', '-shortest']
    cmd += [a.out]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for f in range(f0, f1 + 1):
        p.stdin.write(compose_frame(a.root, f, rng).tobytes())
        if f % 60 == 0:
            print('compose', f, flush=True)
    p.stdin.close(); p.wait()


if __name__ == '__main__':
    main()
