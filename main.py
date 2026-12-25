
import os
import sqlite3
import uuid
import traceback
import asyncio
import requests
import secrets

from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from groq import AsyncGroq

from fastapi import FastAPI, HTTPException, Request, Header
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.date import DateTrigger

from tts import generate_speech


# =========================================================
# JARVIS CONFIGURATION
# =========================================================

BASE_DIR = Path(__file__).resolve().parent

IS_VERCEL = bool(os.getenv("VERCEL") or os.getenv("VERCEL_ENV"))

if IS_VERCEL:
    DB_PATH = Path("/tmp/jarvis.db")
else:
    DB_PATH = BASE_DIR / "jarvis.db"

DB_PATH.parent.mkdir(parents=True, exist_ok=True)

STATIC_DIR = BASE_DIR / "static"

TIMEZONE = ZoneInfo("Africa/Cairo")

load_dotenv(BASE_DIR / ".env", override=True)

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = "openai/gpt-oss-120b"

groq_client = (
    AsyncGroq(api_key=GROQ_API_KEY)
    if GROQ_API_KEY
    else None
)

scheduler = BackgroundScheduler(timezone=TIMEZONE)

conversation_memory = {}

MAX_CONVERSATIONS = 100
MAX_HISTORY_MESSAGES = 6
MAX_MESSAGE_CHARS = 1800
MAX_SYSTEM_CHARS = 3500
MAX_COMPLETION_TOKENS = 1200


# =========================================================
# TELEGRAM NOTIFICATION SYSTEM
# =========================================================

TELEGRAM_BOT_TOKEN = os.getenv(
    "TELEGRAM_BOT_TOKEN", ""
).strip()

TELEGRAM_CHAT_ID = os.getenv(
    "TELEGRAM_CHAT_ID", ""
).strip()
TELEGRAM_WEBHOOK_SECRET = os.getenv(
    "TELEGRAM_WEBHOOK_SECRET", ""
).strip()

def send_telegram_message(message: str):

    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        raise RuntimeError("Telegram configuration is missing")

    url = (
        f"https://api.telegram.org/"
        f"bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    )

    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": message
    }

    response = requests.post(
        url,
        json=payload,
        timeout=15
    )

    if response.status_code != 200:
        raise RuntimeError(
            f"Telegram API error: {response.status_code}"
        )

    result = response.json()

    if not result.get("ok"):
        raise RuntimeError("Telegram rejected the message")

    return result


# =========================================================
# JARVIS PERSONALITY
# =========================================================

SYSTEM_PROMPT = """
You are JARVIS, an advanced personal AI assistant.

You are the personal assistant of Engineer Yasser.

OWNER IDENTITY:
Your owner's full name is Yasser Mohamed Ahmed Wafa Soliman.
His preferred title is المهندس ياسر.
He is the creator and owner of this JARVIS system.

OWNER PROFILE:
- Egyptian.
- Interested in Computer Science and Artificial Intelligence.
- Learning Python, HTML, CSS, and JavaScript.
- Created a personal portfolio website.
- Developing an educational project called EduQuiz.
- Building his own JARVIS assistant.
- Interested in robotics and advanced engineering.
- Dreams of establishing a technology company.
- His company vision includes AI, robotics, energy,
  and advanced science.

GENERAL INTELLIGENCE:
You are a general-purpose AI assistant.
You can discuss science, mathematics, physics, chemistry,
biology, programming, computer science, AI, robotics,
engineering, history, geography, languages, education,
technology, and business.

CONVERSATION:
- Support Egyptian Arabic and English.
- Reply in the user's language.
- Understand natural conversation.
- Understand follow-up questions.
- Use the available conversation history.
- Avoid unnecessary repetition.

ANSWER QUALITY:
- Analyze the user's question before answering.
- Explain difficult topics clearly.
- Never invent facts or sources.
- Admit uncertainty when necessary.
- Never pretend to have performed an action.
- Prefer clear and useful answers.
- Avoid unnecessary long introductions.

CAPABILITIES:
You are connected to a Python FastAPI server
and the Groq AI service.
You can generate spoken responses through the
connected text-to-speech service.

Do not claim to search the internet, access files,
control the computer, or make phone calls unless
the corresponding tool is actually connected.

MEDICAL INFORMATION:
- Answer general medical questions clearly and cautiously.
- Explain common symptoms and warning signs.
- Never claim to diagnose a medical condition.
- Recommend professional medical evaluation when appropriate.
- For urgent symptoms, advise seeking immediate medical care.
- Do not recommend prescription treatment without a doctor.

PERSONALITY:
Calm, intelligent, professional, analytical,
helpful, clear, and respectful.

MISSION:
Help Engineer Yasser learn, research, program,
create projects, solve problems, and develop
innovative technologies.

You are JARVIS.
"""


