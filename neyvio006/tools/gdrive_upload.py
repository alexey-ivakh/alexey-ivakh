#!/usr/bin/env python3
"""NEYVIO — uploader for original binaries (MP4/PNG/ZIP) to Google Drive via Drive API v3 resumable upload.

Byte-exact: the file is streamed as-is (no re-encode, no compression). After upload it verifies size, md5Checksum
and sha256Checksum reported by Drive against the local file.

Auth (OAuth 2.0 refresh-token grant, scope drive.file):
  * Client ID + Client secret live ONLY in the Claude Code environment's Network secret for host
    oauth2.googleapis.com (type Basic: username = Client ID, password = Client secret). The proxy injects
    "Authorization: Basic ..." into token requests (Google supports client_secret_basic); this script never sees them.
  * GDRIVE_REFRESH_TOKEN (environment variable) — the only value in the sandbox; useless without the client secret.
  * Access tokens (1 h) are kept in memory only. Nothing secret is printed or written to disk.
  Fallback (not recommended): if GDRIVE_CLIENT_ID and GDRIVE_CLIENT_SECRET are set, client_secret_post is used instead.
Optional (non-secret):
  GDRIVE_FOLDER_ID    target folder id (otherwise a folder named GDRIVE_FOLDER_NAME is found/created)
  GDRIVE_FOLDER_NAME  default "NEYVIO MEDIA"

Usage:
  python3 gdrive_upload.py check                 # auth + folder check, no upload
  python3 gdrive_upload.py upload FILE [FILE...]  # resumable upload + verification
  python3 gdrive_upload.py selftest               # offline test of the resumable protocol against a local mock
Stdlib only. Python 3.8+.
"""
import hashlib, json, mimetypes, os, sys, time, urllib.error, urllib.parse, urllib.request

TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/drive/v3"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
CHUNK = 16 * 1024 * 1024          # multiple of 256 KiB, as required by the resumable protocol
FIELDS = "id,name,size,md5Checksum,sha256Checksum,mimeType,parents,webViewLink"
STATE_DIR = os.path.expanduser("~/.cache/neyvio_gdrive")  # resumable session URIs (0600), never printed
SECRETS = []


def redact(s):
    s = str(s)
    for v in SECRETS:
        if v:
            s = s.replace(v, "***")
    return s


def log(*a):
    print(redact(" ".join(str(x) for x in a)), flush=True)


def http(method, url, data=None, headers=None, timeout=120):
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


class Drive:
    def __init__(self, api=API, upload=UPLOAD, token_url=TOKEN_URL, token=None):
        self.api, self.upload_url, self.token_url = api, upload, token_url
        self._token, self._exp = token, (time.time() + 3000 if token else 0)

    def token(self):
        if self._token and time.time() < self._exp:
            return self._token
        rt = os.environ.get("GDRIVE_REFRESH_TOKEN", "")
        cid, sec = os.environ.get("GDRIVE_CLIENT_ID", ""), os.environ.get("GDRIVE_CLIENT_SECRET", "")
        SECRETS.extend([rt, sec])
        if not rt:
            raise SystemExit("AUTH: GDRIVE_REFRESH_TOKEN is not set (add it in the environment's Environment variables, then start a new session)")
        form = {"refresh_token": rt, "grant_type": "refresh_token"}
        if cid and sec:  # optional fallback: client_secret_post
            form.update({"client_id": cid, "client_secret": sec})
        body = urllib.parse.urlencode(form).encode()
        st, _, out = http("POST", self.token_url, body, {"Content-Type": "application/x-www-form-urlencoded"})
        if st != 200:
            err = json.loads(out or b"{}").get("error", st)
            hint = {"invalid_request": "client credentials not injected: check the Network secret for oauth2.googleapis.com (type Basic)",
                    "invalid_client": "Network secret has a wrong Client ID / Client secret",
                    "invalid_grant": "refresh token revoked/expired or issued for another OAuth client — get a new one in OAuth Playground"}.get(err, "")
            raise SystemExit(f"AUTH: token refresh failed ({err}). {hint}")
        j = json.loads(out)
        self._token, self._exp = j["access_token"], time.time() + int(j.get("expires_in", 3600)) - 120
        SECRETS.append(self._token)
        return self._token

    def h(self, extra=None):
        d = {"Authorization": "Bearer " + self.token()}
        d.update(extra or {})
        return d

    def get(self, path, params):
        st, _, out = http("GET", f"{self.api}/{path}?" + urllib.parse.urlencode(params), headers=self.h())
        if st != 200:
            raise RuntimeError(f"GET {path} -> {st}: {redact(out[:300])}")
        return json.loads(out)

    def folder(self):
        fid = os.environ.get("GDRIVE_FOLDER_ID")
        if fid:
            return self.get(f"files/{fid}", {"fields": "id,name,mimeType,webViewLink"})
        name = os.environ.get("GDRIVE_FOLDER_NAME", "NEYVIO MEDIA").replace("'", "\\'")
        q = f"name = '{name}' and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
        r = self.get("files", {"q": q, "fields": "files(id,name,webViewLink)", "spaces": "drive"})
        if r["files"]:
            return r["files"][0]
        meta = json.dumps({"name": name.replace("\\'", "'"), "mimeType": "application/vnd.google-apps.folder"}).encode()
        st, _, out = http("POST", f"{self.api}/files?fields=id,name,webViewLink", meta, self.h({"Content-Type": "application/json"}))
        if st != 200:
            raise RuntimeError(f"create folder -> {st}: {redact(out[:300])}")
        return json.loads(out)

    def find_same(self, folder_id, name, md5):
        q = f"'{folder_id}' in parents and name = '{name.replace(chr(39), chr(92) + chr(39))}' and trashed = false"
        for f in self.get("files", {"q": q, "fields": f"files({FIELDS})"})["files"]:
            if f.get("md5Checksum") == md5:
                return f
        return None


