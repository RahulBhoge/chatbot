import os

import google.genai as genai

GEMINI_API_KEY = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()

try:
    if not GEMINI_API_KEY:
        raise RuntimeError("Set GEMINI_API_KEY or GOOGLE_API_KEY before running this script.")

    client = genai.Client(api_key=GEMINI_API_KEY)
    chat = client.chats.create(model="models/gemini-2.5-flash")
    response = chat.send_message("What is the capital of France?")

    text = None
    if response.candidates and len(response.candidates) > 0:
        cand = response.candidates[0]
        if cand.content and cand.content.parts:
            text = cand.content.parts[0].text

    print("response:", text)
except Exception as e:
    print("error:", e)
