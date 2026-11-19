# policies/ — 서경대 규정 RAG 코퍼스

출처: 서경대학교 학칙(2026학년도 요람) + 규정집(2024. 9. 1. 기준)의 시험 및 성적·휴·복학·장학금 지급 규정 + 학교 휴·복학 운영 안내(FAQ·학기별 공지·2026 학사일정). 규정은 부칙·서식 제외, 개정 이력 표기 제거.

| 파일 | 규정 | 조항 수 | policy_id 접두사 |
|---|---|---|---|
| sku_hakchik.md | 서경대학교 학칙 (2026학년도 요람) | 111 | SKU-HAKCHIK- |
| sku_exam_grade.md | 시험 및 성적에 관한 규정 | 11 | SKU-GRADE- |
| sku_leave_return.md | 휴·복학에 관한 규정 | 11 | SKU-LEAVE- |
| sku_scholarship.md | 장학금 지급 규정 (+ 별표 1 장학금 종류) | 20 | SKU-SCHOLAR- |
| sku_course_registration.md | 수강신청에 관한 시행세칙 (재수강) | 15 | SKU-SUGANG- |
| sku_academic_warning.md | 학사경고 및 학사경고 제적에 관한 규정 | 3 | SKU-WARN- |
| sku_class_operation.md | 수업 운영에 관한 규정 (+ 별표 1 유고결석) | 20 | SKU-CLASS- |
| sku_library.md | 학술정보관 규정 | 24 | SKU-LIB- |
| sku_readmission_bylaw.md | 재입학에 관한 시행세칙 (2026학년도 요람) | 8 | SKU-READMIT- |
| sku_faq_leave_return.md | 휴·복학 운영 안내 | 12 | SKU-FAQ-001~012 |
| sku_faq_academic.md | 성적·장학·출결·열람실 운영 안내 | 9 | SKU-FAQ-013~021 |

합계 244개 (규정 223 + 운영 안내 21).

## 형식
- `.md`: 사람이 읽는 원본. 조항마다 `## 제N조(제목)` + 메타 주석
  `<!-- policy_id | categories | chapter | page -->`
- `chunks.jsonl`: 인덱싱용. 한 줄 = 한 조항(청크)
  `policy_id, version, regulation, chapter, article, title, section, categories, text, source_page, source_url`
  (규정은 `source_page`, 운영 안내는 `source_url`에 출처)

## categories
`leave`, `return`, `grade`, `attendance`, `scholarship`, `seat`, `enrollment`, `general` (복수 가능)
→ `search_policy(query, category)`의 필터로 사용.

## 인덱싱 예시
```python
chunks = [json.loads(l) for l in open("policies/chunks.jsonl", encoding="utf-8")]
docs = [f"{c['section']} {c['text']}" for c in chunks]   # 제목을 본문 앞에 붙여 인덱싱
```

## 주의
- PDF 줄바꿈 복원 과정에서 띄어쓰기가 일부 어색할 수 있음 (검색에는 영향 거의 없음).
- 학칙은 2026학년도 요람 기준. 시험·성적, 휴·복학, 장학 규정은 요람에 없어 2024. 9. 1. 규정집 기준이며, 개정 여부는 학교 홈페이지의 최신 규정집으로 확인할 것.

## rules/ — Rule Engine 판정 기준
| 파일 | 내용 |
|---|---|
| leave.json | 일반휴학·재휴학 (1회 1학기, 연속 4학기, 통산 10학기, 입학·편입·재입학 학기 불가, 일반휴학은 신청 시작~개시 90일·재휴학은 정규 신청기간만, 중복·번복 불가) |
| return.json | 복학 (휴학 상태, 학사일정 신청 시작~수업일수 1/4선, 중복·번복 불가) |
| scholarship.json | 공통 규칙(학사경고·대상 학기 재학·정규학기 8학기 이내·기간·중복) + 장학금 16종 (신청 방법 AUTO_SELECTION/PORTAL/EMAIL/NOTICE, 판정 ELIGIBLE/NEEDS_VERIFICATION/PENDING_GRADES/NOT_ELIGIBLE, 파생값 target_semester_no·basis_term 정의) |
| grade.json | 평점 환산·소수 셋째 자리 절사, 재수강·학점포기 제외, 학사경고(9학기 이상 10학점 미만 예외), 출석미달(설명용) |
| seat.json | 이용 자격(재학·휴학생), 휴관일(토·일·공휴일, 운영일 예외는 DB `library_operation_days`), 자유열람실 06:00~23:00(시험기간 24시간 개방 가능) + 1인 1좌석 등 데모 가정 |

- 각 규칙의 `source`는 `chunks.jsonl`의 `policy_id`. 규정에 없는 값은 `DEMO_ASSUMPTION`.
- 판정 결과를 반환할 때 `source`를 함께 돌려주면 GPT가 근거 조항을 인용할 수 있다.
- 휴학 신청은 포털 온라인 대상(일반휴학·재휴학·일반 복학)만 지원. 군입대·질병·출산·창업휴학, 군제대 복학은 RAG 안내만 제공.
- 운영 안내(`SKU-FAQ-*`)는 학기마다 바뀔 수 있으므로 새 학기 공지가 나오면 갱신할 것.
