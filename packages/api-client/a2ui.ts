import { MessageProcessor } from "@a2ui/web_core";
import { basicCatalog } from "@a2ui/web_core/catalogs/basic/v1";

export type A2uiMessage = { version: "1.0" } & Record<string, unknown>;
export type A2uiAction = { name: string; surfaceId: string; sourceComponentId: string; timestamp: string; context: Record<string, unknown> };

// Holds the surfaces that A2UI messages describe. A renderer draws `surfaces()` and listens for `onChange`.
// Messages only ever grow during a replay, so a longer list is applied as a delta. Anything else rebuilds
// the surfaces from scratch, which is what stepping back to an earlier scenario needs.
export function createA2uiSession(onAction: (action: A2uiAction) => void) {
  let processor = create();
  let applied: string[] = [];
  let generation = 0;
  let errors: string[] = [];
  const listeners = new Set<() => void>();
  const keys = new WeakMap<object, number>();
  let created = 0;

  function create() {
    return new MessageProcessor([basicCatalog], action => onAction(action as unknown as A2uiAction));
  }

  return {
    // Changes whenever the surfaces were rebuilt.
    get generation() { return generation; },
    // Why a message was not applied. A renderer should show these, because the agent does not hear of them.
    get errors() { return errors; },
    // A replaced surface keeps its id but gets a new key, so a renderer that keys on it starts over.
    surfaces() {
      return [...processor.getSurfaces().values()].map(surface => {
        if (!keys.has(surface)) keys.set(surface, created++);
        return { key: keys.get(surface)!, surface };
      });
    },
    apply(messages: readonly A2uiMessage[]) {
      const next = messages.map(message => JSON.stringify(message));
      const grows = applied.length <= next.length && applied.every((item, index) => item === next[index]);
      if (grows && applied.length === next.length) return;
      if (!grows) {
        processor.dispose();
        processor = create();
        applied = [];
        errors = [];
        generation += 1;
      }
      const failed = processor.processMessagesWithErrors(messages.slice(applied.length));
      errors = [...errors, ...failed.map(item => "error" in item ? item.error.message : JSON.stringify(item))];
      applied = next;
      listeners.forEach(listener => listener());
    },
    onChange(listener: () => void) {
      listeners.add(listener);
      return () => { listeners.delete(listener); };
    },
    dispose() {
      processor.dispose();
      listeners.clear();
    },
  };
}

export type A2uiSession = ReturnType<typeof createA2uiSession>;
