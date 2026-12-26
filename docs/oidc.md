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

**Set `AGENT_OIDC_ALLOWED_USERS` when the provider is open to the public.** Without it, every account that the provider signs in gets access, which for Google means any Google account. The list accepts only addresses that the provider marks with `email_verified`. If your provider does not send that claim, as with Microsoft Entra ID, leave the list empty and assign users at the provider.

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

## How it behaves

- `AGENT_USER_TOKENS` and `AGENT_API_TOKEN` keep working next to OIDC. Scripts and the TUI send a bearer token, and the sign-in page shows both options.
- Each account owns its sessions by issuer and subject. A new name or email keeps the data. Data from access token users or anonymous browsers does not move to the OIDC account.
- The API verifies the ID token's signature, issuer, audience, expiry and nonce, and uses PKCE. It does not store the provider's tokens.
- Signing out ends the session here. The user stays signed in at the provider.
- Access is checked at sign-in. Removing a user at the provider takes effect when the session ends.

## Add another method

Register a `SignInMethod` from `apps/api/fastapi/auth.py` with an ID, a label and a path that starts the sign-in, and create sessions whose owner starts with that ID. Both web apps draw their buttons from the list in `GET /providers/default`. See `apps/api/fastapi/oidc.py`.
