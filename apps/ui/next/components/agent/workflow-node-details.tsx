"use client";

import { useCopy } from "./copy";


import type { WorkflowNode } from "@workbench/design-tokens/workflow";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";

export function WorkflowNodeDetails({ node, onClose, restoreFocus }: {
  node?: WorkflowNode;
  onClose: () => void;
  restoreFocus: (event: Event) => void;
}) {
  const t = useCopy();
  return (
    <Sheet open={!!node} onOpenChange={open => { if (!open) onClose(); }}>
      <SheetContent side="right" className="gap-0 data-[side=right]:w-full data-[side=right]:sm:max-w-md"
        onCloseAutoFocus={restoreFocus}>
        <SheetHeader className="border-b pr-12">
          <SheetTitle>{node?.label ?? "Workflow node"}</SheetTitle>
          <SheetDescription><code>{node?.id}</code></SheetDescription>
        </SheetHeader>
        {node && (
          <div className="min-h-0 space-y-5 overflow-y-auto p-4">
            <section aria-label={t.status} className="space-y-2">
              <h3 className="font-medium">{t.status}</h3>
              <p className="font-medium" aria-live="polite">
                {node.blocked ? t.blocked : t[node.state === "pending" ? "queued" : node.state]}
              </p>
            </section>
            {node.dependencies?.length ? (
              <section aria-label={t.dependsOn} className="space-y-2">
                <h3 className="font-medium">{t.dependsOn}</h3>
                <ul className="list-disc space-y-1 pl-5 text-sm">
                  {node.dependencies.map(dep => <li key={dep}>{dep}</li>)}
                </ul>
              </section>
            ) : null}
            <section aria-label={t.log} className="space-y-2">
              <h3 className="font-medium">{t.log}</h3>
              {node.logs?.length ? (
                <ol className="space-y-2 rounded-md border bg-muted/35 p-3">
                  {node.logs.map(({ message, timestamp }, index) => (
                    <li key={index} className="break-words">
                      {timestamp && <time dateTime={timestamp} className="block text-xs text-muted-foreground">{new Date(timestamp).toLocaleString(t.languageTag)}</time>}
                      {message}
                    </li>
                  ))}
                </ol>
              ) : <p className="text-muted-foreground">{t.noLog}</p>}
            </section>
            <section aria-label={t.artifacts} className="space-y-2">
              <h3 className="font-medium">{t.artifacts}</h3>
              {node.artifacts?.length ? node.artifacts.map(artifact => (
                <details key={artifact.name} open className="rounded-md border bg-muted/35 p-3">
                  <summary className="cursor-pointer break-all font-medium">{artifact.name}</summary>
                  <pre className="mt-2 whitespace-pre-wrap break-words text-xs">{artifact.content || "(empty)"}</pre>
                </details>
              )) : <p className="text-muted-foreground">{t.noArtifacts}</p>}
            </section>
          </div>
        )}
      </SheetContent>
    </Sheet>
  );
}
