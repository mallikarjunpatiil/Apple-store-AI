import json
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..agent.orchestrator import (
    get_or_create_session,
    run_chat_turn,
    run_chat_turn_stream,
)
from ..auth import get_current_user
from ..db.models import ChatMessage, ChatSession, User
from ..db.session import AsyncSessionLocal

router = APIRouter(prefix="/api/chat", tags=["chat"])


async def get_db():
    async with AsyncSessionLocal() as session:
        yield session


class ChatRequest(BaseModel):
    user_id: uuid.UUID
    message: str
    session_id: Optional[uuid.UUID] = None
    history: Optional[list[dict[str, str]]] = None


class CreateSessionRequest(BaseModel):
    user_id: uuid.UUID
    title: Optional[str] = "New Shopping Session"


@router.post("")
async def send_chat_message(
    req: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if req.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Forbidden")
    user = await db.scalar(select(User).where(User.id == current_user.id))
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    chat_session = await get_or_create_session(db, user.id, req.session_id)
    result = await run_chat_turn(
        db, user, chat_session, req.message, client_history=req.history
    )
    return result


@router.post("/stream")
async def stream_chat_message(
    req: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if req.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Forbidden")
    user = await db.scalar(select(User).where(User.id == current_user.id))
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    chat_session = await get_or_create_session(db, user.id, req.session_id)

    async def event_generator():
        async for event in run_chat_turn_stream(
            db, user, chat_session, req.message, client_history=req.history
        ):
            yield f"data: {json.dumps(event)}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.get("/sessions")
async def list_sessions(
    user_id: uuid.UUID = Query(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Forbidden")
    sessions = (
        await db.scalars(
            select(ChatSession)
            .where(ChatSession.user_id == current_user.id)
            .order_by(ChatSession.updated_at.desc())
        )
    ).all()
    return [
        {
            "id": str(s.id),
            "title": s.title,
            "summary": s.summary,
            "created_at": s.created_at.isoformat(),
            "updated_at": s.updated_at.isoformat(),
        }
        for s in sessions
    ]


@router.post("/sessions")
async def create_session(
    req: CreateSessionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if req.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Forbidden")

    s = ChatSession(user_id=current_user.id, title=req.title or "New Shopping Session")
    db.add(s)
    await db.commit()
    await db.refresh(s)
    return {
        "id": str(s.id),
        "title": s.title,
        "created_at": s.created_at.isoformat(),
    }


@router.get("/sessions/{session_id}/messages")
async def get_session_messages(
    session_id: uuid.UUID,
    user_id: uuid.UUID = Query(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Forbidden")
    chat_session = await db.scalar(
        select(ChatSession).where(
            ChatSession.id == session_id, ChatSession.user_id == current_user.id
        )
    )
    if not chat_session:
        raise HTTPException(status_code=404, detail="Session not found")

    msgs = (
        await db.scalars(
            select(ChatMessage)
            .where(
                ChatMessage.session_id == session_id,
                ChatMessage.role.in_(["user", "assistant"]),
                ChatMessage.content.is_not(None),
            )
            .order_by(ChatMessage.created_at.asc())
        )
    ).all()

    return [
        {
            "id": str(m.id),
            "role": m.role,
            "content": m.content,
            "thinking_steps": m.thinking_steps or [],
            "created_at": m.created_at.isoformat(),
        }
        for m in msgs
    ]
