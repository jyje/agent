export function ScenarioDetails({ id, state, sources }: { id: string; state: string; sources: readonly string[] }) {
  return <div className="scenario-details">
    <code>{id}</code>
    <details>
      <summary>Agent state</summary>
      <pre aria-label="Agent state data">{state}</pre>
    </details>
    <details>
      <summary>Source paths</summary>
      <ul>{sources.map(path => <li key={path}><code>{path}</code></li>)}</ul>
    </details>
  </div>;
}
