#!/usr/bin/env bash
# Технический контроль готового MP4: параметры потоков, CFR, громкость/пики, кадры на стыках.
# usage: post/qc.sh build/NEYVIO_002_FINAL.mp4 OUTDIR
set -uo pipefail
V=${1:?mp4}; O=${2:?outdir}; mkdir -p "$O"
echo "== streams"
ffprobe -v error -show_entries stream=codec_name,profile,width,height,pix_fmt,r_frame_rate,avg_frame_rate,nb_frames,sample_rate,channels,bit_rate,color_space -show_entries format=duration,size,bit_rate -of default=nw=1 "$V"
echo "== size MB: $(du -m "$V" | cut -f1)"
echo "== frame timestamps (CFR check)"
ffprobe -v error -select_streams v -show_entries frame=pts_time -of csv=p=0 "$V" | tr -d , | python3 -c "
import sys
t=[float(x) for x in sys.stdin.read().split()]
d=[round(b-a,5) for a,b in zip(t,t[1:])]
print('frames',len(t),'dt min',min(d),'max',max(d))"
echo "== loudness (EBU R128, true peak)"
ffmpeg -nostats -hide_banner -i "$V" -filter_complex ebur128=peak=true -f null - 2>&1 | grep -A20 "Summary" | grep -E "I:|LRA:|Peak:"
echo "== clipping samples (|x|>=0.999)"
ffmpeg -v error -i "$V" -f f32le -ac 2 -ar 48000 - | python3 -c "
import sys,numpy as np
a=np.frombuffer(sys.stdin.buffer.read(),np.float32)
print('max',float(np.abs(a).max()),'clipped',int((np.abs(a)>=0.999).sum()))"
echo "== frames at boundaries"
for f in 0 6 12 15 30 43 46 60 104 105 108 252 253 256 301 302 304 306 446 447 450 497 498 501 551 552 640 641 644 776 777 940 1000 1064; do
  ffmpeg -v error -y -i "$V" -vf "select=eq(n\,$f)" -vframes 1 "$O/d$(printf %04d $f).png"
done
ls "$O" | wc -l
