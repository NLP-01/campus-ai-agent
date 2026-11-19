# Implementation Plan: A-01 에이전트 툴 루프와 대화 기록

**Branch**: `001-llm-adapter` (실제 로컬 Git 브랜치; 이번 명령에서 변경하지 않음)
**Feature reference**: `002-agent-tool-loop` (setup-plan이 반환한 기능 참조)
**Date**: 2026-11-19 | **Spec**: [spec.md](spec.md)
**Input**: `specs/002-agent-tool-loop/spec.md`

**Implementation status**: Complete — 2026-11-19, 54/54 작업. 전체 오프라인 241 passed, 1 skipped.
실제 학사 서비스·G 초안 DB·REST/프론트 합류 성공을 의미하지 않는다.

## Summary

A-04의 완료 응답을 소비하는 비동기 Orchestrator와 세션별 메모리 대화를 설계한다.
배치 output 전체와 호출별 결과 슬롯을 보존하고, 한 사용자 턴의 개별 요청 8개 제한을
승인 재개까지 유지한다. 쓰기는 실행 포트를 두지 않고 G의 prepare/결정 결과와 연결한다.
같은 배치의 유효 읽기를 상대 순서대로 모두 실행한 뒤 첫 쓰기를 준비하며, raw output과 결과 슬롯은
원래 호출 순서에 고정한다. 승인 재개는 이미 완료된 같은 배치 읽기를 재실행하지 않는다.
삭제·로그아웃은 세대 무효화를 먼저 수행해 늦은 결과의 재게시와 후속 실행을 차단한다.
초기화는 ClearResult/ResetResult로 메모리 삭제 완료와 외부 정리 완료/미완료를 구분하고 실패 참조를 반환한다.
실제 REST·업무 도구·초안 DB·공통 재시도/로그는 후속 A-02/A-03/G/S/P/F에 남긴다.

## Technical Context

**Language/Version**: Python 3.14.3, 기존 가상환경과 같은 기준.
**Primary Dependencies**: 추가 없음. 표준 asyncio/dataclasses/typing.Protocol/copy/uuid/json을 사용한다.
기존 A-04의 LLMClient/LLMRequest/LLMResult/LLMError를 재사용하며 SDK를 직접 import하지 않는다.
**Storage**: 단일 프로세스 메모리. raw items·public messages·배치/슬롯·receipt를 분리한다.
DB 테이블·마이그레이션·영구 대화 파일 없음.
**Testing**: 기존 pytest 9 계열·asyncio.run, FakeModel/가상 ToolAccess/ApprovalPort,
asyncio.Event 제어 경합, 기존 HTTPX2 MockTransport와 네트워크 차단 fixture.
**Target Platform**: Windows 로컬 데모, 단일 프로세스·단일 이벤트 루프.
스레드/여러 워커 사이에 저장소를 공유하지 않는다.
**Project Type**: 후속 FastAPI 계층이 소비할 백엔드 Python 라이브러리. 이번 단계에서 endpoint를 열지 않는다.
**Performance Goals**: 개별 도구 요청 최대 8개, 정상 반복 모델 요청 최대 9회(초기 1회+결과 설명 8회),
초과 실행·중복 실행·교차 이력 유출 0건. 승인 대기 동안 모델 요청 0회.
**Constraints**: A-04 기본 medium 및 연결/읽기/전체 10/120/180초 유지.
A-04b high/300초 설정·실호출 예산은 재사용하지 않는다. 이력 무절단·무요약,
서버 demo_date/학기 컨텍스트를 매 요청 갱신, 승인 전 쓰기 0회, 모델 자동 재시도 0회.
**Scale/Scope**: 로컬 가상 학생 5~10명 규모, 대화 하나당 처리/재개 1개.
실제 승인 계층이 없는 구성은 쓰기를 준비/실행하지 않고 안전하게 중단한다.

## Constitution Check

사전 점검을 마치고 연구·설계 후 아래 결과를 다시 확인했다. 미해결 충돌이나 면제 요청은 없다.

| 원칙 | 설계 근거 | 연구 전 | 설계 후 |
|---|---|---|---|
| I 실행 우선 | 읽기 반복과 쓰기 hold/resume 연결을 먼저 확보 | PASS | PASS |
| II 승인 | write executor 없음, 첫 쓰기만 준비, G 결정+Verify 소비, 대기 1개 제한은 G 소유 | PASS | PASS |
| III 코드 판정 | 학사 계산/규칙 판정 미구현, 등록된 서비스 결과·source 원형 전달 | PASS | PASS |
| IV 내부 코퍼스 | 새 웹/검색 도구 없음, A-02 제공 도메인 지침·허용 목록만 사용 | PASS | PASS |
| V demo_date | ContextProvider를 매 모델 호출에 조회, 시계는 세대/기록 관리에만 사용 | PASS | PASS |
| VI 독립 검증 | 가짜 모델·도구·G와 제어 가능한 경합, A-04만 모델 연결 | PASS | PASS |
| VII 비밀/가상 데이터 | raw/public 분리, auth·reasoning 원문 진단 금지, 테스트는 가상값 | PASS | PASS |
| VIII 단순성 | 기존 런타임·표준 라이브러리, 신규 DB/의존성/endpoint 없음, 계약 먼저 작성 | PASS | PASS |

