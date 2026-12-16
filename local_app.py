import json
import sqlite3
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie
from urllib.parse import urlparse, parse_qs

# ---------------- CONFIGURATION ----------------

HOST = "0.0.0.0"
PORT = 8080
DB_FILE = "taiyebi_smart_bell.db"

IST = timezone(timedelta(hours=5, minutes=30))
SESSIONS = {}
PBKDF2_ITERATIONS = 180000

DAYS = [
    "Monday", "Tuesday", "Wednesday", "Thursday",
    "Friday", "Saturday", "Sunday"
]


# ---------------- DATABASE ----------------

def db():
    conn = sqlite3.connect(DB_FILE, timeout=20)
    conn.row_factory = sqlite3.Row
    return conn


def make_password(password):
    salt = secrets.token_bytes(16)
    hashed = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"),
        salt, PBKDF2_ITERATIONS
    )
    return salt.hex() + "$" + hashed.hex()


def check_password(password, stored):
    try:
        salt_hex, hash_hex = stored.split("$", 1)
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"),
            bytes.fromhex(salt_hex), PBKDF2_ITERATIONS
        )
        return hmac.compare_digest(actual, bytes.fromhex(hash_hex))
    except Exception:
        return False


def init_db():
    con = db()
    cur = con.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            name TEXT,
            password TEXT NOT NULL,
            role TEXT DEFAULT 'admin',
            active INTEGER DEFAULT 1
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS bells (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            day TEXT NOT NULL,
            tm TEXT NOT NULL,
            label TEXT NOT NULL,
            enabled INTEGER DEFAULT 1
        )
    """)

    user = cur.execute("""
        SELECT id FROM users
        WHERE username=? AND role='admin'
    """, ("admin",)).fetchone()

    if not user:
        cur.execute("""
            INSERT INTO users(username,name,password,role,active)
            VALUES(?,?,?,?,1)
        """, (
            "admin", "Administrator",
            make_password("admin123"), "admin"
        ))

    con.commit()
    con.close()


# ---------------- TIME HELPERS ----------------

def now_ist():
    return datetime.now(IST)


def current_day():
    return now_ist().strftime("%A")


def valid_time(value):
    try:
        datetime.strptime(value, "%H:%M")
        return True
    except ValueError:
        return False


def time_to_12h(value):
    try:
        return datetime.strptime(value, "%H:%M").strftime("%I:%M %p")
    except Exception:
        return value


def get_today_bells():
    con = db()
    rows = con.execute("""
        SELECT id,day,tm,label
        FROM bells
        WHERE day=? AND enabled=1
        ORDER BY tm,id
    """, (current_day(),)).fetchall()
    con.close()
    return [dict(row) for row in rows]


def get_next_bell():
    now = now_ist()
    today = now.strftime("%A")
    current_time = now.strftime("%H:%M")

    con = db()
    rows = con.execute("""
        SELECT id,day,tm,label
        FROM bells
        WHERE day=? AND enabled=1 AND tm>?
        ORDER BY tm,id
    """, (today, current_time)).fetchall()
    con.close()

    if rows:
        result = dict(rows[0])
        result["date"] = now.strftime("%Y-%m-%d")
        return result

    con = db()
    rows = con.execute("""
        SELECT id,day,tm,label
        FROM bells WHERE enabled=1
    """).fetchall()
    con.close()

    candidates = []

    for row in rows:
        try:
            target_index = DAYS.index(row["day"])
        except ValueError:
            continue

        days_ahead = (target_index - now.weekday()) % 7
        if days_ahead == 0:
            days_ahead = 7

        candidates.append((days_ahead, row["tm"], dict(row)))

    if not candidates:
        return None

    candidates.sort(key=lambda item: (item[0], item[1]))

    result = candidates[0][2]
    result["date"] = (
        now.date() + timedelta(days=candidates[0][0])
    ).isoformat()

    return result


# ---------------- LIGHT LUXURY NAVY THEME ----------------

THEME = r"""
<style>
:root{
    --navy:#102744;
    --navy2:#183858;
    --blue:#3478D4;
    --blue-dark:#2865BA;
    --bg:#102744;
    --white:#FFFFFF;
    --text:#F8FAFC;
    --muted:#C0D0E2;
    --border:#45617F;
    --green:#4ADE80;
    --red:#EF4444;
    --gold:#F0CE83;
    --shadow:0 12px 35px rgba(0,0,0,.20);
}

*{box-sizing:border-box}

