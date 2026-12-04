"""Chat endpoint: POST /api/v1/chat streams Server-Sent Events."""
from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..chat.service import chat_turn
from ..db import get_db
from ..deps import get_current_user
from ..models import ChatMessage, User

router = APIRouter(prefix="/api/v1/chat", tags=["chat"])


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    language: Literal["ar", "en"] | None = None


class ChatMessageOut(BaseModel):
    id: int
    role: str
    content: str
    tool_calls: list | None
    created_at: str


def _sse(ev: dict) -> str:
    if ev.get("type") == "tool":            # the browser only needs the tool name and arguments
        ev = {"type": "tool", "name": ev["name"], "args": ev["args"]}
    return f"data: {json.dumps(ev, ensure_ascii=False, default=str)}\n\n"


@router.post("", description="Streams `text/event-stream`: `data: {\"type\": \"tool\"|\"text\"|\"error\"|\"done\", ...}`")
def chat(body: ChatIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    def gen():
        for ev in chat_turn(db, user, body.message.strip(), body.language):
            yield _sse(ev)
    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/history", response_model=list[ChatMessageOut])
def get_history(limit: int = Query(50, ge=1, le=500), user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    rows = db.execute(select(ChatMessage).where(ChatMessage.user_id == user.id)
                      .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc()).limit(limit)).scalars().all()
    return [ChatMessageOut(id=r.id, role=r.role, content=r.content,
                           tool_calls=[{"name": c["name"], "args": c.get("args")} for c in (r.tool_calls or [])] or None,
                           created_at=r.created_at.isoformat()) for r in reversed(rows)]


@router.delete("/history", status_code=204)
def clear_history(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.execute(delete(ChatMessage).where(ChatMessage.user_id == user.id))
    db.commit()
    return Response(status_code=204)
