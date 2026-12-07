"""The assistant ("Ask"): everyone signed in can ask; answers stay within each person's permissions."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import db_dep
from app.deps import current_user
from app.models import AssistantQuestion, User
from app.services import assistant
from app.services.access import require_roles

router = APIRouter()


class Question(BaseModel):
    question: str = Field(max_length=600)
    # The page the person is on (e.g. /faults?fault=…, /equipment/…): "this" and "it" refer to what is on it.
    page: str = Field(default="", max_length=400)


class Feedback(BaseModel):
    helpful: bool


@router.post("/api/v1/assistant/ask")
def ask(req: Question, user: User = Depends(current_user), db: Session = Depends(db_dep)):
    return assistant.ask(db, user, req.question, req.page)


@router.post("/api/v1/assistant/{question_id}/feedback")
def feedback(question_id: str, req: Feedback, user: User = Depends(current_user), db: Session = Depends(db_dep)):
    row = db.get(AssistantQuestion, question_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Question not found")
    row.helpful = int(req.helpful)
    db.commit()
    return {"id": row.id, "helpful": req.helpful}


@router.get("/api/v1/admin/assistant")
def recent_questions(user: User = Depends(current_user), db: Session = Depends(db_dep)):
    """What people asked, whether the model wrote it, and their feedback: for checking quality."""
    require_roles(user, "system_administrator")
    rows = db.scalars(select(AssistantQuestion).order_by(AssistantQuestion.created_at.desc()).limit(100)).all()
    names = {person.id: person.display_name for person in db.scalars(select(User).where(User.id.in_({row.user_id for row in rows})))}
    return [{
        "id": row.id, "at": row.created_at.isoformat() if row.created_at else None, "who": names.get(row.user_id, ""),
        "question": row.question, "answer": row.answer, "used_ai": bool(row.used_ai), "model": row.model, "error": row.error,
        "helpful": None if row.helpful is None else bool(row.helpful), "sources": len(json.loads(row.sources or "[]")),
    } for row in rows]
