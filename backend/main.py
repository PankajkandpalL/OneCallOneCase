from contextlib import asynccontextmanager
import os
from pathlib import Path
import shutil
from uuid import UUID

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .domain import Draft, InterpretationRequest, SPOKEN_STATUSES, Status, interpret, spoken_draft
from .store import Store
from .voice import MAX_AUDIO_BYTES, credentials, speak, transcribe

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "frontend" / "dist"
store = Store(Path(os.getenv("CASE_DB_PATH", str(ROOT / "data" / "cases.sqlite3"))))


@asynccontextmanager
async def lifespan(_app):
    store.initialize()
    yield


app = FastAPI(title="One Call, One Case", lifespan=lifespan)


class CaseRequest(Draft):
    id: UUID


class StatusUpdate(BaseModel):
    status: Status


@app.get("/api/config")
def config():
    return {
        "voice_input": bool(credentials()),
        "voice_output": bool(credentials() or shutil.which("espeak-ng")),
    }


@app.post("/api/interpret")
def interpret_turn(request: InterpretationRequest):
    return interpret(request)


@app.post("/api/cases", status_code=201)
def create_case(request: CaseRequest):
    if not request.gate or not request.issues:
        raise HTTPException(422, "Choose a location and at least one issue before submitting.")
    try:
        return store.save(request.id, request)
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
async def voice_review(draft: Draft):
    return await spoken_reply(spoken_draft(draft))


@app.get("/api/voice/cases/{case_id}")
async def voice_status(case_id: UUID):
    report = require_case(case_id)
    summary = " ".join(SPOKEN_STATUSES[order["issue"]][order["status"]] for order in report["orders"])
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
