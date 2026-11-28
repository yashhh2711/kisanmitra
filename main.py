import os, json, re
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from google import genai
from google.genai import types
import base64
from dotenv import load_dotenv

load_dotenv()
MODEL = os.getenv("MODEL", "gemini-2.5-flash")
client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
app = FastAPI(title="KisanMitra")
LANGS = {"en": "English", "hi": "Hindi (Devanagari script)", "bho": "Bhojpuri (Devanagari script)"}
CROPS = {"Wheat", "Rice", "Maize", "Mustard", "Potato"}

CHAT_SYS = """You are KisanMitra's voice assistant for small farmers in India.
Scope: weather-based farm decisions, irrigation timing, crop growth stages and tasks, leaf problems, and using the KisanMitra app.
Rules: answer in 2 to 4 short, simple sentences. Never invent weather numbers; tell the farmer to open Weather Advisory for the forecast.
For leaf or pest problems, say it is only a possibility, suggest the Crop Scanner, and advise confirming with the nearest Krishi Vigyan Kendra.
Never name specific pesticides or doses. If the question is outside farming help, decline politely in one sentence and offer a farming topic."""

SCAN_SYS = """You examine a photo of a crop leaf and describe visible symptoms only. You are not diagnosing.
Return ONLY JSON: {"not_leaf": bool, "poor_quality": bool, "name": "possible symptom, phrased like 'Leaf rust-like spots'", "conf": integer 0-100,
"desc": "2 simple sentences on what is visible", "steps": ["3 safe, non-chemical first steps"]}.
Be honest about uncertainty: lower conf for blurry or ambiguous images. Never recommend chemicals."""

class Msg(BaseModel):
    role: str
    content: str

class Chat(BaseModel):
    message: str
    lang: str = "en"
    history: list[Msg] = []
    crops: list[str] = []
    location: str = ""

class Scan(BaseModel):
    crop: str
    image: str
    media_type: str = "image/jpeg"

@app.post("/api/chat")
def chat(b: Chat):
    system = CHAT_SYS + f"\nReply in {LANGS.get(b.lang, 'English')}."
    if b.crops: system += f"\nFarmer's crops: {', '.join(b.crops[:6])}."
    if b.location: system += f"\nLocation: {b.location[:80]}."
    hist = [m.model_dump() for m in b.history[-10:] if m.role in ("user", "assistant")]
    while hist and hist[0]["role"] != "user": hist.pop(0)
    contents = [types.Content(role="user" if m["role"] == "user" else "model", parts=[types.Part(text=m["content"][:1000])]) for m in hist]
    contents.append(types.Content(role="user", parts=[types.Part(text=b.message[:1000])]))
    try:
        r = client.models.generate_content(model=MODEL, contents=contents,
            config=types.GenerateContentConfig(system_instruction=system, max_output_tokens=1024))
        return {"answer": r.text}
    except Exception:
        raise HTTPException(502, "AI service unavailable")

@app.post("/api/scan")
def scan(b: Scan):
    if b.crop not in CROPS: raise HTTPException(400, "Unknown crop")
    if b.media_type not in ("image/jpeg", "image/png", "image/webp"): raise HTTPException(400, "Unsupported image")
    if len(b.image) > 6_000_000: raise HTTPException(413, "Image too large")
    try:
        img = types.Part.from_bytes(data=base64.b64decode(b.image), mime_type=b.media_type)
        r = client.models.generate_content(model=MODEL, contents=[img, f"Crop selected by farmer: {b.crop}. Return the JSON."],
            config=types.GenerateContentConfig(system_instruction=SCAN_SYS, max_output_tokens=1024, response_mime_type="application/json"))
        d = json.loads(r.text)
    except Exception:
        raise HTTPException(502, "Could not analyse the image. Please try again.")
    if d.get("not_leaf"): raise HTTPException(422, "This does not look like a crop leaf. Take a clear close-up photo of one leaf.")
    conf = max(0, min(85, int(d.get("conf", 50))))  # never show near-certainty
    return {"name": str(d.get("name", "Unclear symptoms"))[:80], "conf": conf, "desc": str(d.get("desc", ""))[:400],
            "steps": [str(s)[:160] for s in d.get("steps", [])][:4], "poor": bool(d.get("poor_quality"))}

# Vercel serves public/ from its CDN. Locally we serve it ourselves.
if not os.getenv("VERCEL"):
    app.mount("/", StaticFiles(directory="public", html=True), name="public")
