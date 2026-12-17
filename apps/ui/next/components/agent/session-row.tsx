"use client";

import { useEffect, useRef, useState } from "react";
import { Popover } from "radix-ui";
import { Activity, Ellipsis, GitFork, Pencil, Pin, PinOff, Trash2 } from "lucide-react";
import type { Session } from "@workbench/api-client/personal";
import type { Copy } from "@workbench/design-tokens/locale";
import { Button } from "@/components/ui/button";

export function SessionRow({ session, active, disabled, t, onOpen, onRename, onPin, onFork, onInspect, onDelete }: {
  session: Session;
  active: boolean;
  disabled: boolean;
  t: Copy;
  onOpen: (id: string) => void;
  onRename: (id: string, title: string) => void;
  onPin: (id: string, pinned: boolean) => void;
  onFork: (id: string) => void;
  onInspect: (session: Session) => void;
  onDelete: (id: string) => void;
}) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (editing) {
      inputRef.current?.focus();
      inputRef.current?.select();
    }
  }, [editing]);

  const startRename = () => {
    setMenuOpen(false);
    setDraft(session.title);
    setEditing(true);
  };

  const commitRename = () => {
    if (!editing) return;
    setEditing(false);
    const cleaned = draft.trim();
    if (cleaned && cleaned !== session.title) {
      onRename(session.id, cleaned);
    }
  };

  return (
    <div className="orbit-session-item" data-active={active || undefined}>
      {editing ? (
        <form className="orbit-session-rename" onSubmit={event => { event.preventDefault(); commitRename(); }}>
          <input ref={inputRef} value={draft} onChange={event => setDraft(event.target.value)}
            aria-label={t.rename} maxLength={64}
            onKeyDown={event => { if (event.key === "Escape") { event.preventDefault(); setEditing(false); } }}
            onBlur={commitRename} />
        </form>
      ) : (
        <>
          <Button variant="ghost" className="orbit-session-open" title={session.title}
            data-status={session.status} data-kind={session.kind}
            aria-current={active || undefined} disabled={disabled}
            onClick={() => onOpen(session.id)}>
            {session.pinned && <Pin className="orbit-session-pin" aria-hidden="true" />}
            {session.forked_from && <GitFork className="orbit-session-fork" aria-hidden="true" />}
            <span>{session.title}</span>
          </Button>
          <Popover.Root open={menuOpen} onOpenChange={setMenuOpen}>
            <Popover.Trigger asChild>
              <Button type="button" variant="ghost" size="icon-sm" className="orbit-session-more"
                aria-label={t.sessionActions} title={t.sessionActions} disabled={disabled}
                onClick={event => event.stopPropagation()}>
                <Ellipsis />
              </Button>
            </Popover.Trigger>
            <Popover.Portal>
              <Popover.Content align="start" side="right" sideOffset={6} className="orbit-session-menu" aria-label={t.sessionActions}>
                <Button type="button" variant="ghost" onClick={startRename}>
                  <Pencil /><span>{t.rename}</span>
                </Button>
                <Button type="button" variant="ghost" onClick={() => { setMenuOpen(false); onPin(session.id, !session.pinned); }}>
                  {session.pinned ? <PinOff /> : <Pin />}<span>{session.pinned ? t.unpin : t.pin}</span>
                </Button>
                <Button type="button" variant="ghost" onClick={() => { setMenuOpen(false); onFork(session.id); }}>
                  <GitFork /><span>{t.forkSession}</span>
                </Button>
                {session.forked_from && (
                  <Button type="button" variant="ghost" onClick={() => { setMenuOpen(false); onOpen(session.forked_from!); }}>
                    <GitFork /><span>{t.openParentSession}</span>
                  </Button>
                )}
                <Button type="button" variant="ghost" onClick={() => { setMenuOpen(false); onInspect(session); }}>
                  <Activity /><span>{t.inspect}</span>
                </Button>
                <Button type="button" variant="ghost" data-destructive="true" onClick={() => { setMenuOpen(false); onDelete(session.id); }}>
                  <Trash2 /><span>{t.delete}</span>
                </Button>
              </Popover.Content>
            </Popover.Portal>
          </Popover.Root>
        </>
      )}
    </div>
  );
}
