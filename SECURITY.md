# Security Policy

## Supported Versions

`jyje/agent` is developed continuously on `main` and publishes commit-tagged container images (`ghcr.io/jyje/agent/{next,api,aegra}`) alongside versioned Helm charts (`oci://ghcr.io/jyje/charts/agent`). Security fixes are applied to `main` and released in the next chart version; older releases are not backported.

| Version | Supported |
| --- | --- |
| `main` / latest `0.2.x` Helm chart & images | :white_check_mark: |
| Older `0.2.x` builds / `< 0.2.0` | :x: |

## Reporting a Vulnerability

**Please do not report security vulnerabilities through public GitHub issues or pull requests.**

Instead, report them privately using GitHub Private Vulnerability Reporting:

- https://github.com/jyje/agent/security/advisories/new

To help triage the issue quickly, please include:

- The affected component (for example `core/`, `apps/api/fastapi/`, `apps/api/aegra/`, `apps/ui/next/`, `apps/ui/vue/`, `apps/ui/tauri/`, or `charts/agent/`)
- The commit SHA, image tag, or Helm chart version
- Minimal reproduction steps or a proof of concept
- Expected vs. actual behavior and potential security impact

Leave out real tokens, API keys and other people's data. Test on your own copy, not on a deployment that someone else runs.

### What to Expect

- **Acknowledgement:** within 5 business days of your report.
- **Triage & updates:** once reproduced, we will confirm whether the report is accepted and share a remediation plan or explain why it is out of scope.
- **Fix & disclosure:** accepted vulnerabilities are fixed on `main`, published in new container images and a new Helm chart version, and disclosed in a coordinated GitHub Security Advisory after the fix is available.

## Scope and Security Boundaries

### In Scope

- Authentication, OIDC/PKCE validation, session lifecycle, and `AGENT_TOKEN_AUTH_ENABLED` enforcement (`apps/api/fastapi/auth.py`, `apps/api/fastapi/oidc.py`)
- Guest view isolation (memory-only `agent-guest` server, secret/storage/egress isolation in `apps/api/fastapi/guest.py` and `charts/agent/templates/guest.yaml`)
- Cloud deployment profile guards (`AGENT_DEPLOYMENT_PROFILE=cloud`) and local runtime launcher allowlist (`apps/api/fastapi/local_launcher.py`)
- Per-user data isolation in PostgreSQL and SQLite (`runs`, `sessions`, `provider_settings`, `user_sessions`)
- Untrusted model output rendering, A2UI schema validation, XSS, and embed sandboxing (`apps/ui/next`, `apps/ui/vue`, `packages/api-client`)
- Helm chart security defaults (`production: true`, `NetworkPolicy`, non-root container contexts, and secret handling in `charts/agent/`)

### Out of Scope and Deployment Assumptions

- Development defaults (`production: false`, `local.enabled: true`, or unauthenticated local servers) exposed directly to untrusted networks without TLS, authentication, and a `NetworkPolicy`-enforcing CNI (see [docs/production.md](docs/production.md))
- Direct network access to `agent-aegra` when cluster `NetworkPolicy` is not enforced (`agent-aegra` trusts `agent-api` inside the cluster)
- Publicly tracked upstream dependency advisories with documented interim risk tracking (for example [Issue #4](https://github.com/jyje/agent/issues/4) for Zod / A2UI compatibility)
- Unsigned or unnotarized desktop installers (tracked in [docs/roadmap.md](docs/roadmap.md))
