import asyncio
import os
import shutil
from urllib.parse import quote

import httpx
from fastapi import HTTPException

ELEVENLABS_URL = "https://api.elevenlabs.io/v1"
MAX_AUDIO_BYTES = 5 * 1024 * 1024


def credentials() -> str:
    return os.getenv("ELEVENLABS_API_KEY", "").strip()


async def elevenlabs_request(endpoint: str, **options) -> httpx.Response:
    try:
        async with httpx.AsyncClient(timeout=25) as client:
            response = await client.post(
                ELEVENLABS_URL + endpoint,
                headers={"xi-api-key": credentials()},
                **options,
            )
        response.raise_for_status()
        return response
    except (httpx.HTTPError, TimeoutError) as exc:
        raise HTTPException(
            502, "ElevenLabs is unavailable. Try again or continue with text."
        ) from exc


async def transcribe(audio: bytes, filename: str, content_type: str) -> str:
    response = await elevenlabs_request(
        "/speech-to-text",
        data={"model_id": "scribe_v2", "tag_audio_events": "false"},
        files={"file": (filename, audio, content_type)},
    )
    try:
        transcript = response.json().get("text", "").strip()
    except (ValueError, AttributeError) as exc:
        raise HTTPException(502, "ElevenLabs returned an unreadable transcript.") from exc
    if not transcript:
        raise HTTPException(422, "No clear speech detected. Try again or type your update.")
    return transcript


async def speak(text: str) -> tuple[bytes, str]:
    if credentials():
        voice_id = quote(os.getenv("ELEVENLABS_VOICE_ID") or "JBFqnCBsd6RMkjVDRZzb", safe="")
        try:
            response = await elevenlabs_request(
                f"/text-to-speech/{voice_id}",
                params={"output_format": "mp3_22050_32"},
                json={"model_id": "eleven_multilingual_v2", "text": text},
            )
            return response.content, "audio/mpeg"
        except HTTPException:
            if not shutil.which("espeak-ng"):
                raise

    binary = shutil.which("espeak-ng")
    if binary is None:
        raise HTTPException(503, "Local Hindi playback is available in the Docker image.")
    process = await asyncio.create_subprocess_exec(
        binary, "-v", "hi", "-s", "145", "--stdout", "--stdin",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        audio, _ = await asyncio.wait_for(process.communicate(text.encode("utf-8")), timeout=8)
    except TimeoutError as exc:
        if process.returncode is None:
            process.kill()
            await process.wait()
        raise HTTPException(503, "Hindi playback timed out.") from exc
    if process.returncode != 0 or not audio:
        raise HTTPException(503, "Hindi playback is unavailable.")
    return audio, "audio/wav"