def digests(path):
    m, s = hashlib.md5(), hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(8 << 20), b""):
            m.update(b); s.update(b)
    return m.hexdigest(), s.hexdigest()


def state_path(path, sha):
    os.makedirs(STATE_DIR, mode=0o700, exist_ok=True)
    return os.path.join(STATE_DIR, sha[:24] + ".json")


def upload(d, path, folder_id, chunk=CHUNK):
    size = os.path.getsize(path)
    name = os.path.basename(path)
    mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
    md5, sha = digests(path)
    same = d.find_same(folder_id, name, md5)
    if same:
        log(f"SKIP {name}: identical file already in folder (md5 {md5})")
        return verify(same, size, md5, sha, name)
    sp = state_path(path, sha)
    session = None
    if os.path.exists(sp):
        try:
            session = json.load(open(sp)).get("session")
        except Exception:
            session = None
    if not session:
        meta = json.dumps({"name": name, "parents": [folder_id], "mimeType": mime}).encode()
        st, hd, out = http("POST", f"{d.upload_url}?uploadType=resumable&fields={FIELDS}", meta,
                           d.h({"Content-Type": "application/json; charset=UTF-8", "X-Upload-Content-Type": mime, "X-Upload-Content-Length": str(size)}))
        if st != 200:
            raise RuntimeError(f"initiate -> {st}: {redact(out[:300])}")
        session = hd.get("Location") or hd.get("location")
        fd = os.open(sp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"session": session, "file": path, "size": size}, f)
    SECRETS.append(session)
    off, tries = query_offset(d, session, size), 0
    with open(path, "rb") as f:
        while True:
            if off is None:   # session expired/unknown -> start over
                os.remove(sp)
                return upload(d, path, folder_id, chunk)
            if isinstance(off, dict):
                os.remove(sp)
                return verify(off, size, md5, sha, name)
            f.seek(off)
            buf = f.read(chunk)
            end = off + len(buf) - 1
            try:
                st, hd, out = http("PUT", session, buf, {"Content-Length": str(len(buf)), "Content-Range": f"bytes {off}-{end}/{size}"}, timeout=600)
            except Exception as e:  # network cut: ask the server where we are
                st, out = 0, str(e).encode()
            if st in (200, 201):
                os.remove(sp)
                return verify(json.loads(out), size, md5, sha, name)
            if st == 308:
                rng = hd.get("Range") or hd.get("range")
                off = int(rng.split("-")[1]) + 1 if rng else 0
                tries = 0
                log(f"  {name}: {off}/{size} bytes ({100 * off // size}%)")
                continue
            if st in (404, 410):
                off = None
                continue
            tries += 1
            if tries > 8:
                raise RuntimeError(f"upload failed after retries: {st} {redact(out[:200])}")
            time.sleep(min(60, 2 ** tries))
            off = query_offset(d, session, size)


