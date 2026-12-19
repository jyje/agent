# 데이터 저장소 고가용성과 트레이스 영속 전송

[English](kind-ha.md) / [한국어](kind-ha-ko.md)

외부 데이터 저장소를 연결할 때 [values-ha.yaml](../charts/agent/values-ha.yaml)을 적용합니다. 릴리스 네임스페이스에 참조할 Secret을 만들고 PostgreSQL 쓰기 주소를 `DATABASE_URL`에, Redis 쓰기 주소를 `REDIS_URL`에 넣습니다. FastAPI와 Aegra는 같은 PostgreSQL 데이터베이스를 사용합니다. 두 주소는 주 서버가 바뀌어도 유지되어야 합니다. 배포 환경에 맞는 TLS와 자격 증명을 설정하세요. Aegra는 Redis URL 하나를 사용하므로 관리형 쓰기 주소나 주 서버를 찾는 프록시를 연결합니다. 읽기 복제본이 섞인 서비스에서는 쓰기가 실패할 수 있습니다.

[외부 Langfuse 설정](gateway-langfuse-ko.md#kind에서-외부-langfuse-연동)과 함께 `otel.enabled`를 켭니다. Collector는 애플리케이션 트레이스를 OTLP/HTTP로 받고, 복제본별 PVC에 전송 큐를 저장합니다. 재시도 가능한 오류에는 시간 한도를 두지 않습니다. 트레이스 발생량과 예상 장애 시간에 맞춰 `otel.queueSize`와 `otel.storage`를 정하고, 큐 사용량과 내보내기 오류를 모니터링하며, 재시작 시 PVC를 유지하세요. Collector가 받아 기록한 항목은 Pod 재시작 후에도 남습니다. 저장 확인 전 SDK 버퍼, 가득 찼거나 유실된 볼륨, 재시도 불가 오류, Langfuse Gateway가 별도로 전송하는 관측은 이 범위 밖입니다.

## kind에서 재현

[외부 Langfuse kind 가이드](gateway-langfuse-ko.md#kind에서-외부-langfuse-연동)의 설정 단계까지 진행하고 실험 클러스터와 kubeconfig를 유지합니다. 이번 실험은 별도 네임스페이스와 Helm 릴리스를 사용합니다. Redis 실험 매니페스트에는 인증이 없으므로 격리된 클러스터에서만 사용하세요. 단일 kind 노드를 사용하므로 노드가 내려가면 모든 복제본이 함께 중단됩니다.

[재현 명령](kind-ha.md#reproduce-on-kind)을 순서대로 실행합니다. PostgreSQL 이미지는 기존 로컬 이미지를 숫자 버전 태그로 재사용합니다. CloudNativePG 운영자, HAProxy, OTel Collector는 캐시에 없으면 새로 가져옵니다.

PostgreSQL은 CloudNativePG 인스턴스 3개를 사용하며, 쓰기에는 동기 대기 서버 1개가 필요합니다. Redis는 데이터 인스턴스 3개, Sentinel 3개, 쓰기 역할을 확인하는 HAProxy 복제본 2개로 구성합니다. Redis 복제는 비동기이므로 일부 장애에서는 최근 브로커 쓰기가 유실될 수 있습니다. PostgreSQL의 실행 상태를 보존하고 배포 환경에서 필요한 장애 조건을 따로 검증하세요. 실험용 HAProxy는 역할을 기준으로 동작하며 임의의 네트워크 분할에서 Redis 쓰기 노드를 격리하는 기능은 제공하지 않습니다.

[Collector 복구 설계](https://opentelemetry.io/docs/collector/resiliency/) · [CloudNativePG 장애 전환](https://cloudnative-pg.io/docs/1.28/failover/) · [Redis Sentinel](https://redis.io/docs/latest/manual/sentinel/)
