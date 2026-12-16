"use client";

import { useRef, useState, type Ref } from "react";
import { ArrowUp, FileText, Plus, Square, X } from "lucide-react";
import { authLocked } from "@workbench/api-client/personal";
import {
  attachmentAccept, attachmentPrompt, promptLimit, readAttachments, submitStatus,
  type Kind, type PromptAttachment,
} from "@workbench/api-client";
import { EffortPicker, ModelPicker, type Controls } from "./model-settings";
import { InputGroup, InputGroupAddon, InputGroupButton, InputGroupTextarea } from "@/components/ui/input-group";
import { Spinner } from "@/components/ui/spinner";

export type PromptInputMessage = { text: string; files: PromptAttachment[] };

interface PromptInputProps {
  controls: Controls;
  kind: Kind;
  value: string;
  onChange: (value: string) => void;
  onSubmit: (prompt: string) => Promise<boolean | undefined> | boolean | undefined;
  busy?: boolean;
  active?: boolean;
  onCancel?: () => void;
  textareaRef?: Ref<HTMLTextAreaElement>;
}

// Follows the shadcn AI Elements Prompt Input pattern: attachments on top, the textarea,
// then attach, model and effort menus, and a submit button that turns into stop while a run is active.
export function PromptInput({
  controls, kind, value, onChange, onSubmit, busy = false, active = false, onCancel, textareaRef,
}: PromptInputProps) {
  const { t } = controls;
  const [files, setFiles] = useState<PromptAttachment[]>([]);
  const [notice, setNotice] = useState("");
  const picker = useRef<HTMLInputElement>(null);
  const status = submitStatus(busy, active);
  const locked = authLocked(controls.ui) || !!controls.ui.reconnect;
  const prompt = attachmentPrompt(value, files);
  const canSend = !locked && status === "ready" && !!prompt && prompt.length <= promptLimit;

  async function submit() {
    if (!canSend) return;
    if (await onSubmit(prompt)) {
      setFiles([]);
      setNotice("");
    }
  }

  async function attach(list: FileList | null) {
    if (!list?.length) return;
    const result = await readAttachments(Array.from(list), files);
    setFiles(result.files);
    setNotice(result.rejected.length ? `${t.rejectedFiles} ${result.rejected.join(", ")}` : "");
  }

  return (
    <form onSubmit={event => { event.preventDefault(); void submit(); }}>
      <input ref={picker} type="file" multiple hidden accept={attachmentAccept}
        onChange={event => { void attach(event.target.files); event.target.value = ""; }} />
      <InputGroup className="workbench-composer rounded-2xl bg-card">
        {files.length > 0 && (
          <InputGroupAddon align="block-start" className="flex-wrap">
            {files.map(file => (
              <span key={file.id} className="prompt-attachment">
                <FileText aria-hidden="true" />
                <span title={file.name}>{file.name}</span>
                <button type="button" aria-label={`${t.removeFile} ${file.name}`}
                  onClick={() => setFiles(files.filter(item => item.id !== file.id))}><X /></button>
              </span>
            ))}
          </InputGroupAddon>
        )}
        <InputGroupTextarea
          ref={textareaRef}
          className="p-3"
          aria-label={t.message}
          value={value}
          maxLength={promptLimit}
          rows={2}
          placeholder={kind === "chat" ? t.chatPrompt : t.pipelinePrompt}
          onChange={event => onChange(event.target.value)}
          onKeyDown={event => {
            // Korean and other IME input confirms a syllable with Enter, so wait until composition ends.
            if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              if (canSend) event.currentTarget.form?.requestSubmit();
            }
          }}
        />
        <InputGroupAddon align="block-end">
          <InputGroupButton type="button" size="icon-sm" variant="outline" className="rounded-full"
            aria-label={t.attach} title={t.attach} disabled={locked || status !== "ready"}
            onClick={() => picker.current?.click()}><Plus /></InputGroupButton>
          <ModelPicker {...controls} kind={kind} />
          <EffortPicker {...controls} />
          {status === "streaming" ? (
            <InputGroupButton type="button" size="icon-sm" variant="default" className="rounded-full"
              aria-label={t.cancel} title={t.cancel} disabled={!onCancel} onClick={onCancel}><Square className="fill-current" /></InputGroupButton>
          ) : (
            <InputGroupButton type="submit" size="icon-sm" variant="default" className="rounded-full"
              aria-label={status === "submitted" ? t.sending : t.send} disabled={!canSend}>
              {status === "submitted" ? <Spinner /> : <ArrowUp />}
            </InputGroupButton>
          )}
        </InputGroupAddon>
      </InputGroup>
      {(notice || prompt.length > promptLimit) && (
        <p role="alert" className="prompt-notice">{prompt.length > promptLimit ? t.tooLong : notice}</p>
      )}
    </form>
  );
}
