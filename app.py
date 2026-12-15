import os
import hmac
import hashlib
import secrets
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
from flask import Flask, request, jsonify, session, redirect, url_for, render_template_string

IST = ZoneInfo("Asia/Kolkata")
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_SECRET_KEY = os.environ.get("SUPABASE_SECRET_KEY", "")
SECRET_KEY = os.environ.get("FLASK_SECRET_KEY", "")
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")

app = Flask(__name__)
app.secret_key = SECRET_KEY or secrets.token_urlsafe(48)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "true").lower() == "true",
    PERMANENT_SESSION_LIFETIME=60 * 60 * 24 * 14,
)

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
_BOOTSTRAP_CHECKED = False

def configured():
    return bool(SUPABASE_URL and SUPABASE_SECRET_KEY)

def sb_headers(extra=None):
    headers = {
        "apikey": SUPABASE_SECRET_KEY,
        "Authorization": f"Bearer {SUPABASE_SECRET_KEY}",
        "Content-Type": "application/json",
    }
    if extra:
        headers.update(extra)
    return headers

def sb_request(method, table, params=None, body=None, prefer=None):
    if not configured():
        raise RuntimeError("Supabase is not configured. Add SUPABASE_URL and SUPABASE_SECRET_KEY in Render Environment.")
    headers = sb_headers()
    if prefer:
        headers["Prefer"] = prefer
    response = requests.request(
        method,
        f"{SUPABASE_URL}/rest/v1/{table}",
        headers=headers,
        params=params,
        json=body,
        timeout=20,
    )
    if not response.ok:
        try:
            detail = response.json().get("message") or response.text
        except Exception:
            detail = response.text
        raise RuntimeError(f"Supabase error ({response.status_code}): {detail}")
    if response.text.strip():
        return response.json()
    return []

def make_password_hash(password):
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 180000).hex()
    return f"pbkdf2_sha256${salt}${digest}"

def check_password(password, stored):
    try:
        algorithm, salt, expected = stored.split("$", 2)
        if algorithm != "pbkdf2_sha256":
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 180000).hex()
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False

def bootstrap_admin():
    # Create the first admin only when ADMIN_PASSWORD is set and username does not exist.
    if not configured() or not ADMIN_PASSWORD:
        return
    rows = sb_request("GET", "app_users", {
        "select": "id,username",
        "username": f"eq.{ADMIN_USERNAME}",
        "limit": "1",
    })
    if not rows:
        sb_request("POST", "app_users", body={
            "username": ADMIN_USERNAME,
            "full_name": "School Administrator",
            "password_hash": make_password_hash(ADMIN_PASSWORD),
            "role": "admin",
            "active": True,
        }, prefer="return=minimal")

def current_time():
    return datetime.now(IST)

def require_admin():
    return session.get("role") == "admin"

def login_page(error=""):
    return render_template_string(LOGIN_HTML, error=error)

LOGIN_HTML = r"""
<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Taiyebi Smart Bell</title><style>
*{box-sizing:border-box}body{margin:0;background:#101d31;color:#f8f4e9;font-family:Arial,sans-serif;min-height:100vh;display:grid;place-items:center;padding:20px}
.card{width:min(430px,100%);background:#192d49;border:1px solid #b8944e;border-radius:18px;padding:28px;box-shadow:0 18px 55px #0006}
h1{color:#f0ce83;margin:0 0 8px}p{color:#cbd5e1}label{display:block;margin:16px 0 6px}input,select{width:100%;padding:13px;border-radius:9px;border:1px solid #60738d;background:#0f2038;color:white;font-size:16px}
button,.btn{border:0;border-radius:9px;padding:13px 17px;background:#e6c276;color:#18243a;font-weight:bold;cursor:pointer;text-decoration:none;display:inline-block}
button{width:100%;margin-top:20px}.error{color:#ffb4b4}
</style></head><body><div class="card"><h1>Taiyebi Smart Bell</h1><p>Secure school bell management</p>
{% if error %}<p class="error">{{error}}</p>{% endif %}
<form method="post" action="/login"><label>Username</label><input name="username" required autocomplete="username">
<label>Password</label><input name="password" type="password" required autocomplete="current-password">
<button>Sign in</button></form><p><a class="btn" href="/teacher">Open Teacher Dashboard</a></p></div></body></html>
"""

