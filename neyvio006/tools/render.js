// usage: node render.js <fps> <startFrame> <endFrame(excl)> <out.mp4|stills:dir> [method]
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const http = require('http'), fs = require('fs'), path = require('path');
const [fps, f0, f1, out, method='jpeg'] = [Number(process.argv[2]), Number(process.argv[3]), Number(process.argv[4]), process.argv[5], process.argv[6]];
const root = path.resolve(__dirname, '../src');
const srv = http.createServer((q, r) => { const p = path.join(root, decodeURIComponent(q.url.split('?')[0])); fs.readFile(p, (e, d) => { if (e) { r.writeHead(404); r.end(); return; } r.end(d); }); });
srv.listen(0, async () => {
  const port = srv.address().port;
  const b = await chromium.launch({ args: ['--disable-gpu-vsync', '--force-color-profile=srgb'] });
  const pg = await b.newPage({ viewport: { width: 1080, height: 1920 }, deviceScaleFactor: 1 });
  await pg.goto(`http://127.0.0.1:${port}/index.html`); await pg.evaluate(() => window.READY);
  let ff = null;
  const stills = out.startsWith('stills:');
  if (!stills) {
    ff = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', String(fps), '-i', '-', '-c:v', 'libx264', '-preset', 'medium', '-crf', '16', '-pix_fmt', 'yuv420p', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', '-r', String(fps), out], { stdio: ['pipe', 'inherit', 'inherit'] });
  }
  const t0 = Date.now();
  const list = stills ? out.slice(7).split(',').slice(1).map(Number) : null;
  const dir = stills ? out.slice(7).split(',')[0] : null;
  const frames = stills ? list.map(s => Math.round(s * fps)) : Array.from({ length: f1 - f0 }, (_, i) => f0 + i);
  for (const f of frames) {
    const t = f / fps;
    let buf;
    if (method === 'dataurl') {
      const d = await pg.evaluate(t => { render(t); return document.getElementById('c').toDataURL('image/jpeg', 0.96); }, t);
      buf = Buffer.from(d.split(',')[1], 'base64');
    } else {
      await pg.evaluate(t => render(t), t);
      buf = await pg.screenshot({ type: stills ? 'png' : 'jpeg', quality: stills ? undefined : 96, clip: { x: 0, y: 0, width: 1080, height: 1920 } });
    }
    if (stills) fs.writeFileSync(path.join(dir, `f_${t.toFixed(2)}.png`), buf);
    else if (!ff.stdin.write(buf)) await new Promise(r => ff.stdin.once('drain', r));
  }
  const ms = (Date.now() - t0) / frames.length;
  console.error(`frames=${frames.length} ms/frame=${ms.toFixed(1)}`);
  if (ff) { ff.stdin.end(); await new Promise(r => ff.on('close', r)); }
  await b.close(); srv.close();
});
