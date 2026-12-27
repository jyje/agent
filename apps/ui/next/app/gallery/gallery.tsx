"use client";

import { useCallback, useEffect, useState } from "react";
import dynamic from "next/dynamic";
import { FlaskConical, GitBranch, LayoutTemplate, Sparkles } from "lucide-react";
import { galleryRoute, pushGalleryRoute } from "@workbench/design-tokens/workflow";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { DagGallery } from "./dag-gallery";
import { LiveChatGallery } from "./live-chat-gallery";
import { TestsGallery } from "./tests-gallery";

// The A2UI renderer registers browser custom elements, so it only loads in the browser.
const A2uiGallery = dynamic(() => import("./a2ui-gallery").then(module => module.A2uiGallery), { ssr: false });

export function Gallery() {
  const [route, setRoute] = useState<ReturnType<typeof galleryRoute>>();
  const tab = route?.tab ?? "chat";

  useEffect(() => {
    function sync() { setRoute(galleryRoute(new URL(location.href))); }
    sync();
    window.addEventListener("hashchange", sync);
    window.addEventListener("popstate", sync);
    return () => {
      window.removeEventListener("hashchange", sync);
      window.removeEventListener("popstate", sync);
    };
  }, []);

  // Every tab stays mounted, so only the tab that the route names follows its step.
  const stepOf = (name: string) => tab === name ? route?.step : undefined;
  const selectChat = useCallback((index: number) => setRoute(pushGalleryRoute("chat", index)), []);
  const selectWorkflow = useCallback((index: number) => setRoute(pushGalleryRoute("pipeline", index)), []);
  const selectTests = useCallback((index: number) => setRoute(pushGalleryRoute("tests", index)), []);
  const selectA2ui = useCallback((index: number) => setRoute(pushGalleryRoute("a2ui", index)), []);

  return (
      <div className="workbench-gallery mx-auto max-w-7xl px-4 py-7 sm:px-8 sm:py-10">
        <h2 className="workbench-heading">Gallery</h2>
        <p className="mt-3 text-sm text-muted-foreground">Try conversation, tools, workflow and A2UI surface scenarios from the workbench.</p>
        <Tabs className="mt-7 gap-0" value={tab} onValueChange={next => setRoute(pushGalleryRoute(next))}>
          <div className="border-b border-border pb-3">
            <TabsList aria-label="Agent surfaces">
              <TabsTrigger value="chat"><Sparkles /> Agent</TabsTrigger>
              <TabsTrigger value="pipeline"><GitBranch /> Workflow (To Do List)</TabsTrigger>
              <TabsTrigger value="a2ui"><LayoutTemplate /> A2UI</TabsTrigger>
              <TabsTrigger value="tests"><FlaskConical /> Tests</TabsTrigger>
            </TabsList>
          </div>
          <TabsContent value="chat" forceMount className="min-w-0 data-[state=inactive]:hidden">
            {route && <LiveChatGallery active={tab === "chat"} step={stepOf("chat")} select={selectChat} />}
          </TabsContent>
          <TabsContent value="pipeline" forceMount className="min-w-0 data-[state=inactive]:hidden">
            {route && <DagGallery id={route.id} active={tab === "pipeline"} select={selectWorkflow} />}
          </TabsContent>
          <TabsContent value="a2ui" forceMount className="min-w-0 data-[state=inactive]:hidden">
            {route && <A2uiGallery active={tab === "a2ui"} step={stepOf("a2ui")} select={selectA2ui} />}
          </TabsContent>
          <TabsContent value="tests" forceMount className="min-w-0 data-[state=inactive]:hidden">
            {route && <TestsGallery active={tab === "tests"} step={stepOf("tests")} select={selectTests} />}
          </TabsContent>
        </Tabs>
      </div>
  );
}
