"""Resolve the session student's live demo settings and academic terms for each request."""
from backend.services import terms
from backend.services.demo_settings import create_service_context
from .conversation import RuntimeContext, check_owner
from .system_prompt import SYSTEM_PROMPT


class ServiceContextProvider:
    def __init__(self, engine, root):
        self.engine = engine
        self.root = root

    async def current(self, owner):
        check_owner(owner)
        ctx = create_service_context(owner.student_id, root=self.root)
        with self.engine.connect() as conn:
            return RuntimeContext(SYSTEM_PROMPT, ctx.demo_date.isoformat(),
                                  terms.current_term_id(conn, ctx.demo_date),
                                  terms.next_term_id(conn, ctx.demo_date))
