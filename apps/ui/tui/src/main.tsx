import React, { useEffect, useRef, useState } from "react";
import { Box, Text, render, useApp, useInput } from "ink";
import TextInput from "ink-text-input";
import { createWorkbench, isTerminal, type Kind, type WorkbenchState } from "@workbench/api-client";

const baseUrl = process.env.AGENT_API_URL || "http://127.0.0.1:8000";
const token = process.env.AGENT_API_TOKEN;

function App() {
  const { exit } = useApp();
  const [kind, setKind] = useState<Kind>("chat");
  const [prompt, setPrompt] = useState("");
  const [state, setState] = useState<WorkbenchState>({ history: [], busy: false, connected: true, error: "" });
  const controller = useRef<ReturnType<typeof createWorkbench> | null>(null);
  const { run, history, busy, connected, error } = state;
  const active = !!run && !isTerminal(run.status);
  const timeline = run ? [...history, run] : history;

  useEffect(() => {
    const workbench = createWorkbench(baseUrl, setState, token);
    controller.current = workbench;
    return () => workbench.close();
  }, []);

  useInput((input, key) => {
    if (key.escape) {
      exit();
      return;
    }
    if (busy) return;
    if (key.tab && !active) setKind(current => current === "chat" ? "pipeline" : "chat");
    if (key.ctrl && input === "n" && !active) {
      controller.current?.reset();
      setPrompt("");
    }
    if (key.ctrl && input === "x" && active) void controller.current?.cancel();
    if (run?.status === "waiting") {
      if (input === "y" || input === "n") void controller.current?.decide(input === "y");
    }
  });

  async function send(text: string) {
    if (!active && !busy && text.trim() && await controller.current?.start(kind, text)) {
      setPrompt("");
    }
  }

  return (
    <Box flexDirection="column" paddingX={1}>
      <Text bold>Agent Orbit / {kind === "chat" ? "Chat" : "Workflow"}</Text>
      {timeline.map(item => (
        <Box flexDirection="column" marginTop={1} key={item.id}>
          <Text bold>You: {item.prompt}</Text>
          <Text dimColor>{item.status}{item.step ? ` · ${item.step}` : ""}</Text>
          {item.tools.length > 0 && <Text dimColor>Tools: {item.tools.join(", ")}</Text>}
          {item.output && <Text>{item.output}</Text>}
          {item.error && <Text color="red">{item.error}</Text>}
          {item.status === "waiting" && (
            <>
              <Text color="yellow">Review draft: {item.approval}</Text>
              <Text>Y to approve, N to reject</Text>
            </>
          )}
        </Box>
      ))}
      {error && <Text color="red">{error}</Text>}
      {!connected && active && <Text color="yellow">Reconnecting to the run…</Text>}
      <Box marginTop={1}>
        {!active && <><Text bold>{"> "}</Text><TextInput value={prompt} onChange={setPrompt}
          onSubmit={value => { void send(value); }} focus={!busy} placeholder="Enter a message" /></>}
        {active && <Text dimColor>Ctrl+X cancel · Esc exit</Text>}
      </Box>
      {!active && <Text dimColor>Tab switch runtime · Ctrl+N new session · Esc exit</Text>}
    </Box>
  );
}

render(<App />);
