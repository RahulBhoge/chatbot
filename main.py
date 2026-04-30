import base64
import io
import os
import re
import sqlite3
import time
import wave

import requests
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from langdetect import detect_langs

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def load_local_env(env_path: str = ".env") -> None:
    if not os.path.exists(env_path):
        return

    try:
        with open(env_path, "r", encoding="utf-8") as env_file:
            for raw_line in env_file:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue

                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip().strip("'").strip('"')
                if key and key not in os.environ:
                    os.environ[key] = value
    except OSError:
        pass


load_local_env()

GEMINI_API_KEY = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
GEMINI_BASE_URL = os.getenv(
    "GEMINI_BASE_URL",
    "https://generativelanguage.googleapis.com/v1beta",
).rstrip("/")
GEMINI_CHAT_MODEL = os.getenv("GEMINI_CHAT_MODEL", "gemini-2.5-flash")
GEMINI_CHAT_FALLBACK_MODELS = [
    model.strip()
    for model in os.getenv("GEMINI_CHAT_FALLBACK_MODELS", "").split(",")
    if model.strip()
]
GEMINI_TRANSCRIBE_MODEL = os.getenv("GEMINI_TRANSCRIBE_MODEL", "gemini-2.5-flash")
GEMINI_TRANSCRIBE_FALLBACK_MODELS = [
    model.strip()
    for model in os.getenv("GEMINI_TRANSCRIBE_FALLBACK_MODELS", "").split(",")
    if model.strip()
]
GEMINI_TTS_MODEL = os.getenv("GEMINI_TTS_MODEL", "gemini-3.1-flash-tts-preview")
GEMINI_TTS_FALLBACK_MODELS = [
    model.strip()
    for model in os.getenv("GEMINI_TTS_FALLBACK_MODELS", "").split(",")
    if model.strip()
]
GEMINI_TTS_VOICE = os.getenv("GEMINI_TTS_VOICE", "Kore")
GEMINI_REQUEST_TIMEOUT_SECONDS = float(os.getenv("GEMINI_REQUEST_TIMEOUT_SECONDS", "12"))
GEMINI_RETRIES_PER_MODEL = max(0, int(os.getenv("GEMINI_RETRIES_PER_MODEL", "1")))
DB_PATH = os.getenv("DB_PATH", "local_db.sqlite")

DB_RELATED_TERMS = {
    "anganwadi", "anganvadi", "awc", "center", "centre", "worker", "beneficiary",
    "beneficiaries", "project", "beat", "pregnant", "lactating", "nutrition",
    "medical", "water", "toy", "education", "nagpur",
}

COMMON_ENGLISH_HINTS = {
    "a", "an", "and", "are", "can", "from", "hello", "help", "hey", "hi",
    "how", "i", "is", "my", "please", "thanks", "the", "to", "we", "what",
    "where", "who", "why", "you",
}


@app.get("/")
def home():
    return {"message": "Gemini AI Assistant running"}


def require_gemini_key() -> str:
    if GEMINI_API_KEY:
        return GEMINI_API_KEY
    raise RuntimeError("Gemini is not configured. Set GEMINI_API_KEY or GOOGLE_API_KEY.")


def get_gemini_headers() -> dict:
    require_gemini_key()
    return {
        "x-goog-api-key": GEMINI_API_KEY,
        "Content-Type": "application/json",
    }


def detect_text_language(text: str) -> str:
    normalized = (text or "").strip()
    if not normalized:
        return "en"

    english_hint_words = {
        token.lower()
        for token in re.findall(r"[A-Za-z']+", normalized)
    }
    if normalized.isascii() and english_hint_words:
        if len(english_hint_words) <= 12 and english_hint_words.intersection(COMMON_ENGLISH_HINTS):
            return "en"

    try:
        candidates = detect_langs(normalized)
        if not candidates:
            return "en"

        top_match = candidates[0]
        detected_lang = getattr(top_match, "lang", "en") or "en"
        confidence = float(getattr(top_match, "prob", 0.0) or 0.0)

        if normalized.isascii() and len(normalized) <= 24 and confidence < 0.90:
            return "en"

        return detected_lang
    except Exception:
        return "en"