ADMIN_HTML = r"""
<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>Admin | Taiyebi Smart Bell</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#101d31;color:#f8f4e9;font-family:Arial;padding:18px}
.wrap{max-width:1050px;margin:auto}.top{display:flex;justify-content:space-between;gap:12px;align-items:center;flex-wrap:wrap}
h1,h2{color:#f0ce83}.panel{background:#192d49;border:1px solid #53647d;border-radius:15px;padding:18px;margin:16px 0}
input,select{padding:11px;border-radius:8px;border:1px solid #60738d;background:#0f2038;color:white;min-width:0}
button,.btn{padding:11px 15px;border:0;border-radius:8px;background:#e6c276;color:#18243a;font-weight:bold;cursor:pointer}
.danger{background:#d46b6b;color:#fff}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:10px}
table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:11px;border-bottom:1px solid #465873}td button{margin:2px}
.muted{color:#bac7d7}.msg{color:#f0ce83;min-height:22px}@media(max-width:600px){table{font-size:13px}th,td{padding:7px}}
</style></head><body><div class="wrap">
<div class="top"><div><h1>Taiyebi Smart Bell</h1><div class="muted">Admin Dashboard</div></div>
<div><a class="btn" href="/teacher">Teacher view</a> <button onclick="logout()">Logout</button></div></div>
<div class="panel"><h2 id="formTitle">Add a bell</h2><div class="grid">
<input id="bellId" type="hidden"><select id="day">{% for d in days %}<option>{{d}}</option>{% endfor %}</select>
<input id="time" type="time" required><input id="label" placeholder="Bell name (e.g. Period 1 ends)" required>
<select id="enabled"><option value="true">Enabled</option><option value="false">Disabled</option></select>
<button onclick="saveBell()">Save bell</button><button class="danger" onclick="resetForm()">Clear form</button>
</div><p class="msg" id="msg"></p></div>
<div class="panel"><h2>Weekly timetable</h2><div style="overflow-x:auto"><table><thead><tr><th>Day</th><th>Time</th><th>Bell</th><th>Status</th><th>Actions</th></tr></thead><tbody id="rows"></tbody></table></div></div>
</div>
<script>
async function api(url,opts={}){let r=await fetch(url,{headers:{'Content-Type':'application/json'},...opts});let j=await r.json();if(!r.ok)throw Error(j.error||'Request failed');return j}
function say(t){document.getElementById('msg').textContent=t}
function resetForm(){bellId.value='';time.value='';label.value='';enabled.value='true';formTitle.textContent='Add a bell'}
async function load(){try{let a=await api('/api/bells');rows.innerHTML=a.bells.map(b=>`<tr><td>${esc(b.day)}</td><td>${esc(b.bell_time)}</td><td>${esc(b.label)}</td><td>${b.enabled?'Enabled':'Disabled'}</td><td><button onclick='editBell(${JSON.stringify(b).replace(/'/g,"&#39;")})'>Edit</button><button class="danger" onclick="delBell(${b.id})">Delete</button></td></tr>`).join('')||'<tr><td colspan="5">No bells added yet.</td></tr>'}catch(e){say(e.message)}}
function esc(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function editBell(b){bellId.value=b.id;day.value=b.day;time.value=String(b.bell_time).slice(0,5);label.value=b.label;enabled.value=String(b.enabled);formTitle.textContent='Edit bell';window.scrollTo({top:0,behavior:'smooth'})}
async function saveBell(){try{let body={day:day.value,bell_time:time.value,label:label.value.trim(),enabled:enabled.value==='true'};if(!body.label||!body.bell_time)throw Error('Enter a time and bell name.');if(bellId.value){await api('/api/bells/'+bellId.value,{method:'PUT',body:JSON.stringify(body)})}else{await api('/api/bells',{method:'POST',body:JSON.stringify(body)})}resetForm();say('Saved successfully.');load()}catch(e){say(e.message)}}
async function delBell(id){if(!confirm('Delete this bell?'))return;try{await api('/api/bells/'+id,{method:'DELETE'});say('Bell deleted.');load()}catch(e){say(e.message)}}
async function logout(){await api('/api/logout',{method:'POST'});location.href='/login'}
load();
</script></body></html>
"""

