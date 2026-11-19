# 001-llm-adapter 최종 완료 판정

2026-11-19. **판정: COMPLETE — 승인된 기능 범위에서 남은 필수 작업 없음.**

사용자 승인 개정 SC-001과 SC-002 실호출 범위 외 방침을 기준으로 판단했다.
A-04는 41/41 완료이고 별도 후속 진단 A-04b도 실제 암호화 추론 항목 왕복에 성공했다.
이번 최종 확인에서는 추가 LLM 실호출을 하지 않았다.

## 검증 결과

| 확인 대상 | 증거와 판정 |
|---|---|
| 전체 오프라인 회귀 | `python -m pytest tests/unit tests/contract -q --tb=short`: **130 passed, 1 skipped (10.77s)** |
| OS 별 검사 | Windows owner-only DACL 허용/거부 검증 통과. SKIP 1개는 Unix mode 전용 |
| 의존성 | `pip check`: No broken requirements found |
| 문서·작업 | FR 16개·SC 5개, 고유 작업 41개 모두 완료, 요구사항 체크리스트 미체크 0개 |
| 개정 SC-001 | 기존 실제 completed 2회·반환 항목 전체 원형/순서/호출 대응·fixture 정답 증거 충족 |
| A-04b 실제 왕복 | 요청/완료 3회, 실제 암호화 reasoning 항목 1개를 후속 요청에 원형 재전송, 정답·wire 동일성 true |
| 호출 예산·옵션 | A-04b 3/3회에서 종료, summary 미사용, 일반 10/120/180초 유지, 진단만 300초 |
| 오류·상태 보호 | quota/403 자동 재시도·자동 backend/계정 전환 없음, 완료 전 부분 결과 미게시 계약 테스트 통과 |
| 인증 | 로컬 status READY·plan_enabled=true·expired=false. 로그인·갱신·실패·원자 저장·경합 테스트 통과 |
| 이력·격리 | 암호화/확장/null/순서·다음 요청·빈 이력·다른 대화 격리 테스트 통과 |
| 단일 SDK 경계 | 애플리케이션의 AsyncOpenAI 및 responses.create 호출은 backend/agent/llm_client.py에만 존재 |
| 비밀 제외 | git check-ignore로 .env·인증/진단 파일·DB·로그·프론트 소스 제외 확인 |
| 진단 비노출 | 저장된 A-04b 보고서에서 원문·텍스트·암호화 내용·토큰·ID 필드가 없음을 구조적으로 확인 |
| 체크리스트·후크 | 요구사항 체크리스트 해시 유지. .specify/extensions.yml 없음 |

실행한 테스트는 가상 응답·임시 인증 저장소를 사용하며 실제 네트워크를 차단한다.
실제 모델 검증 증거는 이미 완료한 [T039 기록](t039-diagnosis.md)과
[A-04b 기록](a04b-diagnostic.md)을 사용했다. 상세 메타데이터는 Git 제외 경로에 유지한다.

## 핵심 위험에 대한 결론

기존 단순 조회에서 reasoning=0, 계산에서 40, 후속 검산에서 15가 관측됐다.
이는 과제·단계별 추론 사용 차이와 부합한다. 서버 내부의 선택 정책까지 단정하지 않는다.
운영에 필요한 보장은 반환량에 관계없이 루프가 정상 동작하고, 반환된 추론 항목은
암호화 내용까지 그대로 보존·재전송하는 것이다. 이 두 경로가 각각 실제 요청과 회귀 테스트로
확인되어 이번 기능의 핵심 통합 위험은 해소된 것으로 판정한다.

## 범위 한계

- SC-002 API 키 실호출은 **범위 외(크레딧 미사용 방침)**다. 같은 요청/결과 계약과
  설정 전환은 가짜 응답으로 검증했다. 실제 유료 호출 성공으로 표시하지 않는다.
