# Contract: 로컬 인증 CLI와 설정

## 실행 인터페이스

구현할 진입점은 `python -m scripts.chatgpt_login`이다.

| 명령 | 동작 |
|---|---|
| login [--profile LABEL] | 본인 계정 브라우저 OAuth; 로그인 대상 label의 신원 검증 후 저장 |
| status | 현재 backend/profile의 설정·scope·만료 상태만 표시; 토큰 출력 없음 |
| accounts | 등록 label과 검증된 계정의 마스킹 표시; 자동 선택·회전 없음 |
| models | 선택 backend의 공식 모델 catalog 조회; 추론·과금 요청 없음 |

`status`는 네트워크 없는 점검이다. `models`는 명시적인 인증 네트워크 요청이다.
login은 갱신이나 재로그인에 성공해도 추론을 실행하지 않는다.
계정 추가는 새 profile label을 지정한다. 기존 label의 검증된 신원과 다른 계정은 덮어쓰지 않는다.
로그인 저장 대상의 우선순위는 명시적 `--profile LABEL`, CHATGPT_PROFILE, default 순이다.
명시적으로 빈 LABEL을 전달하면 CONFIG_INVALID·종료 코드 2로 거부한다.
로그인 성공은 CHATGPT_PROFILE·.env를 변경하지 않는다.
status·models·실제 추론의 활성 등록은 CHATGPT_PROFILE을 사용하며 미설정 시 default다.
로그인 저장 대상이 달라도 활성 등록은 유지하고 실패 시 다른 등록을 사용하지 않는다.
완료 안내에는 저장한 프로필과 현재 활성 프로필을 각각 표시한다.

| 환경·명령 | 로그인 저장 대상 | 로그인 후 활성 프로필 |
|---|---|---|
| CHATGPT_PROFILE=alice, login --profile bob | bob | alice |
| CHATGPT_PROFILE=alice, login | alice | alice |
| CHATGPT_PROFILE 미설정, login | default | default |

CLI 종료 코드는 성공 0, 설정·인증/자격 오류 2, 일시 네트워크 오류 3이다.
사용자 취소도 오류 2로 처리하며 로그인 대상·현재 활성 등록의 유효 토큰을 덮어쓰지 않는다.

## 설정 계약

| 환경변수 | 기본값 / 의미 |
|---|---|
| LLM_BACKEND | chatgpt_plan; api_key로 명시 변경 가능 |
| LLM_MODEL | gpt-6.1-sol; 양쪽 권한이 있는 공통 reasoning 모델 후보 |
| CHATGPT_TOKEN_FILE | .local/chatgpt_auth.json; 상대 경로는 프로젝트 루트 기준 |
| CHATGPT_PROFILE | default |
| OPENAI_API_KEY | api_key 선택 시 필수; 비밀 |

`.env`는 프로젝트 루트에서 python-dotenv로 한 번 읽고 이미 존재하는 프로세스 환경을
덮어쓰지 않는다. 설정은 시작 시 고정하며 변경 후 재시작한다.
양 방식의 자격증명·공통 모델을 사전에 준비하면 LLM_BACKEND 한 값만 바꿔 전환할 수 있다.
임의 base URL·프록시·다른 앱 인증 파일을 받는 설정은 제공하지 않는다.
공식 TLS 검증을 유지하고 TLS 검증 비활성화 옵션을 만들지 않는다.

## OAuth wire와 검증

