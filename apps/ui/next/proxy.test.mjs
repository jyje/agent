import { test } from "node:test";
import assert from "node:assert/strict";
import { POST } from "./app/api/[[...path]]/route.ts";

test("the proxy tells FastAPI about HTTPS and returns its cookie unchanged", async (t) => {
  const cookie = "agent_session=example; HttpOnly; Path=/; SameSite=lax; Secure";
  const upstream = t.mock.method(globalThis, "fetch", async () => new Response("{}", { headers: { "set-cookie": cookie } }));
  const url = "http://agent-web:3000/api/auth/session";
  const request = new Request(url, { method: "POST", body: "{}", headers: { "x-forwarded-proto": "https", "x-agent-workspace": "tests", "x-other": "dropped" } });
  Object.assign(request, { nextUrl: new URL(url) });

  const response = await POST(request);

  const [target, init] = upstream.mock.calls[0].arguments;
  assert.equal(target.pathname, "/auth/session");
  assert.equal(init.headers.get("x-forwarded-proto"), "https");
  assert.equal(init.headers.get("x-agent-workspace"), "tests");
  assert.equal(init.headers.get("x-other"), null);
  assert.deepEqual(response.headers.getSetCookie(), [cookie]);
});
