"""Scholarship list and single eligibility for the menu (P-01, API_SPEC 4장·4.5). Login required."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from backend import rules
from backend.api.demo import service_context
from backend.services import scholarships
from backend.services.contracts import ServiceContext

router = APIRouter(prefix="/api/scholarships", tags=["scholarships"])


@router.get("")
def list_scholarships(request: Request, target_term_id: str | None = None,
                      ctx: ServiceContext = Depends(service_context)):
    with request.app.state.engine.connect() as conn:
        return {"scholarships": scholarships.list(conn, ctx, target_term_id or None)}


@router.get("/{scholarship_id}/eligibility")
def check_scholarship(request: Request, scholarship_id: int, ctx: ServiceContext = Depends(service_context)):
    with request.app.state.engine.connect() as conn:
        return rules.check_scholarship(conn, ctx, scholarship_id)
