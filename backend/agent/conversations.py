"""Single-loop memory store. Metadata locks never span external calls."""
from __future__ import annotations

import asyncio
import copy
from uuid import uuid4

from .conversation import (BoundaryError, Conversation, OperationLease, CleanupPlan,
                           PrepareCorrelation, check_owner, nonempty)


class ConversationStore:
    def __init__(self):
        self._records = {}
        self._lock = asyncio.Lock()
        self._generation = 0
        self._store_epoch = 0
        self._session_epochs = {}

    def _owned(self, owner, conversation_id):
        check_owner(owner)
        if not nonempty(conversation_id):
            raise BoundaryError("INVALID_PARAMETER")
        record = self._records.get(conversation_id)
        if record is None or record.owner != owner:
            raise BoundaryError("NOT_FOUND")
        return record

    def _lease(self, record, operation_id):
        return OperationLease(record.conversation_id, record.generation, operation_id,
                              self._store_epoch, self._session_epochs.get(record.owner, 0))

    async def admit(self, owner, conversation_id=None):
        check_owner(owner)
        async with self._lock:
            if conversation_id is None:
                self._generation += 1
                record = Conversation("c_" + uuid4().hex, owner, self._generation)
                self._records[record.conversation_id] = record
            else:
                record = self._owned(owner, conversation_id)
            if record.busy_operation_id is not None:
                return record.conversation_id, None
            record.busy_operation_id = uuid4().hex
            return record.conversation_id, self._lease(record, record.busy_operation_id)

    def current(self, lease):
        record = self._records.get(lease.conversation_id)
        if (record is None or record.generation != lease.generation
                or self._store_epoch != lease.store_epoch
                or self._session_epochs.get(record.owner, 0) != lease.session_epoch
                or lease.operation_id is not None and record.busy_operation_id != lease.operation_id):
            raise BoundaryError("NOT_FOUND")
        return record

    def is_current(self, lease):
        try:
            self.current(lease)
            return True
        except BoundaryError:
            return False

    async def snapshot(self, owner, conversation_id):
        async with self._lock:
            record = self._owned(owner, conversation_id)
            return copy.deepcopy(record), self._lease(record, None)

    async def release(self, lease):
        async with self._lock:
            if self.is_current(lease):
                self.current(lease).busy_operation_id = None

    async def invalidate(self, scope, owner=None, conversation_id=None):
        if scope != "runtime":
            check_owner(owner)
        async with self._lock:
            if scope == "conversation":
                records = [self._owned(owner, conversation_id)]
            elif scope == "session":
                records = [r for r in self._records.values() if r.owner == owner]
                self._session_epochs[owner] = self._session_epochs.get(owner, 0) + 1
            elif scope == "runtime":
                records = list(self._records.values())
                self._store_epoch += 1
            else:
                raise BoundaryError("INVALID_PARAMETER")
            refs = {}
            for record in records:
                pending = record.active_turn.pending if record.active_turn else None
                correlations = list(record.inflight_prepares)
                if pending:
                    correlations.append(PrepareCorrelation(record.owner, record.conversation_id,
                                                           pending.call_id, pending.action_id))
                for ref in correlations:
                    key = (ref.owner, ref.conversation_id, ref.call_id)
                    if key not in refs or ref.action_id is not None:
                        refs[key] = ref
                del self._records[record.conversation_id]
            return CleanupPlan(len(records), tuple(copy.deepcopy(list(refs.values()))))
