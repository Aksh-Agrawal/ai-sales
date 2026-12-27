import asyncio
import json
import logging

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from .. import agent, voice
from ..commerce import BusinessError, require, settings
from ..db import Sessions, row
from ..models import CallSession, ToolExecutionLog
from ..schemas import ConfirmationInput, SpeechInput, TurnInput
from . import DB, write_lock

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["Calls"])


@router.post("/sessions", status_code=201)
def start_call(db: DB):
    return agent.start_session(db) | {"voice_provider": voice.voice_provider()}


class SpeechResponse(StreamingResponse):
    def __init__(self, chunks, first):
        self.upstream = chunks

        async def body():
            yield first
            async for chunk in chunks:
                yield chunk

        super().__init__(body(), media_type="audio/mpeg", headers={
            "Cache-Control": "no-store", "X-Accel-Buffering": "no",
        })

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            await self.upstream.aclose()


@router.post("/sessions/{session_id}/speech")
async def call_speech(session_id: str, payload: SpeechInput, db: DB, request: Request):
    if require(db, CallSession, session_id).ended_at:
        raise BusinessError("This call has ended", 409)
    language = settings(db)["language"]
    db.rollback()
    client = getattr(request.app.state, "http_client", None)
    chunks = voice.audio_chunks(payload.text, client=client, language=language)
    # Check the upstream status and its first chunk before committing audio headers.
    try:
        async with asyncio.timeout(voice.FIRST_AUDIO_TIMEOUT):
            first = await anext(chunks)
    except TimeoutError as exc:
        raise BusinessError("Cloud speech took too long to start", 503) from exc
    return SpeechResponse(chunks, first)


@router.get("/sessions")
def sessions(db: DB):
    return [
        {"id": call.id, "started_at": row(call)["started_at"], "ended_at": row(call)["ended_at"],
         "summary": call.summary, "intent": call.context.get("intent")}
        for call in db.scalars(select(CallSession).order_by(CallSession.started_at.desc()).limit(500))
    ]


@router.get("/sessions/{session_id}")
def session_details(session_id: str, db: DB):
    data = agent.call_details(db, require(db, CallSession, session_id))
    return data | {"pending": None}


@router.post("/sessions/{session_id}/resume")
def resume_call(session_id: str, db: DB):
    call = require(db, CallSession, session_id)
    if call.ended_at:
        raise BusinessError("This call has ended", 409)
    return agent.call_details(db, call) | {"language": settings(db)["language"], "voice_provider": voice.voice_provider()}


@router.post("/sessions/{session_id}/turn")
async def conversation(session_id: str, payload: TurnInput):
    events = asyncio.Queue()

    async def emit(event, data):
        await events.put((event, data))

    async def execute():
        async with agent.session_lock(session_id):
            try:
                with Sessions() as db:
                    await agent.turn(db, session_id, payload, emit)
            except BusinessError as exc:
                await emit("error", {"message": str(exc), "data": exc.details})
            except Exception:
                logger.exception("Agent session failed")
                await emit("error", {"message": "The agent could not complete this turn"})
            finally:
                await events.put(None)

    async def stream():
        task = asyncio.create_task(execute())
        try:
            while True:
                try:
                    event = await asyncio.wait_for(events.get(), 12)
                except TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                if event is None:
                    break
                name, data = event
                yield f"event: {name}\ndata: {json.dumps(data)}\n\n"
        finally:
            # Keep a disconnected turn serialized with any following turn or end request.
            await asyncio.shield(task)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/sessions/{session_id}/confirm")
async def confirmation(session_id: str, payload: ConfirmationInput, db: DB):
    async with agent.session_lock(session_id):
        write_lock(db)
        return agent.confirm(db, require(db, CallSession, session_id), payload.token, payload.accepted)


@router.post("/sessions/{session_id}/end")
async def end_call(session_id: str, db: DB):
    async with agent.session_lock(session_id):
        return agent.end_session(db, require(db, CallSession, session_id))


@router.delete("/sessions/{session_id}")
async def delete_call(session_id: str, db: DB):
    async with agent.session_lock(session_id):
        call = require(db, CallSession, session_id)
        if call.ended_at is None:
            raise BusinessError("End the session before deleting the transcript", 409)
        db.delete(call)
        db.commit()
        return {"deleted": True}


@router.get("/activity")
def activity(db: DB, tool: str | None = None, success: bool | None = None):
    stmt = select(ToolExecutionLog).order_by(ToolExecutionLog.id.desc()).limit(250)
    if tool:
        stmt = stmt.where(ToolExecutionLog.tool == tool)
    if success is not None:
        stmt = stmt.where(ToolExecutionLog.success == success)
    return [row(log) for log in db.scalars(stmt)]
