"""
Dinely - Gemini-powered AI Assistant & Live Order Tracking.

Uses Google Gemini API (key read from GEMINI_API_KEY in .env) with a built-in
menu-based answer engine as fallback, so the chat always gives a real answer.
Provides:
  - Menu Assistant Chatbot (/api/chat)
  - Live Order Tracking AI Updates (/api/orders/<order_id>/live-status)
"""

import os
import json
import urllib.request
import urllib.parse
from database import get_all_menu_items, get_order

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")


def _build_menu_context():
    """Turn the current menu into a compact text block for the model."""
    items = get_all_menu_items()
    lines = [
        f"- {i['name']} | Rs.{i['price']} | {i['category']} | "
        f"tags: {', '.join(i.get('tags', []))} | {i.get('description', '')}"
        for i in items
    ]
    return "\n".join(lines)


SYSTEM_PROMPT = """You are the friendly AI menu assistant for "Dinely",
an all-vegetarian Indian restaurant. Use ONLY the menu below to answer
questions, give recommendations, suggest combos, and answer dietary
questions (e.g. spice level, price range).

Menu (name | price in INR | category | tags | description):
{menu}

Rules:
- Only recommend dishes that appear in the menu above.
- Keep answers short and conversational (2-3 sentences), formatted for a chat bubble.
- Prices are in Indian Rupees (Rs.).
"""


