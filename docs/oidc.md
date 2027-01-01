# OIDC sign-in

Sign in to the web app with any OpenID Connect provider, such as Keycloak, Authentik, Google or Okta. The feature is an optional plugin. While it is off, its routes do not exist. The desktop app never uses it.

## Turn it on

1. Register a web application at the provider. Use the authorization code flow and add the redirect URI `https://<web host>/api/auth/oidc/callback`.
2. Set these variables on the API and restart it.

| Variable | Value |
| --- | --- |
| `AGENT_OIDC_ENABLED` | `true` turns the plugin on |
| `AGENT_OIDC_ISSUER` | Issuer URL, exactly as the provider's discovery document spells it |
| `AGENT_OIDC_CLIENT_ID` | Client ID |
| `AGENT_OIDC_CLIENT_SECRET` | Client secret. Leave it out for a public client |
| `AGENT_OIDC_REDIRECT_URI` | The redirect URI from step 1 |
| `AGENT_OIDC_LABEL` | Name on the sign-in button. The default is `SSO` |
| `AGENT_OIDC_ALLOWED_USERS` | Emails or domains, such as `alice@example.com,@example.org` |
| `AGENT_OIDC_SESSION_HOURS` | Hours until users sign in again. The default is `12` |

The API refuses to start when the configuration is incomplete. URLs must use HTTPS, except on localhost.

**Set `AGENT_OIDC_ALLOWED_USERS` when the provider is open to the public.** Without it, every account that the provider signs in gets access, which for Google means any Google account. The list accepts only addresses that the provider marks with `email_verified`. Microsoft Entra ID does not send that claim, and authentik sends `false` by default. With such a provider, leave the list empty and decide at the provider who may use the application.

## Helm

Put `AGENT_OIDC_CLIENT_SECRET` in the Secret named by `api.envSecret`, then add:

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

Checked against authentik 2026.11.

1. Copy [the example blueprint](examples/authentik-blueprint.yaml), replace `agent.example.com` and add it to authentik. It creates the provider, the application and an `Agent users` group.
2. Add your users to that group. Only its members can sign in.
3. Copy the client secret from the `Agent` provider in the authentik admin interface to `AGENT_OIDC_CLIENT_SECRET`.
4. Set these values and leave `allowedUsers` empty:

```yaml
oidc:
  enabled: true
  issuer: https://authentik.example.com/application/o/agent/
  clientId: agent
  redirectUri: https://agent.example.com/api/auth/oidc/callback
  label: authentik
```

If you create the provider by hand, choose a confidential client, a strict redirect URI, a signing key and no encryption key.

| Symptom | Cause |
| --- | --- |
| The API log says `The provider calls itself …` | The issuer must end with `/` and use the application's slug |
| The API log says `unsupported algorithm` | The provider has no signing key |
| The API log says `refused the sign-in: 'invalid_request'` | The provider allows no `authorization_code` grant |
| authentik shows `Permission denied` | The user is not in the bound group |
| Agent says the account is not allowed | `allowedUsers` is set, but authentik sends `email_verified: false` |

To use `allowedUsers` as well, replace the default email mapping with one that returns `email_verified: true`. Do that only when users cannot choose their own address. See [the authentik guide](https://docs.goauthentik.io/add-secure-apps/providers/oauth2/verify-email-address/).

## How it behaves

- `AGENT_USER_TOKENS` and `AGENT_API_TOKEN` keep working next to OIDC. Scripts and the TUI send a bearer token. The sign-in page shows the access token form only at a local address, or when there is no other way to sign in. This hides the form and does not turn the tokens off. To block access tokens completely on the server (login route, bearer tokens and existing token cookies, even if the secret still holds `AGENT_USER_TOKENS`), set `AGENT_TOKEN_AUTH_ENABLED=false`.
- Each account owns its sessions by issuer and subject. A new name or email keeps the data. Data from access token users or anonymous browsers does not move to the OIDC account.
- The API verifies the ID token's signature, issuer, audience, expiry and nonce, and uses PKCE. It does not store the provider's tokens.
- Signing out ends the session here. The user stays signed in at the provider.
- Access is checked at sign-in. Removing a user at the provider takes effect when the session ends.

## Guest view

Set `guest.enabled: true` in the chart to add a "Continue as a guest" button to the sign-in page. Guests can chat, run workflows and play the Gallery with the offline model. Provider settings, device logins and runtime settings need an account.

Nothing a guest does is stored:

- The API passes a guest's requests to a separate server, `agent-guest`, before any route or the store sees them.
- That server keeps runs in memory for up to an hour. It refuses to start when it has a database address, a state file, a sign-in secret or a trace exporter.
- In the chart its pod gets no Secret, has a read-only file system, and a NetworkPolicy blocks every outgoing connection. The policy needs a CNI that enforces it.
- The browser keeps a guest's sessions, ratings and Gallery recordings in memory only.
- The usual access logs remain, with request paths and addresses. Prompts and replies are not logged.

Runs disappear when the guest pod restarts. It has one replica, because runs live in its memory.

To try it locally, start a second API with `AGENT_GUEST_SERVER=1 AGENT_STATE_PATH=none AGENT_EXECUTION_MODE=local LLM_PROVIDER=fake` and set `AGENT_GUEST_URL` to its address on the first one. The button appears only when a sign-in method is configured.

## Add another method

Register a `SignInMethod` from `apps/api/fastapi/auth.py` with an ID, a label and a path that starts the sign-in, and create sessions whose owner starts with that ID. Both web apps draw their buttons from the list in `GET /providers/default`. See `apps/api/fastapi/oidc.py`.
