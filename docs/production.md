# Production release

Before rollout, review the Zod advisory and A2UI input limits in [long-term issue #4](https://github.com/jyje/agent/issues/4) and record residual risk.

Next.js serves the web UI and proxies /api to FastAPI. Vue is the Tauri client. The Images workflow builds Linux ARM64 images on standard GitHub runners. Main publishes three commit tags to GHCR, then packages the chart with those tags and verifies a byte-for-byte pull. Use the exact version from the job summary. PRs build without publishing.

The public release paths are `ghcr.io/jyje/agent/{next,api,aegra}`. CI checks anonymous manifest access for each commit tag before publishing its chart. Older agent-workbench images retain their original permissions.

```sh
helm pull oci://ghcr.io/jyje/charts/agent --version "$VERSION" --untar
helm template agent ./agent -f ./agent/values-production.yaml --namespace agent
```

1. Confirm the chart and each image can be pulled by the deployment identity. Package visibility is independent of repository visibility. For private packages authenticate Helm and configure imagePullSecrets in the namespace. Schedule on ARM64 nodes.
2. Set `production: true` and `local.enabled: false`. Connect external datastores via `externalPostgres` (for example a CloudNativePG `<cluster>-app` Secret using `existingSecret` + `uriKey: uri`) and `externalRedis` (for example a standalone or primary-writer Sentinel Redis-compatible instance such as Valkey via `host` + `existingSecret`/`passwordKey`, or `existingSecret` + `uriKey`; Aegra 0.13.x does not support sharded Redis Cluster mode or `redis+sentinel://` URLs), or use legacy `connectionSecret` (`DATABASE_URL` + `REDIS_URL`). Provision `agent-auth` with `AGENT_USER_TOKENS` (per-user tokens), `AGENT_OIDC_CLIENT_SECRET` for [OIDC sign-in](oidc.md), or both, and put plain runtime flags such as `AGENT_DEPLOYMENT_PROFILE: "cloud"` in `api.env`. Empty authentication blocks API startup. Development defaults use local data stores and fake inference.
3. Require a NetworkPolicy-capable CNI. Expose only `agent-web` port 3000 via top-level `ingress` (with TLS, SSE buffering disabled, and a long read timeout). Confirm unrelated Pods cannot reach `agent-api` or `agent-aegra`. Aegra trusts the API. Keep the namespace isolated. Configure external Langfuse and persistent OTel queues as described in [HA testing](kind-ha.md).
4. In `jyje/cluster` open a tracking issue, vendor only the packaged chart in a PR, then after review submit a separate Argo CD Application PR with the production values. Place app-scoped Secrets, the CloudNativePG `Cluster`/backup objects, and the Redis-compatible operator CR inside the chart's `extraResources` so the entire workload deploys as one Argo CD Application. Check Synced, Healthy, Ready and actual image tags. Verify anonymous denial, authenticated chat, workflow approval, resume and SSE reconnect after a Pod replacement.
5. On failure revert the Application revision and values to the last verified version after checking database migration compatibility. Keep the issue open until rollout and smoke evidence are recorded.

## Navigation acceptance check

On Next.js and Vue, test the home page at 320, 375 and 1280 CSS pixels. Check for horizontal overflow and run axe with WCAG 2.0 and 2.1 A/AA rules. Tab to Skip to content, press Enter and check focus in the content region. At 375 px, open navigation with Enter and press Escape to return focus to its toggle. Test with reduced motion, touch and a screen reader before release. Automated home-page checks cover only part of the application.
