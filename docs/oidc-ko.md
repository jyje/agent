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

**누구나 가입할 수 있는 공급자라면 `AGENT_OIDC_ALLOWED_USERS`를 꼭 설정하세요.** 비워 두면 공급자가 로그인시킨 모든 계정이 들어옵니다. Google이라면 모든 Google 계정입니다. 이 목록은 공급자가 `email_verified`로 확인한 주소만 받습니다. Microsoft Entra ID처럼 이 값을 보내지 않는 공급자는 목록을 비우고 공급자 쪽에서 사용자를 지정하세요.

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

## 동작 방식

- `AGENT_USER_TOKENS`와 `AGENT_API_TOKEN`은 OIDC와 함께 쓸 수 있습니다. 스크립트와 TUI는 Bearer 토큰을 보내고, 로그인 화면에는 두 방식이 모두 나옵니다.
- 계정은 발급자와 subject로 구분합니다. 이름이나 이메일이 바뀌어도 데이터는 그대로입니다. 접근 토큰 사용자나 익명 브라우저의 데이터는 OIDC 계정으로 옮겨지지 않습니다.
- API는 ID 토큰의 서명, 발급자, 대상, 만료, nonce를 확인하고 PKCE를 사용합니다. 공급자의 토큰은 저장하지 않습니다.
- 로그아웃하면 이 앱의 세션만 끝납니다. 공급자에는 로그인된 상태로 남습니다.
- 접근 권한은 로그인할 때 확인합니다. 공급자에서 사용자를 지우면 현재 세션이 끝난 뒤부터 적용됩니다.

## 다른 방식 추가

`apps/api/fastapi/auth.py`의 `SignInMethod`에 ID, 이름, 로그인을 시작할 경로를 넣어 등록하고, 세션 소유자가 그 ID로 시작하도록 만듭니다. 두 웹 앱은 `GET /providers/default`의 목록으로 버튼을 그립니다. `apps/api/fastapi/oidc.py`를 참고하세요.