def query_gemini(prompt, system_instruction="", history=None):
    """Executes a call to Gemini API using SDK or direct HTTP fallback."""
    api_key = os.environ.get("GEMINI_API_KEY") or GEMINI_API_KEY
    if not api_key or "your-gemini" in api_key:
        return None

    # 1. Try SDK if available
    try:
        from google import genai
        from google.genai import types
        client = genai.Client(api_key=api_key)
        
        contents = []
        if history:
            for turn in history:
                role = "user" if turn.get("role") == "user" else "model"
                contents.append(types.Content(role=role, parts=[types.Part(text=turn.get("text", ""))]))
        contents.append(types.Content(role="user", parts=[types.Part(text=prompt)]))

        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction or None,
                temperature=0.7,
                max_output_tokens=512,
            ),
        )
        if response and response.text:
            return response.text.strip()
    except Exception as e:
        print(f"SDK call failed, using REST fallback: {e}")

    # 2. Direct HTTP REST fallback
    for model in [GEMINI_MODEL, "gemini-1.5-flash", "gemini-pro"]:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            
            payload = {
                "contents": [{
                    "role": "user",
                    "parts": [{"text": prompt}]
                }]
            }
            if system_instruction:
                payload["systemInstruction"] = {
                    "parts": [{"text": system_instruction}]
                }

            data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(
                url,
                data=data,
                headers={"Content-Type": "application/json"}
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                res_json = json.loads(resp.read().decode("utf-8"))
                candidates = res_json.get("candidates", [])
                if candidates:
                    parts = candidates[0].get("content", {}).get("parts", [])
                    if parts and parts[0].get("text"):
                        return parts[0].get("text").strip()
        except Exception as err:
            print(f"Gemini REST model {model} error: {err}")

    return None



# ---------------------------------------------------------------------------
# Local menu-based answer engine (used when Gemini is unavailable)
# ---------------------------------------------------------------------------
import re

_STOP = {"a","an","the","me","i","we","you","is","are","for","with","and","or","of","to","in","on","some",
         "what","whats","which","good","best","suggest","recommend","want","need","give","show","please",
         "dish","dishes","food","item","items","have","do","does","can","get","like","something","any",
         "under","below","less","than","within","upto","up","budget","cost","low","cheap","cheapest","rs","inr"}


def _fmt(items, n=4):
    return ", ".join(f"{i['name']} (Rs.{int(i['price'])})" for i in items[:n])


def _last_topic(history):
    """Look back at the previous user message so 'yes' / 'more' make sense."""
    for turn in reversed(history or []):
        if turn.get("role") == "user":
            return turn.get("text", "")
    return ""


def local_menu_reply(message, history=None):
    items = get_all_menu_items()
    msg = (message or "").lower().strip()
    words = re.findall(r"[a-z]+", msg)

    # Short follow-ups: reuse the previous question
    if msg in {"yes", "yeah", "yep", "ok", "okay", "sure", "more", "show more", "y"}:
        prev = _last_topic(history)
        if prev:
            msg = prev.lower()
            words = re.findall(r"[a-z]+", msg)
        else:
            return "Great! Tell me your budget or mood - e.g. \"light dinner under 200\" or \"something spicy\"."

    if any(w in words for w in ("hi", "hello", "hey", "namaste")) and len(words) <= 3:
        return "Namaste! I can suggest dishes by budget, meal time or taste. Try: \"low cost dish\" or \"good dinner under 200\"."

    if any(w in msg for w in ("open", "timing", "hours", "address", "location", "reserve", "reservation", "table")):
        return "You can book a table from the Reservations page - check the Availability Calendar for open days. For timings and address, see the Contact/Policies section."

    pool = list(items)

    # Meal category
    cat_map = {"breakfast": "Breakfast", "lunch": "Lunch", "dinner": "Dinner",
               "fastfood": "Fastfood", "fast": "Fastfood", "snack": "Fastfood", "snacks": "Fastfood"}
    label = ""
    for k, v in cat_map.items():
        if k in words:
            pool = [i for i in pool if i["category"] == v]
            label = v.lower()
            break

    # Price limit
    m = re.search(r"(?:under|below|less than|within|upto|up to|budget of|max|<)\s*(?:rs\.?|inr|\u20b9)?\s*(\d+)", msg) \
        or re.search(r"(?:rs\.?|inr|\u20b9)\s*(\d+)", msg) or re.search(r"(\d+)\s*(?:rs|rupees|inr)", msg)
    limit = int(m.group(1)) if m else None
    if limit:
        pool = [i for i in pool if i["price"] <= limit]

    # Taste / diet filters
    if "light" in words or "healthy" in words or "diet" in words or "low calorie" in msg:
        pool = sorted(pool, key=lambda i: i.get("calories") or 9999)
        mode = "light"
    elif "protein" in words:
        pool = sorted(pool, key=lambda i: -(i.get("protein_g") or 0))
        mode = "protein"
    elif "spicy" in words or "spice" in words:
        spicy = [i for i in pool if re.search(r"spic|masala|tikka|chole|chaat|kolhapuri|lababdar|kurma", i["name"].lower() + i.get("description", "").lower())]
        pool = spicy or pool
        mode = "spicy"
    elif "sweet" in words or "dessert" in words:
        pool = [i for i in pool if re.search(r"sweet|dessert|kheer|jamun|toast", i["name"].lower() + i.get("description", "").lower())] or pool
        mode = "sweet"
    elif any(w in words for w in ("cheap", "cheapest", "low", "budget", "affordable", "economical")) or limit:
        pool = sorted(pool, key=lambda i: i["price"])
        mode = "cheap"
    elif any(w in words for w in ("popular", "best", "bestseller", "famous", "special")):
        fav = ["Dal Makhani", "Paneer Butter Masala", "Veg Biryani", "Masala Dosa", "Chole Bhature", "Paneer Tikka"]
        pool = [i for i in pool if i["name"] in fav] or pool
        mode = "best"
    else:
        mode = ""

    # Keyword search (paneer, dal, rice, burger...)
    kws = [w for w in words if w not in _STOP and len(w) > 2 and w not in cat_map
           and w not in ("light","healthy","spicy","spice","sweet","protein","popular","bestseller","famous","special",
                         "affordable","economical","dessert","diet","combo","people","person","hungry","eat","lunch","dinner")]
    if kws:
        hits = [i for i in pool if any(k in (i["name"] + " " + i.get("description", "")).lower() for k in kws)]
        if hits:
            pool = hits
        elif mode == "" and not limit:
            return "I couldn't find that on our menu. Try asking by budget (\"under 150\"), meal (\"breakfast\") or taste (\"spicy\", \"light\")."

    # Combo
    if "combo" in words or "people" in words or "family" in words:
        mains = [i for i in items if i["name"] in ("Paneer Butter Masala", "Dal Makhani", "Naan Basket", "Jeera Rice")]
        if mains:
            total = sum(i["price"] for i in mains)
            return f"A great combo for 2: {_fmt(mains, 4)} - about Rs.{int(total)} in total."

    if not pool:
        cheapest = sorted(items, key=lambda i: i["price"])
        return f"Nothing {('in ' + label + ' ') if label else ''}fits that budget, but our cheapest dishes are {_fmt(cheapest, 4)}."

    intro = {"cheap": "Here are our best low-cost picks", "light": "Light and healthy options",
             "protein": "High-protein picks", "spicy": "Spicy favourites", "sweet": "Something sweet",
             "best": "Our most loved dishes"}.get(mode, "I'd suggest")
    where = f" for {label}" if label else ""
    under = f" under Rs.{limit}" if limit else ""
    extra = ""
    if mode == "light" and pool[0].get("calories"):
        extra = f" ({pool[0]['name']} is only {pool[0]['calories']} kcal)"
    return f"{intro}{where}{under}: {_fmt(pool, 4)}{extra}. Want me to narrow it down further?"


def get_chat_reply(message, history=None):
    """Generates an AI reply for the user's message using Gemini."""
    menu_context = _build_menu_context()
    sys_prompt = SYSTEM_PROMPT.format(menu=menu_context)
    
    reply = query_gemini(message, system_instruction=sys_prompt, history=history)
    if reply:
        return reply

    return local_menu_reply(message, history)


def get_live_tracking_summary(order):
    """Uses Gemini API to generate a real-time live tracking status update for an order."""
    if not order:
        return {"status": "NOT_FOUND", "liveUpdate": "Order not found."}

    order_id = order.get("orderId", "")
    status = (order.get("status") or "PREPARING").upper()
    items_summary = ", ".join([f"{item.get('quantity', 1)}x {item.get('name', '')}" for item in order.get("items", [])])
    total = order.get("total", 0)

    prompt = (
        f"Generate a friendly, exciting 2-sentence live status update for customer order #{order_id}.\n"
        f"Current Order Status: {status}\n"
        f"Order Items: {items_summary}\n"
        f"Total Price: Rs. {total}\n\n"
        f"Write a cheerful message describing what the kitchen/driver is doing right now for status {status}."
    )

    sys_instruction = "You are the automated Live Order Tracking AI for Dinely restaurant."
    ai_msg = query_gemini(prompt, system_instruction=sys_instruction)

    if not ai_msg:
        if status == "PENDING":
            ai_msg = f"Order #{order_id} received! Our kitchen is preparing to fire up the stove for your {items_summary}."
        elif status == "PREPARING":
            ai_msg = f"Chef is currently cooking your delicious {items_summary} fresh with authentic Indian spices!"
        elif status == "READY":
            ai_msg = f"Your order #{order_id} is packed hot & fresh and ready for pickup or delivery!"
        else:
            ai_msg = f"Order #{order_id} has been delivered! Enjoy your meal from Dinely!"

    return {
        "orderId": order_id,
        "status": status,
        "liveUpdate": ai_msg,
        "total": total,
        "items": order.get("items", [])
    }
