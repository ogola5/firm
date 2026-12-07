"""Repeat faults: "last time" on the fault page, "is it the same as ...?" while reporting, and "same as" links."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import db_dep
from app.deps import current_user
from app.models import User
from app.schemas import SameAsRequest
from app.services import repeats
from app.services.access import require_roles
from app.services.fault_operations import REPORTING_ROLES, get_fault_in_scope

router = APIRouter()


@router.get("/api/v1/faults/{fault_id}/repeat")
def fault_repeat(fault_id: str, user: User = Depends(current_user), db: Session = Depends(db_dep)):
    fault = get_fault_in_scope(db, user, fault_id)
    return repeats.repeat_payload(db, user, fault)


@router.get("/api/v1/intelligence/possible-repeats")
def possible_repeats(q: str = "", equipment_id: str | None = None, user: User = Depends(current_user),
                     db: Session = Depends(db_dep)):
    # Operations, technical staff and managers: whoever can report a breakdown.
    require_roles(user, *REPORTING_ROLES)
    return repeats.possible_repeats(db, user, q, equipment_id or None)


@router.post("/api/v1/faults/{fault_id}/same-as")
def same_as(fault_id: str, req: SameAsRequest, user: User = Depends(current_user), db: Session = Depends(db_dep)):
    result = repeats.link(db, user, fault_id, req.earlier_fault_id, req.note)
    db.commit()
    return result
