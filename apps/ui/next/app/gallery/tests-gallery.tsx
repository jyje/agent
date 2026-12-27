"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { CircleCheck, CircleDashed, CircleMinus, CircleX } from "lucide-react";
import { isTerminal } from "@workbench/api-client";
import {
  createGalleryTests, initialTestState, testReport, testScenarios, testSources, testSummary,
  type CheckResult, type GalleryTests, type TestResults,
} from "@workbench/api-client/gallery-tests";
import { copy } from "@workbench/design-tokens/locale";
import { useCopy } from "@/components/agent/copy";
import { Observability } from "@/components/agent/observability";
import { RunMeta } from "@/components/agent/run-meta";
import { RunConversation, RunStatus } from "@/components/agent/run-presentation";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ScenarioControls } from "./scenario-controls";
import { ScenarioDetails } from "./scenario-details";

const icons = { pending: CircleDashed, passed: CircleCheck, failed: CircleX, skipped: CircleMinus };

function CheckRow({ label, result }: { label: string; result: CheckResult }) {
  const Icon = icons[result.status];
  return <li data-status={result.status}>
    <Icon aria-hidden="true" />
    <span>{label}{result.detail && <small>{result.detail}</small>}</span>
    <em>{result.status}</em>
  </li>;
}

function Checks({ results }: { results: TestResults }) {
  const summary = testSummary(results);
  return <section className="test-checks" aria-label="Checks">
    <h3>Checks <span role="status" data-failed={summary.failed > 0}>
      {summary.passed}/{summary.total} passed{summary.failed > 0 && `, ${summary.failed} failed`}{summary.skipped > 0 && `, ${summary.skipped} skipped`}
    </span></h3>
    {testScenarios.map(scenario => <div key={scenario.id}>
      <h4>{scenario.title}</h4>
      <ul>{scenario.checks.map(check =>
        <CheckRow key={check.id} label={check.label} result={results[scenario.id][check.id]} />)}</ul>
    </div>)}
  </section>;
}

export function TestsGallery({ active, step, select }: { active: boolean; step?: number; select: (i: number) => void }) {
  const t = useCopy();
  const [state, setState] = useState(initialTestState);
  const [focus, setFocus] = useState<string>();
  const [tests, setTests] = useState<GalleryTests>();
  const preview = useRef<HTMLDivElement>(null);
  const routeStep = useRef(step);

  useEffect(() => {
    const controller = createGalleryTests("/api", setState, { navigate: select, initial: routeStep.current, preview: () => preview.current });
    setTests(controller);
    return () => controller.close();
  }, [select]);
  useEffect(() => { if (!active && state.playing) tests?.pause(); }, [active, state.playing, tests]);
  useEffect(() => {
    if (routeStep.current === step) return;
    routeStep.current = step;
    if (step !== undefined && step !== state.index) tests?.select(step, false, false);
  }, [step, state.index, tests]);

  const { index, playing, items, error, recording, scenarios, recordings, results } = state;
  // The grid reloads when a run in this list changes its status.
  const key = items.map(run => `${run.id}:${run.status}`).join();
  const thread = items[0]?.thread_id;
  const workspace = useMemo(() => ({
    locale: "en" as const, ratings: {},
    sessions: [{ id: `${thread}:${key}`, title: "", runs: [] }],
  }), [thread, key]);

  return (
    <div className="mt-5 grid min-w-0 gap-4 lg:grid-cols-[15rem_minmax(0,1fr)]">
      <Card size="sm" className="h-fit">
        <CardContent className="space-y-3">
          <ScenarioControls index={index} scenarios={scenarios} playing={playing} recording={recording} recordings={recordings}
            newSession={() => { setFocus(undefined); void tests?.newSession(); }} openRecording={id => tests?.openRecording(id)}
            select={(i, play) => tests?.select(i, play)}
            onAutoplayChange={auto => tests?.setAutoAdvance(auto)}
            toggle={auto => playing ? tests?.pause() : tests?.play(auto)} />
        </CardContent>
      </Card>
      <Card role="region" aria-label="Test preview" className="min-w-0 gap-0 overflow-hidden py-0">
        <CardHeader className="flex items-center justify-between border-b px-4 py-3">
          <CardTitle><h2 key={index} className="scenario-title">{scenarios[index].title}</h2></CardTitle>
          {state.current && <RunStatus status={state.current.status} />}
        </CardHeader>
        {error && <p role="alert" className="px-4 py-2 text-sm text-destructive">{error}</p>}
        <div ref={preview} className="h-96 min-w-0 bg-background">
          {items.length ? <RunConversation items={items} replay={state} onDecide={() => {}} showRunId={false}
            footer={run => isTerminal(run.status) && <div className="agent-actions"><RunMeta run={run} t={t} onInspect={() => setFocus(run.id)} /></div>} /> : (
            <p className="p-5 text-sm text-muted-foreground">
              {playing ? "Starting test…" : "Press Play to run every test, or New session to run them afresh."}
            </p>
          )}
        </div>
        <Checks results={results} />
        <ScenarioDetails id={scenarios[index].id ?? ""} state={testReport(state)} sources={testSources} />
      </Card>
      <Card role="region" aria-label="Test observability" className="test-observability min-w-0 gap-0 overflow-hidden py-0 lg:col-span-2">
        <CardHeader className="border-b px-4 py-3">
          <CardTitle><h2>Test observability</h2></CardTitle>
          <p className="text-sm text-muted-foreground">Only test runs appear here. They stay out of your sessions and Langfuse, and New session clears them.</p>
        </CardHeader>
        {active && tests && <Observability ui={workspace} api={tests} t={copy("en", "next")} focus={focus} />}
      </Card>
    </div>
  );
}