def extract_upstream_error(response: requests.Response, default_message: str) -> str:
    try:
        payload = response.json()
    except ValueError:
        text = response.text.strip()
        return text or default_message

    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            message = error.get("message")
            if isinstance(message, str) and message.strip():
                return message.strip()

        detail = payload.get("detail")
        if isinstance(detail, str) and detail.strip():
            return detail.strip()

        message = payload.get("message")
        if isinstance(message, str) and message.strip():
            return message.strip()

    return default_message


def extract_candidate_text(data: dict) -> str:
    candidates = data.get("candidates") or []
    if not candidates:
        return ""

    parts = candidates[0].get("content", {}).get("parts") or []
    return "\n".join(
        part.get("text", "").strip()
        for part in parts
        if isinstance(part, dict) and part.get("text")
    ).strip()


def extract_inline_audio_bytes(data: dict) -> bytes:
    candidates = data.get("candidates") or []
    if not candidates:
        return b""

    parts = candidates[0].get("content", {}).get("parts") or []
    for part in parts:
        if not isinstance(part, dict):
            continue
        inline_data = part.get("inlineData") or part.get("inline_data") or {}
        payload = inline_data.get("data")
        if payload:
            return base64.b64decode(payload)
    return b""


def pcm_to_wav_bytes(
    pcm_data: bytes,
    channels: int = 1,
    rate: int = 24000,
    sample_width: int = 2,
) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav_file:
        wav_file.setnchannels(channels)
        wav_file.setsampwidth(sample_width)
        wav_file.setframerate(rate)
        wav_file.writeframes(pcm_data)
    return buffer.getvalue()


def normalize_gemini_model_name(model_name: str) -> str:
    return (model_name or "").strip().removeprefix("models/")


def build_gemini_model_list(primary_model: str, extra_models: list[str], defaults: list[str]) -> list[str]:
    models = []
    seen = set()
    for model_name in [primary_model, *extra_models, *defaults]:
        normalized = normalize_gemini_model_name(model_name)
        if normalized and normalized not in seen:
            seen.add(normalized)
            models.append(normalized)
    return models


def get_gemini_chat_models() -> list[str]:
    return build_gemini_model_list(
        GEMINI_CHAT_MODEL,
        GEMINI_CHAT_FALLBACK_MODELS,
        ["gemini-flash-latest", "gemini-2.0-flash", "gemini-2.5-flash-lite"],
    )


def get_gemini_transcribe_models() -> list[str]:
    return build_gemini_model_list(
        GEMINI_TRANSCRIBE_MODEL,
        GEMINI_TRANSCRIBE_FALLBACK_MODELS,
        ["gemini-2.0-flash", "gemini-flash-latest"],
    )


def get_gemini_tts_models() -> list[str]:
    return build_gemini_model_list(
        GEMINI_TTS_MODEL,
        GEMINI_TTS_FALLBACK_MODELS,
        ["gemini-2.5-flash-preview-tts"],
    )


def is_retryable_gemini_issue(status_code: int | None, message: str) -> bool:
    if status_code in {429, 500, 502, 503, 504}:
        return True

    lowered = (message or "").lower()
    retryable_markers = (
        "high demand",
        "spikes in demand",
        "temporarily",
        "try again later",
        "busy",
        "overloaded",
        "rate limit",
        "resource exhausted",
        "unavailable",
        "deadline exceeded",
    )
    return any(marker in lowered for marker in retryable_markers)


