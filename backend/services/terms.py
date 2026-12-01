"""Term list and `demo_date`-based current/next term lookup (B-05, API_SPEC 4장)."""
from __future__ import annotations

from datetime import date

from sqlalchemy import Connection, text

from backend.services.contracts import ServiceContext, TermId, TermsResponse


def current_term_id(conn: Connection, demo_date: date) -> TermId | None:
    """Term whose start and end dates include `demo_date`; None between terms.

    Takes `demo_date` instead of `ctx` so callers without a student can use it too.
    """
    return conn.execute(
        text("SELECT term_id FROM academic_terms WHERE start_date <= :day AND :day <= end_date"
             " ORDER BY start_date DESC LIMIT 1"),
        {"day": demo_date.isoformat()},
    ).scalar_one_or_none()


def next_term_id(conn: Connection, demo_date: date) -> TermId | None:
    """Nearest term that has not started by `demo_date` (API_SPEC 4장); None when there is none."""
    return conn.execute(
        text("SELECT term_id FROM academic_terms WHERE start_date > :day ORDER BY start_date LIMIT 1"),
        {"day": demo_date.isoformat()},
    ).scalar_one_or_none()


def list_terms(conn: Connection, ctx: ServiceContext) -> TermsResponse:
    """All terms, oldest first, with the current and next term IDs."""
    rows = conn.execute(text("SELECT term_id, academic_year, semester FROM academic_terms ORDER BY start_date"))
    return {
        "terms": [{"term_id": row.term_id, "label": f"{row.academic_year}학년도 {row.semester}학기"}
                  for row in rows],
        "current_term_id": current_term_id(conn, ctx.demo_date),
        "next_term_id": next_term_id(conn, ctx.demo_date),
    }
