# ============================================================
# Webventis AI Assistant
#
#   knowledge.md  -> everything the bot knows (edit this to "train" it)
#   prompt.txt    -> how the bot behaves (tone, rules, sales style)
#   app.py        -> web server: chat, booking flow, photo upload, leads
#
# Flow: visitor message -> app.py -> Gemini (prompt.txt + knowledge.md) -> reply + buttons
# ============================================================
import base64
import csv
import datetime
import hmac
import io
import json
import logging
import os
import re
import sqlite3
import threading
import time
import uuid

import requests
from dotenv import load_dotenv
from flask import Flask, Response, jsonify, request, send_file

load_dotenv()  # reads .env (secret key lives there - NEVER share or upload it)

# ---------------- Configuration ----------------
BASE = os.path.dirname(os.path.abspath(__file__))
API_KEY = os.getenv("GEMINI_API_KEY", "")
MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
WHATSAPP_LINK = os.getenv("WHATSAPP_LINK", "https://wa.me/923001234567")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
DB_PATH = os.getenv("DB_PATH", os.path.join(BASE, "leads.db"))

MAX_MESSAGE_LEN = 1000            # characters per visitor message
MAX_IMAGE_BYTES = 4 * 1024 * 1024  # 4 MB
SESSION_TTL = 60 * 60 * 6         # forget idle visitors after 6 hours
MAX_SESSIONS = 5000               # hard cap so memory can never grow forever
RATE_LIMIT = 30                   # max requests ...
RATE_WINDOW = 60                  # ... per IP per this many seconds
HISTORY_TURNS = 12                # messages sent to Gemini for context

DEFAULT_BUTTONS = ["View services", "Check prices", "Book free consultation", "Talk to team"]

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("webventis")

if not API_KEY:
    log.warning("GEMINI_API_KEY is missing - the bot will answer with the fallback message only. Check your .env file.")
if not ADMIN_PASSWORD:
    log.warning("ADMIN_PASSWORD is not set - the /leads page is disabled until you set it.")

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_IMAGE_BYTES + 512 * 1024


# ---------------- Prompt + knowledge (re-read on every request) ----------------
def read_file(name):
    with open(os.path.join(BASE, name), encoding="utf-8") as f:
        return f.read()


def build_system_prompt():
    # Re-read each time, so editing knowledge.md works without restarting the server.
    return read_file("prompt.txt").replace("{knowledge}", read_file("knowledge.md"))


# ---------------- Leads database (SQLite) ----------------
db_lock = threading.Lock()


