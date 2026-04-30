import os

import google.genai as genai

api_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
if not api_key:
    raise RuntimeError("Set GEMINI_API_KEY or GOOGLE_API_KEY before running this script.")

client = genai.Client(api_key=api_key)
models = client.models.list()
print([m.name for m in models[:20]])
