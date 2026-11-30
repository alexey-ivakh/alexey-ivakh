"""NEYVIO 002 — сведение звука только из существующих материалов ElevenLabs.
python mix.py OUT.wav  → 48 кГц стерео, затем нормализация -14 LUFS / TP ≤ -1 dBTP (ffmpeg loudnorm, 2 прохода).
"""
import sys, os, json, subprocess
import numpy as np
from scipy.signal import butter, sosfilt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
A = os.path.join(ROOT, 'audio_src')
SR = 48000
DUR = 35.5


def load(name):
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', os.path.join(A, name), '-ac', '2', '-ar', str(SR),
                          '-f', 'f32le', '-'], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).astype(np.float64)


def db(x):
    return 10 ** (x / 20)


def place(track, clip, at, gain_db=0.0, src_in=0.0, src_out=None, fade_in=0.01, fade_out=0.05):
    """Положить фрагмент клипа [src_in, src_out) в позицию at (сек) с фейдами."""
    a = int(src_in * SR); b = int((src_out if src_out is not None else len(clip) / SR) * SR)
    seg = clip[a:b].copy()
    n = len(seg)
    fi = max(1, int(fade_in * SR)); fo = max(1, int(fade_out * SR))
    env = np.ones(n)
    env[:fi] = np.linspace(0, 1, fi) ** 2 if fi < n else env[:fi]
    env[-fo:] = np.minimum(env[-fo:], np.linspace(1, 0, fo) ** 2)
    seg *= env[:, None] * db(gain_db)
    s = int(at * SR)
    if s < 0:
        seg = seg[-s:]; s = 0
    e = min(len(track), s + len(seg))
    track[s:e] += seg[:e - s]


def envelope(points, n):
    """Кусочно-линейная автоматизация громкости в dB: [(t, dB), ...]."""
    t = np.arange(n) / SR
    ts, vs = zip(*points)
    return db(np.interp(t, ts, vs))


def lowpass(x, fc, order=2):
    sos = butter(order, fc, btype='low', fs=SR, output='sos')
    return sosfilt(sos, x, axis=0)


def highpass(x, fc, order=2):
    sos = butter(order, fc, btype='high', fs=SR, output='sos')
    return sosfilt(sos, x, axis=0)


