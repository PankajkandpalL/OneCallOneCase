from contextlib import asynccontextmanager
import os
from pathlib import Path
import shutil
from uuid import UUID
from urllib.parse import quote

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .catalog import public_catalog
from .domain import (
    MAX_EVIDENCE_BYTES, Complainant, Draft, Evidence, InterpretationRequest,
    Status, interpret, location_ready, spoken_draft, spoken_status,
)
from .location import WARD_FILE, LocationLookup, geocoding_key, lookup_location, ward_boundaries
from .store import Store
from .voice import MAX_AUDIO_BYTES, credentials, speak, transcribe

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env", override=False)
DIST = ROOT / "frontend" / "dist"
store = Store(Path(os.getenv("CASE_DB_PATH", str(ROOT / "data" / "cases.sqlite3"))))


@asynccontextmanager
async def lifespan(_app):
    store.initialize()
    yield


app = FastAPI(title="One Call, One Case", lifespan=lifespan)


class CaseRequest(Draft):
    id: UUID
    complainant: Complainant = Field(default_factory=Complainant)
    declaration: bool = False
    evidence: list[Evidence] = Field(default_factory=list, max_length=4)


class StatusUpdate(BaseModel):
    status: Status


class VoiceReview(Draft):
    repeat: bool = False


@app.get("/api/config")
def config():
    return {
        "voice_input": bool(credentials()),
        "voice_output": bool(credentials() or shutil.which("espeak-ng")),
        "address_lookup": bool(geocoding_key()),
        "ward_lookup": bool(ward_boundaries(WARD_FILE)),
        "categories": public_catalog(),
    }


@app.post("/api/location/lookup")
async def location_lookup(request: LocationLookup):
    return await lookup_location(request)


@app.post("/api/interpret")
def interpret_turn(request: InterpretationRequest):
    return interpret(request)


@app.post("/api/cases", status_code=201)
def create_case(request: CaseRequest):
    if not location_ready(request) or not request.issues:
        raise HTTPException(422, "Choose a location and at least one issue before submitting.")
    if not request.declaration:
        raise HTTPException(422, "Confirm the declaration before submitting.")
    try:
        evidence = [(item.name, item.media_type, item.decode()) for item in request.evidence]
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if sum(len(item[2]) for item in evidence) > MAX_EVIDENCE_BYTES:
        raise HTTPException(413, "Keep all attachments under 10 MB in total.")
    try:
        return store.save(request, evidence)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


def require_case(case_id: UUID):
    report = store.case(case_id)
    if report is None:
        raise HTTPException(404, "Report not found.")
    return report


@app.get("/api/cases/{case_id}")
def get_case(case_id: UUID):
    return require_case(case_id)


@app.get("/api/cases/{case_id}/evidence/{attachment_id}")
def get_evidence(case_id: UUID, attachment_id: int):
    attachment = store.evidence(case_id, attachment_id)
    if attachment is None:
        raise HTTPException(404, "Attachment not found.")
    filename = quote(attachment["name"], safe="")
    return Response(attachment["payload"], media_type=attachment["media_type"], headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{filename}",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-store",
    })


@app.get("/api/ward/orders")
def ward_orders():
    return store.orders()


@app.patch("/api/ward/orders/{order_id}")
def update_order(order_id: int, request: StatusUpdate):
    order = store.update(order_id, request.status)
    if order is None:
        raise HTTPException(404, "Work order not found.")
    return order


@app.post("/api/voice/transcribe")
async def voice_input(audio: UploadFile = File(...)):
    if not credentials():
        raise HTTPException(503, "ElevenLabs key not set. Continue with typed input.")
    payload = await audio.read(MAX_AUDIO_BYTES + 1)
    if not payload:
        raise HTTPException(422, "Record a short voice clip first.")
    if len(payload) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "The recording is too long. Try a shorter clip.")
    return {"text": await transcribe(payload, audio.filename or "report.webm",
                                     audio.content_type or "application/octet-stream")}


async def spoken_reply(text: str):
    audio, media_type = await speak(text)
    return Response(audio, media_type=media_type, headers={"Cache-Control": "no-store"})


@app.post("/api/voice/review")
async def voice_review(draft: VoiceReview):
    return await spoken_reply(spoken_draft(draft, repeat=draft.repeat))


@app.get("/api/voice/cases/{case_id}")
async def voice_status(case_id: UUID):
    report = require_case(case_id)
    summary = " ".join(spoken_status(order) for order in report["orders"])
    return await spoken_reply(summary)


if DIST.is_dir():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")


@app.get("/", include_in_schema=False)
@app.get("/ward", include_in_schema=False)
def frontend():
    page = DIST / "index.html"
    if not page.is_file():
        raise HTTPException(503, "Build the frontend first or start the Docker Compose project.")
    return FileResponse(page)
