# 운영 배포

배포 전 [장기 보안 이슈 #4](https://github.com/jyje/agent/issues/4)에서 Zod 경고와 A2UI 입력 제한을 검토하고 남은 위험을 기록합니다.

웹은 Next.js가 /api 요청을 FastAPI로 전달하며 Tauri 앱은 Vue를 사용합니다. Images 워크플로우는 GitHub 표준 러너에서 Linux ARM64 이미지를 빌드합니다. main에서는 세 이미지의 커밋 태그로 차트를 패키징하고 GHCR에 올린 뒤 다시 받아 원본과 비교합니다. PR에서는 게시하지 않습니다. 작업 요약에 나온 버전을 지정합니다.

공개 릴리스 경로는 `ghcr.io/jyje/agent/{next,api,aegra}`입니다. CI는 각 커밋 태그의 매니페스트를 익명으로 조회할 수 있는지 확인한 뒤 차트를 게시합니다. 이전 agent-workbench 이미지의 권한은 유지합니다.

```sh
helm pull oci://ghcr.io/jyje/charts/agent --version "$VERSION" --untar
helm template agent ./agent -f ./agent/values-production.yaml --namespace agent
```

1. 배포 계정에서 차트와 이미지 세 개를 모두 받을 수 있는지 확인합니다. 패키지 공개 여부는 저장소와 별개입니다. 비공개라면 Helm 인증과 네임스페이스의 imagePullSecrets를 준비합니다. ARM64 노드를 사용합니다.
2. values-production.yaml을 적용합니다. 비밀 관리 도구로 agent-ha-connections에 HA 쓰기 엔드포인트 DATABASE_URL과 REDIS_URL을, agent-auth에 사용자별 AGENT_USER_TOKENS나 [OIDC 로그인](oidc-ko.md)에 쓸 AGENT_OIDC_CLIENT_SECRET을 넣습니다. 둘 다 넣어도 됩니다. 인증 값이 비면 API 시작이 차단됩니다. 개발 기본값은 로컬 저장소와 모의 추론입니다.
3. NetworkPolicy를 지원하는 CNI를 사용합니다. agent-web의 3000 포트만 TLS로 노출하고 SSE 버퍼링을 끄고 읽기 제한 시간을 충분히 둡니다. 다른 Pod에서 agent-api와 agent-aegra 접근이 차단되는지 확인합니다. Aegra는 API를 신뢰하므로 네임스페이스를 격리합니다. 외부 Langfuse와 영속 OTel 큐는 [HA 검증](kind-ha-ko.md)을 따릅니다.
4. jyje/cluster에 추적 이슈를 만들고 차트만 등록하는 PR을 먼저 제출합니다. 승인 후 별도 Argo CD Application PR에 운영 설정을 적용합니다. Synced, Healthy, Ready와 이미지 태그를 확인하고 익명 요청 거부, 인증 채팅, 승인과 재개, Pod 교체 후 SSE 재연결을 검증합니다.
5. 실패하면 DB 마이그레이션 호환성을 확인하고 직전 검증된 Application 버전과 설정으로 복구합니다. 실측 기록을 남길 때까지 이슈를 열어 둡니다.

## 탐색 검증

Next.js와 Vue 홈에서 너비 320, 375, 1280 CSS 픽셀마다 가로 넘침을 확인하고 axe로 WCAG 2.0 및 2.1 A/AA 규칙을 검사합니다. Tab으로 본문 건너뛰기를 선택하고 Enter로 본문에 초점이 이동하는지 확인합니다. 375픽셀에서 Enter로 메뉴를 열고 Escape로 토글에 초점을 돌려봅니다. 출시 전에는 동작 줄이기, 터치, 스크린 리더도 점검합니다. 홈 자동 검사는 앱의 일부만 다룹니다.
