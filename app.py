from flask import Flask, render_template, request, jsonify
from datetime import datetime
import requests
import os
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)

# ── CONFIG ──────────────────────────────────────────────
OLLAMA_URL      = "http://localhost:11434/api/generate"
OLLAMA_MODEL    = "llama3.2:1b"
NEWS_API_KEY    = os.getenv("085b9697be824e5a842ad3a475cb5229")       # https://newsapi.org  (free)
WEATHER_API_KEY = os.getenv("567e27d94d471b32fe353fcad0533614")    # https://openweathermap.org (free)
SUPABASE_URL    = os.getenv("https://fhtfzugypmijhdxiiruu.supabase.co")        # e.g. https://xxxx.supabase.co
SUPABASE_KEY    = os.getenv("eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImZodGZ6dWd5cG1pamhkeGlpcnV1Iiwicm9sZSI6ImFub24iLCJpYXQiOjE3ODM4MjkzODEsImV4cCI6MjA5OTQwNTM4MX0.C3EHHNbeVV8_7FF6EoaEzlaQt_8QpKadYFFxTEgDkIE")        # anon/public key
CITY            = "Coimbatore"

chat_history = []

# ── SUPABASE HELPERS ────────────────────────────────────
def sb_headers():
    return {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
        "Prefer": "return=representation"
    }

def sb_get(table, params=""):
    r = requests.get(f"{SUPABASE_URL}/rest/v1/{table}?{params}", headers=sb_headers())
    return r.json()

def sb_post(table, data):
    r = requests.post(f"{SUPABASE_URL}/rest/v1/{table}", headers=sb_headers(), json=data)
    return r.json()

def sb_patch(table, id_, data):
    h = sb_headers()
    h["Prefer"] = "return=representation"
    r = requests.patch(f"{SUPABASE_URL}/rest/v1/{table}?id=eq.{id_}", headers=h, json=data)
    return r.json()

def sb_delete(table, id_):
    r = requests.delete(f"{SUPABASE_URL}/rest/v1/{table}?id=eq.{id_}", headers=sb_headers())
    return r.status_code

# ── ROUTES ──────────────────────────────────────────────

@app.route("/")
def home():
    return render_template("index.html")


@app.route("/chat", methods=["POST"])
def chat():
    user_message = request.json.get("message", "").strip()
    if not user_message:
        return jsonify({"reply": "I didn't receive any message."})

    # Gather live context
    now     = datetime.now().strftime("%A, %d %B %Y — %I:%M %p")
    weather = get_weather_summary()
    tasks   = get_tasks_summary()

    chat_history.append(f"User: {user_message}")
    context = "\n".join(chat_history[-10:])

    prompt = f"""You are JARVIS, Arun's personal AI assistant based in Coimbatore, India.

Current date & time : {now}
Current weather     : {weather}
Arun's pending tasks: {tasks}

You can help with:
- General questions and conversation
- Explaining tasks Arun has saved
- Advice on news, weather, planning
- Coding, studies, and life questions

Rules:
- Be direct, friendly, and concise
- Use the live context above naturally when relevant
- If Arun says "add task <something>", tell him to use the task panel
- Keep answers short unless depth is needed

Conversation:
{context}

JARVIS:"""

    payload = {"model": OLLAMA_MODEL, "prompt": prompt, "stream": False}

    try:
        response = requests.post(OLLAMA_URL, json=payload, timeout=60)
        reply = response.json().get("response", "").strip()
        if not reply:
            reply = "Hmm, no response from the model. Is Ollama running?"
        chat_history.append(f"JARVIS: {reply}")
        return jsonify({"reply": reply})
    except requests.exceptions.ConnectionError:
        return jsonify({"reply": "Cannot reach Ollama. Run: ollama serve"})
    except Exception as e:
        return jsonify({"reply": f"Error: {str(e)}"})


@app.route("/clear", methods=["POST"])
def clear():
    chat_history.clear()
    return jsonify({"status": "ok"})


# ── NEWS ────────────────────────────────────────────────

@app.route("/news")
def news():
    try:
        category = request.args.get("category", "general")
        url = (
            f"https://newsapi.org/v2/top-headlines"
            f"?country=in&category={category}&pageSize=8&apiKey={NEWS_API_KEY}"
        )
        r = requests.get(url, timeout=10)
        articles = r.json().get("articles", [])
        result = []
        for a in articles:
            if a.get("title") and a["title"] != "[Removed]":
                result.append({
                    "title":       a["title"],
                    "source":      a["source"]["name"],
                    "url":         a["url"],
                    "publishedAt": a.get("publishedAt", ""),
                    "description": a.get("description", "")
                })
        return jsonify({"articles": result})
    except Exception as e:
        return jsonify({"articles": [], "error": str(e)})


# ── WEATHER ─────────────────────────────────────────────

@app.route("/weather")
def weather():
    try:
        url = (
            f"https://api.openweathermap.org/data/2.5/weather"
            f"?q={CITY}&appid={WEATHER_API_KEY}&units=metric"
        )
        r = requests.get(url, timeout=10)
        d = r.json()
        return jsonify({
            "city":        d["name"],
            "temp":        round(d["main"]["temp"]),
            "feels_like":  round(d["main"]["feels_like"]),
            "humidity":    d["main"]["humidity"],
            "description": d["weather"][0]["description"].title(),
            "icon":        d["weather"][0]["icon"],
            "wind":        round(d["wind"]["speed"] * 3.6)  # m/s → km/h
        })
    except Exception as e:
        return jsonify({"error": str(e)})


# ── TASKS ────────────────────────────────────────────────

@app.route("/tasks")
def get_tasks():
    try:
        rows = sb_get("tasks", "order=created_at.desc")
        return jsonify({"tasks": rows})
    except Exception as e:
        return jsonify({"tasks": [], "error": str(e)})


@app.route("/tasks", methods=["POST"])
def add_task():
    data = request.json
    title    = data.get("title", "").strip()
    priority = data.get("priority", "medium")
    due_date = data.get("due_date", None)
    if not title:
        return jsonify({"error": "Title required"}), 400
    row = sb_post("tasks", {
        "title":    title,
        "priority": priority,
        "due_date": due_date,
        "done":     False
    })
    return jsonify({"task": row})


@app.route("/tasks/<int:task_id>/done", methods=["PATCH"])
def complete_task(task_id):
    row = sb_patch("tasks", task_id, {"done": True})
    return jsonify({"task": row})


@app.route("/tasks/<int:task_id>", methods=["DELETE"])
def delete_task(task_id):
    sb_delete("tasks", task_id)
    return jsonify({"status": "deleted"})


# ── HELPERS ──────────────────────────────────────────────

def get_weather_summary():
    try:
        url = (
            f"https://api.openweathermap.org/data/2.5/weather"
            f"?q={CITY}&appid={WEATHER_API_KEY}&units=metric"
        )
        d = requests.get(url, timeout=5).json()
        return f"{round(d['main']['temp'])}°C, {d['weather'][0]['description']} in {CITY}"
    except:
        return "Weather unavailable"

def get_tasks_summary():
    try:
        rows = sb_get("tasks", "done=eq.false&order=created_at.desc&limit=5")
        if not rows:
            return "No pending tasks"
        return ", ".join(r["title"] for r in rows)
    except:
        return "Tasks unavailable"


if __name__ == "__main__":
    app.run(debug=True)