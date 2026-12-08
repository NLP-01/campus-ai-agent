"""ContextProvider implementation (A-02b): demo date and current/next term for every model request."""
from __future__ import annotations

import asyncio
from collections.abc import Mapping
from pathlib import Path

from sqlalchemy import Engine

from backend.services import terms
from backend.services.demo_settings import load_settings

from .conversation import RuntimeContext, SessionOwner, check_owner
from .system_prompt import SYSTEM_PROMPT


class DemoRuntimeContext:
    """Reads the stored demo settings and the term table on every call, so admin changes to
    `demo_date` apply from the next model request (constitution V, API_SPEC 7장)."""

    def __init__(self, engine: Engine, *, root: Path | None = None, environ: Mapping[str, str] | None = None,
                 base_instructions: str = SYSTEM_PROMPT):
        self._engine = engine
        self._root = root
        self._environ = environ
        self._base_instructions = base_instructions

    def _load(self) -> RuntimeContext:
        demo_date = load_settings(root=self._root, environ=self._environ).demo_date
        with self._engine.connect() as conn:
            current, upcoming = terms.current_term_id(conn, demo_date), terms.next_term_id(conn, demo_date)
        return RuntimeContext(self._base_instructions, demo_date.isoformat(), current, upcoming)

    async def current(self, owner: SessionOwner) -> RuntimeContext:
        check_owner(owner)
        return await asyncio.to_thread(self._load)
