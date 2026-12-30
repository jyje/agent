<script setup lang="ts">
import { computed } from "vue";
import { Activity, GitBranch, GitFork, KeyRound, LayoutGrid, Pin, Plus, Settings, Sparkles } from "@lucide/vue";
import { workspaceSummary, type PersonalState } from "@workbench/api-client/personal";
import type { Copy } from "@workbench/design-tokens/locale";
import type { WorkbenchView } from "@workbench/design-tokens/workspace";
import { Button } from "@/components/ui/button";

const props = defineProps<{
  ui: PersonalState;
  t: Copy;
  ready: boolean;
}>();

const emit = defineEmits<{
  navigate: [view: WorkbenchView];
  newSession: [];
  openSession: [id: string];
}>();

const summary = computed(() => workspaceSummary(props.ui));
const liveModels = computed(() =>
  props.ui.models.filter(m => !["fake", "none", "server"].includes(m.provider)).length,
);
const recentSessions = computed(() => props.ui.sessions.slice(0, 5));
const waitingSession = computed(() => props.ui.sessions.find(s => s.status === "waiting"));

const features = computed(() => [
  {
    key: "dag",
    icon: GitBranch,
    title: props.t.homeFeatureDagTitle,
    desc: props.t.homeFeatureDagDesc,
    action: () => emit("navigate", "gallery"),
  },
  {
    key: "fork",
    icon: GitFork,
    title: props.t.homeFeatureForkTitle,
    desc: props.t.homeFeatureForkDesc,
    action: () => emit("newSession"),
  },
  {
    key: "providers",
    icon: KeyRound,
    title: props.t.homeFeatureProvidersTitle,
    desc: props.t.homeFeatureProvidersDesc,
    action: () => emit("navigate", "settings"),
  },
  {
    key: "observe",
    icon: Activity,
    title: props.t.homeFeatureObserveTitle,
    desc: props.t.homeFeatureObserveDesc,
    action: () => emit("navigate", "observe"),
  },
]);
</script>

<template>
  <div class="agent-home">
    <section class="agent-home-hero" :aria-label="t.homeTitle">
      <div class="agent-home-hero-head">
        <span class="workbench-logo" aria-hidden="true" />
        <h2>{{ t.homeTitle }}</h2>
        <span class="agent-home-eyebrow">jyje/agent</span>
      </div>
      <p>{{ t.homeTagline }}</p>
      <div class="agent-home-cta">
        <Button size="sm" @click="emit('newSession')"><Plus /> {{ t.homeStart }}</Button>
        <Button size="sm" variant="outline" @click="emit('navigate', 'gallery')"><LayoutGrid /> {{ t.homeExploreGallery }}</Button>
        <Button size="sm" variant="outline" @click="emit('navigate', 'settings')"><Settings /> {{ t.homeConfigureModels }}</Button>
      </div>
    </section>

    <section class="agent-home-section" :aria-label="t.homeStatusTitle">
      <h3>{{ t.homeStatusTitle }}</h3>
      <div class="agent-home-kpis">
        <div class="agent-home-kpi" :data-status="ready ? 'online' : undefined">
          <span>{{ t.homeRuntime }}</span>
          <strong>{{ ready ? t.homeConnected : t.homeOffline }}</strong>
          <small>
            {{
              ui.server?.managed
                ? (ui.runtime?.remote_version || ui.server?.remote_version
                    ? `${t.runtimeRemote} (Aegra v${ui.runtime?.remote_version || ui.server?.remote_version})`
                    : t.homeManagedAegra)
                : ui.auth?.guest ? t.homeGuestRuntime : t.homeDirectSqlite
            }}
          </small>
        </div>
        <button type="button" class="agent-home-kpi" @click="emit('navigate', 'settings')">
          <span>{{ t.homeProvidersLabel }}</span>
          <strong>{{ liveModels }}</strong>
          <small>{{ (ui.serverProviders ?? ui.savedProviders).length }} {{ t.providers }}</small>
        </button>
        <button type="button" class="agent-home-kpi" :data-alert="summary.waiting > 0 || undefined"
          @click="waitingSession ? emit('openSession', waitingSession.id) : emit('navigate', 'sessions')">
          <span>{{ t.sessions }}</span>
          <strong>{{ ui.sessions.length }}</strong>
          <small>{{ t.homeWaitingLabel }}: {{ summary.waiting }}</small>
        </button>
        <button type="button" class="agent-home-kpi" @click="emit('navigate', 'observe')">
          <span>{{ t.totalTokens }}</span>
          <strong>{{ summary.total_tokens.toLocaleString() }}</strong>
          <small>{{ summary.calls }} {{ t.calls }} · {{ t.approvalRate }} {{ summary.approvalRate == null ? "–" : `${summary.approvalRate}%` }}</small>
        </button>
      </div>
    </section>

    <section class="agent-home-section" :aria-label="t.homeFeaturesTitle">
      <h3>{{ t.homeFeaturesTitle }}</h3>
      <div class="agent-home-features">
        <button v-for="item in features" :key="item.key" type="button" class="agent-home-feature" @click="item.action()">
          <component :is="item.icon" aria-hidden="true" />
          <strong>{{ item.title }}</strong>
          <p>{{ item.desc }}</p>
        </button>
      </div>
    </section>

    <section class="agent-home-section" :aria-label="t.homeRecentTitle">
      <h3>{{ t.homeRecentTitle }}</h3>
      <div v-if="recentSessions.length" class="agent-home-recent">
        <button v-for="session in recentSessions" :key="session.id" type="button"
          class="agent-home-recent-row" @click="emit('openSession', session.id)">
          <Pin v-if="session.pinned" aria-hidden="true" />
          <GitFork v-else-if="session.forked_from" aria-hidden="true" />
          <Sparkles v-else aria-hidden="true" />
          <span>{{ session.title }}</span>
          <span v-if="session.status" class="obs-status" :data-status="session.status">{{ t[session.status] }}</span>
        </button>
      </div>
      <p v-else class="text-sm text-muted-foreground">{{ t.homeNoSessions }}</p>
    </section>
  </div>
</template>