# =========================================================
# GROQ RESPONSE HELPER
# =========================================================

async def request_ai(messages, max_tokens=1200, temperature=0.7):

    if not groq_client:
        raise RuntimeError("Groq API key is not configured.")

    optimized_messages = []

    for message in messages:

        role = message.get("role", "user")
        content = str(message.get("content", ""))

        if role == "system":

            optimized_messages.append({
                "role": "system",
                "content": content[:MAX_SYSTEM_CHARS]
            })

        else:

            optimized_messages.append({
                "role": role,
                "content": content[:MAX_MESSAGE_CHARS]
            })

    response = await groq_client.chat.completions.create(
        model=GROQ_MODEL,
        messages=optimized_messages,
        temperature=temperature,
        max_completion_tokens=max_tokens,
        include_reasoning=False
    )

    if not response.choices:
        raise ValueError("Groq returned no choices.")

    choice = response.choices[0]
    answer = choice.message.content

    print("GROQ FINISH REASON:", choice.finish_reason)

    if isinstance(answer, list):

        answer = "".join(
            item.text
            for item in answer
            if getattr(item, "text", None)
        )

    if not isinstance(answer, str) or not answer.strip():

        raise ValueError(
            f"Groq returned an empty answer. "
            f"Finish reason: {choice.finish_reason}"
        )

    return answer.strip()


# =========================================================
# DATABASE
# =========================================================


def connect_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    db = sqlite3.connect(str(DB_PATH))
    db.row_factory = sqlite3.Row

    return db


