"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, GitBranch, Sparkles } from "lucide-react";
import { galleryRoute, pushGalleryRoute } from "@workbench/design-tokens/workflow";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { DagGallery } from "./dag-gallery";
import { LiveChatGallery } from "./live-chat-gallery";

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

  const selectChat = useCallback((index: number) => setRoute(pushGalleryRoute("chat", index)), []);
  const selectWorkflow = useCallback((index: number) => setRoute(pushGalleryRoute("pipeline", index)), []);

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
        <Tabs className="mt-7 gap-0" value={tab} onValueChange={next => setRoute(pushGalleryRoute(next))}>
          <div className="border-b border-border pb-3">
            <TabsList aria-label="Agent surfaces">
              <TabsTrigger value="chat"><Sparkles /> Deep Agents</TabsTrigger>
              <TabsTrigger value="pipeline"><GitBranch /> Workflow</TabsTrigger>
            </TabsList>
          </div>
          <TabsContent value="chat" forceMount className="min-w-0 data-[state=inactive]:hidden">
            {route && <LiveChatGallery active={tab === "chat"} step={route.step} select={selectChat} />}
          </TabsContent>
          <TabsContent value="pipeline" forceMount className="min-w-0 data-[state=inactive]:hidden">
            {route && <DagGallery id={route.id} active={tab === "pipeline"} select={selectWorkflow} />}
          </TabsContent>
        </Tabs>
      </main>
    </div>
  );
}
