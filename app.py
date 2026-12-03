from flask import Flask, request, jsonify, send_file
import requests, re, os

app = Flask(__name__)
# GEMINI_API_KEY = "API KEY"

POLICY_REFUND = "100% refund before project starts, 50% refund after work starts, no refund after project is complete."
POLICY_PAYMENT = "50% Advance first, 50% after project completion. Payment via JazzCash, EasyPaisa, Bank Transfer."
POLICY_PRIVACY = "Your Name and Number will stay only with Webventis team, we never share your data with any 3rd party."
POLICY_DELIVERY = "Website 5-7 Days, E-Commerce 10-14 Days, Mobile App 20-30 Days, SEO Results in 2-3 Months."
POLICY_WORKING = "Monday to Saturday, 10 AM to 7 PM. Sunday Off. You can message on WhatsApp 24/7."
POLICY_REVISION = "2 Free Revisions in every project, after that $10 per revision."
ABOUT_TEXT = "Webventis is a digital agency. We build Websites, Mobile Apps, and grow businesses with SEO and Social Media."
LOCATION_TEXT = "We work online worldwide. You can contact us on WhatsApp anytime."
CONTACT_TEXT = "You can message us here on chat or on WhatsApp. Our team replies within 24 hours."
DISCOUNT_TEXT = "Yes! First-time customers get 10% OFF on Website package. Book now to claim it."
PORTFOLIO_TEXT = "We have built 50+ Websites, E-Commerce Stores and Apps. Share your business idea, we will show you similar samples."

state = {"step": "normal", "service": "", "name": "", "booked": []}

@app.route("/")
def home():
    return send_file("chat-widget.html")
@app.route("/style.css")
def css():
    return send_file("style.css")

# ===== NEW - LEADS DASHBOARD =====
@app.route("/leads")
def show_leads():
    if not os.path.exists("leads.txt"):
        return "<h2>No leads yet.</h2><p>Abhi kisi ne booking nahi ki.</p>"
    with open("leads.txt", "r", encoding="utf-8") as f:
        lines = f.readlines()
    html = "<h1>Webventis - Leads</h1><p>Total Leads: " + str(len(lines)) + "</p><hr>"
    for line in lines:
        html += "<p>" + line.strip() + "</p>"
    html += "<hr><a href='/'>Back to Chat</a>"
    return html
# ==================================

