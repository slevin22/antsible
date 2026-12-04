import { test } from "node:test";
import assert from "node:assert/strict";
import { send } from "../../antsible/web/session.js";

test("send never throws when the server is out of reach", async () => {
  globalThis.fetch = async () => { throw new TypeError("Failed to fetch"); };
  const result = await send("api/x", {});
  assert.equal(result.ok, false);
  assert.match(result.body.error, /could not be reached/);
});

test("send turns a reply that is not JSON into a message", async () => {
  globalThis.fetch = async () => ({ ok: false, status: 404, json: async () => { throw new SyntaxError("x"); } });
  const result = await send("api/x", {});
  assert.deepEqual([result.ok, result.status, result.body.error], [false, 404, "The server said 404."]);
});

test("send passes a refusal's own message through", async () => {
  globalThis.fetch = async () => ({ ok: false, status: 403, json: async () => ({ error: "Not yours." }) });
  assert.equal((await send("api/x", {})).body.error, "Not yours.");
});

test("signing in returns to the page asked for, with its tab, and only to Antsible's own", async () => {
  const { returnAddress } = await import("../../antsible/web/session.js");
  const next = (address) => `?${new URLSearchParams({ next: address })}`;
  assert.equal(returnAddress(next("runs.html?org=web"), ""), "./runs.html?org=web");
  assert.equal(returnAddress(next("environments.html"), "#collections"), "./environments.html#collections");
  assert.equal(returnAddress(next("people.html#accounts"), "#other"), "./people.html#accounts");
  assert.equal(returnAddress(next("?org=web"), ""), "./?org=web");
  assert.equal(returnAddress("", "#reset=abc"), "./");
  for (const away of ["https://elsewhere.example/", "//elsewhere.example/x.html", "/etc/passwd", "javascript:alert(1)"]) {
    assert.equal(returnAddress(next(away), ""), "./");
  }
});