def gemini_generate_content(
    candidate_models: list[str],
    payload_builder,
    timeout_seconds: float,
    operation_name: str,
    busy_message: str,
) -> dict:
    last_error = ""
    saw_capacity_issue = False

    for model_name in candidate_models:
        for attempt in range(GEMINI_RETRIES_PER_MODEL + 1):
            try:
                response = requests.post(
                    f"{GEMINI_BASE_URL}/models/{model_name}:generateContent",
                    headers=get_gemini_headers(),
                    json=payload_builder(model_name),
                    timeout=timeout_seconds,
                )
            except requests.RequestException as exc:
                last_error = f"{operation_name} failed using {model_name}: {exc}"
                if attempt < GEMINI_RETRIES_PER_MODEL:
                    time.sleep(0.8 * (attempt + 1))
                    continue
                break

            if not response.ok:
                detail = extract_upstream_error(response, "Upstream request failed.")
                last_error = f"{operation_name} failed using {model_name}: {detail}"
                if is_retryable_gemini_issue(response.status_code, detail):
                    saw_capacity_issue = True
                    if attempt < GEMINI_RETRIES_PER_MODEL:
                        time.sleep(0.8 * (attempt + 1))
                        continue
                break

            return response.json()

    if saw_capacity_issue:
        raise RuntimeError(busy_message)
    if last_error:
        raise RuntimeError(last_error)
    raise RuntimeError(f"{operation_name} failed before any model could return a result.")


def build_system_prompt(db_context: str = "") -> str:
    system_prompt = (
        "You are a helpful and professional Government AI Assistant. "
        "Always answer the user's question. "
        "If the question is about Anganwadi or the provided records, use the database context carefully. "
        "If the question is general, conversational, educational, or unrelated to the database, answer it normally using your general knowledge. "
        "Do not say you cannot answer only because database context is missing. "
        "Always reply in the same language as the user. Keep answers natural, clear, and concise."
    )

    if db_context:
        system_prompt += (
            "\n\nDATABASE CONTEXT:\n"
            f"{db_context}\n\n"
            "Use this context when relevant. Otherwise answer from general knowledge."
        )

    return system_prompt


def search_database(query: str) -> str:
    try:
        query_words = re.findall(r"\w+", query.lower(), re.UNICODE)
        if not any(word in DB_RELATED_TERMS for word in query_words):
            return ""

        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        stop_words = {
            "the", "a", "an", "is", "are", "was", "were", "in", "on", "at",
            "of", "and", "or", "for", "to", "with", "what", "who", "where",
            "how", "many", "total", "number", "count", "list", "show", "give",
            "me", "tell", "about", "all", "any", "which", "have", "has",
        }

        words = re.findall(r"\w+", query, re.UNICODE)
        keywords = [word for word in words if word.lower() not in stop_words and len(word) > 2]

        if not keywords:
            conn.close()
            return ""

        conditions = []
        params = []
        for keyword in keywords[:5]:
            like = f"%{keyword}%"
            conditions.append(
                """
                (project_name LIKE ? OR beat_name LIKE ? OR anganwadi_center_name LIKE ?
                 OR anganwadi_worker_name LIKE ? OR worker_responsibility LIKE ?)
                """
            )
            params.extend([like, like, like, like, like])

        where_clause = " OR ".join(conditions)
        sql = f"""
            SELECT project_name, beat_name, anganwadi_center_name, anganwadi_number,
                   anganwadi_worker_name, worker_mobile_number, worker_service_duration_years,
                   beneficiaries_total, drinking_water_facility, educational_material_available,
                   toy_material_available, medical_checkup_facility
            FROM anganwadi_information
            WHERE {where_clause}
            LIMIT 5
        """
        cursor.execute(sql, params)
        rows = cursor.fetchall()
        conn.close()

        if not rows:
            return ""

        context = f"Relevant database records ({len(rows)} found):\n"
        for row in rows:
            context += (
                f"\n- Center: {row['anganwadi_center_name']} | Project: {row['project_name']} | "
                f"Beat: {row['beat_name']} | Number: {row['anganwadi_number']}\n"
                f"  Worker: {row['anganwadi_worker_name']} | Mobile: {row['worker_mobile_number']} | "
                f"Service: {row['worker_service_duration_years']} years\n"
                f"  Total Beneficiaries: {row['beneficiaries_total']}\n"
                f"  Drinking Water: {row['drinking_water_facility']} | "
                f"Education Material: {row['educational_material_available']} | "
                f"Toys: {row['toy_material_available']} | "
                f"Medical Checkup: {row['medical_checkup_facility']}\n"
            )
        return context
    except Exception as exc:
        print(f"DB search error: {exc}")
        return ""