def init_db():
    with db_lock, sqlite3.connect(DB_PATH) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS leads(
            id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT, name TEXT,
            phone TEXT, service TEXT, status TEXT DEFAULT 'new')""")


def save_lead(name, phone, service):
    with db_lock, sqlite3.connect(DB_PATH) as db:
        db.execute("INSERT INTO leads(created,name,phone,service) VALUES(?,?,?,?)",
                   (datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), name, phone, service))
    log.info("LEAD SAVED: %s | %s | %s", name, phone, service)
    # TODO (later): send the team a WhatsApp / email alert here


def fetch_leads():
    with db_lock, sqlite3.connect(DB_PATH) as db:
        return db.execute(
            "SELECT created,name,phone,service,status FROM leads ORDER BY id DESC").fetchall()


init_db()


# ---------------- Sessions: one per visitor (kept in memory) ----------------
# Run gunicorn with --workers 1 (see Procfile) so every visitor keeps the same session.
SESSIONS = {}
sessions_lock = threading.Lock()


def get_session(sid):
    now = time.time()
    with sessions_lock:
        if len(SESSIONS) > MAX_SESSIONS:  # drop expired sessions first, then the oldest
            for k in [k for k, v in SESSIONS.items() if now - v["seen"] > SESSION_TTL]:
                SESSIONS.pop(k, None)
            while len(SESSIONS) > MAX_SESSIONS:
                SESSIONS.pop(min(SESSIONS, key=lambda k: SESSIONS[k]["seen"]), None)
        s = SESSIONS.setdefault(sid, {"history": [], "step": "chat", "service": "", "name": "", "seen": now})
        s["seen"] = now
        return s


# ---------------- Simple abuse protection ----------------
HITS = {}
hits_lock = threading.Lock()


def rate_limited():
    ip = (request.headers.get("X-Forwarded-For", request.remote_addr) or "?").split(",")[0].strip()
    now = time.time()
    with hits_lock:
        recent = [t for t in HITS.get(ip, []) if now - t < RATE_WINDOW]
        recent.append(now)
        HITS[ip] = recent
        if len(HITS) > 10000:  # keep this table small too
            for k in [k for k, v in HITS.items() if not v or now - v[-1] > RATE_WINDOW]:
                HITS.pop(k, None)
        return len(recent) > RATE_LIMIT


# ---------------- Talking to Gemini ----------------
def call_gemini(history, user_text, image_part=None):
    parts = [{"text": user_text}] + ([image_part] if image_part else [])
    body = {
        "system_instruction": {"parts": [{"text": build_system_prompt()}]},
        "contents": history[-HISTORY_TURNS:] + [{"role": "user", "parts": parts}],
        "generationConfig": {"temperature": 0.4, "maxOutputTokens": 600,
                             "responseMimeType": "application/json"},
    }
    r = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent",
        headers={"x-goog-api-key": API_KEY}, json=body, timeout=25)
    r.raise_for_status()
    text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
    text = re.sub(r"^```(?:json)?|```$", "", text.strip()).strip()
    return json.loads(text)


def fallback_reply():
    # Only used when the AI is down. Still helpful, never "I did not understand".
    return {"reply": "I'm having a small connection issue, but I can still help! "
                     "Pick an option below or message our team on WhatsApp: " + WHATSAPP_LINK,
            "suggestions": DEFAULT_BUTTONS, "intent": "chat", "service": ""}


def clean(out):
    """Make sure the AI answer always has every field the website needs."""
    if not isinstance(out, dict) or not str(out.get("reply", "")).strip():
        return fallback_reply()
    out["reply"] = str(out["reply"]).strip()
    sugg = out.get("suggestions")
    out["suggestions"] = [str(x)[:40] for x in sugg][:4] if isinstance(sugg, list) and sugg else DEFAULT_BUTTONS
    if out.get("intent") not in ("chat", "book", "handoff"):
        out["intent"] = "chat"
    out["service"] = str(out.get("service") or "")[:60]
    return out


def answer(s, msg, image_part=None):
    try:
        out = clean(call_gemini(s["history"], msg, image_part))
    except Exception as e:
        log.error("AI ERROR: %r", e)
        out = fallback_reply()
    if out["service"]:
        s["service"] = out["service"]
    s["history"] += [{"role": "user", "parts": [{"text": msg}]},
                     {"role": "model", "parts": [{"text": out["reply"]}]}]
    s["history"] = s["history"][-20:]
    return out


# ---------------- Booking helpers ----------------
NOT_A_NAME = {"yes", "no", "ok", "okay", "hi", "hello", "hey", "salam", "thanks", "price",
              "prices", "website", "seo", "app", "help", "cancel", "stop", "book"}


def looks_like_name(t):
    t = t.strip()
    return (1 <= len(t.split()) <= 4 and len(t) <= 40 and "?" not in t
            and not re.search(r"\d", t) and t.lower() not in NOT_A_NAME)


def valid_phone(t):
    return 10 <= len(re.sub(r"\D", "", t)) <= 15


# ---------------- Pages ----------------
@app.route("/")
def home():
    # The WhatsApp link comes from .env, so the number is changed in ONE place.
    html = read_file("chat-widget.html").replace("__WHATSAPP_LINK__", WHATSAPP_LINK)
    return Response(html, mimetype="text/html")


@app.route("/style.css")
def css():
    return send_file(os.path.join(BASE, "style.css"))


@app.route("/health")
def health():
    return jsonify({"status": "ok", "ai_key_set": bool(API_KEY), "model": MODEL})


def admin_ok():
    key = request.args.get("key", "")
    return bool(ADMIN_PASSWORD) and hmac.compare_digest(key.encode(), ADMIN_PASSWORD.encode())


@app.route("/leads")
def show_leads():
    # Password protected:  /leads?key=YOUR_ADMIN_PASSWORD
    if not admin_ok():
        return Response("Not allowed.", status=401)
    rows = fetch_leads()
    esc = lambda x: str(x).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    html = ("<!DOCTYPE html><meta charset='utf-8'><title>Webventis Leads</title>"
            "<style>body{font-family:Arial,sans-serif;margin:30px;color:#222}"
            "table{border-collapse:collapse;width:100%}th,td{border:1px solid #ddd;padding:8px;text-align:left}"
            "th{background:#6C5CE7;color:#fff}tr:nth-child(even){background:#f8f8fb}</style>"
            f"<h1>Webventis - Leads</h1><p>Total: {len(rows)} &middot; "
            f"<a href='/leads.csv?key={esc(request.args.get('key', ''))}'>Download CSV</a></p>"
            "<table><tr><th>Date</th><th>Name</th><th>Phone</th><th>Service</th><th>Status</th></tr>")
    for r in rows:
        html += "<tr>" + "".join(f"<td>{esc(c)}</td>" for c in r) + "</tr>"
    return html + "</table><p><a href='/'>Back to chat</a></p>"


@app.route("/leads.csv")
def leads_csv():
    if not admin_ok():
        return Response("Not allowed.", status=401)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["date", "name", "phone", "service", "status"])
    w.writerows(fetch_leads())
    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=webventis_leads.csv"})


# ---------------- Chat ----------------
@app.route("/chat", methods=["POST"])
def chat():
    if rate_limited():
        return jsonify({"reply": "You are sending messages very fast. Please wait a moment and try again.",
                        "suggestions": DEFAULT_BUTTONS}), 429

    data = request.get_json(silent=True) or {}
    sid = str(data.get("session_id") or uuid.uuid4())[:64]
    msg = str(data.get("message") or "").strip()[:MAX_MESSAGE_LEN]
    s = get_session(sid)

    def reply(out):
        out["session_id"] = sid
        return jsonify(out)

    if not msg:
        return reply({"reply": "Hi! How can I help you today?", "suggestions": DEFAULT_BUTTONS})

    # Cancel only matters while a booking is running
    if s["step"] != "chat" and msg.lower() in ("cancel", "stop"):
        s.update(step="chat", name="")
        return reply({"reply": "No problem, booking cancelled. Is there anything else I can help with?",
                      "suggestions": DEFAULT_BUTTONS})

    # --- Booking step 1: name ---
    if s["step"] == "ask_name":
        if looks_like_name(msg):
            s["name"], s["step"] = msg, "ask_phone"
            return reply({"reply": f"Nice to meet you, {msg}! What is your WhatsApp number? (e.g. 0300-1234567)",
                          "suggestions": ["Cancel"]})
        out = answer(s, msg)  # it was a question: answer it, then return to the booking
        out["reply"] += "\n\nTo continue your booking, may I have your name?"
        out["suggestions"] = ["Cancel"]
        return reply(out)

    # --- Booking step 2: phone ---
    if s["step"] == "ask_phone":
        if valid_phone(msg):
            svc = s["service"] or "Free Consultation"
            save_lead(s["name"], msg, svc)
            name = s["name"]
            s.update(step="chat", name="", service="")
            return reply({"reply": f"Thank you {name}! Your request for {svc} is confirmed. "
                                   f"Our team will contact you on {msg} within 24 hours. Anything else I can help with?",
                          "suggestions": ["View services", "Check prices", "Talk to team"]})
        out = answer(s, msg)
        out["reply"] += "\n\nWhenever you are ready, please share your WhatsApp number to finish the booking."
        out["suggestions"] = ["Cancel"]
        return reply(out)

    # --- Normal chat: the AI handles everything ---
    out = answer(s, msg)
    if out["intent"] == "book":
        s["step"] = "ask_name"
        if "name" not in out["reply"].lower():
            out["reply"] += "\n\nMay I have your name to start the booking?"
        out["suggestions"] = ["Cancel"]
    elif out["intent"] == "handoff":
        out["reply"] += f"\n\nChat with our team directly: {WHATSAPP_LINK}"
    return reply(out)


# ---------------- Photo upload (Product Sourcing) ----------------
@app.route("/upload-image", methods=["POST"])
def upload_image():
    if rate_limited():
        return jsonify({"reply": "Too many requests. Please wait a moment and try again.",
                        "suggestions": DEFAULT_BUTTONS}), 429
    f = request.files.get("image")
    if not f:
        return jsonify({"reply": "I did not receive the photo, please send it again.", "suggestions": DEFAULT_BUTTONS})
    if f.mimetype not in ("image/jpeg", "image/png", "image/webp"):
        return jsonify({"reply": "Please send a JPG, PNG or WEBP photo.", "suggestions": DEFAULT_BUTTONS})
    raw = f.read()
    if len(raw) > MAX_IMAGE_BYTES:
        return jsonify({"reply": "The photo is too large (max 4 MB). Please send a smaller one.",
                        "suggestions": DEFAULT_BUTTONS})
    sid = str(request.form.get("session_id") or uuid.uuid4())[:64]
    s = get_session(sid)
    text = (request.form.get("message") or "").strip()[:MAX_MESSAGE_LEN] or "Customer sent this photo."
    note = ("[The customer attached a photo for PRODUCT SOURCING. Describe what the product is, "
            "do NOT invent prices or MOQ, ask for quantity / target price / country / branding, "
            "and say our team will confirm real supplier quotes.] " + text)
    part = {"inline_data": {"mime_type": f.mimetype, "data": base64.b64encode(raw).decode()}}
    out = answer(s, note, part)
    out["session_id"] = sid
    return jsonify(out)


@app.errorhandler(413)
def too_big(_):
    return jsonify({"reply": "That file is too large. Please send a photo under 4 MB.",
                    "suggestions": DEFAULT_BUTTONS}), 413


if __name__ == "__main__":
    app.run(debug=False, port=int(os.getenv("PORT", "5000")))