TEACHER_HTML = r"""
<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>Teacher | Taiyebi Smart Bell</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#101d31;color:#f8f4e9;font-family:Arial;padding:18px}
.wrap{max-width:850px;margin:auto}.hero,.panel{background:#192d49;border:1px solid #53647d;border-radius:16px;padding:20px;margin:14px 0}
h1,h2{color:#f0ce83}.clock{font-size:clamp(34px,8vw,64px);font-weight:bold}.next{font-size:clamp(23px,5vw,38px);color:#f0ce83}
table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:12px;border-bottom:1px solid #465873}.muted{color:#bac7d7}
button{padding:12px 16px;border:0;border-radius:9px;background:#e6c276;color:#18243a;font-weight:bold}
</style></head><body><div class="wrap"><div class="hero"><h1>Taiyebi Smart Bell</h1><div class="muted" id="day"></div><div class="clock" id="clock">--:--:--</div><h2>Next bell</h2><div class="next" id="next">Loading...</div><p id="nextTime"></p><button onclick="enableSound()">Enable announcements</button><p class="muted" id="soundInfo">Keep this page open for announcements.</p></div>
<div class="panel"><h2>Today's timetable</h2><table><thead><tr><th>Time</th><th>Bell</th></tr></thead><tbody id="bells"></tbody></table></div></div>
<script>
let soundEnabled=false,lastIds=new Set();
function enableSound(){soundEnabled=true;document.getElementById('soundInfo').textContent='Announcements enabled while this page remains open.';if('speechSynthesis'in window)speechSynthesis.speak(new SpeechSynthesisUtterance('Taiyebi Smart Bell announcements enabled.'))}
function tick(){let d=new Date();clock.textContent=d.toLocaleTimeString('en-IN',{hour12:true});day.textContent=d.toLocaleDateString('en-IN',{weekday:'long',day:'numeric',month:'long',year:'numeric'})}
async function load(){try{let r=await fetch('/api/teacher-data'),j=await r.json();if(!r.ok)throw Error(j.error);bells.innerHTML=j.bells.map(b=>`<tr><td>${b.time12}</td><td>${esc(b.label)}</td></tr>`).join('')||'<tr><td colspan="2">No bells scheduled today.</td></tr>';next.textContent=j.next?j.next.label:'No upcoming bell';nextTime.textContent=j.next?j.next.time12:''}catch(e){next.textContent=e.message}}
function esc(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
async function poll(){try{let r=await fetch('/api/poll');let j=await r.json();for(let b of j.events||[]){if(!lastIds.has(b.id)){lastIds.add(b.id);if(soundEnabled&&'speechSynthesis'in window)speechSynthesis.speak(new SpeechSynthesisUtterance(b.label))}}}catch(e){}}
tick();load();setInterval(tick,1000);setInterval(load,30000);setInterval(poll,5000);
</script></body></html>
"""

@app.before_request
def initialize_first_admin():
    global _BOOTSTRAP_CHECKED
    if not _BOOTSTRAP_CHECKED:
        _BOOTSTRAP_CHECKED = True
        if configured() and ADMIN_PASSWORD:
            try:
                bootstrap_admin()
            except Exception as exc:
                app.logger.error("Admin bootstrap failed: %s", exc)

@app.get("/")
def home():
    return redirect("/teacher")

@app.get("/health")
def health():
    return jsonify({"ok": True, "supabase_configured": configured(), "timezone": "Asia/Kolkata"})

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return login_page()
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    try:
        rows = sb_request("GET", "app_users", {
            "select": "id,username,full_name,password_hash,role,active",
            "username": f"eq.{username}",
            "limit": "1",
        })
        if rows and rows[0]["active"] and check_password(password, rows[0]["password_hash"]):
            session.clear()
            session.permanent = True
            session["user_id"] = rows[0]["id"]
            session["username"] = rows[0]["username"]
            session["full_name"] = rows[0]["full_name"]
            session["role"] = rows[0]["role"]
            return redirect("/admin" if rows[0]["role"] == "admin" else "/teacher")
        return login_page("Incorrect username or password.")
    except Exception as e:
        return login_page(str(e))