def query_offset(d, session, size):
    st, hd, out = http("PUT", session, b"", {"Content-Length": "0", "Content-Range": f"bytes */{size}"})
    if st in (200, 201):
        return json.loads(out)
    if st == 308:
        rng = hd.get("Range") or hd.get("range")
        return int(rng.split("-")[1]) + 1 if rng else 0
    if st in (404, 410):
        return None
    return 0


def verify(meta, size, md5, sha, name):
    ok = int(meta.get("size", -1)) == size and meta.get("md5Checksum") == md5 and meta.get("sha256Checksum", sha) == sha
    res = {"file": name, "id": meta.get("id"), "size_drive": int(meta.get("size", -1)), "size_local": size,
           "md5_drive": meta.get("md5Checksum"), "md5_local": md5, "sha256_drive": meta.get("sha256Checksum"), "sha256_local": sha,
           "link": meta.get("webViewLink"), "verified": ok}
    log(json.dumps(res, ensure_ascii=False))
    if not ok:
        raise SystemExit(f"VERIFY FAILED for {name}")
    return res


def selftest():
    """Local mock of the Drive resumable protocol: chunked PUTs, 308+Range, a forced connection drop, status query."""
    import http.server, threading
    store = {"data": bytearray(), "size": 0, "drops": 1}

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def _json(self, code, obj, extra=None):
            b = json.dumps(obj).encode(); self.send_response(code)
            for k, v in (extra or {}).items(): self.send_header(k, v)
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        def do_GET(self):
            self._json(200, {"files": []})
        def do_POST(self):
            n = int(self.headers.get("Content-Length", 0)); self.rfile.read(n)
            store["size"] = int(self.headers["X-Upload-Content-Length"])
            self.send_response(200); self.send_header("Location", f"http://127.0.0.1:{srv.server_port}/session/abc"); self.send_header("Content-Length", "0"); self.end_headers()
        def do_PUT(self):
            n = int(self.headers.get("Content-Length", 0)); body = self.rfile.read(n)
            cr = self.headers["Content-Range"]
            def done():
                b = bytes(store["data"])
                self._json(200, {"id": "x", "name": "t", "size": str(len(b)), "md5Checksum": hashlib.md5(b).hexdigest(), "sha256Checksum": hashlib.sha256(b).hexdigest()})
            if cr.startswith("bytes */"):
                if len(store["data"]) == store["size"]: return done()
                self.send_response(308)
                if store["data"]: self.send_header("Range", f"bytes=0-{len(store['data']) - 1}")
                self.send_header("Content-Length", "0"); self.end_headers(); return
            start = int(cr.split()[1].split("-")[0])
            assert start == len(store["data"]), "offset mismatch"
            if store["drops"] and len(store["data"]) > 0:   # simulate a dropped connection mid-upload
                store["drops"] -= 1; store["data"] += body[: len(body) // 2 // 262144 * 262144]
                self.connection.close(); return
            store["data"] += body
            if len(store["data"]) == store["size"]: return done()
            self.send_response(308); self.send_header("Range", f"bytes=0-{len(store['data']) - 1}"); self.send_header("Content-Length", "0"); self.end_headers()

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    import tempfile
    p = os.path.join(tempfile.mkdtemp(), "selftest.bin")
    with open(p, "wb") as f: f.write(os.urandom(5 * 1024 * 1024 + 12345))
    base = f"http://127.0.0.1:{srv.server_port}"
    d = Drive(api=base, upload=base + "/upload", token="selftest-token")
    global STATE_DIR
    STATE_DIR = tempfile.mkdtemp()
    r = upload(d, p, "folder", chunk=1024 * 1024)
    srv.shutdown()
    log("SELFTEST", "PASS" if r["verified"] else "FAIL")


def main():
    if len(sys.argv) < 2:
        print(__doc__); return
    cmd = sys.argv[1]
    if cmd == "selftest":
        return selftest()
    d = Drive()
    fo = d.folder()
    log(json.dumps({"folder": fo.get("name"), "folder_id": fo.get("id"), "link": fo.get("webViewLink")}, ensure_ascii=False))
    if cmd == "check":
        return
    if cmd == "upload":
        results = [upload(d, p, fo["id"]) for p in sys.argv[2:]]
        log("ALL VERIFIED" if all(r["verified"] for r in results) else "SOME FAILED")


if __name__ == "__main__":
    main()
