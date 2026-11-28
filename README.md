# KisanMitra
1. python -m venv venv && source venv/bin/activate   (Windows: venv\Scripts\activate)
2. pip install -r requirements.txt
3. copy .env.example to .env and put your GEMINI_API_KEY
4. uvicorn main:app --reload
5. Open http://localhost:8000
Vercel: push to GitHub, import at vercel.com/new, add GEMINI_API_KEY and MODEL in Environment Variables.