공식 기준: [Registration and sign-in](https://developers.openai.com/siwc/token-sharing-open-source/sign-in).

1. 인증 파일 잠금 아래 같은 host의 `ext_agent_host_id`를 생성·보존한다.
   localhost 서비스 시작·DB 리셋 때 새 ID를 만들지 않는다.
2. loopback listener를 `127.0.0.1`의 사용 가능한 포트에 먼저 bind한다.
   callback 경로는 `/auth/callback`이며 URL·코드 교환에 정확히 같은 URI를 쓴다.
3. 시도마다 암호학적 난수 state·nonce·PKCE verifier를 생성한다.
   S256 challenge를 사용하고 임시 인증 시도 값은 메모리에만 보관한다.
4. 시스템 브라우저로 `https://auth.openai.com/api/accounts/authorize`를 연다.
   신규 등록은 `client_id=dynamic_agent_client`, `agent_name_hint=Campus Admin Demo`를 사용한다.
   재로그인은 저장된 issued client ID를 쓰며 agent_name_hint를 생략한다.
5. 공통 scope는 `openid profile email offline_access resource.invoke chatgpt.tokens.use.direct`,
   resource는 `https://api.openai.com/v1`이다. response_type=code,
   redirect_uri·state·nonce·code_challenge·code_challenge_method·host ID를 포함한다.
6. callback의 state를 먼저 검증한다. 오류·누락·중복 필드·다른 경로를 거부하고 로그에 쿼리를 남기지 않는다.
   신규 등록은 callback의 issued client ID가 필수이며 dynamic_agent_client로 교환하지 않는다.
   재로그인의 반환 client ID는 선택 등록과 같아야 한다. 생략 시 기존 ID를 유지한다.
   신규 issued ID는 코드 교환 전에 pending registration으로 보호 저장한다.
   활성 인증과 분리하며 교환 실패·코드 만료 후 새 시도에 같은 ID를 재사용한다.
   이 저장 작업의 파일 잠금은 즉시 해제하고 브라우저 대기·네트워크 동안 유지하지 않는다.
7. `https://auth.openai.com/api/accounts/oauth/token`에 form으로 authorization_code,
   issued client_id·code·code_verifier·동일 redirect_uri·resource를 전송한다. client secret은 없다.
8. 공식 discovery와 JWKS를 HTTPS로 가져와 issuer를 고정 확인한다.
   PyJWT로 RS256 서명·issuer·issued client ID audience·exp를 검증하고 nonce와 sub를 확인한다.
   JWT 헤더가 지정한 임의 알고리즘이나 jku URL은 신뢰하지 않는다.
9. 기존 등록이면 issuer·subject·client ID가 일치해야 한다.
   granted scope의 실제 플랜 권한을 검사해 READY 또는 PLAN_DISABLED로 기록한다.
   callback scope만 보고 플랜 권한을 허용하지 않는다.
10. 검증 후만 활성 CredentialRecord를 원자적으로 갱신하고 pending 등록을 제거한다.
    listener를 닫고 임시 값을 폐기한다.
    300초 제한·사용자 취소·검증 실패 시 활성 등록을 교체하지 않는다.

발견 문서: `https://auth.openai.com/.well-known/openid-configuration`.
기준 issuer는 `https://auth.openai.com`, JWKS는 discovery의 허용된 공식 HTTPS URI를 사용한다.
재로그인 id_token_hint를 쓰는 경우 authorize URL도 비밀로 취급하며 출력·로그에서 제거한다.

## 갱신과 저장

공식 기준: [Accounts and sessions](https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions).

- 실제 UTC 만료 60초 전 갱신한다. 프로세스 내부 async 잠금과 OS 파일 잠금으로
  인증 CLI·서버 간 갱신을 직렬화한다. 잠금 후 파일을 다시 읽어 이미 갱신됐으면 재사용한다.
- refresh grant는 저장한 issued client_id·최신 refresh_token·같은 resource를 사용하고
  scope를 생략한다. 새 access/refresh/id token과 만료·scope를 검증 후 함께 교체한다.
  응답에서 생략된 scope는 기존 grant를 유지하고 새 값이 오면 갱신한다.
- refresh에서 새 ID token이 오면 서명·issuer·audience·만료·기존 subject를 검증한다.
  새 OAuth 인증의 nonce 검사는 fresh login에 적용하며 refresh에서 nonce를 새로 만들지 않는다.
- terminal invalid_grant·refresh_token_reused 등은 토큰을 사용 중지하고 기존 등록으로
  재로그인하도록 안내한다. 네트워크·5xx만으로 등록을 삭제하지 않는다.
- 401 추론 응답을 무조건 재전송하지 않는다. 잘못된 grant를 구분해 안전한 인증 오류를 반환한다.

인증 registry·잠금·임시 파일은 일반 대화 로그와 분리한다.
Unix 디렉터리 0700·파일 0600을 사용한다. Windows에서는 owner SID 전용 DACL을
적용·검증하고 넓은 inherited ACE를 남기지 않는다. chmod만으로 검증했다고 표시하지 않는다.
보호 디렉터리를 먼저 만들고 임시 파일에 보호를 적용한 후 토큰을 기록·fsync·원자적 교체한다.
보호 확인 실패·symlink/reparse 경로·형식 손상은 저장/사용을 중단하고 원인을 안내한다.
잠금은 표준 라이브러리의 Windows msvcrt / Unix fcntl 경로를 사용하며 5초 대기 후 AUTH_BUSY다.
Windows ACL은 기본 보안 API를 표준 라이브러리 ctypes로 호출해 적용·검증한다.

구현 시 `.gitignore`에 `.env`, `.local/`, 토큰 파일·lock·temp,
DB·로그·프론트 경로를 제외하고 `.env.example`에는 실제 비밀을 넣지 않는다.
현재 단계는 설계이며 제외 파일·인증 파일은 만들지 않는다.

## 검증

가상 OAuth·JWKS와 임시 보호 디렉터리로 다음을 검증한다.

- 위 세 가지 프로필 선택 사례와 빈 --profile 거부, 로그인 성공 후 환경·.env·활성 등록 불변을 확인.
  저장 대상과 활성 프로필의 완료 안내도 각각 검증.
- state/nonce/issuer/audience/서명 불일치, 신규 issued client ID 누락,
  기존 계정 신원 바뀜, scope 거절에서 추론 요청·기존 토큰 덮어쓰기 0회.
- 만료 전 재사용·만료 임박 갱신·terminal 갱신 실패·임시 장애를 각각 구분.
- 코드 교환 실패 후 pending issued ID가 보존되고 기존 활성 토큰은 바뀌지 않음.
- 두 호출의 동시 갱신·CLI/서버 경합 시 rotating token 교환이 한 번만 실행됨.
- Unix mode와 Windows DACL을 각 지원 OS에서 검사. 다른 OS 검사는 SKIP으로 기록하고
  대상 Windows 권한 검증이 생략되면 Windows 인수 통과로 표시하지 않음.
- 진단·exception·repr·callback 안내에 가짜 비밀 sentinel이 노출되지 않음.
