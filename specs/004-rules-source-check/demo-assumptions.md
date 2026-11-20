# 남은 데모 가정 값 보고 (B-03, 팀 합의 대상)

**작성일**: 2026-11-20 · **근거**: `docs/DB_SPEC.md` 7장 학기 시드 표의 `*`(학사일정에 없어 정한 데모 가정), `backend/db/seed_data.py` `TERMS`

> 값은 B-03에서 변경하지 않았다. 변경하려면 팀 합의 후 `docs/DB_SPEC.md` 7장 → `backend/db/seed_data.py` → 테스트(`test_terms_match_db_spec_table`) 순으로 고친다(헌장: 문서 선행).

두 출처의 값은 서로 같다(2026-11-20 확인, `tests/integration/test_seed_contents.py::test_terms_match_db_spec_table` 통과).

## 팀 합의 대상

| # | 항목 | 현재 값 | 쓰는 규칙·처리 | 영향 |
|---|---|---|---|---|
| 1 | 2026-1 휴·복학 정규 신청기간 | 2026-01-19 ~ 2026-01-30 | `LEAVE-APPLICATION-WINDOW`(시작일), `LEAVE-RE-LEAVE-WINDOW`(시작~마감), `RETURN-APPLICATION-WINDOW`(시작일) | 대상 학기가 2026-1일 때만 쓰인다. 기본 데모 날짜(2026-11-16)의 판정 대상은 2026-2·2027-1이라 현재 시나리오 결과에는 영향이 없다 |
| 2 | 2027-1 개강일 | 2027-03-02 | `LEAVE-APPLICATION-WINDOW`(마감 = 개강일 + 90일), `apply_term_transitions()`의 학적 반영·학기 전환 시점(DB_SPEC 3.2) | 시나리오 10·13(2027-03-02에 `ON_LEAVE`/`ENROLLED` 반영), 2027-1 일반휴학 마감일, 장학 대상 학기 선택("아직 시작하지 않은 가장 가까운 학기") |
| 3 | 2027-1 1/4선 | 2027-03-29 | `RETURN-APPLICATION-WINDOW`(마감 = `quarter_line_date`) | 2027-1 복학 신청 마감 |

## 참고 (합의 대상으로 지정되지 않음)

**학기 시드의 다른 `*` 값**

| 항목 | 현재 값 |
|---|---|
| 이전 학기 2022-2 ~ 2025-2 전체 일정 | 1학기 03-02~08-31(신청 01-19~01-30, 1/4선 03-27, 성적발표 07-03), 2학기 09-01~다음 해 2월 말일(신청 07-20~07-31, 1/4선 09-29, 성적발표 다음 해 01-04). 입학·휴학 참조용, 수강 기록 없음 |
| 2027-1 성적발표일 | 2027-07-02 |
| 면학A·희망플러스 신청기간 | 2027-01-26 ~ 2027-02-02 |
| 면학B 신청기간 | 2027-03-16 ~ 2027-03-27 (기본 시나리오에서는 기간 외) |

**규칙 JSON의 `DEMO_ASSUMPTION` (6건)**

| 파일 | 위치 | 내용 |
|---|---|---|
| `grade.json` | `GPA-PNP` | P/NP 과목 MVP 미지원 (`SKU-HAKCHIK-050`과 함께) |
| `scholarship.json` | `SCH-NO-DUPLICATE` | 같은 장학금 중복 신청 불가 |
| `seat.json` | `SEAT-ONE-PER-STUDENT` | 1인 1좌석 |
| `seat.json` | `SEAT-AVAILABLE` | 비활성·사용 중 좌석 발급 불가 |
| `seat.json` | `info_only` 이용시간·연장 | 반납 전까지 계속 사용으로 단순화 |
| `seat.json` | `info_only` 반납 | 휴관일·운영시간과 무관하게 반납 가능 |