## Project Structure

### Documentation (this feature)

```text
specs/002-agent-tool-loop/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── agent-engine.md
│   ├── dependency-ports.md
│   └── conversation-lifecycle.md
└── checklists/requirements.md
```

`tasks.md`는 I1/U1 보완 및 실제 구현·검증 결과를 반영했다. 상세 근거는 quickstart.md를 따른다.

### Source Code (repository root, 구현 완료)

```text
backend/agent/
├── llm_client.py              # 기존 A-04; 계약 그대로 소비
├── chatgpt_auth.py            # 기존 A-04; A-01 변경 없음
├── orchestrator.py           # submit/resume, 배치·예산·공개 응답
├── conversations.py          # 저장소, 세션 소유권, lease·세대 무효화
├── conversation.py           # 메모리 DTO·상태·결과 슬롯·receipt
└── ports.py                  # 컨텍스트/등록·검증/읽기/G 의존 계약

tests/
├── conftest.py               # 기존 네트워크 차단 유지, 가짜 의존성 fixture 연결
├── agent_fakes.py            # 가상 모델·도구·G, 대기 Event
├── unit/
│   ├── test_agent_loop.py
│   ├── test_agent_limits.py
│   ├── test_agent_conversations.py
│   └── test_agent_approval.py
├── contract/
│   ├── test_agent_ports.py
│   └── test_agent_history.py
└── integration/
    └── test_agent_scenarios.py
```

**Structure Decision**: 상위 설계의 orchestrator.py/conversations.py/conversation.py 이름을 따른다.
ports.py는 외부 기능을 대체 구현하지 않는 표준 Protocol 경계다. 전체 tool_registry/tool_schemas와
approval_gate 구현 파일은 A-02/G 작업에 남긴다. 위 소스/테스트 파일을 생성하고 가짜 포트로 인수했다.

## Phase 0: Research 완료

[research.md](research.md) R1~R10에서 기술 미결정을 해소했다.
중요 결정은 세션 결속·짧은 메타데이터 잠금·세대 무효화, batch 결과 슬롯,
8회 예약 예산, 신뢰된 승인 결과 조회, 후보 선택 장벽, raw/public 이력 분리다.
서비스 정책을 웹에서 찾지 않았다. Python 비동기 사용 검증에만 공식 기술 문서를 참고했다.

## Phase 1: Design 완료

- [data-model.md](data-model.md): DTO, 상태, 결과 슬롯·receipt·lease 불변식.
- [agent-engine.md](contracts/agent-engine.md): 호출자 공개 라이브러리 계약과 처리 우선순위.
- [dependency-ports.md](contracts/dependency-ports.md): A-02/A-03/G/S/P와 경계, 쓰기 executor 배제.
- [conversation-lifecycle.md](contracts/conversation-lifecycle.md): 세션·초기화·동시 요청·지연 결과·카드 갱신.
- [quickstart.md](quickstart.md): 구현 후 실행할 오프라인 명령과 SC별 검증 사례.

설계는 모호한 후보 뒤 같은 배치의 조회를 실행하지 않고, overflow+hold의 유효 카드를 유지하며,
중복 결정과 초기화 중 늦은 prepare 결과까지 안전하게 처리한다.

## Requirements Traceability

| 요구사항 | 핵심 설계·검증 |
|---|---|
| FR-001·014~015 | SessionOwner·ConversationStore·ClearResult/ResetResult, 교차 세션 NOT_FOUND·초기화 SC-003 |
| FR-002~003·006 | BatchFrame·CallSlot, 읽기 우선 실행/원순서 결과·서비스 결과 보존 SC-001 |
| FR-004~005 | ToolAccess 검증·ordinal 1~8·overflow 결과 SC-002·006 |
| FR-007~010·016 | PendingApproval·ApprovalPort·ResumeReceipt·CleanupFailure, 중단/재개·정리 실패 분리 SC-004·006 |
| FR-011·020 | raw output+원순서 결과·공개 projection, A-04 wire 계약 SC-005 |
| FR-012~013 | ContextProvider 매 호출·무절단 메모리 SC-003·005 |
| FR-017~019 | 실패 체크포인트·busy/lease·재시도 없음 SC-006 |
| FR-021 | FakeModel/가상 포트·Event 제어·네트워크 차단 SC-007 |

## 다음 단계

구현 순서는 DTO/포트 → 저장소/생명주기 → 읽기 루프/예산 → 승인 중단·재개 →
오류/무효화 경합 → 전체 오프라인 검증으로 나눈다. 각 단계의 테스트를 먼저 작성한다.
위 순서로 구현·검증을 완료했다. 요구사항 품질 체크리스트와 A-04 코드는 변경하지 않았다.
ConversationView의 카드 갱신 실패 반환과 카드 연결 검증은 계약에 먼저 명시한 뒤 구현했다.
