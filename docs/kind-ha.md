# Highly available datastores and persistent trace export

[English](kind-ha.md) / [한국어](kind-ha-ko.md)

Deploy [values-ha.yaml](../charts/agent/values-ha.yaml) to use external datastores. Create the referenced Secret in the release namespace with `DATABASE_URL` for the PostgreSQL writer and `REDIS_URL` for the Redis writer. Both FastAPI and Aegra use the same PostgreSQL database. Use stable addresses that follow primary changes and TLS credentials appropriate to the deployment. Aegra uses a single Redis URL, so use a managed writer endpoint or a primary-aware proxy. A round-robin service that includes replicas cannot serve writes reliably.

Enable `otel.enabled` with the [external Langfuse settings](gateway-langfuse.md#external-langfuse-on-kind). The Collector receives application traces over OTLP/HTTP and writes its export queue to a PVC per replica. Retryable errors have no time limit. Size `otel.queueSize` and `otel.storage` for the expected trace rate and outage window, alert on queue usage and export errors, and retain the PVCs through restarts. Queue entries already accepted by the Collector survive a Pod restart. SDK buffers before acceptance, full or lost volumes, permanent export rejections and telemetry emitted independently by the Langfuse Gateway fall outside that guarantee.

## Reproduce on kind

Follow the [external Langfuse kind guide](gateway-langfuse.md#external-langfuse-on-kind) through setup. Keep the test cluster and its kubeconfig. This experiment uses a separate namespace and Helm release. The Redis fixtures are unauthenticated and intended only for this isolated cluster. The cluster has one kind node, so losing that node takes down all replicas.

```sh
# Reuse the existing local PostgreSQL image. CNPG requires a numeric tag.
docker tag pgvector/pgvector:pg18 jyje-agent-postgres:18.0
docker pull haproxy:3.2-alpine
docker pull otel/opentelemetry-collector-contrib:0.153.0
kind load docker-image --name jyje-agent-lab jyje-agent-postgres:18.0 \
  haproxy:3.2-alpine otel/opentelemetry-collector-contrib:0.153.0
kubectl --context kind-jyje-agent-lab apply --server-side \
  -f https://raw.githubusercontent.com/cloudnative-pg/cloudnative-pg/v1.28.1/releases/cnpg-1.28.1.yaml
kubectl --context kind-jyje-agent-lab -n cnpg-system rollout status deploy/cnpg-controller-manager
kubectl --context kind-jyje-agent-lab create namespace agent-ha
kubectl --context kind-jyje-agent-lab -n agent-ha apply -f tests/fixtures/kind-ha/
kubectl --context kind-jyje-agent-lab -n agent-ha wait cluster/agent-ha-pg --for=condition=Ready --timeout=180s
uv run python -m scripts.check_kind_ha setup
helm upgrade --install agent-ha charts/agent --kube-context kind-jyje-agent-lab -n agent-ha \
  -f charts/agent/values-kind.yaml -f charts/agent/values-kind-langfuse.yaml \
  -f charts/agent/values-ha.yaml --set otel.enabled=true --wait --timeout 4m
uv run python -m scripts.check_kind_ha postgres
uv run python -m scripts.check_kind_ha redis
uv run python -m scripts.check_kind_ha otel
```

PostgreSQL uses CloudNativePG with three instances and requires a synchronous standby for writes. Redis uses three data instances, three Sentinels and two HAProxy replicas watching the writer role. Sentinel replication is asynchronous and can lose recent broker writes under some failures. Use durable PostgreSQL run state and verify what your own failure model requires. HAProxy in this isolated test is role-based and does not fence Redis writers during arbitrary network partitions.

[Collector resiliency](https://opentelemetry.io/docs/collector/resiliency/) · [CloudNativePG failover](https://cloudnative-pg.io/docs/1.28/failover/) · [Redis Sentinel](https://redis.io/docs/latest/manual/sentinel/)
