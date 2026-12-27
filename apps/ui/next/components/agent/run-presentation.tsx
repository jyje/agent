"use client";

import { Fragment, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { AlertCircle, CheckCircle2, ChevronDown, Clock, FileText, ShieldCheck, Wrench } from "lucide-react";
import { executedTasks, promptParts, workflowProgress, workflowApprovalText, type Run } from "@workbench/api-client";
import { holdMessage, type GalleryPlaybackState } from "@workbench/api-client/gallery-playback";
import { copy, type Copy } from "@workbench/design-tokens/locale";
import { useCopy } from "./copy";
import { Feedback, type Controls } from "./model-settings";
import { MessageResponse } from "./message-response";
import { ReasoningBlock } from "./reasoning-block";
import { CodeBlock, CodeBlockContent } from "@/components/ui/code-block";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Bubble, BubbleContent } from "@/components/ui/bubble";
import { Button } from "@/components/ui/button";
import { Item, ItemActions, ItemContent, ItemMedia, ItemTitle } from "@/components/ui/item";
import { Message, MessageContent } from "@/components/ui/message";
import {
  MessageScroller, MessageScrollerButton, MessageScrollerContent,
  MessageScrollerItem, MessageScrollerProvider, MessageScrollerViewport, useMessageScroller,
} from "@/components/ui/message-scroller";
import { Spinner } from "@/components/ui/spinner";

export function RunStatus({ status, t = copy("en", "next") }: { t?: Copy; status: Run["status"] }) {
  return (
    <Badge variant={status === "failed" ? "destructive" : status === "waiting" ? "secondary" : "outline"} role="status">
      {t[status]}
    </Badge>
  );
}