def generate_gemini_chat_reply(user_message: str, db_context: str = "") -> str:
    system_prompt = build_system_prompt(db_context)
    data = gemini_generate_content(
        candidate_models=get_gemini_chat_models(),
        payload_builder=lambda _model_name: {
            "systemInstruction": {
                "parts": [{"text": system_prompt}],
            },
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": user_message}],
                }
            ],
            "generationConfig": {
                "temperature": 0.5,
                "maxOutputTokens": 400,
            },
        },
        timeout_seconds=GEMINI_REQUEST_TIMEOUT_SECONDS,
        operation_name="Gemini chat",
        busy_message="Gemini is busy right now. Please try again in a few seconds.",
    )

    reply = extract_candidate_text(data)
    if not reply:
        raise RuntimeError("Gemini returned an empty reply.")
    return reply


def transcribe_with_gemini(audio_bytes: bytes, content_type: str) -> dict:
    if len(audio_bytes) > 14 * 1024 * 1024:
        raise RuntimeError("Recorded audio is too large for Gemini transcription. Please keep the clip shorter.")

    audio_b64 = base64.b64encode(audio_bytes).decode("ascii")
    data = gemini_generate_content(
        candidate_models=get_gemini_transcribe_models(),
        payload_builder=lambda _model_name: {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": (
                                "Transcribe the spoken audio exactly. "
                                "Return only the spoken words, with no labels, markdown, timestamps, or explanation."
                            )
                        },
                        {
                            "inline_data": {
                                "mime_type": content_type,
                                "data": audio_b64,
                            }
                        },
                    ],
                }
            ],
        },
        timeout_seconds=max(20, GEMINI_REQUEST_TIMEOUT_SECONDS * 2),
        operation_name="Gemini transcription",
        busy_message="Gemini transcription is busy right now. Please try again in a few seconds.",
    )

    transcript = extract_candidate_text(data)
    if not transcript:
        raise RuntimeError("Gemini returned an empty transcription.")
    return {"text": transcript, "lang": detect_text_language(transcript)}


def synthesize_with_gemini(text: str, lang: str) -> bytes:
    prompt = f"Say naturally and professionally in {lang}: {text[:2000]}"
    data = gemini_generate_content(
        candidate_models=get_gemini_tts_models(),
        payload_builder=lambda _model_name: {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": prompt}],
                }
            ],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {
                        "prebuiltVoiceConfig": {
                            "voiceName": GEMINI_TTS_VOICE,
                        }
                    }
                },
            },
        },
        timeout_seconds=max(30, GEMINI_REQUEST_TIMEOUT_SECONDS * 3),
        operation_name="Gemini speech generation",
        busy_message="Gemini speech generation is busy right now. Please try again in a few seconds.",
    )

    pcm_audio = extract_inline_audio_bytes(data)
    if not pcm_audio:
        raise RuntimeError("Gemini returned empty audio.")
    return pcm_to_wav_bytes(pcm_audio)


@app.post("/chat")
def chat(req: dict):
    user_message = (req.get("message") or "").strip()
    if not user_message:
        raise HTTPException(status_code=400, detail="Message is required.")

    lang = detect_text_language(user_message)
    db_context = search_database(user_message)

    try:
        reply = generate_gemini_chat_reply(user_message, db_context)
        return {"reply": reply, "lang": lang}
    except Exception as exc:
        print(f"CHAT ERROR: {exc}")
        raise HTTPException(status_code=502, detail=str(exc))


@app.post("/transcribe")
async def transcribe_audio(request: Request):
    audio_bytes = await request.body()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Audio file is empty.")

    content_type = request.headers.get("Content-Type", "audio/webm")

    try:
        return transcribe_with_gemini(audio_bytes, content_type)
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Transcription failed: {str(exc)}")
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@app.post("/speech")
async def text_to_speech(request: Request):
    body = await request.json()
    text = (body.get("text") or "").strip()
    lang = (body.get("lang") or "en").strip()

    if not text:
        raise HTTPException(status_code=400, detail="Text is required.")

    try:
        audio_bytes = synthesize_with_gemini(text, lang)
        return Response(content=audio_bytes, media_type="audio/wav")
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Speech generation failed: {str(exc)}")
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