@app.get("/admin")
def admin():
    if not require_admin():
        return redirect("/login")
    return render_template_string(ADMIN_HTML, days=DAYS)

@app.get("/teacher")
def teacher():
    return render_template_string(TEACHER_HTML)

@app.get("/api/bells")
def list_bells():
    if not require_admin():
        return jsonify({"error": "Admin login required"}), 401
    try:
        rows = sb_request("GET", "bells", {
            "select": "id,day,bell_time,label,enabled",
            "order": "day.asc,bell_time.asc",
        })
        return jsonify({"bells": rows})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

def validate_bell(data):
    day = str(data.get("day", ""))
    bell_time = str(data.get("bell_time", ""))
    label = str(data.get("label", "")).strip()
    enabled = data.get("enabled", True)
    if day not in DAYS:
        raise ValueError("Choose a valid day.")
    try:
        datetime.strptime(bell_time, "%H:%M")
    except ValueError:
        raise ValueError("Choose a valid time.")
    if not label or len(label) > 100:
        raise ValueError("Bell name must be between 1 and 100 characters.")
    return {"day": day, "bell_time": bell_time, "label": label, "enabled": bool(enabled)}

@app.post("/api/bells")
def add_bell():
    if not require_admin():
        return jsonify({"error": "Admin login required"}), 401
    try:
        item = validate_bell(request.get_json(force=True))
        sb_request("POST", "bells", body=item, prefer="return=minimal")
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@app.put("/api/bells/<int:bell_id>")
def update_bell(bell_id):
    if not require_admin():
        return jsonify({"error": "Admin login required"}), 401
    try:
        item = validate_bell(request.get_json(force=True))
        sb_request("PATCH", "bells", params={"id": f"eq.{bell_id}"}, body=item, prefer="return=minimal")
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@app.delete("/api/bells/<int:bell_id>")
def delete_bell(bell_id):
    if not require_admin():
        return jsonify({"error": "Admin login required"}), 401
    try:
        sb_request("DELETE", "bells", params={"id": f"eq.{bell_id}"}, prefer="return=minimal")
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@app.get("/api/teacher-data")
def teacher_data():
    try:
        day = current_time().strftime("%A")
        now = current_time().strftime("%H:%M:%S")
        rows = sb_request("GET", "bells", {
            "select": "id,day,bell_time,label,enabled",
            "day": f"eq.{day}",
            "enabled": "eq.true",
            "order": "bell_time.asc",
        })
        bells = []
        upcoming = None
        for b in rows:
            raw = str(b["bell_time"])
            hm = raw[:5]
            dt = datetime.strptime(hm, "%H:%M")
            time12 = dt.strftime("%I:%M %p").lstrip("0")
            bells.append({"id": b["id"], "time12": time12, "label": b["label"], "raw": hm})
            if upcoming is None and raw > now:
                upcoming = {"label": b["label"], "time12": time12}
        return jsonify({"day": day, "bells": bells, "next": upcoming})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.get("/api/poll")
def poll():
    # Returns bells scheduled in the current minute. Teacher page announces once per page session.
    try:
        now = current_time()
        day = now.strftime("%A")
        minute = now.strftime("%H:%M")
        rows = sb_request("GET", "bells", {
            "select": "id,label,bell_time",
            "day": f"eq.{day}",
            "bell_time": f"gte.{minute}:00",
            "enabled": "eq.true",
            "order": "bell_time.asc",
        })
        events = [r for r in rows if str(r["bell_time"])[:5] == minute]
        return jsonify({"events": events})
    except Exception as e:
        return jsonify({"events": [], "error": str(e)}), 500

@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify({"ok": True})

@app.errorhandler(404)
def not_found(_):
    return jsonify({"error": "Not found"}), 404

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "10000"))
    app.run(host="0.0.0.0", port=port)
