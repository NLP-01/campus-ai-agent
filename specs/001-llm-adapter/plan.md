# Implementation Plan: A-04 LLM 어댑터

**Branch**: `001-llm-adapter` (구현 시작 시 사용자 로컬 Git 브랜치 확인)
**Date**: 2026-11-17 | **Spec**: [spec.md](spec.md)

**Input**: `specs/001-llm-adapter/spec.md`

## Summary

플랜 OAuth와 API 키를 단일 `llm_client.py` 어댑터로 연결한다.
정상 완료한 Responses 출력 전체를 원형 보존해 암호화된 추론 항목·툴 호출·결과가
이어지는 2턴 왕복을 지원한다. 양 방식은 같은 namespace 툴·stateless 요청 계약을 쓰며
사전 준비된 자격증명과 공통 모델을 유지한 채 `LLM_BACKEND`만 바꿔 전환한다.
실제 학사 서비스·DB·전체 툴 루프·화면은 추가하지 않는다.
T039 추가 진단은 선택적 StreamDiagnostics와 `--live --diagnose`로 수행한다.
실제 전송 body의 키 및 include/store/reasoning.effort 설정과 SSE 타입별 개수만 수집한다.
2026-11-19 사용자 승인 개정에 따라 정상 스모크도 reasoning 부재에 관계없이 반환된
전체 output을 보존해 실제 2턴 완료·정답을 확인한다. A-04는 이 기준으로 완료한다.
실제 추론 항목 왕복·300초 제한·최대 3회 호출은 별도 A-04b 진단으로 분리한다.
2026-11-17 사용자 지시로 실호출은 chatgpt_plan만 인수한다.
api_key 경로는 오프라인 검증만 수행하며 SC-002 실호출은 "범위 외(크레딧 미사용 방침)"이다.
원격 확인·공개 작업은 제외하고 로컬 비밀 제외 규칙을 git check-ignore로 검증한다.

## Technical Context

**Language/Version**: Python 3.14.3 (기존 venv); 구현·검증 기준 Python 3.14.
**Primary Dependencies**: `openai==3.52.0`, `httpx2>=2.12,<3`,
`PyJWT[crypto]>=2.15.1,<3`, `python-dotenv>=1.2,<2`.
구현 단계에서 전이 의존성을 포함한 재현 가능한 requirements 고정 파일을 만든다.
**Storage**: 호출자 소유 메모리 대화 이력; owner-only 인증 JSON registry와 잠금 파일.
학사 DB·테이블·마이그레이션 추가 없음.
**Testing**: `pytest>=9,<10`, `asyncio.run`, HTTPX2 MockTransport,
가상 SSE·OAuth·JWKS 응답. 실제 인수는 별도 명시 실행 스모크.
**Target Platform**: Windows 로컬 개발·시연; 인증 저장의 Unix 0600 경로도 검증 대상으로 둔다.
**Project Type**: 향후 FastAPI에서 소비하는 백엔드 라이브러리 + 로컬 인증·검증 CLI.
**Performance Goals**: 2턴 툴 왕복을 누락 0건으로 완료; 연결 10초·읽기 120초 제한,
모델 요청 전체 180초·로그인 300초 제한. 제한은 프로젝트 운영값이며 공급자 SLA가 아니다.
**Constraints**: `store:false`, `stream:true`, `parallel_tool_calls:false`, `instructions`, 전체 input,
명시적 encrypted content include; previous_response_id·hosted tool·sampling 필드 생략.
LLMRequest.reasoning_effort의 기본값은 medium이며 일반 요청과 스모크에 명시해 전달한다.
호출자의 명시적 low/high도 허용하고 명시적 None만 생략한다. A-04b 진단의 high는 유지한다.
output_item.done의 완성 항목을 보존하고 response.completed 이후에만 결과를 게시한다.
SDK/전송 재시도 0회; quota/eligibility 비재시도; 자동 유료 전환 금지.
**Scale/Scope**: 사용자 소유 로컬 runtime 1개·활성 ChatGPT 등록 1개;
등록은 계정별로 분리해 선택 가능. 검증용 읽기 툴 1개. A-01/A-03/G-*의 구현은 별도다.

## Constitution Check

Phase 0 시작 전 기존 명세·헌장·기준 설계를 대조했다. 아래 항목은 Phase 1 설계 후에도 재확인했다.

