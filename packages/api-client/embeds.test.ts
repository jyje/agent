import { test } from "node:test";
import assert from "node:assert/strict";
import { youtubeEmbed } from "./embeds";

test("YouTube addresses become the privacy-enhanced player", () => {
  for (const address of [
    "https://www.youtube.com/watch?v=aqz-KE-bpKQ&t=30", "https://youtu.be/aqz-KE-bpKQ?si=x", "https://m.youtube.com/watch?v=aqz-KE-bpKQ",
    "https://www.youtube.com/embed/aqz-KE-bpKQ?autoplay=1", "https://www.youtube.com/shorts/aqz-KE-bpKQ",
    "https://www.youtube-nocookie.com/embed/aqz-KE-bpKQ",
  ]) assert.equal(youtubeEmbed(address), "https://www.youtube-nocookie.com/embed/aqz-KE-bpKQ", address);
});

test("any other address is not embedded", () => {
  for (const address of [
    undefined, "", "aqz-KE-bpKQ", "about:blank", "javascript:alert(1)", "http://www.youtube.com/embed/aqz-KE-bpKQ",
    "https://www.youtube.com.example.com/embed/aqz-KE-bpKQ", "https://example.com/embed/aqz-KE-bpKQ",
    "https://www.youtube.com@example.com/embed/aqz-KE-bpKQ", "https://www.youtube.com/embed/short",
    "https://www.youtube.com/redirect?q=https://example.com&v=aqz-KE-bpKQ", "https://www.youtube.com/watch",
  ]) assert.equal(youtubeEmbed(address), undefined, address);
});
