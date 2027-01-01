# OIDC 로그인

Keycloak, Authentik, Google, Okta 같은 OpenID Connect 공급자로 웹에 로그인합니다. 필요할 때만 켜는 플러그인이며, 꺼져 있으면 관련 경로가 아예 없습니다. 데스크톱 앱은 이 기능을 쓰지 않습니다.

## 켜기

1. 공급자에 웹 애플리케이션을 등록합니다. 인증 코드 흐름을 선택하고 리디렉션 URI로 `https://<웹 주소>/api/auth/oidc/callback`을 추가합니다.
2. API에 다음 환경 변수를 설정하고 다시 시작합니다.

| 변수 | 값 |
| --- | --- |
| `AGENT_OIDC_ENABLED` | `true`로 플러그인을 켭니다 |
| `AGENT_OIDC_ISSUER` | 발급자 URL. 공급자의 discovery 문서에 적힌 값과 똑같아야 합니다 |
| `AGENT_OIDC_CLIENT_ID` | 클라이언트 ID |
| `AGENT_OIDC_CLIENT_SECRET` | 클라이언트 비밀. 공개 클라이언트면 비워 둡니다 |
| `AGENT_OIDC_REDIRECT_URI` | 1단계에서 등록한 리디렉션 URI |
| `AGENT_OIDC_LABEL` | 로그인 버튼에 표시할 이름. 기본값은 `SSO`입니다 |
| `AGENT_OIDC_ALLOWED_USERS` | 허용할 이메일이나 도메인. 예: `alice@example.com,@example.org` |
| `AGENT_OIDC_SESSION_HOURS` | 다시 로그인하기까지의 시간. 기본값은 `12`입니다 |

설정이 빠지면 API가 시작되지 않습니다. localhost가 아니면 URL은 HTTPS여야 합니다.

**누구나 가입할 수 있는 공급자라면 `AGENT_OIDC_ALLOWED_USERS`를 꼭 설정하세요.** 비워 두면 공급자가 로그인시킨 모든 계정이 들어옵니다. Google이라면 모든 Google 계정입니다. 이 목록은 공급자가 `email_verified`로 확인한 주소만 받습니다. Microsoft Entra ID는 이 값을 보내지 않고, authentik은 기본으로 `false`를 보냅니다. 이런 공급자를 쓸 때는 목록을 비우고 누가 들어올 수 있는지 공급자 쪽에서 정하세요.

## Helm

`api.envSecret`으로 지정한 Secret에 `AGENT_OIDC_CLIENT_SECRET`을 넣고 다음 값을 추가합니다.

```yaml
oidc:
  enabled: true
  issuer: https://id.example.com/realms/team
  clientId: agent
  redirectUri: https://agent.example.com/api/auth/oidc/callback
  label: Example ID
  allowedUsers: ["@example.com"]
```

## authentik

authentik 2026.11을 기준으로 확인했습니다.

1. [예시 Blueprint](examples/authentik-blueprint.yaml)를 복사해 `agent.example.com`을 바꾸고 authentik에 추가합니다. 공급자, 애플리케이션, `Agent users` 그룹이 만들어집니다.
2. 사용자를 그 그룹에 넣습니다. 그룹에 속한 사용자만 로그인할 수 있습니다.
3. authentik 관리 화면의 `Agent` 공급자에서 클라이언트 비밀을 복사해 `AGENT_OIDC_CLIENT_SECRET`에 넣습니다.
4. 다음 값을 설정하고 `allowedUsers`는 비워 둡니다.

```yaml
oidc:
  enabled: true
  issuer: https://authentik.example.com/application/o/agent/
  clientId: agent
  redirectUri: https://agent.example.com/api/auth/oidc/callback
  label: authentik
```

공급자를 직접 만든다면 기밀(confidential) 클라이언트와 strict 리디렉션 URI를 고르고, 서명 키는 지정하고 암호화 키는 비워 둡니다.

| 증상 | 원인 |
| --- | --- |
| API 로그에 `The provider calls itself …`가 나옴 | issuer는 애플리케이션 slug를 쓰고 `/`로 끝나야 합니다 |
| API 로그에 `unsupported algorithm`이 나옴 | 공급자에 서명 키가 없습니다 |
| API 로그에 `refused the sign-in: 'invalid_request'`가 나옴 | 공급자의 `grant_types`에 `authorization_code`가 없습니다 |
| authentik에 `Permission denied`가 나옴 | 사용자가 연결된 그룹에 없습니다 |
| Agent가 허용되지 않은 계정이라고 표시함 | `allowedUsers`를 설정했지만 authentik이 `email_verified: false`를 보냅니다 |

