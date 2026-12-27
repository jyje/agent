export type GalleryRecording = { id: string; label: string };

export function galleryArchive<T>(key: string, limit = Infinity) {
  type Entry = GalleryRecording & { snapshot: T };
  const archiveKey = `${key}.archive`;

  function entries(): Entry[] {
    try {
      const data: unknown = JSON.parse(localStorage.getItem(archiveKey) ?? "[]");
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
      localStorage.setItem(archiveKey, JSON.stringify([{ id, label, snapshot }, ...next].slice(0, limit)));
    },
    restore: (id: string) => entries().find(entry => entry.id === id)?.snapshot,
  };
}