html{
    min-height:100%;
    background:var(--bg);
}

body{
    margin:0;
    min-height:100vh;
    background:
        radial-gradient(ellipse at 15% 0%,#31577F 0%,transparent 45%),
        linear-gradient(145deg,#102744,#173653 55%,#0D2139);
    color:var(--text);
    font-family:Inter,"Segoe UI",Arial,sans-serif;
    -webkit-font-smoothing:antialiased;
}

header{
    background:linear-gradient(115deg,#122D4B,#254766);
    color:#fff;
    padding:25px max(22px,calc((100% - 1100px)/2));
    border-bottom:1px solid #607B99;
    box-shadow:0 8px 25px rgba(0,0,0,.20);
    position:relative;
}

header:before{
    content:"";
    position:absolute;
    left:max(22px,calc((100% - 1100px)/2));
    top:20px;
    bottom:20px;
    width:4px;
    background:#FFFFFF;
    border-radius:5px;
}

header h1{
    margin:0 0 0 17px;
    font-size:26px;
    font-weight:750;
    letter-spacing:-.5px;
}

header p{
    margin:7px 0 0 17px;
    color:#D0DCE9;
    font-size:12px;
    letter-spacing:1.2px;
}

main{
    max-width:1100px;
    margin:30px auto;
    padding:0 18px 35px;
}

.panel,.card{
    background:linear-gradient(145deg,#1D3B5C,#183451);
    border:1px solid #4A6684;
    border-radius:16px;
    padding:25px;
    margin-bottom:20px;
    box-shadow:var(--shadow);
}

h2{
    font-size:18px;
    font-weight:700;
    margin:0 0 20px;
    color:#FFFFFF;
    letter-spacing:-.2px;
}

input,select,button{
    font:inherit;
    padding:12px 14px;
    border-radius:9px;
}

input,select{
    width:100%;
    background:#122B47;
    color:#FFFFFF;
    border:1px solid #587492;
    outline:none;
    transition:border .2s,box-shadow .2s;
}

input::placeholder{color:#AFC1D5}

input:focus,select:focus{
    border-color:var(--gold);
    box-shadow:0 0 0 3px #F0CE8320;
}

select option{
    background:#183451;
    color:#FFFFFF;
}

button{
    border:1px solid #6795CF;
    background:linear-gradient(135deg,#3478D4,#2865BA);
    color:#FFFFFF;
    cursor:pointer;
    font-weight:650;
    transition:background .2s,transform .2s,box-shadow .2s;
    box-shadow:0 4px 12px rgba(37,99,235,.2);
}

button:hover{
    background:linear-gradient(135deg,#478BE5,#3474CC);
    transform:translateY(-1px);
    box-shadow:0 6px 16px rgba(37,99,235,.3);
}

button:active{transform:translateY(0)}

.danger{
    background:#A52A2A;
    border-color:#C34B4B;
    box-shadow:none;
}

.danger:hover{background:#C13B3B}

label{
    display:block;
    font-size:12px;
    font-weight:700;
    margin-bottom:7px;
    color:#D5E1EF;
    letter-spacing:.3px;
}

.row{
    display:grid;
    grid-template-columns:repeat(2,minmax(0,1fr));
    gap:15px;
}

.formgrid{
    display:grid;
    grid-template-columns:1.1fr 1fr 1fr 1fr 1.4fr auto;
    gap:11px;
    align-items:end;
}

.statgrid,.grid{
    display:grid;
    grid-template-columns:repeat(3,minmax(0,1fr));
    gap:15px;
}

.stat{
    background:linear-gradient(145deg,#294D70,#203F5F);
    border:1px solid #587797;
    padding:19px;
    border-radius:13px;
    transition:border .2s,transform .2s;
}

.stat:hover{
    border-color:#A2B7CE;
    transform:translateY(-2px);
}

.stat strong{
    display:block;
    font-size:27px;
    color:var(--gold);
    font-weight:750;
    letter-spacing:-.7px;
    margin-bottom:6px;
}

.stat span{
    font-size:12px;
    color:#D0DCE9;
    font-weight:650;
}

table{
    width:100%;
    border-collapse:collapse;
    min-width:350px;
}

th,td{
    text-align:left;
    padding:14px 12px;
    border-bottom:1px solid #405D7C;
}

th{
    color:#F0CE83;
    font-size:11px;
    text-transform:uppercase;
    letter-spacing:.8px;
    background:#183451;
}

td{
    font-size:13px;
    color:#EAF1F8;
}

tbody tr:hover{background:#294B6C}
tbody tr:last-child td{border-bottom:0}

.small{
    font-size:13px;
    line-height:1.6;
    color:#C0D0E2;
}

.hidden{display:none!important}

#message,#loginMessage{
    margin-top:12px;
    color:#FFB4B4;
    font-size:13px;
}

.toplinks{
    display:flex;
    gap:12px;
    flex-wrap:wrap;
    margin-top:20px;
}

a{
    color:var(--gold);
    text-decoration:none;
    font-weight:650;
    font-size:13px;
}

a:hover{
    color:#FFFFFF;
    text-decoration:underline;
}

.notice{
    background:#294968;
    border:1px solid #587797;
    padding:15px;
    border-radius:10px;
    color:#EAF1F8;
    font-size:13px;
    line-height:1.7;
}

#alert{
    font-size:20px;
    font-weight:750;
    color:var(--green);
    min-height:28px;
    margin-top:12px;
}

#voiceStatus{
    color:#D0DCE9;
    font-size:13px;
    margin-top:12px;
}

@media(max-width:850px){
    .formgrid{grid-template-columns:repeat(3,minmax(0,1fr))}
}

@media(max-width:600px){
    header{padding:22px 18px 22px 25px}
    header:before{left:12px}
    header h1{font-size:22px}
    main{width:100%;margin:19px auto;padding:0 12px 25px}
    .panel,.card{padding:16px;border-radius:13px}
    .row{grid-template-columns:1fr}
    .grid{grid-template-columns:1fr 1fr}
    .statgrid{grid-template-columns:1fr}
    .formgrid{grid-template-columns:1fr 1fr}
    .stat strong{font-size:24px}
    input,select,button{font-size:16px;min-height:44px}
    button{width:100%;}
    table{min-width:390px}
    th,td{padding:12px 9px}
}

@media(max-width:380px){
    .grid,.formgrid{grid-template-columns:1fr}
    header h1{font-size:20px}
    .panel,.card{padding:14px}
}

button,a,select{-webkit-tap-highlight-color:transparent;touch-action:manipulation}
</style>
"""


# ---------------- ADMIN HTML ----------------

ADMIN_HTML = r"""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Taiyebi Smart Bell - Admin</title>
""" + THEME + r"""
</head>
<body>
<header>
<h1>Taiyebi Smart Bell</h1>
<p>ADMINISTRATION &nbsp; / &nbsp; CONTROL PANEL</p>
</header>
<main>
<section class="panel" id="loginPanel">
<h2>Administrator Login</h2>
<p class="small">Sign in to manage the school's weekly bell schedule.</p>
<div class="row">
<div><label>Username</label><input id="username" value="admin"></div>
<div><label>Password</label><input id="password" type="password" placeholder="Enter password"></div>
</div>
<br>
<button onclick="login()">Sign In</button>
<div id="loginMessage"></div>
<p class="small">Default login for a new database: admin / admin123</p>
</section>

<div id="app" class="hidden">
<section class="panel">
<h2>Dashboard Overview</h2>
<div class="statgrid">
<div class="stat"><strong id="bellCount">0</strong><span>SCHEDULED BELLS TODAY</span></div>
<div class="stat"><strong id="dayName">--</strong><span>CURRENT DAY</span></div>
<div class="stat"><strong id="clock">--:--</strong><span>LOCAL TIME (IST)</span></div>
</div>
<div class="toplinks"><a href="/teacher" target="_blank">↗ Open Teacher Dashboard</a></div>
</section>

<section class="panel">
<h2>Weekly Bell Schedule</h2>
<p class="small">Add the time when the next period begins. The teacher page will announce "Period get over."</p>
<div class="formgrid">
<div><label>Day</label><select id="day">
<option>Monday</option><option>Tuesday</option><option>Wednesday</option>
<option>Thursday</option><option>Friday</option><option>Saturday</option><option>Sunday</option>
</select></div>
<div><label>Hour</label><select id="hour"></select></div>
<div><label>Minute</label><select id="minute"></select></div>
<div><label>AM / PM</label><select id="ampm"><option>AM</option><option>PM</option></select></div>
<div><label>Bell name</label><input id="label" placeholder="Example: Period 2"></div>
<div><button onclick="addBell()">Add Bell</button></div>
</div>
<div id="message"></div>
</section>

<section class="panel">
<h2>All Scheduled Bells</h2>
<div style="overflow-x:auto">
<table>
<thead><tr><th>Day</th><th>Time</th><th>Bell</th><th>Action</th></tr></thead>
<tbody id="bellRows"></tbody>
</table>
</div>
</section>

<section class="panel">
<h2>Security Settings</h2>
<p class="small">Update your administrator password regularly.</p>
<div class="row">
<div><label>Current password</label><input id="oldPassword" type="password"></div>
<div><label>New password</label><input id="newPassword" type="password"></div>
</div>
<br>
<button onclick="changePassword()">Update Password</button>
</section>

<section class="panel"><button class="danger" onclick="logout()">Sign Out</button></section>
</div>
</main>

<script>
async function api(url,data){
    const options=data===undefined?{}:{
        method:"POST",
        headers:{"Content-Type":"application/json"},
        body:JSON.stringify(data)
    };
    const response=await fetch(url,options);
    const result=await response.json();
    if(!response.ok)throw new Error(result.error||"Request failed");
    return result;
}

function showMessage(message){
    document.getElementById("message").textContent=message;
}

async function login(){
    try{
        await api("/api/login",{
            username:document.getElementById("username").value,
            password:document.getElementById("password").value
        });
        await startAdmin();
    }catch(e){
        document.getElementById("loginMessage").textContent=e.message;
    }
}

async function startAdmin(){
    document.getElementById("loginPanel").classList.add("hidden");
    document.getElementById("app").classList.remove("hidden");
    await load();
}

let adminLoadRunning=false;
function localClockText(){
    return new Intl.DateTimeFormat("en-IN",{
        timeZone:"Asia/Kolkata",hour:"2-digit",minute:"2-digit",second:"2-digit",hour12:true
    }).format(new Date());
}
function localDayText(){
    return new Intl.DateTimeFormat("en-IN",{timeZone:"Asia/Kolkata",weekday:"long"}).format(new Date());
}
function updateLiveClock(){
    const clock=document.getElementById("clock");
    const day=document.getElementById("dayName");
    if(clock)clock.textContent=localClockText();
    if(day)day.textContent=localDayText();
}

async function load(){
    if(adminLoadRunning)return;
    adminLoadRunning=true;
    try{
        const bells=await api("/api/bells");
        const dayName=localDayText();
        document.getElementById("bellCount").textContent=bells.bells.filter(b=>b.day===dayName&&b.enabled!==false).length;
        updateLiveClock();

        const rows=document.getElementById("bellRows");
        const fragment=document.createDocumentFragment();
        for(const b of bells.bells){
            const tr=document.createElement("tr");
            const day=document.createElement("td");
            const time=document.createElement("td");
            const label=document.createElement("td");
            const action=document.createElement("td");
            day.textContent=b.day;
            time.textContent=b.display_time;
            label.textContent=b.label;
            const btn=document.createElement("button");
            btn.textContent="Delete";
            btn.className="danger";
            btn.type="button";
            btn.onclick=()=>deleteBell(b.id,btn);
            action.appendChild(btn);
            tr.append(day,time,label,action);
            fragment.appendChild(tr);
        }
        rows.replaceChildren(fragment);
    }catch(e){
        if(e.message==="Login required"){
            document.getElementById("loginPanel").classList.remove("hidden");
            document.getElementById("app").classList.add("hidden");
        }else showMessage(e.message);
    }finally{adminLoadRunning=false;}
}

async function addBell(){
    const buttons=[...document.querySelectorAll('.formgrid button')];
    const button=buttons[0];
    if(button&&button.disabled)return;
    if(button){button.disabled=true;button.textContent="Adding...";}
    try{
        let hour=parseInt(document.getElementById("hour").value,10);
        const minute=document.getElementById("minute").value;
        const ampm=document.getElementById("ampm").value;
        if(!Number.isInteger(hour)||hour<1||hour>12)throw new Error("Select a valid hour.");
        if(ampm==="PM" && hour!==12)hour+=12;
        if(ampm==="AM" && hour===12)hour=0;
        const tm=String(hour).padStart(2,"0")+":"+minute;
        const label=document.getElementById("label").value.trim();
        if(!label)throw new Error("Enter a bell name.");
        await api("/api/bells/add",{day:document.getElementById("day").value,tm,label});
        document.getElementById("label").value="";
        showMessage("Bell added successfully.");
        await load();
    }catch(e){showMessage(e.message);}
    finally{if(button){button.disabled=false;button.textContent="Add Bell";}}
}

async function deleteBell(id,button){
    if(!confirm("Delete this bell timing?"))return;
    if(button){button.disabled=true;button.textContent="Deleting...";}
    try{
        await api("/api/bells/delete",{id});
        showMessage("Bell deleted successfully.");
        await load();
    }catch(e){
        showMessage("Could not delete bell: "+e.message);
        if(button){button.disabled=false;button.textContent="Delete";}
    }
}

async function changePassword(){
    try{
        await api("/api/password",{
            old_password:document.getElementById("oldPassword").value,
            new_password:document.getElementById("newPassword").value
        });
        document.getElementById("oldPassword").value="";
        document.getElementById("newPassword").value="";
        alert("Password updated successfully.");
    }catch(e){alert(e.message);}
}

async function logout(){
    try{await api("/api/logout",{});}catch(e){}
    location.reload();
}

for(let h=1;h<=12;h++){
    const o=document.createElement("option");
    o.value=h;o.textContent=h;
    document.getElementById("hour").appendChild(o);
}

for(let m=0;m<60;m++){
    const o=document.createElement("option");
    o.value=String(m).padStart(2,"0");
    o.textContent=String(m).padStart(2,"0");
    document.getElementById("minute").appendChild(o);
}

(async()=>{
    try{
        const r=await api("/api/me");
        if(r.user)await startAdmin();
    }catch(e){}
})();

updateLiveClock();
setInterval(updateLiveClock,1000);
// Reconcile schedule occasionally; mutations refresh immediately.
setInterval(()=>{
    if(!document.getElementById("app").classList.contains("hidden"))load();
},45000);
</script>
</body>
</html>
"""


# ---------------- TEACHER HTML ----------------

TEACHER_HTML = r"""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Taiyebi Smart Bell - Teacher</title>
""" + THEME + r"""
<style>
main{max-width:950px}
.grid{grid-template-columns:repeat(2,minmax(0,1fr))}
.grid .stat{min-height:105px}
.notice{line-height:1.7}
@media(max-width:600px){
main{width:100%;padding-left:12px;padding-right:12px}
.card{padding:16px}
.grid{grid-template-columns:1fr 1fr;gap:10px}
.grid .stat{min-width:0;padding:14px;min-height:96px}
.grid .stat strong{font-size:21px;overflow-wrap:anywhere}
.grid .stat span{font-size:10px;line-height:1.4;display:block}
table{min-width:320px}
}
@media(max-width:380px){
.grid{grid-template-columns:1fr}
.grid .stat{min-height:auto}
}
</style>
</head>
<body>
<header>
<h1>Taiyebi Smart Bell</h1>
<p>TEACHER DASHBOARD &nbsp; / &nbsp; LIVE BELL INFORMATION</p>
</header>
<main>
<section class="card">
<h2 id="welcome">Today's Dashboard</h2>
<div class="grid">
<div class="stat"><span>CURRENT TIME</span><strong id="clock">--:--</strong></div>
<div class="stat"><span>TODAY</span><strong id="day">--</strong></div>
<div class="stat"><span>NEXT BELL</span><strong id="nextBell">No upcoming bell</strong></div>
<div class="stat"><span>NEXT BELL TIME</span><strong id="nextTime">--</strong></div>
</div>
</section>

<section class="card">
<h2>Bell Announcements</h2>
<p class="notice">Scheduled bell announcements are played automatically when this page is open and the browser allows speech.</p>
<div id="voiceStatus">Checking announcement system...</div>
<div id="alert"></div>
</section>

<section class="card">
<h2>Today's Timetable</h2>
<div style="overflow-x:auto">
<table>
<thead><tr><th>Time</th><th>Bell / Period</th></tr></thead>
<tbody id="todayRows">
<tr><td colspan="2">Loading timetable...</td></tr>
</tbody>
</table>
</div>
</section>
</main>

<script>
let lastServerTime=null;
let pollRunning=false;
let speechQueue=[];
let speaking=false;
let retryTimer=null;

const queuedKeys=new Set();

function eventKey(event){
    return event.date+"-"+event.id;
}

function wasHandled(key){
    try{
        return sessionStorage.getItem("taiyebi_bell_"+key)==="1";
    }catch(e){return false;}
}

function markHandled(key){
    try{
        sessionStorage.setItem("taiyebi_bell_"+key,"1");
    }catch(e){}
}

function queueEvent(event){
    const key=eventKey(event);
    if(wasHandled(key)||queuedKeys.has(key))return;

    queuedKeys.add(key);
    speechQueue.push({key:key,text:"Period get over."});
    document.getElementById("alert").textContent="Period get over.";
    processSpeechQueue();
}

function processSpeechQueue(){
    if(speaking||!speechQueue.length)return;

    if(!("speechSynthesis" in window)){
        document.getElementById("voiceStatus").textContent=
            "This browser does not support speech announcements.";
        return;
    }

    const item=speechQueue[0];

    try{
        window.speechSynthesis.resume();

        const utterance=new SpeechSynthesisUtterance(item.text);
        utterance.lang="en-IN";
        utterance.rate=0.9;

        speaking=true;

        utterance.onend=function(){
            markHandled(item.key);
            speechQueue.shift();
            queuedKeys.delete(item.key);
            speaking=false;
            document.getElementById("voiceStatus").textContent=
                "Announcement system is active.";
            processSpeechQueue();
        };

        utterance.onerror=function(){
            speaking=false;
            document.getElementById("voiceStatus").textContent=
                "Speech is waiting for browser permission or interaction.";
            scheduleSpeechRetry();
        };

        window.speechSynthesis.speak(utterance);

    }catch(e){
        speaking=false;
        scheduleSpeechRetry();
    }
}

function scheduleSpeechRetry(){
    if(retryTimer!==null)return;
    retryTimer=setTimeout(()=>{
        retryTimer=null;
        processSpeechQueue();
    },1500);
}

function attemptSpeech(){
    if(!("speechSynthesis" in window))return;
    try{
        window.speechSynthesis.resume();
        processSpeechQueue();
    }catch(e){}
}

document.addEventListener("click",attemptSpeech);
document.addEventListener("keydown",attemptSpeech);
document.addEventListener("touchstart",attemptSpeech);
document.addEventListener("visibilitychange",()=>{
    if(!document.hidden){attemptSpeech();poll();}
});
window.addEventListener("focus",attemptSpeech);

async function api(url){
    const response=await fetch(url,{cache:"no-store"});
    const data=await response.json();
    if(!response.ok)throw new Error(data.error||"Request failed");
    return data;
}

function updateLiveClock(){
    const clock=document.getElementById("clock");
    const day=document.getElementById("day");
    if(clock)clock.textContent=new Intl.DateTimeFormat("en-IN",{
        timeZone:"Asia/Kolkata",hour:"2-digit",minute:"2-digit",second:"2-digit",hour12:true
    }).format(new Date());
    if(day)day.textContent=new Intl.DateTimeFormat("en-IN",{
        timeZone:"Asia/Kolkata",weekday:"long"
    }).format(new Date());
}

async function refresh(){
    try{
        const [status,timetable]=await Promise.all([api("/api/status"),api("/api/today-bells")]);
        document.getElementById("welcome").textContent=status.day+" Dashboard";
        if(status.next){
            document.getElementById("nextBell").textContent=status.next.label;
            document.getElementById("nextTime").textContent=status.next.display_time;
        }else{
            document.getElementById("nextBell").textContent="No upcoming bell";
            document.getElementById("nextTime").textContent="--";
        }
        const body=document.getElementById("todayRows");
        const fragment=document.createDocumentFragment();
        if(!timetable.bells.length){
            const tr=document.createElement("tr");
            const td=document.createElement("td");
            td.colSpan=2;td.textContent="No bells scheduled for today.";
            tr.appendChild(td);fragment.appendChild(tr);
        }else{
            for(const bell of timetable.bells){
                const tr=document.createElement("tr");
                const td1=document.createElement("td");
                const td2=document.createElement("td");
                td1.textContent=bell.display_time;td2.textContent=bell.label;
                tr.append(td1,td2);fragment.appendChild(tr);
            }
        }
        body.replaceChildren(fragment);
        updateLiveClock();
    }catch(e){document.getElementById("voiceStatus").textContent=e.message;}
}

async function poll(){
    if(pollRunning)return;
    pollRunning=true;

    try{
        let url="/api/poll";
        if(lastServerTime!==null){
            url+="?since="+encodeURIComponent(lastServerTime);
        }

        const data=await api(url);
        lastServerTime=data.server_time;

        for(const event of data.events){
            queueEvent(event);
        }

        if(!speechQueue.length&&!speaking){
            document.getElementById("voiceStatus").textContent=
                "Announcement system is ready.";
        }

    }catch(e){
        console.error("Bell polling error:",e);
    }finally{
        pollRunning=false;
    }
}

refresh();
poll();
attemptSpeech();
updateLiveClock();

setInterval(updateLiveClock,1000);
// Polling every 3 seconds keeps announcement delay low without excessive reads.
setInterval(poll,1000);
// Timetable and next-bell data do not need to be fetched every few seconds.
setInterval(refresh,30000);
</script>
</body>
</html>
"""


# ---------------- HTTP SERVER ----------------

class Handler(BaseHTTPRequestHandler):

    def log_message(self, format, *args):
        print("%s - %s" % (
            self.address_string(), format % args
        ))

    def send_json(self, data, status=200, extra_headers=None):
        raw=json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(raw)))
        self.send_header("Cache-Control","no-store")

        if extra_headers:
            for key,value in extra_headers.items():
                self.send_header(key,value)

        self.end_headers()
        self.wfile.write(raw)

    def send_html(self, html):
        raw=html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type","text/html; charset=utf-8")
        self.send_header("Content-Length",str(len(raw)))
        self.send_header("Cache-Control","no-store")
        self.end_headers()
        self.wfile.write(raw)

    def read_json(self):
        try:
            length=int(self.headers.get("Content-Length","0"))
            if length>100000:
                raise ValueError()
            raw=self.rfile.read(length)
            return json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            raise ValueError("Invalid request data")

    def session_token(self):
        cookie=SimpleCookie()
        cookie.load(self.headers.get("Cookie",""))
        if "taiyebi_session" in cookie:
            return cookie["taiyebi_session"].value
        return None

    def is_admin(self):
        token=self.session_token()
        return bool(token and SESSIONS.get(token)=="admin")

    def require_admin(self):
        if not self.is_admin():
            self.send_json({"error":"Login required"},401)
            return False
        return True

    # ---------------- GET ----------------

    def do_GET(self):
        parsed=urlparse(self.path)
        path=parsed.path

        if path in ("/","/admin"):
            self.send_html(ADMIN_HTML)
            return

        if path=="/teacher":
            self.send_html(TEACHER_HTML)
            return

        if path=="/api/me":
            self.send_json({
                "user":{"username":"admin","role":"admin"}
                if self.is_admin() else None
            })
            return

        if path=="/api/bells":
            if not self.require_admin():
                return

            con=db()
            rows=con.execute("""
                SELECT id,day,tm,label
                FROM bells
                ORDER BY
                CASE day
                    WHEN 'Monday' THEN 1
                    WHEN 'Tuesday' THEN 2
                    WHEN 'Wednesday' THEN 3
                    WHEN 'Thursday' THEN 4
                    WHEN 'Friday' THEN 5
                    WHEN 'Saturday' THEN 6
                    WHEN 'Sunday' THEN 7
                END,tm,id
            """).fetchall()
            con.close()

            bells=[]
            for row in rows:
                item=dict(row)
                item["display_time"]=time_to_12h(item["tm"])
                bells.append(item)

            self.send_json({"bells":bells})
            return

        if path=="/api/today-bells":
            bells=get_today_bells()
            for item in bells:
                item["display_time"]=time_to_12h(item["tm"])
            self.send_json({"bells":bells})
            return

        if path=="/api/status":
            now=now_ist()
            bells=get_today_bells()
            next_bell=get_next_bell()

            if next_bell:
                next_bell["display_time"]=time_to_12h(next_bell["tm"])

            self.send_json({
                "date":now.strftime("%Y-%m-%d"),
                "day":now.strftime("%A"),
                "time":now.strftime("%I:%M:%S %p"),
                "today_count":len(bells),
                "next":next_bell
            })
            return

        if path=="/api/poll":
            now=now_ist()
            now_timestamp=now.timestamp()
            query=parse_qs(parsed.query)
            since_values=query.get("since",[])
            events=[]

            if since_values:
                try:
                    since_timestamp=float(since_values[0])
                    since_timestamp=max(
                        since_timestamp,
                        now_timestamp-7*24*60*60
                    )
                    since_timestamp=min(since_timestamp,now_timestamp)

                    start=datetime.fromtimestamp(since_timestamp,IST)
                    con=db()
                    rows=con.execute("""
                        SELECT id,day,tm,label
                        FROM bells WHERE enabled=1
                    """).fetchall()
                    con.close()

                    current_date=start.date()

                    while current_date<=now.date():
                        day_name=current_date.strftime("%A")

                        for row in rows:
                            if row["day"]!=day_name:
                                continue
                            try:
                                bell_time=datetime.strptime(
                                    row["tm"],"%H:%M"
                                ).time()
                                scheduled=datetime.combine(
                                    current_date,bell_time,tzinfo=IST
                                )
                            except ValueError:
                                continue

                            if start<scheduled<=now:
                                events.append({
                                    "id":row["id"],
                                    "tm":row["tm"],
                                    "label":row["label"],
                                    "date":current_date.isoformat()
                                })

                        current_date+=timedelta(days=1)

                    events.sort(key=lambda e:(e["date"],e["tm"],e["id"]))

                except (ValueError,OverflowError,OSError):
                    events=[]

            self.send_json({
                "date":now.strftime("%Y-%m-%d"),
                "server_time":now_timestamp,
                "events":events
            })
            return

        self.send_json({"error":"Not found"},404)

    # ---------------- POST ----------------

    def do_POST(self):
        path=urlparse(self.path).path

        try:
            data=self.read_json()
        except ValueError as e:
            self.send_json({"error":str(e)},400)
            return

        if path=="/api/login":
            username=str(data.get("username","")).strip()
            password=str(data.get("password",""))

            con=db()
            user=con.execute("""
                SELECT id,password FROM users
                WHERE username=? AND role='admin' AND active=1
            """,(username,)).fetchone()
            con.close()

            if not user or not check_password(password,user["password"]):
                self.send_json({
                    "error":"Incorrect username or password"
                },401)
                return

            token=secrets.token_urlsafe(32)
            SESSIONS[token]="admin"

            self.send_json(
                {"success":True},
                extra_headers={
                    "Set-Cookie":(
                        "taiyebi_session="+token+
                        "; HttpOnly; Path=/; SameSite=Lax"
                    )
                }
            )
            return

        if path=="/api/logout":
            token=self.session_token()
            if token:
                SESSIONS.pop(token,None)

            self.send_json(
                {"success":True},
                extra_headers={
                    "Set-Cookie":(
                        "taiyebi_session=; HttpOnly; Path=/; "
                        "Max-Age=0; SameSite=Lax"
                    )
                }
            )
            return

        if path=="/api/bells/add":
            if not self.require_admin():
                return

            day=str(data.get("day","")).strip()
            tm=str(data.get("tm","")).strip()
            label=str(data.get("label","")).strip()

            if day not in DAYS:
                self.send_json({"error":"Select a valid day"},400)
                return

            if not valid_time(tm):
                self.send_json({"error":"Invalid time"},400)
                return

            if not label or len(label)>80:
                self.send_json({
                    "error":"Enter a bell name (maximum 80 characters)"
                },400)
                return

            con=db()
            con.execute("""
                INSERT INTO bells(day,tm,label,enabled)
                VALUES(?,?,?,1)
            """,(day,tm,label))
            con.commit()
            con.close()

            self.send_json({"success":True})
            return

        if path=="/api/bells/delete":
            if not self.require_admin():
                return

            try:
                bell_id=int(data.get("id"))
            except (TypeError,ValueError):
                self.send_json({"error":"Invalid bell ID"},400)
                return

            con=db()
            con.execute("DELETE FROM bells WHERE id=?",(bell_id,))
            con.commit()
            con.close()

            self.send_json({"success":True})
            return

        if path=="/api/password":
            if not self.require_admin():
                return

            old_password=str(data.get("old_password",""))
            new_password=str(data.get("new_password",""))

            if len(new_password)<6:
                self.send_json({
                    "error":"New password must be at least 6 characters"
                },400)
                return

            con=db()
            user=con.execute("""
                SELECT id,password FROM users
                WHERE username='admin' AND role='admin'
            """).fetchone()

            if not user or not check_password(old_password,user["password"]):
                con.close()
                self.send_json({
                    "error":"Current password is incorrect"
                },400)
                return

            con.execute("""
                UPDATE users SET password=? WHERE id=?
            """,(make_password(new_password),user["id"]))

            con.commit()
            con.close()

            self.send_json({"success":True})
            return

        self.send_json({"error":"Not found"},404)


# ---------------- START SERVER ----------------

if __name__=="__main__":
    init_db()

    server=ThreadingHTTPServer((HOST,PORT),Handler)

    print("\n========================================")
    print("          TAIYEBI SMART BELL")
    print("========================================")
    print("Admin panel:   http://127.0.0.1:8080/admin")
    print("Teacher panel: http://127.0.0.1:8080/teacher")
    print("Network access: http://YOUR-COMPUTER-IP:8080/teacher")
    print("Press CTRL+C to stop the server.")
    print("========================================\n")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nSmart Bell server stopped.")
    finally:
        server.server_close()
