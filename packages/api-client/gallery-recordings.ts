export type GalleryRecording = { id: string; label: string };

// A guest's recordings stay in memory and are gone after a reload.
const memory = new Map<string, string>();
let guest = false;
const inMemory: Pick<Storage, "getItem" | "setItem"> = {
  getItem: key => memory.get(key) ?? null,
  setItem: (key, value) => { memory.set(key, value); },
};
export function keepRecordingsInMemory(value: boolean) { guest = value; }
export const recordingStorage = () => guest ? inMemory : localStorage;

export function galleryArchive<T>(key: string, limit = Infinity) {
  type Entry = GalleryRecording & { snapshot: T };
  const archiveKey = `${key}.archive`;

  function entries(): Entry[] {
    try {
      const data: unknown = JSON.parse(recordingStorage().getItem(archiveKey) ?? "[]");
      return Array.isArray(data) ? data : [];
    } catch {
      return [];
    }
  }

  return {
    list: () => entries().map(({ id, label }) => ({ id, label })),
    archive(id: string, snapshot: T) {
      const next = entries().filter(entry => entry.id !== id);
      const label = `${new Date().toLocaleString()} · ${id.slice(0, 8)}`;
      recordingStorage().setItem(archiveKey, JSON.stringify([{ id, label, snapshot }, ...next].slice(0, limit)));
    },
    restore: (id: string) => entries().find(entry => entry.id === id)?.snapshot,
  };
}
