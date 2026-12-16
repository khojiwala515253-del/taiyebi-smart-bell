import os
import requests
from threading import RLock
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from flask import Flask, request, jsonify, make_response, session
import local_app as original

# Keep the original website HTML, CSS and JavaScript unchanged.
ADMIN_HTML = original.ADMIN_HTML
TEACHER_HTML = original.TEACHER_HTML
DAYS = original.DAYS
IST = ZoneInfo("Asia/Kolkata")

SUPABASE_URL = os.environ["SUPABASE_URL"].rstrip("/")
SUPABASE_KEY = os.environ["SUPABASE_SECRET_KEY"]
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ["ADMIN_PASSWORD"]
FLASK_SECRET_KEY = os.environ["FLASK_SECRET_KEY"]

app = Flask(__name__)
app.secret_key = FLASK_SECRET_KEY
app.config.update(
    SESSION_COOKIE_NAME="taiyebi_session",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "true").lower() == "true",
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(days=7),
)

HTTP = requests.Session()
BELL_CACHE = {}
BELL_CACHE_LOCK = RLock()
BELL_CACHE_TTL = 3.0

HEADERS = {
    "apikey": SUPABASE_KEY,
    "Authorization": f"Bearer {SUPABASE_KEY}",
    "Content-Type": "application/json",
}

class CloudDBError(Exception):
    pass


def supabase(table, method="GET", params=None, payload=None, prefer=None):
    headers = dict(HEADERS)

    if prefer:
        headers["Prefer"] = prefer

    url = f"{SUPABASE_URL}/rest/v1/{table}"

    try:
        # Reuse TLS connections to Supabase instead of reconnecting for every API call.
        response = HTTP.request(
            method,
            url,
            headers=headers,
            params=params,
            json=payload,
            timeout=(5, 12)
        )

    except requests.RequestException:
        app.logger.exception("Could not connect to Supabase")
        raise CloudDBError(
            "Could not connect to the online database."
        )

    if not response.ok:
        # Log the actual Supabase error for debugging.
        # Never log API keys or authorization headers.
        app.logger.error(
            "SUPABASE ERROR | Table: %s | Method: %s | Status: %s | Details: %s",
            table,
            method,
            response.status_code,
            response.text[:1500]
        )

        raise CloudDBError(
            f"Online database request failed ({response.status_code}). "
            "Check Render logs."
        )

    if not response.content:
        return []

    try:
        return response.json()

    except ValueError:
        return []


def ensure_admin():
    rows = supabase(
        "users", params={
            "select": "id,username",
            "username": f"eq.{ADMIN_USERNAME}",
            "role": "eq.admin",
            "limit": "1",
        }
    )
    if rows:
        return
    # The password is hashed before it is stored. Never store the environment
    # password in plain text in Supabase.
    supabase(
        "users",
        method="POST",
        payload={
            "username": ADMIN_USERNAME,
            "name": "Administrator",
            "password_hash": original.make_password(ADMIN_PASSWORD),
            "role": "admin",
            "active": True,
        },
        prefer="return=minimal",
    )

def require_admin():
    if session.get("admin") is not True:
        return jsonify({"error": "Login required"}), 401
    return None

def normalize_time(value):
    if value is None:
        return ""
    # Postgres TIME values are commonly returned as HH:MM:SS.
    return str(value)[:5]

def invalidate_bell_cache():
    with BELL_CACHE_LOCK:
        BELL_CACHE.clear()