def main(out):
    N = int(DUR * SR)
    voice = load('voice_krush.mp3'); music = load('music_bed.mp3')
    splash = load('sfx_splash.mp3'); bubbles = load('sfx_bubbles.mp3'); amb = load('sfx_ambience.mp3')
    riser = load('sfx_riser.mp3'); creak = load('sfx_metal_creak.mp3'); glass = load('sfx_glass_crack.mp3')
    whoosh = load('sfx_whoosh.mp3')

    # --- голос: лёгкий срез НЧ, пик -3 dBFS
    v = highpass(voice, 70)
    v *= db(-3) / np.abs(v).max()
    V = np.zeros((N, 2)); place(V, v, 0.0, 0.0, fade_in=0.002, fade_out=0.2)

    # --- музыка: под водой (1.53–3.6 с) сначала глухая, затем раскрывается
    M = np.zeros((N, 2)); place(M, music, 0.0, -9.0, src_out=DUR + 0.2, fade_in=0.05, fade_out=1.2)
    Mlp = lowpass(M, 700, 2)
    t = np.arange(N) / SR
    wet = np.interp(t, [0, 1.50, 1.56, 2.6, 4.2, DUR], [0, 0, 1, 1, 0, 0])[:, None]
    M = M * (1 - wet) + Mlp * wet
    # автоприглушение под речь (огибающая голоса, атака 40 мс, отпускание 350 мс)
    e = np.abs(V).mean(1)
    win = int(0.05 * SR); k = np.ones(win) / win
    rms = np.sqrt(np.convolve(e ** 2, k, mode='same'))
    act = np.clip((20 * np.log10(rms + 1e-9) + 42) / 12, 0, 1)
    sm = np.zeros_like(act); a_up = 1 - np.exp(-1 / (0.04 * SR)); a_dn = 1 - np.exp(-1 / (0.35 * SR)); g = 0.0
    for i in range(0, N, 64):            # блочная огибающая (быстро)
        x = act[i]
        g += (a_up if x > g else a_dn) * 64 * (x - g)
        g = min(max(g, 0.0), 1.0)
        sm[i:i + 64] = g
    duck = db(-7.5 * sm)[:, None]
    # общая драматургия музыки: тише в кульминации речи, громче в финальной паузе
    M *= duck * envelope([(0, 0), (30.9, 0), (31.2, 1.5), (34.0, 1.0), (DUR, 0)], N)[:, None]

    # --- атмосфера под водой (с 1.5 с), две копии с перекрёстным фейдом
    AM = np.zeros((N, 2))
    place(AM, lowpass(amb, 1800), 1.52 - 0.9, -10.0, src_in=0.9, src_out=24.6, fade_in=0.25, fade_out=2.0)
    place(AM, lowpass(amb, 1800), 23.2, -10.0, src_in=2.0, src_out=2.0 + DUR - 23.2, fade_in=2.0, fade_out=1.0)
    # глубже — темнее и тише сверху
    AMd = lowpass(AM, 600)
    deep = np.interp(t, [0, 10, 15, DUR], [0, 0.4, 1, 1])[:, None]
    AM = AM * (1 - deep) + AMd * deep * 1.4

    FX = np.zeros((N, 2))
    place(FX, splash, 1.43 - 0.15, -2.0, fade_in=0.003, fade_out=0.3)                     # вход в воду
    place(FX, lowpass(bubbles, 4000), 1.47 - 1.35, -7.0, src_in=1.35, src_out=7.5, fade_in=0.05, fade_out=1.5)
    place(FX, lowpass(bubbles, 2500), 19.6 - 4.0, -15.0, src_in=4.0, src_out=9.8, fade_in=0.5, fade_out=1.5)  # утечка воздуха
    place(FX, whoosh, 3.50 - 1.0, -10.0, src_in=0.0, src_out=2.2, fade_in=0.02, fade_out=0.6)  # переход S1→S2
    place(FX, whoosh, 8.43 - 0.9, -16.0, src_in=0.1, src_out=2.0, fade_in=0.05, fade_out=0.5)  # «только начало»
    place(FX, whoosh, 14.90 - 1.0, -8.0, src_in=0.0, src_out=2.4, fade_in=0.02, fade_out=0.8)  # переход во впадину
    place(FX, riser, 15.0 - 7.4, -9.0, src_in=0.0, src_out=9.6, fade_in=1.5, fade_out=0.6)    # нарастание до дна
    place(FX, lowpass(creak, 3500), 19.0 - 2.0, -6.0, src_in=1.0, src_out=5.4, fade_in=0.4, fade_out=0.6)
    place(FX, lowpass(creak, 3500), 22.6 - 6.4, -7.0, src_in=6.0, src_out=10.5, fade_in=0.3, fade_out=1.2)
    place(FX, glass, 22.33 - 0.47, -3.0, src_in=0.0, src_out=4.2, fade_in=0.003, fade_out=0.6)
    # посадка на дно: глухой удар из начала всплеска, сильно приглушённый
    place(FX, lowpass(splash, 300), 16.97 - 0.15, -6.0, src_in=0.0, src_out=1.2, fade_in=0.003, fade_out=0.6)

    mix = V + M + AM + FX
    mix = highpass(mix, 25)
    tmp = out + '.pre.wav'
    write_wav(tmp, mix)
    # двухпроходная нормализация громкости
    r = subprocess.run(['ffmpeg', '-hide_banner', '-i', tmp, '-af', 'loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json',
                        '-f', 'null', '-'], capture_output=True, text=True).stderr
    js = json.loads(r[r.rindex('{'):r.rindex('}') + 1])
    af = (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={js['input_i']}:measured_TP={js['input_tp']}:"
          f"measured_LRA={js['input_lra']}:measured_thresh={js['input_thresh']}:offset={js['target_offset']}:linear=true,"
          f"aresample=48000")
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', tmp, '-af', af, '-ar', '48000', '-ac', '2', '-c:a', 'pcm_s24le', out], check=True)
    os.remove(tmp)
    print('pre-mix loudness', js['input_i'], 'LUFS, TP', js['input_tp'])


def write_wav(path, x):
    x = np.clip(x, -1, 1).astype(np.float32)
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'f32le', '-ar', str(SR), '-ac', '2', '-i', '-',
                    '-c:a', 'pcm_f32le', path], input=x.tobytes(), check=True)


if __name__ == '__main__':
    main(sys.argv[1])
