"""One chat turn: save the question, run the provider with the user's toolbox, stream events, save the answer."""
from __future__ import annotations

import json
import logging
from collections.abc import Iterator

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import ChatMessage, User
from .prompt import build_system
from .providers import LLMProvider, get_provider
from .tools import TOOL_SPECS, Toolbox

log = logging.getLogger("khazzan.chat")
HISTORY_TURNS = 10
RESULT_LOG_CHARS = 4000


def history(db: Session, user_id: int, limit: int = HISTORY_TURNS * 2) -> list[dict]:
    rows = db.execute(select(ChatMessage).where(ChatMessage.user_id == user_id,
                                                ChatMessage.role.in_(("user", "assistant")))
                      .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc()).limit(limit)).scalars().all()
    msgs = [{"role": r.role, "content": r.content} for r in reversed(rows) if r.content]
    while msgs and msgs[0]["role"] != "user":       # the API wants the conversation to start with the user
        msgs.pop(0)
    return msgs


def chat_turn(db: Session, user: User, message: str, lang: str | None = None,
              provider: LLMProvider | None = None) -> Iterator[dict]:
    """Yields events: tool / text / error, then done (with the provider name)."""
    s = get_settings()
    provider = provider or get_provider()
    past = history(db, user.id)
    db.add(ChatMessage(user_id=user.id, role="user", content=message))
    db.commit()

    box = Toolbox(db, user.id, lang or user.language)
    text, calls, error = "", [], None
    try:
        for ev in provider.run(build_system(user.name, s.app_timezone), past, message, TOOL_SPECS, box.run):
            if ev["type"] == "text":
                text += ev["delta"]
            elif ev["type"] == "tool":
                res = json.dumps(ev["result"], ensure_ascii=False, default=str)
                calls.append({"name": ev["name"], "args": ev["args"], "result": res[:RESULT_LOG_CHARS]})
            elif ev["type"] == "error":
                error = ev["message"]
            yield ev
    except Exception as e:  # provider bug or config error: tell the client, keep the server alive
        log.exception("chat provider failed")
        error = str(e)
        yield {"type": "error", "message": "chat failed"}
    db.add(ChatMessage(user_id=user.id, role="assistant", content=text, tool_calls=calls or None))
    db.commit()
    yield {"type": "done", "provider": provider.name, "error": error}
