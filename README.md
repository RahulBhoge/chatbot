# Chatbot Demo

## Backend

Set your Gemini key in a `.env` file or in the same shell before starting the backend:

```powershell
$env:GEMINI_API_KEY = "your-gemini-key"
```

Example `.env`:

```text
GEMINI_API_KEY=your-gemini-key
```

Install Python dependencies and run the FastAPI server:

```powershell
cd c:\Users\La F\OneDrive\Desktop\Projects\chatbot-demo
python -m pip install -r requirements.txt
python main.py
```

The backend will start at `http://127.0.0.1:8000`.

Gemini settings:

- `GEMINI_CHAT_MODEL=gemini-2.5-flash`
- `GEMINI_TRANSCRIBE_MODEL=gemini-2.5-flash`
- `GEMINI_TTS_MODEL=gemini-3.1-flash-tts-preview`
- `GEMINI_TTS_VOICE=Kore`
- `GEMINI_RETRIES_PER_MODEL=1`

## Frontend

Install and launch the React UI:

```powershell
cd c:\Users\La F\OneDrive\Desktop\Projects\chatbot-demo\chatbot-ui
npm install
npm start
```

The frontend runs on `http://localhost:3000` and sends chat requests to `http://127.0.0.1:8000/chat`.

If `REACT_APP_API_URL` is not set, the frontend uses the local React proxy or same-origin requests by default.