@app.route("/chat", methods=["POST"])
def chat():
    global state
    user_msg_raw = request.json.get("message", "")
    user_msg = user_msg_raw.lower().strip()

    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={GEMINI_API_KEY}"
        payload = {"contents": [{"parts": [{"text": "You are Webventis AI Assistant. User: " + user_msg}]}]}
        res = requests.post(url, json=payload, timeout=15)
        data = res.json()
        if "candidates" in data:
            return jsonify({"reply": data["candidates"][0]["content"]["parts"][0]["text"]})
    except:
        pass

    if state["step"] == "waiting_name":
        is_question = "which" in user_msg or "other" in user_msg or "service" in user_msg or "price" in user_msg or "?" in user_msg or "what" in user_msg
        if is_question:
            reply = "We provide: 1. Website 2. SEO 3. Mobile App 4. Social Media 5. Email Marketing 6. Product Sourcing. Which one do you want? But first, please share your Name to continue booking."
            return jsonify({"reply": reply})
        state["name"] = user_msg_raw
        state["step"] = "waiting_phone"
        reply = "Nice to meet you, " + user_msg_raw + "! Now please share your WhatsApp Number."
        return jsonify({"reply": reply})

    if state["step"] == "waiting_phone":
        is_question2 = "which" in user_msg or "service" in user_msg or "price" in user_msg or "?" in user_msg
        if is_question2:
            reply = "We provide Website, SEO, App, Social Media, Email Marketing. Your booking for " + state["service"] + " is almost done, just share your WhatsApp Number."
            return jsonify({"reply": reply})
        number = re.sub(r'[^0-9]', '', user_msg_raw)
        if len(number) >= 10:
            with open("leads.txt", "a", encoding="utf-8") as f:
                f.write("Name: " + state["name"] + " | Phone: " + user_msg_raw + " | Service: " + state["service"] + "\n")
            state["booked"].append(state["service"])
            booked_service = state["service"]
            booked_name = state["name"]
            state["step"] = "normal"
            state["service"] = ""
            reply = "Thank you " + booked_name + "! Your booking for " + booked_service + " is confirmed. Our team will call you on " + user_msg_raw + " within 24 hours. Anything else?"
            return jsonify({"reply": reply})
        else:
            reply = "Please share a correct WhatsApp Number, e.g. 0300-1234567"
            return jsonify({"reply": reply})

    if "sourcing" in user_msg or "product" in user_msg:
        state["service"] = "Product Sourcing"
        state["step"] = "service_selected"
        reply = "Product Sourcing - Price depends on product. We find suppliers from China / Alibaba / Local market. Service fee starts from $50. Tell me which product you want to source? Or Type YES to book."
        return jsonify({"reply": reply})

    if "price" in user_msg or "package" in user_msg or "cost" in user_msg or "rate" in user_msg or "charges" in user_msg:
        reply = "All Prices: 1. Website Business - $150, E-Commerce - $400 2. SEO - Basic $50, Standard $120, Premium $250/month 3. Mobile App - $500+ 4. Social Media - $100/month, TikTok $120/month 5. Email Marketing - $80/month 6. Product Sourcing - Starts $50. Which one do you want to book?"
        return jsonify({"reply": reply})

    if "who are you" in user_msg or "about" in user_msg or "webventis" in user_msg:
        reply = ABOUT_TEXT + " Type SERVICES to see all services."
        return jsonify({"reply": reply})
    if "where" in user_msg or "located" in user_msg or "location" in user_msg or "address" in user_msg:
        reply = LOCATION_TEXT
        return jsonify({"reply": reply})
    if "discount" in user_msg or "offer" in user_msg or "sale" in user_msg or "cheap" in user_msg:
        reply = DISCOUNT_TEXT
        return jsonify({"reply": reply})
    if "contact" in user_msg or "number" in user_msg or "whatsapp" in user_msg or "call" in user_msg:
        reply = CONTACT_TEXT
        return jsonify({"reply": reply})
    if "portfolio" in user_msg or "sample" in user_msg or "work" in user_msg or "example" in user_msg or "demo" in user_msg:
        reply = PORTFOLIO_TEXT
        return jsonify({"reply": reply})
    if "consultation" in user_msg or "free" in user_msg:
        reply = "Yes! Free Consultation available. Type YES to book your Free Consultation. Just share your Name."
        return jsonify({"reply": reply})

    if "services" in user_msg or "provide" in user_msg or "what do you do" in user_msg:
        reply = "We provide: 1. Website Development - $150+ 2. SEO - $50/month+ 3. Mobile App - $500+ 4. Social Media - $100/month 5. Email Marketing - $80/month 6. Product Sourcing - $50+. Which one do you want? Type Website, SEO, App, Social Media or Email."
        return jsonify({"reply": reply})

    if "refund" in user_msg or "return" in user_msg:
        reply = "Webventis Refund Policy: " + POLICY_REFUND
        return jsonify({"reply": reply})
    if "payment" in user_msg or "advance" in user_msg or "pay" in user_msg:
        reply = "Webventis Payment Policy: " + POLICY_PAYMENT
        return jsonify({"reply": reply})
    if "privacy" in user_msg or "data" in user_msg or "secure" in user_msg:
        reply = "Webventis Privacy Policy: " + POLICY_PRIVACY
        return jsonify({"reply": reply})
    if "delivery" in user_msg or "kitna time" in user_msg or "duration" in user_msg:
        reply = "Webventis Delivery Policy: " + POLICY_DELIVERY
        return jsonify({"reply": reply})
    if "working" in user_msg or "timing" in user_msg or "open" in user_msg or "office" in user_msg:
        reply = "Webventis Working Hours: " + POLICY_WORKING
        return jsonify({"reply": reply})
    if "revision" in user_msg or "change" in user_msg or "edit" in user_msg:
        reply = "Webventis Revision Policy: " + POLICY_REVISION
        return jsonify({"reply": reply})
    if "policy" in user_msg or "policies" in user_msg:
        reply = "Webventis Policies: Type - Refund Policy, Payment Policy, Privacy Policy, Delivery Policy, Working Hours, Revision Policy. Which one do you want?"
        return jsonify({"reply": reply})

    if user_msg in ["bye", "byee", "bye bye", "goodbye", "allah hafiz", "khuda hafiz", "ok bye"]:
        state["step"] = "normal"
        state["service"] = ""
        reply = "Bye Bye! Thanks for chatting with Webventis. Whenever you need a Website, SEO or App, come back again. Have a great day!"
        return jsonify({"reply": reply})
    if user_msg in ["thanks", "thank you", "shukria", "great", "nice"]:
        reply = "You are most welcome! Do you need any other service? Website, SEO, App, Social Media?"
        return jsonify({"reply": reply})
    if user_msg in ["no", "nahi", "cancel", "stop"]:
        state["step"] = "normal"
        state["service"] = ""
        reply = "No problem! No booking done. Which other service do you want? Website, SEO, App, Social Media or Email Marketing? Or type BYE to end chat."
        return jsonify({"reply": reply})

    if "ecommerce" in user_msg or "e-commerce" in user_msg or "online store" in user_msg or "shop" in user_msg:
        state["service"] = "Website - E-Commerce"
        state["step"] = "service_selected"
        reply = "E-Commerce Website - $400. Includes online payment, product listing, cart. Shall I book? Type YES or NO."
        return jsonify({"reply": reply})

    if "seo" in user_msg or "search" in user_msg:
        state["service"] = "SEO"
        state["step"] = "service_selected"
        reply = "SEO - 3 Packages: 1. Basic - $50/month 2. Standard - $120/month 3. Premium - $250/month. Which one?"
    elif "premium" in user_msg or "standard" in user_msg or "basic" in user_msg:
        state["step"] = "service_selected"
        reply = "Great! " + user_msg + " package selected for " + state["service"] + ". Shall I book? Type YES."
    elif "social" in user_msg or "tiktok" in user_msg or "instagram" in user_msg or "facebook" in user_msg:
        state["service"] = "Social Media"
        state["step"] = "service_selected"
        reply = "Social Media - $100/month. TikTok Special - $120/month with 8 Reels. Shall I book? Type YES."
    elif "email" in user_msg:
        state["service"] = "Email Marketing"
        state["step"] = "service_selected"
        reply = "Email Marketing - $80/month. Shall I book? Type YES."
    elif "web" in user_msg or "website" in user_msg:
        state["service"] = "Website"
        state["step"] = "service_selected"
        reply = "Website - Business $150, E-Commerce $400. Which one do you want? Type Business or Ecommerce."
    elif "app" in user_msg or "mobile" in user_msg:
        state["service"] = "Mobile App"
        state["step"] = "service_selected"
        reply = "Mobile App - $500+. Shall I book? Type YES."
    elif user_msg in ["yes", "ok", "book", "book free consultation"]:
        if state["step"] == "service_selected":
            state["step"] = "waiting_name"
            reply = "Perfect! To book " + state["service"] + ", please share your Name."
        elif len(state["booked"]) > 0:
            reply = "You already booked " + ", ".join(state["booked"]) + ". Do you want to book another service? Type Website, SEO, App or Social Media."
        else:
            state["step"] = "waiting_name"
            reply = "Perfect! To book, please share your Name."
    elif user_msg in ["hello", "hi", "hey", "salam", "assalam"]:
        reply = "Hello! I am Webventis AI Assistant. How can I help you?"
    else:
        reply = "Sorry, I did not understand " + user_msg_raw + ". We offer Website, SEO, App, Social Media and Email Marketing. Which one do you want?"

    return jsonify({"reply": reply})

if __name__ == "__main__":
    app.run(debug=True, port=5000)