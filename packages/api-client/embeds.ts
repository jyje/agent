const hosts = new Set(["youtube.com", "www.youtube.com", "m.youtube.com", "youtube-nocookie.com", "www.youtube-nocookie.com"]);

// The player address for a YouTube link. Replies are untrusted, so only the video ID is taken from them.
export function youtubeEmbed(address: unknown): string | undefined {
  if (typeof address !== "string" || !URL.canParse(address)) return;
  const { protocol, hostname, pathname, searchParams } = new URL(address);
  if (protocol !== "https:") return;
  const id = hostname === "youtu.be" ? pathname.slice(1)
    : !hosts.has(hostname) ? undefined
    : pathname === "/watch" ? searchParams.get("v")
    : /^\/(?:embed|shorts|live)\/([^/]+)\/?$/.exec(pathname)?.[1];
  return id && /^[\w-]{11}$/.test(id) ? `https://www.youtube-nocookie.com/embed/${id}` : undefined;
}

export const videoPermissions = {
  sandbox: "allow-scripts allow-same-origin allow-popups allow-presentation",
  allow: "encrypted-media; fullscreen; picture-in-picture",
  // YouTube refuses to play without a referrer.
  referrerPolicy: "strict-origin-when-cross-origin",
  loading: "lazy",
} as const;