`allowedUsers`도 함께 쓰려면 기본 이메일 매핑을 `email_verified: true`를 반환하는 매핑으로 바꿉니다. 사용자가 이메일 주소를 직접 정할 수 없을 때만 그렇게 하세요. [authentik 안내](https://docs.goauthentik.io/add-secure-apps/providers/oauth2/verify-email-address/)를 참고하세요.

## 동작 방식

- `AGENT_USER_TOKENS`와 `AGENT_API_TOKEN`은 OIDC와 함께 쓸 수 있습니다. 스크립트와 TUI는 Bearer 토큰을 보냅니다. 로그인 화면의 접근 토큰 입력란은 로컬 주소이거나 다른 로그인 방식이 없을 때만 나옵니다. 입력란만 숨기며 토큰 자체는 계속 쓸 수 있습니다. 클라우드 등에서 서버 차원으로 접근 토큰 인증(로그인 엔드포인트·Bearer 헤더·기존 토큰 세션 쿠키)을 완전히 차단하려면(시크릿에 `AGENT_USER_TOKENS`가 남아 있더라도) `AGENT_TOKEN_AUTH_ENABLED=false`를 설정합니다.
- 계정은 발급자와 subject로 구분합니다. 이름이나 이메일이 바뀌어도 데이터는 그대로입니다. 접근 토큰 사용자나 익명 브라우저의 데이터는 OIDC 계정으로 옮겨지지 않습니다.
- API는 ID 토큰의 서명, 발급자, 대상, 만료, nonce를 확인하고 PKCE를 사용합니다. 공급자의 토큰은 저장하지 않습니다.
- 로그아웃하면 이 앱의 세션만 끝납니다. 공급자에는 로그인된 상태로 남습니다.
- 접근 권한은 로그인할 때 확인합니다. 공급자에서 사용자를 지우면 현재 세션이 끝난 뒤부터 적용됩니다.

## 게스트 보기

차트에서 `guest.enabled: true`로 설정하면 로그인 화면에 "게스트로 둘러보기" 버튼이 나옵니다. 게스트는 오프라인 모델로 채팅, 워크플로우, Gallery를 실행할 수 있습니다. 공급자 설정, 기기 로그인, 런타임 설정은 계정이 있어야 합니다.

게스트가 한 일은 저장되지 않습니다.

- API는 게스트의 요청을 라우트나 저장소가 받기 전에 별도 서버 `agent-guest`로 넘깁니다.
- 이 서버는 실행을 최대 한 시간 동안 메모리에만 둡니다. DB 주소, 상태 파일, 로그인 비밀 값, 트레이스 내보내기 설정이 있으면 시작하지 않습니다.
- 차트로 배포한 Pod에는 Secret을 주지 않고, 파일 시스템은 읽기 전용이며, NetworkPolicy로 나가는 연결을 모두 막습니다. 정책을 적용하는 CNI가 필요합니다.
- 브라우저도 게스트의 세션, 평가, Gallery 녹화를 메모리에만 둡니다.
- 요청 경로와 주소가 담긴 접근 로그는 평소처럼 남습니다. 프롬프트와 답변은 로그에 남기지 않습니다.

게스트 Pod가 다시 시작되면 실행 내용은 사라집니다. 실행이 메모리에 있으므로 복제본은 하나만 둡니다.

로컬에서 확인하려면 `AGENT_GUEST_SERVER=1 AGENT_STATE_PATH=none AGENT_EXECUTION_MODE=local LLM_PROVIDER=fake`로 두 번째 API를 띄우고, 첫 번째 API의 `AGENT_GUEST_URL`에 그 주소를 넣습니다. 버튼은 로그인 방식이 설정된 서버에서만 나옵니다.

## 다른 방식 추가

`apps/api/fastapi/auth.py`의 `SignInMethod`에 ID, 이름, 로그인을 시작할 경로를 넣어 등록하고, 세션 소유자가 그 ID로 시작하도록 만듭니다. 두 웹 앱은 `GET /providers/default`의 목록으로 버튼을 그립니다. `apps/api/fastapi/oidc.py`를 참고하세요.
