from datetime import date, datetime

import numpy as np
import pytest

from backend.db.seed import build_database
from backend.db.session import make_engine
from backend.nlp.entity import EntityResolver, ResolutionStatus
from backend.services.contracts import ServiceContext
from backend.services.demo_settings import KST


F, B, M = 6, 2, 13
DEMO = date(2026, 11, 16)


class FakeEncoder:
    model_name = "fake"
    model_revision = "fake"
    dimension = 2
    max_seq_length = 128
    tokenizer = None

    def encode_documents(self, texts):
        return np.tile(np.array([[1.0, 0.0]], dtype=np.float32), (len(texts), 1))

    def encode_query(self, text):
        return np.array([1.0, 0.0], dtype=np.float32)


def context(student_id):
    return ServiceContext(student_id, DEMO, datetime(2026, 11, 16, 12, tzinfo=KST))


@pytest.fixture
def engine(db_path):
    build_database(db_path)
    engine = make_engine(db_path)
    yield engine
    engine.dispose()


@pytest.fixture
def conn(engine):
    with engine.connect() as connection:
        yield connection


def test_student_f_course_scope_and_real_seed_cases(conn):
    resolver = EntityResolver(encoder=FakeEncoder())

    assert resolver.resolve_course(conn, context(F), "AI개론").resolved.entity_id == 7
    assert resolver.resolve_course(conn, context(F), "AI101").resolved.entity_id == 7
    assert resolver.resolve_course(conn, context(F), "AI101 01").resolved.entity_id == 7

    outside = resolver.resolve_course(conn, context(F), "AI101 02")
    assert outside.status is ResolutionStatus.NOT_FOUND

    unrelated = resolver.resolve_course(conn, context(F), "운영체제")
    assert unrelated.status is not ResolutionStatus.RESOLVED
    assert all(candidate.entity_id != 11 for candidate in unrelated.candidates)


def test_student_b_and_student_m_term_scope(conn):
    resolver = EntityResolver(encoder=FakeEncoder())
    assert resolver.resolve_course(conn, context(B), "AI개론").resolved.entity_id == 8

    ambiguous = resolver.resolve_course(conn, context(M), "데이터베이스")
    assert ambiguous.status is ResolutionStatus.AMBIGUOUS_ENTITY
    assert {candidate.entity_id for candidate in ambiguous.candidates} == {2, 17}

    assert resolver.resolve_course(conn, context(M), "2026-1 데이터베이스").resolved.entity_id == 2
    assert resolver.resolve_course(conn, context(M), "2026-2 데이터베이스").resolved.entity_id == 17


def test_scholarship_documents_use_real_seed_ids(conn):
    resolver = EntityResolver(encoder=FakeEncoder())
    result = resolver.resolve_scholarship(conn, context(F), "면학A")
    assert result.status is ResolutionStatus.RESOLVED
    assert result.resolved.entity_id == 4
    assert resolver.resolve_scholarship(conn, context(F), "면학B").resolved.entity_id == 5