def fetch_bells(day=None, enabled_only=False):
    cache_key = (day or "*", bool(enabled_only))
    now_mono = __import__("time").monotonic()
    with BELL_CACHE_LOCK:
        cached = BELL_CACHE.get(cache_key)
        if cached and now_mono - cached[0] < BELL_CACHE_TTL:
            return [dict(row) for row in cached[1]]

    params = {"select": "id,day,bell_time,label,enabled"}
    if day:
        params["day"] = f"eq.{day}"
    if enabled_only:
        params["enabled"] = "eq.true"
    params["order"] = "bell_time.asc,id.asc"
    rows = supabase("bells", params=params)
    result = []
    for row in rows:
        result.append({
            "id": row["id"],
            "day": row["day"],
            "tm": normalize_time(row.get("bell_time")),
            "label": row["label"],
            "enabled": row.get("enabled", True),
        })
    with BELL_CACHE_LOCK:
        BELL_CACHE[cache_key] = (now_mono, [dict(row) for row in result])
    return result


def get_today_bells():
    return fetch_bells(day=datetime.now(IST).strftime("%A"), enabled_only=True)


def next_bell_from_rows(rows, now):
    today = now.strftime("%A")
    current_time = now.strftime("%H:%M")
    todays = [b for b in rows if b["day"] == today and b["tm"] > current_time]
    if todays:
        result = dict(min(todays, key=lambda b: (b["tm"], b["id"])))
        result["date"] = now.strftime("%Y-%m-%d")
        return result

    candidates = []
    for row in rows:
        try:
            target_index = DAYS.index(row["day"])
        except ValueError:
            continue
        days_ahead = (target_index - now.weekday()) % 7
        if days_ahead == 0:
            days_ahead = 7
        candidates.append((days_ahead, row["tm"], row["id"], row))
    if not candidates:
        return None
    days_ahead, _, _, bell = min(candidates, key=lambda item: item[:3])
    result = dict(bell)
    result["date"] = (now.date() + timedelta(days=days_ahead)).isoformat()
    return result

def display_bell(bell):
    item = dict(bell)
    item["display_time"] = original.time_to_12h(item["tm"])
    return item

@app.errorhandler(CloudDBError)
def database_error(error):
    app.logger.exception("Cloud database operation failed")
    return jsonify({"error": str(error)}), 503

@app.get("/")
@app.get("/admin")
def admin_page():
    return app.response_class(ADMIN_HTML, mimetype="text/html", headers={"Cache-Control": "public, max-age=60"})

@app.get("/teacher")
def teacher_page():
    return app.response_class(TEACHER_HTML, mimetype="text/html", headers={"Cache-Control": "public, max-age=60"})

@app.get("/api/me")
def api_me():
    return jsonify({
        "user": {"username": ADMIN_USERNAME, "role": "admin"}
        if session.get("admin") is True else None
    })

@app.get("/api/bells")
def api_bells():
    denied = require_admin()
    if denied:
        return denied
    bells = fetch_bells()
    bells.sort(key=lambda b: (DAYS.index(b["day"]) if b["day"] in DAYS else 99, b["tm"], b["id"]))
    return jsonify({"bells": [display_bell(b) for b in bells]})

@app.get("/api/today-bells")
def api_today_bells():
    return jsonify({"bells": [display_bell(b) for b in get_today_bells()]})

@app.get("/api/status")
def api_status():
    now = datetime.now(IST)
    rows = fetch_bells(enabled_only=True)
    today_name = now.strftime("%A")
    today_bells = [b for b in rows if b["day"] == today_name]
    next_bell = next_bell_from_rows(rows, now)
    return jsonify({
        "date": now.strftime("%Y-%m-%d"),
        "day": today_name,
        "time": now.strftime("%I:%M:%S %p"),
        "today_count": len(today_bells),
        "next": display_bell(next_bell) if next_bell else None,
    })

