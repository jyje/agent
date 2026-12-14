"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, GitBranch, Sparkles } from "lucide-react";
import { workflowScenarioId, workflowScenarios, type WorkflowScenarioId } from "@workbench/design-tokens/workflow";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { DagGallery } from "./dag-gallery";
import { LiveChatGallery } from "./live-chat-gallery";

export function Gallery() {
  const [tab, setTab] = useState("chat");
  const [ready, setReady] = useState(false);
  const [scenario, setScenario] = useState<WorkflowScenarioId>(workflowScenarios[0].id);

  useEffect(() => {
    function sync() {
      const url = new URL(window.location.href);
      const id = url.searchParams.get("scenario");
      const numbered = /^#[1-9]\d*$/.test(url.hash) ? workflowScenarios[Number(url.hash.slice(1)) - 1] : undefined;
      const workflow = numbered || id || url.hash === "#workflow-dag" || url.searchParams.get("tab") === "workflow";
      setTab(workflow ? "pipeline" : "chat");
      setScenario(numbered?.id ?? workflowScenarioId(id));
      setReady(true);
    }
    sync();
    window.addEventListener("hashchange", sync);
    window.addEventListener("popstate", sync);
    return () => {
      window.removeEventListener("hashchange", sync);
      window.removeEventListener("popstate", sync);
    };
  }, []);

  const navigate = useCallback((next: string, id?: WorkflowScenarioId) => {
    const url = new URL(window.location.href);
    url.searchParams.delete("scenario");
    url.searchParams.delete("tab");
    if (next === "pipeline" && !id) url.searchParams.set("tab", "workflow");
    url.hash = id ? String(workflowScenarios.findIndex(item => item.id === id) + 1) : "";
    if (url.href !== window.location.href) window.history.pushState(null, "", url);
    setTab(next);
    setScenario(id ?? workflowScenarios[0].id);
  }, []);
  const selectWorkflow = useCallback((id: WorkflowScenarioId) => navigate("pipeline", id), [navigate]);

  return (
    <div className="min-h-dvh bg-background">
      <header className="border-b border-border bg-card">
        <div className="mx-auto max-w-7xl px-4 py-3 sm:px-8">
          <Button asChild variant="ghost" size="sm"><Link href="/"><ArrowLeft /> Workbench</Link></Button>
        </div>
      </header>
      <main className="workbench-gallery mx-auto max-w-7xl px-4 py-7 sm:px-8 sm:py-10">
        <h1 className="workbench-heading">Gallery</h1>
        <p className="mt-3 text-sm text-muted-foreground">Try conversation, tools, and workflow scenarios from the workbench.</p>
        <Tabs className="mt-7 gap-0" value={tab} onValueChange={next => navigate(next)}>
          <div className="border-b border-border pb-3">
            <TabsList aria-label="Agent surfaces">
              <TabsTrigger value="chat"><Sparkles /> Deep Agents</TabsTrigger>
              <TabsTrigger value="pipeline"><GitBranch /> Workflow</TabsTrigger>
            </TabsList>
          </div>
          <TabsContent value="chat" forceMount className="min-w-0 data-[state=inactive]:hidden">
            <LiveChatGallery active={tab === "chat"} />
          </TabsContent>
          <TabsContent value="pipeline" forceMount className="min-w-0 data-[state=inactive]:hidden">
            {ready && <DagGallery id={scenario} active={tab === "pipeline"} select={selectWorkflow} />}
          </TabsContent>
        </Tabs>
      </main>
    </div>
  );
}
