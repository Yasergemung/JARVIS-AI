
import asyncio
import os
import uuid
from pathlib import Path

import requests
from dotenv import load_dotenv


# إعداد المسارات
BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
AUDIO_DIR = STATIC_DIR / "audio"

AUDIO_DIR.mkdir(parents=True, exist_ok=True)

load_dotenv(BASE_DIR / ".env", override=True)

# إعداد SILMA
API_KEY = os.getenv("SILMA_API_KEY")
API_URL = "https://api.silma.ai/tts/v2/generate"

MODEL_ID = "silma-tts-v2-msa"
VOICE_ID = "omar"

SPEECH_RATE = 0.9
CREATIVITY = 0.2

MAX_CHARS = 950


def split_text(text: str, limit: int = MAX_CHARS):
    """تقسيم النص إلى أجزاء مناسبة لخدمة SILMA."""
    text = " ".join(text.split())

    if not text:
        return []

    chunks = []

    while len(text) > limit:
        split_at = text.rfind(" ", 0, limit + 1)

        if split_at <= 0:
            split_at = limit

        chunks.append(text[:split_at].strip())
        text = text[split_at:].strip()

    if text:
        chunks.append(text)

    return chunks


def generate_audio_file(text: str) -> str:
    """إرسال النص إلى SILMA وحفظ الصوت الناتج."""

    if not API_KEY:
        raise RuntimeError("SILMA_API_KEY غير موجود في ملف .env")

    payload = {
        "model_id": MODEL_ID,
        "voice_id": VOICE_ID,
        "text": text,
        "speech_rate": SPEECH_RATE,
        "creativity": CREATIVITY,
        "response_format": "mp3"
    }

    headers = {
        "apiKey": API_KEY,
        "Content-Type": "application/json"
    }

    response = requests.post(
        API_URL,
        headers=headers,
        json=payload,
        timeout=90
    )

    if response.status_code != 200:
        raise RuntimeError(
            f"SILMA API Error {response.status_code}: "
            f"{response.text[:500]}"
        )

    if not response.content:
        raise RuntimeError("SILMA أعادت ملفًا صوتيًا فارغًا")

    return response.content


async def generate_speech(text: str):
    """إنشاء ملف MP3 وإرجاع رابطه."""

    chunks = split_text(text)

    if not chunks:
        raise ValueError("النص فارغ")

    audio_parts = []

    for chunk in chunks:
        audio_data = await asyncio.to_thread(
            generate_audio_file,
            chunk
        )
        audio_parts.append(audio_data)

    # دمج أجزاء MP3 في ملف واحد
    filename = f"{uuid.uuid4().hex}.mp3"
    output_path = AUDIO_DIR / filename

    with output_path.open("wb") as audio_file:
        for part in audio_parts:
            audio_file.write(part)

    return f"/static/audio/{filename}"


if __name__ == "__main__":

    async def test():
        url = await generate_speech(
            "مرحباً يا مهندس ياسر. أنا جارفس، مساعدك الذكي. "
            "تم تشغيل نظام الصوت الجديد باستخدام خدمة SILMA."
        )

        print("Audio generated successfully:")
        print(url)

    asyncio.run(test())