| 원칙 / 게이트 | 설계와 증거 | 연구 전 | 설계 후 |
|---|---|---|---|
| I 실행 우선 | 쓰기 경로가 의존하는 연결·원형 이력·실패 구분만 제공 | PASS | PASS |
| II 승인 게이트 | 툴 요청을 반환할 뿐 실행하지 않음. mock 읽기 툴만 스모크에서 실행 | PASS | PASS |
| III 코드 판정·툴 수치 | SQL·판정 권한 없음. 고정 가상 툴 결과로 왕복 검증 | PASS | PASS |
| IV 내부 근거 | 학칙 검색·웹 툴 미추가. 개발용 공식 API 조사는 서비스의 학칙 근거와 별개 | PASS | PASS |
| V demo_date | 요청별 instructions를 보존; 인증 만료는 실제 UTC를 쓰고 업무 날짜 계산은 하지 않음 | PASS | PASS |
| VI 독립 검증·단일 어댑터 | MockTransport 계약 테스트, SDK 호출은 llm_client.py 하나 | PASS | PASS |
| VII 비밀·가상 데이터 | 개인별 OAuth, 0600/Windows DACL, 비밀 제외·redaction, 원격 배포 없음 | PASS | PASS |
| VIII 단순성·문서 선행 | 신규 의존성·CLI·인터페이스를 이 설계에 먼저 기록. 추가 DB/API 없음 | PASS | PASS |
| 기준 설계 정합성 | docs/SPEC.md 2.1·6.5 준수; namespace는 wire 포장으로 기존 업무 툴 수·이름 유지 | PASS | PASS |

위반·면제 요청은 없다. Phase 0의 SDK 버전·인증·namespace·Windows 저장 방식 미결정은
[research.md](research.md)에서 해결했다. 계정 사용 자격과 실제 호출 성공은 인수 단계에서 확인한다.

## Project Structure

### Documentation (this feature)

```text
specs/001-llm-adapter/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── llm-adapter.md
│   └── auth-cli.md
└── checklists/requirements.md
```

`tasks.md`는 다음 `$speckit-tasks` 단계의 산출물이다.

### Source Code (repository root)

다음은 구현 단계에서 생성할 예정인 경로다. 현재 애플리케이션 소스는 없다.

```text
backend/
└── agent/
    ├── llm_client.py       # 설정·요청·SDK·완료 수집·오류/결과 계약
    └── chatgpt_auth.py     # OAuth·등록·JWT 검증·잠금·보호된 인증 저장
scripts/
├── chatgpt_login.py        # login/status/accounts/models CLI
└── smoke_llm_adapter.py    # 가상 읽기 툴과 실제 연결 최소 인수
tests/
├── unit/test_llm_config.py
├── unit/test_chatgpt_auth.py
├── contract/test_llm_wire.py
├── contract/test_llm_stream.py
├── contract/test_llm_history.py
└── contract/test_llm_errors.py
requirements.in
requirements.txt
requirements-dev.in
requirements-dev.txt
.env.example
.gitignore
```

**Structure Decision**: `docs/SPEC.md` 9장의 `backend/agent/`를 따른다.
DTO·factory는 별도 프레임워크 없이 두 모듈에 둔다. 인증 CLI는 모델 추론을 호출하지 않는다.
전이 의존성 lock·환경 예시·Git 제외 규칙·테스트는 구현 단계 산출물이며 이번 단계에는 생성하지 않는다.

## Complexity Tracking

헌장 위반 없음. 새 서버·DB·에이전트 프레임워크·Node runtime 없이
공식 SDK와 공개 OAuth 계약만 사용한다.

## Phase 0: Research 완료

[research.md](research.md)의 R1~R7에 선택·이유·대안과 공식 출처를 기록했다.
Python/SDK·HTTPX2, 공개 OAuth, namespace, 원형 직렬화, 오류, Windows 보안,
모델 선택 정책을 확정했다. 라이브 인증·모델 가용성은 구현 후 환경 사전 점검에 속한다.

## Phase 1: Design 완료

- [data-model.md](data-model.md): 런타임 DTO·인증 registry·생명주기와 검증 규칙.
- [contracts/llm-adapter.md](contracts/llm-adapter.md): 호출자 인터페이스, 공통 wire,
  namespace·이력 왕복·완료 판정·오류·검증 계약.
- [contracts/auth-cli.md](contracts/auth-cli.md): OAuth·토큰 저장·갱신·CLI·설정 계약.
- [quickstart.md](quickstart.md): 구현 후 재현할 오프라인 검증과 실제 인수 명령.

설계 후 헌장 게이트를 다시 평가했고 모두 통과했다.
프론트나 REST endpoint를 생성하지 않으며, OAuth callback은 일시적인 로컬 인증 listener다.

## Validation and Handoff

| 요구사항 | 설계·검증 위치 |
|---|---|
| FR-001~003, FR-013 | 어댑터 설정·wire 계약; config/errors 테스트; SC-002 |
| FR-004~005 | 인증 계약·registry·보호 저장; auth 테스트; SC-004 |
| FR-006~007, FR-009~010, FR-015 | 원형 이력 계약; history/wire 테스트; SC-001·005 |
| FR-008, FR-011~012, FR-014 | terminal·오류 계약; stream/errors 테스트; SC-003 |
| FR-016 | 모든 오프라인 테스트 + 별도 명시 live 스모크 |

다음 단계는 `$speckit-tasks`다. 구현 순서는 환경·비밀 제외 기반, 인증과 wire 계약,
완료/오류·이력 테스트, 최소 실제 인수로 나눈다.
명세·헌장·품질 체크리스트는 변경하지 않는다. 이번 단계의 완료는 설계 산출물 생성이며,
SC-001~005의 실행 완료나 SDK 설치·모델 호출 성공을 뜻하지 않는다.
