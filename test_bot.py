"""
Run:  python test_bot.py          -> asks the REAL bot every question in test_questions.txt
      python test_bot.py --mock   -> checks the code works WITHOUT using Gemini (no key needed)
Read the answers. If one is wrong or weak, fix knowledge.md or prompt.txt and run again.
"""
import sys, json, os, tempfile
os.environ.setdefault("DB_PATH", os.path.join(tempfile.gettempdir(), "wv_test.db"))
import app as bot

if "--mock" in sys.argv:
    def fake(history, text, image=None):
        t = text.lower()
        intent = "book" if "book" in t else "chat"
        return {"reply": f"(mock) answer to: {text}", "suggestions": ["Check prices", "Talk to team"],
                "intent": intent, "service": "SEO" if "seo" in t else ""}
    bot.call_gemini = fake

client = bot.app.test_client()
sid = "test-session"
bad = 0
for q in open(os.path.join(os.path.dirname(__file__), "test_questions.txt"), encoding="utf-8"):
    q = q.strip()
    if not q:
        continue
    r = client.post("/chat", json={"message": q, "session_id": sid}).get_json()
    reply = r["reply"]
    flag = ""
    if "did not understand" in reply.lower() or "didn't understand" in reply.lower():
        flag, bad = "   <-- BAD: bot said it did not understand", bad + 1
    print(f"\nQ: {q}\nA: {reply}\n   buttons: {r['suggestions']}  {flag}")
print(f"\nDone. Problems found: {bad}")
