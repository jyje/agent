// English is the fallback. Override individual strings per surface without forking a component.
const en = {
  copyCode: "Copy code", copied: "Copied", copyFailed: "Select the code and copy it manually.",
  totalTokens: "Tokens", workspaceUsage: "Workspace summary", approvalRate: "Positive",
  access: "Access control", accessToken: "Access token", signIn: "Sign in", signOut: "Sign out",
  signedInAs: "Signed in", authRequired: "Sign in with an access token in Settings to continue.",
  deviceStore: "Device logins are saved in ~/.jyje/agent-orbit/auth on this computer. Enable the provider to reconnect.",
  unavailable: "This model is no longer available. Check your account or start a new session with another model.",
  autoRefresh: "Updating automatically",
  inference: "Inference", input: "Input", output: "Output", characters: "characters", calls: "Model calls",
  languageTag: "en", noLog: "No log entries for this node.", noArtifacts: "No artifacts for this node.",
  horizontal: "Horizontal layout", flipDown: "Switch to vertical layout", flipRight: "Switch to horizontal layout",
  progress: "Task progress", reviewing: "Reviewing text", summarizing: "Writing progress update",
  newSession: "New session", chat: "Deep Agents", pipeline: "Workflow", gallery: "Gallery",
  settings: "Settings", recent: "Recent", observe: "Observability", language: "Language", views: "Views",
  providers: "Model providers", connect: "Connect", login: "Sign in with a device code",
  temporary: "Temporary API key", models: "models", choose: "Choose model", search: "Search models",
  settingsHint: "Connect multiple accounts, then choose a model in the prompt.",
  safety: "Temporary API keys stay in this page’s memory and are sent to your API for requests. Live calls may incur charges.",
  secure: "Open localhost or HTTPS to connect accounts.", empty: "No matching models",
  fake: "Simulated response", none: "No LLM", server: "Server default", live: "Live model",
  message: "Message", send: "Send message", cancel: "Cancel run", toggle: "Toggle sidebar",
  shortcuts: "Keyboard shortcuts", newline: "New line", sendKey: "Send message",
  welcome: "What are we working on?", workflowTitle: "Run a workflow",
  chatPrompt: "Message Deep Agents…", pipelinePrompt: "Enter text for the workflow…",
  suggestions: ["AI review", "Plan a workflow", "Make a to-do list", "Count words"],
  cleanup: "Try text cleanup", tool: "Tool", plan: "Plan", review: "AI review", local: "Local",
  result: "Result", approve: "Approve", reject: "Reject", draft: "Review draft", reviewPlan: "Review workflow plan",
  runId: "Run ID", open: "Open", detail: "Run details", trace: "Trace", session: "Session", spans: "Spans",
  inspect: "Inspect trace", good: "Helpful", bad: "Not helpful", score: "Feedback", retry: "Retry sync",
  sent: "Sent to Langfuse", saved: "Saved locally", noTrace: "Select a run to inspect its trace.",
  workflowSteps: "Workflow steps", reconnect: "Reconnecting…", pending: "Connecting…",
  startup: "Starting local API…", retryConnection: "Retry connection", preparing: "Preparing a reply…",
  todos: "To-do list", status: "Status", log: "Execution log", artifacts: "Artifacts", running: "In progress",
  waiting: "Awaiting approval", completed: "Completed", rejected: "Rejected", failed: "Failed", cancelled: "Cancelled",
  done: "Done", skipped: "Skipped", queued: "Pending", refresh: "Refresh", run: "Run", tools: "Ran",
  reconnectModel: "Reconnect in Settings to continue", managed: "This server manages its own model.",
  newThread: "Changing models starts a new session.", scoreHint: "Ratings for this browser",
  sessions: "Sessions", traces: "Traces", name: "Name", time: "Time", latency: "Latency", model: "Model",
  type: "Type", errors: "Errors", feedback: "Feedback", filter: "Filter by name, ID or model",
  started: "Started", duration: "Duration", noRows: "Nothing recorded yet. Send a message to create a session.",
  generation: "Generation", span: "Span", close: "Close", timeline: "Timeline", parent: "Parent",
  avgLatency: "Avg latency", openSession: "Open session", loading: "Loading…",
  toDo: "To do", listView: "List view", graphView: "Graph view", collapse: "Collapse", expand: "Expand",
};
const ko: typeof en = {
  copyCode: "코드 복사", copied: "복사 완료", copyFailed: "코드를 선택해 직접 복사해 주세요.",
  totalTokens: "토큰", workspaceUsage: "누적 관측 요약", approvalRate: "긍정 비율",
  access: "접근 권한", accessToken: "접근 토큰", signIn: "로그인", signOut: "로그아웃",
  signedInAs: "로그인됨", authRequired: "계속하려면 설정에서 접근 토큰으로 로그인하세요.",
  deviceStore: "기기 인증은 이 컴퓨터의 ~/.jyje/agent-orbit/auth에 저장됩니다. 공급자를 다시 체크하면 연결됩니다.",
  unavailable: "이 모델은 현재 사용할 수 없습니다. 계정을 확인하거나 다른 모델로 새 세션을 시작하세요.",
  autoRefresh: "자동 갱신 중",
  inference: "추론", input: "입력", output: "출력", characters: "자", calls: "모델 호출",
  languageTag: "ko", noLog: "아직 실행 기록이 없습니다.", noArtifacts: "아직 생성된 아티팩트가 없습니다.",
  horizontal: "가로 배치", flipDown: "세로 배치로 전환", flipRight: "가로 배치로 전환",
  progress: "작업 진행도", reviewing: "텍스트 검토 중", summarizing: "진행 상황 작성 중",
  newSession: "새 세션", chat: "딥 에이전트", pipeline: "워크플로우", gallery: "갤러리",
  settings: "설정", recent: "최근 세션", observe: "관측성", language: "언어", views: "화면",
  providers: "모델 공급자", connect: "연결", login: "기기 코드로 로그인",
  temporary: "임시 API 키", models: "개 모델", choose: "모델 선택", search: "모델 검색",
  settingsHint: "공급자를 여러 개 연결하고 입력창에서 모델을 선택하세요.",
  safety: "임시 API 키는 페이지 메모리에 두고 요청할 때 API로 전송합니다. 실제 호출은 비용이 발생할 수 있습니다.",
  secure: "계정 연결은 localhost 또는 HTTPS에서 가능합니다.", empty: "검색 결과가 없습니다.",
  fake: "모의 응답", none: "LLM 없음", server: "서버 기본값", live: "실제 모델",
  message: "메시지", send: "메시지 보내기", cancel: "실행 취소", toggle: "사이드바 전환",
  shortcuts: "키보드 단축키", newline: "줄바꿈", sendKey: "보내기",
  welcome: "무엇을 함께 해볼까요?", workflowTitle: "워크플로우 실행",
  chatPrompt: "딥 에이전트에 메시지 보내기…", pipelinePrompt: "워크플로우에 사용할 텍스트 입력…",
  suggestions: ["AI 검토", "워크플로우 계획", "할 일 목록", "단어 수 세기"],
  cleanup: "텍스트 정리", tool: "도구", plan: "계획", review: "AI 검토", local: "로컬",
  result: "결과", approve: "승인", reject: "거절", draft: "초안 검토", reviewPlan: "워크플로우 계획 검토",
  runId: "실행 ID", open: "열기", detail: "실행 정보", trace: "트레이스", session: "세션", spans: "스팬",
  inspect: "트레이스 보기", good: "도움이 됨", bad: "도움이 안 됨", score: "평가", retry: "동기화 재시도",
  sent: "Langfuse 전송 완료", saved: "로컬 저장됨", noTrace: "세션을 열고 실행 기록을 확인하세요.",
  workflowSteps: "워크플로우 단계", reconnect: "재연결 중…", pending: "연결 중…",
  startup: "로컬 API 시작 중…", retryConnection: "다시 연결", preparing: "답변 준비 중…",
  todos: "할 일 목록", status: "상태", log: "실행 로그", artifacts: "아티팩트", running: "실행 중",
  waiting: "승인 대기", completed: "완료", rejected: "거절", failed: "실패", cancelled: "취소",
  done: "완료", skipped: "건너뜀", queued: "대기", refresh: "새로고침", run: "실행", tools: "도구 실행",
  reconnectModel: "계속하려면 설정에서 다시 연결하세요", managed: "이 서버에서 모델을 관리합니다.",
  newThread: "모델을 바꾸면 새 세션을 시작합니다.", scoreHint: "이 브라우저의 평가",
  sessions: "세션", traces: "트레이스", name: "이름", time: "시각", latency: "지연 시간", model: "모델",
  type: "유형", errors: "오류", feedback: "피드백", filter: "이름, ID, 모델로 필터",
  started: "시작", duration: "소요 시간", noRows: "아직 기록이 없습니다. 메시지를 보내면 세션이 생깁니다.",
  generation: "생성", span: "스팬", close: "닫기", timeline: "타임라인", parent: "상위",
  avgLatency: "평균 지연", openSession: "세션 열기", loading: "불러오는 중…",
  toDo: "할 일", listView: "목록 보기", graphView: "그래프 보기", collapse: "접기", expand: "펼치기",
};
export type Copy = typeof en;
type Surface = "next" | "vue" | "tauri";
const overrides: Partial<Record<Surface, Partial<Record<"en" | "ko", Partial<Copy>>>>> = {
  tauri: { en: { scoreHint: "Ratings on this device" }, ko: { scoreHint: "이 기기의 평가" } },
};
export function copy(locale: "en" | "ko", surface: Surface): Copy {
  return { ...en, ...(locale === "ko" ? ko : {}), ...overrides[surface]?.[locale] };
}
export function modeText(provider: string, t: Copy) {
  return provider === "fake" ? t.fake : provider === "none" ? t.none : provider === "server" ? t.server : t.live;
}
export function exampleHint(provider: string, t: Copy) {
  if (provider === "none") return t.none;
  if (provider === "fake") return "Fake";
  if (provider === "server") return t.server;
  return "LLM";
}
