
import asyncio
import os
import base64

import requests
from dotenv import load_dotenv


load_dotenv(override=True)

API_KEY = os.getenv("SILMA_API_KEY")
API_URL = "https://api.silma.ai/tts/v2/generate"

MODEL_ID = "silma-tts-v2-msa"
VOICE_ID = "omar"

SPEECH_RATE = 0.9
CREATIVITY = 0.2
MAX_CHARS = 950


def split_text(text: str, limit: int = MAX_CHARS):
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


def generate_audio_file(text: str) -> bytes:

    if not API_KEY:
        raise RuntimeError("SILMA_API_KEY is missing")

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
        raise RuntimeError("SILMA returned empty audio")

    return response.content


async def generate_speech(text: str):

    chunks = split_text(text)

    if not chunks:
        raise ValueError("Text is empty")

    audio_parts = []

    for chunk in chunks:
        audio_data = await asyncio.to_thread(
            generate_audio_file,
            chunk
        )
        audio_parts.append(audio_data)

    audio_bytes = b"".join(audio_parts)

    encoded_audio = base64.b64encode(
        audio_bytes
    ).decode("ascii")

    return f"data:audio/mpeg;base64,{encoded_audio}"