- summary=auto 분기는 오프라인 검증 및 공식 계약 확인까지 마쳤으나 실제 호출하지 않았다.
  요약 없이 실제 암호화 항목 왕복이 성공했으므로 이 진단에 추가 호출은 필요하지 않았다.
- 원격 저장소 확인·공개·배포·커밋은 이번 판정에 포함하지 않는다.
- 실제 학사 서비스·DB 판정·승인 게이트·전체 Orchestrator는 후속 기능의 검증 범위다.

승인된 범위 안에서 완료를 막는 미해결 항목은 없다. 범위 외 항목을 검증 완료로 바꾸지 않는다.

## 완료 후 기본 effort 조정 (2026-11-19)

사용자 요청으로 일반 요청·스모크의 기본 effort를 medium으로 변경했다.
명시적 설정 우선과 A-04b의 high는 유지했다. 추가 실호출은 없으며
변경 후 전체 오프라인 회귀 **130 passed, 1 skipped (11.20s)**를 통과했다.
기능 완료 판정은 유지한다.

## SPEC v3.9 교차 검증 반영 (2026-11-19)

갱신된 기준 문서와 대조해 발견한 5건을 사용자 지시로 우선순위 순서대로 정합화했다.

| 항목 | 반영 및 증거 |
|---|---|
| parallel_tool_calls 누락 | 양 backend의 공통 body에 false 명시. 기존 wire 테스트를 강화해 수정 전 2 failed로 재현하고 수정 후 wire 15 passed 확인 |
| 출력 수집 계약 | SPEC 2.1·6.5와 디렉터리 설명에 done 원형 우선·completed 완료 확인·done 없는 위치의 최종 output 사용을 명시. 기존 collector 동작은 유지 |
| 수집 실패·보존 검증 | done 도착 순서와 output 순서 분리·원형/projection 보존, 중복/음수/범위 밖 index·ID/type 불일치, done만 받고 completed 없는 EOF의 7개 회귀 사례 추가. stream 15 passed |
| 승인된 인수 기준 | SPEC·백로그에 개정 SC-001의 A-04 완료와 별도 A-04b 암호화 왕복 완료를 구분해 반영 |
| API 키·원격 확인 범위 | SPEC·백로그에 SC-002 실호출 범위 외(크레딧 미사용 방침), 로컬 비밀 제외 검증, 별도 공개 백엔드 배포 전제를 명시 |

최종 오프라인 검증:

```powershell
$a04FixTemp = Join-Path 'C:\dev\campus-ai-agent' ('pytest-cache-files-a04-regression-' + [guid]::NewGuid().ToString('N'))
if (Test-Path -LiteralPath $a04FixTemp) { throw 'Expected a new test directory' }
& .\.venv\Scripts\python.exe -m pytest tests/unit tests/contract -q --tb=short -p no:cacheprovider --basetemp $a04FixTemp
& .\.venv\Scripts\python.exe -m pip check
```

**137 passed, 1 skipped (8.56s)**, pip check 통과. SKIP은 Windows에 해당하지 않는 Unix mode 검사다.
Windows 샌드박스에서 pytest 임시 폴더 접근이 거부되어 위 오프라인 검증은 샌드박스 밖에서 실행했다.
기존 네트워크 차단 fixture와 가상 인증·응답을 사용했다. git check-ignore로 .env·토큰·진단·DB·로그·프론트 제외도 확인했다.

A-04의 기존 41/41 완료와 A-04b의 실제 왕복 완료 증거는 유지한다. 추가 실호출은 0회다.
기존 T039·A-04b 실호출 요청에는 이번에 추가한 parallel_tool_calls 필드가 없었다.
새 옵션을 포함한 플랜 서버의 실제 수용 여부는 이번에 재검증하지 않았다.
기존 실호출 성공을 수정된 전체 요청 body의 실호출 성공으로 소급하지 않는다.
A-04b의 3회 소진 기록과 시작 표식을 유지하고 API 키·자격증명·진단 원문은 읽거나 출력하지 않았다.
