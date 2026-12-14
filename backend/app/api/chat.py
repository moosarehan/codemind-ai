"""AI chat endpoints (blocking and Server-Sent Events) + reflection reports + graph structure."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.common import sse
from app.core.security import chat_rate_limit, get_current_user, require_conversation
from app.database.models import Conversation, Message, ReflectionReport, User
from app.database.session import get_db
from app.self_rag.graph import EDGES, NODES
from app.self_rag.runner import ThreadBusy, get_graph, run_turn

router = APIRouter(prefix="/api", tags=["chat"])


class ChatIn(BaseModel):
    thread_id: str = Field(max_length=64)
    message: str = Field(min_length=1, max_length=4000)


@router.post("/chat")
async def chat(body: ChatIn, request: Request, user: User = Depends(chat_rate_limit), db: Session = Depends(get_db)):
    require_conversation(db, user, body.thread_id)
    db.close()
    graph = await get_graph(request.app.state.checkpoints)
    try:
        return await run_turn(graph=graph, user_id=user.id, thread_id=body.thread_id, question=body.message)
    except ThreadBusy as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


@router.post("/chat/stream")
async def chat_stream(body: ChatIn, request: Request, user: User = Depends(chat_rate_limit), db: Session = Depends(get_db)):
    """Streams reflection status events (node_start/node_end), live draft answer tokens (draft_start/token, from the
    generation nodes, explicitly unverified) and then the validated final answer (final). A draft is never sent as
    the final answer: the final event carries the answer that passed (or was finalized after) the Self-RAG checks.
    Disconnecting the client cancels the run."""
    require_conversation(db, user, body.thread_id)
    db.close()
    graph = await get_graph(request.app.state.checkpoints)
    queue: asyncio.Queue = asyncio.Queue()

    async def emit(ev: dict) -> None:
        await queue.put(ev)

    async def worker():
        try:
            res = await run_turn(graph=graph, user_id=user.id, thread_id=body.thread_id, question=body.message, emit=emit)
            await queue.put({"type": "final", "result": res})
        except ThreadBusy as exc:
            await queue.put({"type": "error", "message": str(exc), "code": "conflict"})
        except asyncio.CancelledError:
            await queue.put({"type": "error", "message": "Cancelled", "code": "cancelled"})
            raise
        except Exception as exc:  # noqa: BLE001
            await queue.put({"type": "error", "message": f"{type(exc).__name__}: {str(exc)[:300]}", "code": "internal"})

    task = asyncio.create_task(worker())

    async def stream():
        yield sse("start", {"thread_id": body.thread_id})
        try:
            while True:
                try:
                    ev = await asyncio.wait_for(queue.get(), timeout=15)
                except asyncio.TimeoutError:
                    if await request.is_disconnected():
                        task.cancel()
                        break
                    yield ": keep-alive\n\n"
                    continue
                if ev["type"] == "final":
                    yield sse("final", ev["result"])
                    break
                if ev["type"] == "error":
                    yield sse("error", ev)
                    break
                if ev["type"] in ("token", "draft_start"):
                    yield sse(ev["type"], {k: v for k, v in ev.items() if k != "type"})
                    continue
                yield sse(ev["type"], {"node": ev["node"], "event": ev.get("event")})
        finally:
            if not task.done() and await request.is_disconnected():
                task.cancel()

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/reflection/{message_id}")
def reflection_report(message_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    msg = db.get(Message, message_id)
    if not msg:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found")
    conv = db.get(Conversation, msg.conversation_id)
    require_conversation(db, user, conv.thread_id)
    rep = db.scalar(select(ReflectionReport).where(ReflectionReport.message_id == message_id))
    if not rep:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No reflection report for this message")
    return rep.report


@router.get("/graph/structure")
def graph_structure(_: User = Depends(get_current_user)):
    return {"nodes": list(NODES.keys()) + ["__start__", "__end__"],
            "edges": [{"source": a, "target": b, "label": lbl} for a, b, lbl in EDGES]}
