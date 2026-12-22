#!/usr/bin/env python3
"""Video linkini canlı yayıma ötürür. Railway üçün."""
import datetime, json, os, secrets, subprocess
import time, urllib.error, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("PORT", 8000))
SERVERS = {
    "youtube": "rtmps://a.rtmps.youtube.com/live2/",
    "facebook": "rtmps://live-api-s.facebook.com:443/rtmp/",
}
proc = None
CID = os.environ.get("CLIENT_ID", "")
SECRET = os.environ.get("CLIENT_SECRET", "")
BASE = os.environ.get("BASE_URL", "").rstrip("/")
refresh = state = browser = None

def start_screen():
    os.environ["DISPLAY"] = ":99"
    subprocess.Popen(["Xvfb", ":99", "-screen", "0", "1280x720x24", "-nolisten", "tcp"])
    subprocess.run(["pulseaudio", "-D", "--exit-idle-time=-1"], check=True)
    time.sleep(2)
    subprocess.run(["pactl", "load-module", "module-null-sink", "sink_name=v"], check=True)
    subprocess.run(["pactl", "set-default-sink", "v"], check=True)

def stop_all():
    for p in (proc, browser):
        if p and p.poll() is None:
            p.terminate()
            p.wait()

def call(url, body=None, token=None, form=False):
    h = {}
    data = b""
    if form:
        data = urllib.parse.urlencode(body).encode()
    elif body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    if token:
        h["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=data, headers=h, method="POST")
    with urllib.request.urlopen(req, timeout=30) as res:
        return json.load(res)

def token(**extra):
    return call("https://oauth2.googleapis.com/token",
                dict(client_id=CID, client_secret=SECRET, **extra), form=True)

def youtube_target(title, privacy):
    t = token(grant_type="refresh_token", refresh_token=refresh)["access_token"]
    api = "https://www.googleapis.com/youtube/v3/"
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    b = call(api + "liveBroadcasts?part=snippet,status,contentDetails", {
        "snippet": {"title": title or "Canlı yayım", "scheduledStartTime": now},
        "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False},
        "contentDetails": {"enableAutoStart": True, "enableAutoStop": True}}, t)
    st = call(api + "liveStreams?part=snippet,cdn", {
        "snippet": {"title": "sayt"},
        "cdn": {"ingestionType": "rtmp", "resolution": "variable", "frameRate": "variable"}}, t)
    call(api + f"liveBroadcasts/bind?part=id&id={b['id']}&streamId={st['id']}", token=t)
    info = st["cdn"]["ingestionInfo"]
    return info["rtmpsIngestionAddress"].rstrip("/") + "/" + info["streamName"]

PAGE = """<!doctype html><html lang="az"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Linkdən canlı yayım</title>
<style>
:root{color-scheme:light dark;--bg:#eef1f6;--fg:#14203a;--on:#d7263d}
@media(prefers-color-scheme:dark){:root{--bg:#10182b;--fg:#e8edf7}}
body{font:17px system-ui,sans-serif;background:var(--bg);color:var(--fg);max-width:440px;margin:auto;padding:24px}
input,select,button{width:100%;box-sizing:border-box;font:inherit;padding:12px;margin:6px 0 14px;border:1px solid #8894ab;border-radius:6px}
button{background:var(--on);color:#fff;border:0;font-weight:600}
#stop{background:#52607a}
</style>
<h1>Linkdən canlı yayım</h1>
<label>Sayt linki<input id="url" type="url"></label>
<label>Platforma<select id="p"><option value="youtube">YouTube</option><option value="facebook">Facebook</option></select></label>
<label>Yayım açarı (Google ilə daxil olmusunuzsa, boş saxlayın)<input id="key" type="password"></label>
<label>Yayımın başlığı<input id="title"></label>
<label>Görünüş<select id="v"><option value="unlisted">Siyahıda olmayan</option><option value="public">Hamıya açıq</option></select></label>
<button id="login">Google ilə daxil ol</button>
<button id="go">Canlı yayımı başlat</button>
<button id="stop">Yayımı dayandır</button>
<p id="s" role="status"></p>
<script>
const $=i=>document.getElementById(i);
async function send(path){
  const r=await fetch(path,{method:"POST",headers:{"X-Canli":"1"},
    body:JSON.stringify({url:$("url").value.trim(),p:$("p").value,key:$("key").value.trim(),title:$("title").value,v:$("v").value})});
  const j=await r.json();
  if(j.go) location.href=j.go; else $("s").textContent=j.msg;
}
$("login").onclick=()=>send("/login");
$("go").onclick=()=>send("/start");
$("stop").onclick=()=>send("/stop");
setInterval(async()=>{const r=await fetch("/status");$("s").textContent=(await r.json()).msg},4000);
</script></html>"""

def status():
    if proc is None:
        return "Yayım yoxdur."
    code = proc.poll()
    if code is None:
        return "Sayt ötürülür."
    return "Video bitdi." if code == 0 else "Yayım alınmadı. Linki və açarı yoxlayın."

class App(BaseHTTPRequestHandler):
    def reply(self, body, kind="application/json"):
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        global refresh, state
        u = urllib.parse.urlparse(self.path)
        if u.path == "/callback":
            q = urllib.parse.parse_qs(u.query)
            if not state or q.get("state", [""])[0] != state or "code" not in q:
                return self.reply("Giriş alınmadı.", "text/plain")
            state = None
            try:
                refresh = token(grant_type="authorization_code", code=q["code"][0],
                                redirect_uri=BASE + "/callback")["refresh_token"]
            except (urllib.error.URLError, KeyError):
                return self.reply("Giriş alınmadı.", "text/plain")
            return self.reply('<meta charset="utf-8">Daxil oldunuz. <a href="/">Sayta qayıt</a>', "text/html")
        if self.path == "/status":
            return self.reply(json.dumps({"msg": status()}))
        self.reply(PAGE, "text/html")

    def do_POST(self):
        global proc, state, browser
        if self.headers.get("X-Canli") != "1":
            return self.send_error(403)
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/login":
            if not (CID and SECRET and BASE):
                return self.reply(json.dumps({"msg": "CLIENT_ID, CLIENT_SECRET, BASE_URL əlavə edin."}))
            state = secrets.token_urlsafe(24)
            q = urllib.parse.urlencode({"client_id": CID, "redirect_uri": BASE + "/callback",
                "response_type": "code", "scope": "https://www.googleapis.com/auth/youtube",
                "access_type": "offline", "prompt": "consent", "state": state})
            return self.reply(json.dumps({"go": "https://accounts.google.com/o/oauth2/v2/auth?" + q}))
        stop_all()
        if self.path == "/stop":
            proc = None
            return self.reply(json.dumps({"msg": "Yayım dayandırıldı."}))
        if not d["url"].startswith(("http://", "https://")) or not (d["key"] or (refresh and d["p"] == "youtube")) or d["p"] not in SERVERS:
            return self.reply(json.dumps({"msg": "Düzgün link və yayım açarı yazın."}))
        target = SERVERS[d["p"]] + d["key"]
        if not d["key"]:
            try:
                target = youtube_target(d.get("title"), d.get("v", "unlisted"))
            except (urllib.error.URLError, KeyError):
                return self.reply(json.dumps({"msg": "YouTube API xətası. Yenidən daxil olun."}))
        browser = subprocess.Popen([
            "chromium", "--kiosk", "--no-sandbox", "--no-first-run",
            "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
            "--ignore-gpu-blocklist", "--test-type", "--enable-logging=stderr", "--log-level=1",
            "--disable-dev-shm-usage", "--autoplay-policy=no-user-gesture-required",
            "--window-position=0,0", "--window-size=1280,720",
            "--user-data-dir=/tmp/profile", d["url"]])
        time.sleep(15)
        print("chromium exit code:", browser.poll(), flush=True)
        proc = subprocess.Popen([
            "ffmpeg", "-loglevel", "error",
            "-thread_queue_size", "512", "-f", "x11grab", "-draw_mouse", "0",
            "-video_size", "1280x720", "-framerate", "24", "-i", ":99",
            "-thread_queue_size", "512", "-f", "pulse", "-i", "v.monitor",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-b:v", "3000k", "-maxrate", "3000k", "-bufsize", "6000k", "-g", "48",
            "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
            "-f", "flv", target])
        self.reply(json.dumps({"msg": "Yayım başladılır..."}))

if __name__ == "__main__":
    start_screen()
    ThreadingHTTPServer(("0.0.0.0", PORT), App).serve_forever()
