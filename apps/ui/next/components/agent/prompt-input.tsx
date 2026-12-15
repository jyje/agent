"use client";

import type { Ref } from "react";
import { ArrowUp } from "lucide-react";
import { authLocked } from "@workbench/api-client/personal";
import { ModelPicker, type Controls } from "./model-settings";
import type { Kind } from "@workbench/api-client";
import { InputGroup, InputGroupAddon, InputGroupButton, InputGroupTextarea } from "@/components/ui/input-group";

interface PromptInputProps {
  controls: Controls;
  kind: Kind;
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  busy?: boolean;
  active?: boolean;
  onCancel?: () => void;
  textareaRef?: Ref<HTMLTextAreaElement>;
}

export function PromptInput({
  controls, kind, value, onChange, onSubmit, busy, active, onCancel, textareaRef,
}: PromptInputProps) {
  const { t } = controls;
  const canSend = !authLocked(controls.ui) && !controls.ui.reconnect && !busy && !active && !!value.trim();

  return (
    <form onSubmit={event => {
      event.preventDefault();
      if (canSend) onSubmit();
    }}>
      <InputGroup className="workbench-composer rounded-2xl bg-card">
        <InputGroupTextarea
          ref={textareaRef}
          aria-label={t.message}
          value={value}
          maxLength={8000}
          rows={2}
          placeholder={kind === "chat" ? t.chatPrompt : t.pipelinePrompt}
          onChange={event => onChange(event.target.value)}
          onKeyDown={event => {
            if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              if (canSend) event.currentTarget.form?.requestSubmit();
            }
          }}
        />
        <InputGroupAddon align="block-end" className="justify-between">
          <ModelPicker {...controls} kind={kind} />
          {active && onCancel && (
            <InputGroupButton type="button" variant="outline" disabled={busy} onClick={onCancel}>
              {t.cancel}
            </InputGroupButton>
          )}
          <InputGroupButton type="submit" variant="default" size="icon-sm" aria-label={t.send} disabled={!canSend}>
            <ArrowUp />
          </InputGroupButton>
        </InputGroupAddon>
      </InputGroup>
    </form>
  );
}