@app.get("/api/poll")
def api_poll():
    now = datetime.now(IST)
    now_timestamp = now.timestamp()
    events = []
    since_value = request.args.get("since")
    if since_value:
        try:
            since_timestamp = float(since_value)
            since_timestamp = max(since_timestamp, now_timestamp - 7 * 24 * 60 * 60)
            since_timestamp = min(since_timestamp, now_timestamp)
            start = datetime.fromtimestamp(since_timestamp, IST)
            rows = fetch_bells(enabled_only=True)
            current_date = start.date()
            while current_date <= now.date():
                day_name = current_date.strftime("%A")
                for row in rows:
                    if row["day"] != day_name:
                        continue
                    try:
                        bell_time = datetime.strptime(row["tm"], "%H:%M").time()
                        scheduled = datetime.combine(current_date, bell_time, tzinfo=IST)
                    except ValueError:
                        continue
                    if start < scheduled <= now:
                        events.append({
                            "id": row["id"],
                            "tm": row["tm"],
                            "label": row["label"],
                            "date": current_date.isoformat(),
                        })
                current_date += timedelta(days=1)
            events.sort(key=lambda e: (e["date"], e["tm"], e["id"]))
        except (ValueError, OverflowError, OSError):
            events = []
    return jsonify({
        "date": now.strftime("%Y-%m-%d"),
        "server_time": now_timestamp,
        "events": events,
    })

@app.post("/api/login")
def api_login():
    data = request.get_json(silent=True) or {}
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    rows = supabase("users", params={
        "select": "id,password_hash,active",
        "username": f"eq.{username}",
        "role": "eq.admin",
        "limit": "1",
    })
    if not rows or not rows[0].get("active") or not original.check_password(password, rows[0]["password_hash"]):
        return jsonify({"error": "Incorrect username or password"}), 401
    session.clear()
    session.permanent = True
    session["admin"] = True
    session["username"] = username
    return jsonify({"success": True})

@app.post("/api/logout")
def api_logout():
    session.clear()
    return jsonify({"success": True})

@app.post("/api/bells/add")
def api_add_bell():
    denied = require_admin()
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    day = str(data.get("day", "")).strip()
    tm = str(data.get("tm", "")).strip()
    label = str(data.get("label", "")).strip()
    if day not in DAYS:
        return jsonify({"error": "Select a valid day"}), 400
    if not original.valid_time(tm):
        return jsonify({"error": "Invalid time"}), 400
    if not label or len(label) > 80:
        return jsonify({"error": "Enter a bell name (maximum 80 characters)"}), 400
    created = supabase("bells", method="POST", payload={
        "day": day, "bell_time": tm, "label": label, "enabled": True
    }, prefer="return=representation")
    if not created:
        return jsonify({"error": "Supabase did not confirm that the bell was saved."}), 502
    invalidate_bell_cache()
    return jsonify({"success": True, "bell": created[0]})

@app.post("/api/bells/delete")
def api_delete_bell():
    denied = require_admin()
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    try:
        bell_id = int(data.get("id"))
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid bell ID"}), 400
    deleted = supabase("bells", method="DELETE", params={"id": f"eq.{bell_id}"}, prefer="return=representation")
    if not deleted:
        return jsonify({"error": "Bell not found or it was not deleted. Refresh the schedule and try again."}), 404
    invalidate_bell_cache()
    return jsonify({"success": True, "deleted_id": bell_id})

@app.post("/api/password")
def api_password():
    denied = require_admin()
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    old_password = str(data.get("old_password", ""))
    new_password = str(data.get("new_password", ""))
    if len(new_password) < 6:
        return jsonify({"error": "New password must be at least 6 characters"}), 400
    username = session.get("username", ADMIN_USERNAME)
    rows = supabase("users", params={
        "select": "id,password_hash",
        "username": f"eq.{username}",
        "role": "eq.admin",
        "limit": "1",
    })
    if not rows or not original.check_password(old_password, rows[0]["password_hash"]):
        return jsonify({"error": "Current password is incorrect"}), 400
    supabase("users", method="PATCH", params={"id": f"eq.{rows[0]['id']}"}, payload={
        "password_hash": original.make_password(new_password)
    }, prefer="return=minimal")
    return jsonify({"success": True})

# Bootstrap configured admin account once when the service starts.
with app.app_context():
    ensure_admin()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))