export function RunFeedback({ error, reconnecting }: { error?: string | null; reconnecting?: boolean }) {
  const t = useCopy();
  return (
    <>
      {error && (
        <Alert variant="destructive">
          <AlertCircle />
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
      {reconnecting && (
        <Alert role="status">
          <Spinner />
          <AlertDescription>{t.reconnect}</AlertDescription>
        </Alert>
      )}
    </>
  );
}

function revealApproval(section: HTMLElement | null) {
  section?.scrollIntoView({ block: "nearest" });
}

export function Confirmation({ t, draft, title = "Review draft", busy, blockApproval, onDecide }: {
  t: Copy;
  draft: string;
  title?: string;
  busy?: boolean;
  blockApproval?: boolean;
  onDecide: (approved: boolean) => void;
}) {
  return (
    <section aria-label="Approval requested" ref={revealApproval}>
      <Item variant="outline" size="sm" className="bg-card">
        <ItemMedia variant="icon"><ShieldCheck aria-hidden="true" /></ItemMedia>
        <ItemContent className="min-w-0 basis-40">
          <ItemTitle>{title}</ItemTitle>
          <p className="whitespace-pre-wrap break-words text-sm text-muted-foreground">{draft}</p>
        </ItemContent>
        <ItemActions>
          <Button size="sm" variant="outline" disabled={busy} onClick={() => onDecide(false)}>{t.reject}</Button>
          <Button size="sm" disabled={busy || blockApproval} onClick={() => onDecide(true)}>{t.approve}</Button>
        </ItemActions>
      </Item>
    </section>
  );
}

function formatToolOutput(raw?: string) {
  if (!raw) return "(empty)";
  const trimmed = raw.trim();
  if ((trimmed.startsWith("{") && trimmed.endsWith("}")) || (trimmed.startsWith("[") && trimmed.endsWith("]"))) {
    try {
      return JSON.stringify(JSON.parse(trimmed), null, 2);
    } catch {
      return raw;
    }
  }
  return raw;
}

export function ToolTrace({ tools, results }: { prefix?: string; tools: string[]; results?: string[] }) {
  const t = useCopy();
  const [openMap, setOpenMap] = useState<Record<string, boolean>>({});
  return (
    <div className="agent-tools touch-manipulation" role="region" aria-label="Tools used">
      {tools.map((tool, index) => {
        const key = `${tool}-${index}`;
        const output = results?.[index];
        const hasOutput = output !== undefined;
        const isOpen = hasOutput && !!openMap[key];
        return (
          <article key={key} className="agent-tool-card" data-open={isOpen}>
            <button
              type="button"
              className="agent-tool-trigger touch-manipulation"
              disabled={!hasOutput}
              aria-expanded={hasOutput ? isOpen : undefined}
              onClick={() => hasOutput && setOpenMap(prev => ({ ...prev, [key]: !prev[key] }))}
              onDoubleClick={event => event.preventDefault()}
            >
              <Wrench aria-hidden="true" />
              <span className="agent-tool-name"><code>{tool}</code></span>
              <span className="agent-tool-badge" data-state={hasOutput ? "completed" : "running"}>
                {hasOutput ? <CheckCircle2 aria-hidden="true" /> : <Clock aria-hidden="true" />}
                {hasOutput ? t.done : t.running}
              </span>
              {hasOutput && <ChevronDown className="agent-tool-chevron" aria-hidden="true" />}
            </button>
            {hasOutput && (
              <div className="agent-collapsible" data-open={isOpen} aria-hidden={!isOpen}>
                <div className="agent-collapsible-inner">
                  <div className="agent-tool-body">
                    <span className="agent-tool-section-label">{t.result}</span>
                    <CodeBlock size="sm">
                      <CodeBlockContent wrap className="max-h-64 break-all">{formatToolOutput(output)}</CodeBlockContent>
                    </CodeBlock>
                  </div>
                </div>
              </div>
            )}
          </article>
        );
      })}
    </div>
  );
}

// Opens a replay at one message. Only the place that it opens at counts: pausing later must not move the reader.
function ReplayPosition({ messageId }: { messageId?: string }) {
  const { scrollToMessage } = useMessageScroller();
  const played = useRef(false);
  // Before the first paint, so the end of the conversation does not flash by.
  useLayoutEffect(() => {
    if (!messageId) played.current = true;
    if (!messageId || played.current) return;
    return holdMessage(messageId, () => scrollToMessage(messageId, { align: "start", scrollMargin: 48 }));
  }, [messageId, scrollToMessage]);
  return null;
}

export function RunConversation({ controls, items, busy, onDecide, showRunId = true, footer, replay }: {
  controls?: Controls;
  items: Run[];
  busy?: boolean;
  onDecide: (approved: boolean) => void;
  showRunId?: boolean;
  footer?: (run: Run) => ReactNode;
  // A Gallery replay. Each question moves to the top, and the conversation opens at the selected scenario's question.
  replay?: Pick<GalleryPlaybackState, "current" | "playing" | "seek">;
}) {
  const t = controls?.t ?? copy("en", "next");
  return (
    <MessageScrollerProvider key={replay?.seek} autoScroll>
      <MessageScroller>
        <MessageScrollerViewport>
          <MessageScrollerContent aria-label="Conversation" className="mx-auto max-w-3xl gap-5 px-5 py-6 sm:px-8">
            {items.map(item => (
              <Fragment key={item.id}>
                <MessageScrollerItem messageId={`${item.id}-user`} scrollAnchor={!!replay}>
                  <Message align="end"><MessageContent>
                    <Bubble align="end" variant="muted">
                      <BubbleContent className="whitespace-pre-wrap break-words">
                        {promptParts(item.prompt).text}
                        {promptParts(item.prompt).files.length > 0 && <span className="bubble-files">
                          {promptParts(item.prompt).files.map((name, index) =>
                            <span key={`${name}-${index}`} className="prompt-attachment"><FileText aria-hidden="true" /><span>{name}</span></span>)}
                        </span>}
                      </BubbleContent>
                    </Bubble>
                  </MessageContent></Message>
                </MessageScrollerItem>
                <MessageScrollerItem messageId={`${item.id}-assistant`}>
                  <Message><MessageContent className="w-full gap-3">
                    {(item.reasoning || item.reasoning_active) && (
                      <ReasoningBlock reasoning={item.reasoning}
                        streaming={!!item.reasoning_active && item.status === "running"}
                        durationMs={item.reasoning_duration_ms} t={t} />
                    )}
                    {!!item.tools.length && <ToolTrace prefix={t.tools} tools={item.tools} results={item.tool_results} />}
                    {item.status === "running" && !item.output && !item.reasoning && (
                      <div className="flex items-center gap-2 text-sm text-muted-foreground" role="status">
                        <Spinner /> {item.kind === "chat" ? t.preparing : t.running}
                      </div>
                    )}
                    {item.output && (item.kind === "chat"
                      ? <MessageResponse text={item.output} streaming={item.status === "running"} />
                      : <p className="workbench-result whitespace-pre-wrap break-words">{item.output}</p>)}
                    {!!executedTasks(item).tools.length && <ToolTrace prefix={t.tools} {...executedTasks(item)} />}
                    {item.model_label && (item.workflow_brief || item.kind === "pipeline") && (
                      <div className="model-progress" role="status" data-active={!!item.model_activity}>
                        <strong>{workflowProgress(item, t)}</strong>
                        {item.workflow_brief && <p>{item.workflow_brief}</p>}
                      </div>
                    )}
                    {item.error && <RunFeedback error={item.error} />}
                    {item.status === "waiting" && (
                      <Confirmation t={t} title={item.workflow_execution ? t.reviewPlan : t.draft}
                        draft={workflowApprovalText(item)} busy={busy} blockApproval={!!controls?.ui.reconnect} onDecide={onDecide} />
                    )}
                    {controls && <Feedback run={item} controls={controls} />}
                    {footer?.(item)}
                    {showRunId && !controls && (
                      <details className="text-xs text-muted-foreground">
                        <summary className="cursor-pointer">Run details</summary>
                        <p className="mt-1 break-all font-mono">{item.id}</p>
                      </details>
                    )}
                  </MessageContent></Message>
                </MessageScrollerItem>
              </Fragment>
            ))}
          </MessageScrollerContent>
        </MessageScrollerViewport>
        <MessageScrollerButton />
        {replay && <ReplayPosition messageId={!replay.playing && replay.current ? `${replay.current.id}-user` : undefined} />}
      </MessageScroller>
    </MessageScrollerProvider>
  );
}
