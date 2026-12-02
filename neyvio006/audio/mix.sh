ffmpeg -y -hide_banner -loglevel error \
 -i vo_raw.mp3 -i music_raw.mp3 -i sfx_train.mp3 -i sfx_whoosh.mp3 -i sfx_clank.mp3 -i sfx_ping.mp3 -filter_complex "
[0:a]aresample=48000,highpass=f=70,acompressor=threshold=-20dB:ratio=2.5:attack=8:release=120:makeup=2dB,apad=whole_dur=53,asplit=2[vo][key];
[1:a]aresample=48000,volume=-12dB,atrim=0:53,afade=t=out:st=52.1:d=0.9[mu0];
[mu0][key]sidechaincompress=threshold=0.03:ratio=3:attack=40:release=450:makeup=1[mu];
[2:a]aresample=48000,asplit=2[tr1][tr2];
[tr1]volume=15dB,atrim=0:4.8,afade=t=in:st=0:d=0.15,afade=t=out:st=3.7:d=1.0[t1];
[tr2]volume=12dB,afade=t=in:st=0:d=2.0,afade=t=out:st=7.6:d=2.4,adelay=43000|43000[t2];
[3:a]aresample=48000,volume=-9dB,asplit=4[w1][w2][w3][w4];
[w1]adelay=3700|3700[wa];[w2]adelay=10850|10850[wb];[w3]adelay=29200|29200[wc];[w4]adelay=42600|42600[wd];
[4:a]aresample=48000,volume=-15dB,asplit=2[k1][k2];
[k1]adelay=7300|7300[ka];[k2]volume=-4dB,adelay=21850|21850[kb];
[5:a]aresample=48000,volume=-13dB,asplit=2[p1][p2];
[p1]adelay=19450|19450[pa];[p2]adelay=33450|33450[pb];
[vo][mu][t1][t2][wa][wb][wc][wd][ka][kb][pa][pb]amix=inputs=12:normalize=0:duration=first,atrim=0:53,aformat=channel_layouts=stereo[mix]" \
 -map "[mix]" -c:a pcm_s24le mix_pre.wav
ffmpeg -hide_banner -i mix_pre.wav -af loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json -f null - 2>&1 | sed -n '/{/,/}/p' > ln.json
python3 - <<'P'
import json,subprocess
j=json.load(open('ln.json'))
f=f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={j['input_i']}:measured_TP={j['input_tp']}:measured_LRA={j['input_lra']}:measured_thresh={j['input_thresh']}:offset={j['target_offset']}:linear=true"
subprocess.run(['ffmpeg','-y','-hide_banner','-loglevel','error','-i','mix_pre.wav','-af',f+',aresample=48000','-c:a','pcm_s24le','mix_final.wav'],check=True)
P
ffmpeg -hide_banner -i mix_final.wav -af ebur128=peak=true -f null - 2>&1 | grep -E "^\s+(I:|LRA:|Peak:)"
