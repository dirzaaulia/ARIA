"""Zero-cost neural speech synthesis router powered by edge-tts (blocked in Work Mode)."""

import re

import edge_tts
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from aria.infrastructure.config.settings import get_settings
from aria.presentation.schemas import VoiceSynthesizeRequest

router = APIRouter(prefix="/api/voice", tags=["Voice"])

_MD_CODE_RE = re.compile(r"```[\s\S]*?```")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")


def _clean_for_speech(raw: str) -> str:
    text = _MD_CODE_RE.sub(" (code snippet omitted) ", raw)
    text = _MD_LINK_RE.sub(r"\1", text)
    text = re.sub(r"[`*_#>~|]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()[:2800]


@router.post("/synthesize")
async def synthesize_speech(body: VoiceSynthesizeRequest, request: Request) -> StreamingResponse:
    container = getattr(request.app.state, "container", None)
    settings = getattr(container, "settings", None) or get_settings()
    if settings.work_privacy_mode and not settings.allow_cloud_voice_in_work_mode:
        raise HTTPException(
            status_code=403,
            detail="Cloud TTS (edge-tts) is disabled in Work Privacy Mode; using offline browser speech.",
        )
    spoken = _clean_for_speech(body.text)
    if not spoken:
        raise HTTPException(status_code=400, detail="No speakable text provided")
    communicate = edge_tts.Communicate(spoken, voice=body.voice, rate=body.rate)

    async def audio_stream():
        async for chunk in communicate.stream():
            data = chunk.get("data")
            if chunk.get("type") == "audio" and data:
                yield data

    return StreamingResponse(audio_stream(), media_type="audio/mpeg")