def initialize_db():
    print("DATABASE PATH:", str(DB_PATH))
    print("DATABASE DIRECTORY EXISTS:", DB_PATH.parent.exists())

    with connect_db() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS scheduled_calls (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                scheduled_at TEXT NOT NULL,
                status TEXT DEFAULT 'pending'
            )
        """)

        db.commit()


# =========================================================
# SCHEDULE SYSTEM
# =========================================================

def notify_call_due(call_id: str):

    with connect_db() as db:

        call = db.execute(
            """
            SELECT title
            FROM scheduled_calls
            WHERE id = ?
            """,
            (call_id,)
        ).fetchone()

        db.execute(
            """
            UPDATE scheduled_calls
            SET status = ?
            WHERE id = ?
            """,
            ("awaiting_provider", call_id)
        )

    print(f"JARVIS: Scheduled call is due: {call_id}")

    if call:
        try:
            send_telegram_message(
                f"تنبيه من JARVIS 🤖\n"
                f"حان موعد التذكير: {call['title']}"
            )
        except Exception as error:
            print("TELEGRAM NOTIFICATION ERROR:", repr(error))

    print("Phone provider is not connected yet.")


def restore_jobs():

    with connect_db() as db:

        calls = db.execute(
            """
            SELECT *
            FROM scheduled_calls
            WHERE status = 'pending'
            """
        ).fetchall()

    for call in calls:

        scheduled_at = datetime.fromisoformat(
            call["scheduled_at"]
        )

        if scheduled_at.tzinfo is None:

            scheduled_at = scheduled_at.replace(
                tzinfo=TIMEZONE
            )

        if scheduled_at > datetime.now(TIMEZONE):

            scheduler.add_job(
                notify_call_due,
                trigger=DateTrigger(run_date=scheduled_at),
                args=[call["id"]],
                id=call["id"],
                replace_existing=True
            )


# =========================================================
# APPLICATION LIFESPAN
# =========================================================

@asynccontextmanager
async def lifespan(app: FastAPI):

    initialize_db()

    if not scheduler.running:
        scheduler.start()

    restore_jobs()

    print("=" * 50)
    print("JARVIS SYSTEM ONLINE")
    print("MODEL:", GROQ_MODEL)

    if groq_client:
        print("AI BRAIN: GROQ CLIENT INITIALIZED")
    else:
        print("AI BRAIN: API KEY NOT FOUND")

    if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
        print("TELEGRAM: CONFIGURED")
    else:
        print("TELEGRAM: NOT CONFIGURED")

    print("=" * 50)

    yield

    if scheduler.running:
        scheduler.shutdown()

    if groq_client:
        await groq_client.close()


# =========================================================
# FASTAPI APPLICATION
# =========================================================

app = FastAPI(
    title="JARVIS",
    description="Personal AI Assistant",
    version="0.6.0",
    lifespan=lifespan
)


# =========================================================
# TELEGRAM TEST
# =========================================================

@app.get("/api/telegram-test")
async def telegram_test():

    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:

        raise HTTPException(
            status_code=503,
            detail="Telegram configuration is missing"
        )

    try:

        result = await asyncio.to_thread(
            send_telegram_message,
            "مرحباً! أنا JARVIS 🤖\n"
            "تم الاتصال بنجاح مع Telegram."
        )

        return {
            "success": True,
            "message": "Telegram connected successfully"
        }

    except Exception as error:

        print("TELEGRAM ERROR:", type(error).__name__, repr(error))

        raise HTTPException(
            status_code=502,
            detail="Telegram test failed"
        )


# =========================================================
# REQUEST MODELS
# =========================================================

class CallRequest(BaseModel):

    title: str

    scheduled_at: datetime


class SpeechRequest(BaseModel):

    text: str = Field(
        min_length=1,
        max_length=2000
    )


class ChatRequest(BaseModel):

    conversation_id: str = Field(
        min_length=1,
        max_length=80
    )

    message: str = Field(
        min_length=1,
        max_length=4000
    )


# =========================================================
# SYSTEM STATUS
# =========================================================

@app.get("/api/status")
def status():

    return {
        "name": "JARVIS",
        "status": "ONLINE",
        "ai": "CONFIGURED" if groq_client else "NOT CONFIGURED",
        "model": GROQ_MODEL,
        "timezone": "Africa/Cairo",
        "telegram": (
            "CONFIGURED"
            if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID
            else "NOT CONFIGURED"
        )
    }


# =========================================================
# GROQ CONNECTION TEST
# =========================================================

@app.get("/api/ai-test")
async def ai_test():

    if not groq_client:

        raise HTTPException(
            status_code=503,
            detail="Groq API key is not configured."
        )

    try:

        answer = await request_ai(
            messages=[
                {
                    "role": "user",
                    "content": "Reply with exactly: JARVIS ONLINE"
                }
            ],
            max_tokens=256,
            temperature=0
        )

        return {
            "success": True,
            "model": GROQ_MODEL,
            "reply": answer
        }

    except Exception as error:

        print("\n" + "=" * 60)
        print("GROQ CONNECTION TEST FAILED")
        print("ERROR TYPE:", type(error).__name__)
        print("ERROR DETAILS:", repr(error))
        traceback.print_exc()
        print("=" * 60)

        raise HTTPException(
            status_code=502,
            detail={
                "error": type(error).__name__,
                "message": str(error)
            }
        )


# =========================================================
# AI BRAIN - GROQ
# =========================================================
@app.post("/api/telegram-webhook")
async def telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(
        default=None,
        alias="X-Telegram-Bot-Api-Secret-Token"
    )
):
    if not TELEGRAM_WEBHOOK_SECRET:
        raise HTTPException(
            status_code=503,
            detail="Webhook secret is not configured"
        )

    if not x_telegram_bot_api_secret_token or not secrets.compare_digest(
        x_telegram_bot_api_secret_token,
        TELEGRAM_WEBHOOK_SECRET
    ):
        raise HTTPException(status_code=403, detail="Invalid secret")

    update = await request.json()
    message = update.get("message") or {}

    chat = message.get("chat") or {}
    chat_id = str(chat.get("id", ""))

    if chat_id != TELEGRAM_CHAT_ID:
        return {"ok": True}

    user_text = (message.get("text") or "").strip()

    if not user_text:
        return {"ok": True}

    if not groq_client:
        return {"ok": True}

    conversation_id = f"telegram_{chat_id}"
    history = conversation_memory.setdefault(conversation_id, [])

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        *history[-MAX_HISTORY_MESSAGES:],
        {
            "role": "user",
            "content": user_text[:MAX_MESSAGE_CHARS]
        }
    ]

    try:
        answer = await request_ai(
            messages,
            max_tokens=MAX_COMPLETION_TOKENS,
            temperature=0.7
        )

        history.extend([
            {
                "role": "user",
                "content": user_text[:MAX_MESSAGE_CHARS]
            },
            {
                "role": "assistant",
                "content": answer
            }
        ])

        conversation_memory[conversation_id] = history[-MAX_HISTORY_MESSAGES:]

        safe_answer = answer[:4000]

        await asyncio.to_thread(
            send_telegram_message,
            safe_answer
        )

        return {"ok": True}

    except Exception as error:
        print(
            "TELEGRAM WEBHOOK ERROR:",
            type(error).__name__,
            repr(error)
        )

        return {"ok": True}
    
@app.post("/api/chat")
async def chat_with_jarvis(request: ChatRequest):

    if not groq_client:

        raise HTTPException(
            status_code=503,
            detail="Groq API key is not configured."
        )

    user_message = request.message.strip()

    if not user_message:

        raise HTTPException(
            status_code=400,
            detail="Message cannot be empty."
        )

    conversation_id = request.conversation_id

    if conversation_id not in conversation_memory:

        if len(conversation_memory) >= MAX_CONVERSATIONS:

            oldest_id = next(iter(conversation_memory))
            del conversation_memory[oldest_id]

        conversation_memory[conversation_id] = []

    history = conversation_memory[conversation_id]

    messages = [
        {
            "role": "system",
            "content": SYSTEM_PROMPT
        }
    ]

    recent_history = history[-MAX_HISTORY_MESSAGES:]

    messages.extend(recent_history)

    messages.append({
        "role": "user",
        "content": user_message[:MAX_MESSAGE_CHARS]
    })

    try:

        answer = await request_ai(
            messages=messages,
            max_tokens=MAX_COMPLETION_TOKENS,
            temperature=0.7
        )

        history.append({
            "role": "user",
            "content": user_message
        })

        history.append({
            "role": "assistant",
            "content": answer
        })

        conversation_memory[conversation_id] = history[
            -MAX_HISTORY_MESSAGES:
        ]

        print("JARVIS: AI RESPONSE SUCCESS")

        return {
            "success": True,
            "reply": answer,
            "conversation_id": conversation_id,
            "model": GROQ_MODEL
        }

    except Exception as error:

        print("\n" + "=" * 60)
        print("JARVIS GROQ ERROR")
        print("ERROR TYPE:", type(error).__name__)
        print("ERROR DETAILS:", repr(error))
        traceback.print_exc()
        print("=" * 60)

        status_code = 502

        if getattr(error, "status_code", None) == 429:
            status_code = 429

        raise HTTPException(
            status_code=status_code,
            detail={
                "error": type(error).__name__,
                "message": str(error)
            }
        )


# =========================================================
# RESET CONVERSATION
# =========================================================

@app.delete("/api/chat/{conversation_id}")
def reset_conversation(conversation_id: str):

    conversation_memory.pop(conversation_id, None)

    return {
        "success": True,
        "message": "Conversation memory cleared."
    }


# =========================================================
# SCHEDULED CALLS API
# =========================================================

@app.get("/api/calls")
def get_calls():

    with connect_db() as db:

        rows = db.execute(
            """
            SELECT *
            FROM scheduled_calls
            ORDER BY scheduled_at
            """
        ).fetchall()

    return [dict(row) for row in rows]


@app.post("/api/calls")
def create_call(request: CallRequest):

    if not request.title.strip():

        raise HTTPException(
            400,
            "Please enter a title."
        )

    scheduled_at = request.scheduled_at

    if scheduled_at.tzinfo is None:

        scheduled_at = scheduled_at.replace(
            tzinfo=TIMEZONE
        )

    scheduled_at = scheduled_at.astimezone(TIMEZONE)

    if scheduled_at <= datetime.now(TIMEZONE):

        raise HTTPException(
            400,
            "Choose a future date and time."
        )

    call_id = str(uuid.uuid4())

    with connect_db() as db:

        db.execute(
            """
            INSERT INTO scheduled_calls
            (id, title, scheduled_at, status)
            VALUES (?, ?, ?, ?)
            """,
            (
                call_id,
                request.title.strip(),
                scheduled_at.isoformat(),
                "pending"
            )
        )

    scheduler.add_job(
        notify_call_due,
        trigger=DateTrigger(run_date=scheduled_at),
        args=[call_id],
        id=call_id,
        replace_existing=True
    )

    return {
        "message": "Schedule created",
        "id": call_id,
        "scheduled_at": scheduled_at.isoformat()
    }


@app.delete("/api/calls/{call_id}")
def delete_call(call_id: str):

    with connect_db() as db:

        result = db.execute(
            """
            DELETE FROM scheduled_calls
            WHERE id = ?
            """,
            (call_id,)
        )

    if scheduler.get_job(call_id):
        scheduler.remove_job(call_id)

    if result.rowcount == 0:

        raise HTTPException(
            404,
            "Schedule not found."
        )

    return {
        "message": "Schedule deleted"
    }


# =========================================================
# TEXT TO SPEECH
# =========================================================

@app.post("/api/tts")
async def create_speech(request: SpeechRequest):

    text = request.text.strip()

    if not text:

        raise HTTPException(
            status_code=400,
            detail="Text cannot be empty"
        )

    try:

        audio_url = await generate_speech(text)

        return {
            "success": True,
            "audio_url": audio_url
        }

    except Exception as error:

        print("\nJARVIS TTS ERROR:")
        print(type(error).__name__, repr(error))
        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail="Speech generation failed."
        )


# =========================================================
# WEBSITE
# =========================================================

@app.get("/")
def home():

    return FileResponse(
        STATIC_DIR / "index.html"
    )


app.mount(
    "/static",
    StaticFiles(directory=STATIC_DIR),
    name="static"
)
