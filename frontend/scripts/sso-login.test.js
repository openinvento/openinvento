import assert from "node:assert/strict";
import { beforeEach, mock, test } from "node:test";

import { SSO_LOGIN_REQUIRED_EVENT, fetchWithSsoLogin, initSsoLogin, startSsoLogin } from "../src/utils/api/sso-login.ts";

const ORIGIN = "https://inventory.example";
const networkError = new TypeError("Failed to fetch");

let page;

// A browser page as far as sso-login.ts uses it. Opening another one with the same storage is a page load in the same tab.
function openPage(path, storage = new Map()) {
  const target = new EventTarget();
  page = { target, storage, steps: [], asked: 0 };
  const location = new URL(path, ORIGIN);
  location.reload = () => page.steps.push("reload");
  globalThis.window = Object.assign(target, {
    location,
    sessionStorage: { getItem: (key) => storage.get(key) ?? null, setItem: (key, value) => storage.set(key, value) },
  });
  const registration = { unregister: async () => { page.steps.push("unregister"); return true; } };
  Object.defineProperty(globalThis, "navigator", {
    configurable: true,
    value: { serviceWorker: { getRegistration: async () => registration } },
  });
  target.addEventListener(SSO_LOGIN_REQUIRED_EVENT, () => { page.asked += 1; });
  initSsoLogin();
}

// The first request fails like a cross-origin redirect without CORS headers, the probe gets the given answer.
function mockFetch(probe) {
  globalThis.fetch = mock.fn(async (_url, init) => {
    if (init?.redirect !== "manual") throw networkError;
    if (probe instanceof Error) throw probe;
    return probe;
  });
}

const redirected = { type: "opaqueredirect" };
const settle = () => new Promise((resolve) => setTimeout(resolve, 5));

beforeEach(() => {
  openPage("/app/areas");
  mockFetch(redirected);
});

test("an untouched page goes to the login once and keeps the calls pending", async () => {
  let settled = 0;
  for (const path of ["/api/modules/", "/api/sidebar/"]) {
    fetchWithSsoLogin(path).finally(() => { settled += 1; }).catch(() => {});
  }
  await settle();
  assert.deepEqual(page.steps, ["unregister", "reload"]);
  assert.equal(settled, 0);
  assert.equal(page.asked, 0);
});

test("a touched page asks instead of leaving", async () => {
  window.dispatchEvent(new Event("input"));
  await assert.rejects(fetchWithSsoLogin("/api/entries/", { method: "POST" }), (error) => error !== networkError);
  assert.deepEqual(page.steps, []);
  assert.equal(page.asked, 1);
  await startSsoLogin();
  assert.deepEqual(page.steps, ["unregister", "reload"]);
});

test("input on an earlier page does not count for the next one", async () => {
  window.dispatchEvent(new Event("pointerdown"));
  window.location.pathname = "/app/settings";
  void fetchWithSsoLogin("/api/modules/");
  await settle();
  assert.deepEqual(page.steps, ["unregister", "reload"]);
});

test("the probe is a GET that does not follow redirects", async () => {
  window.dispatchEvent(new Event("input"));
  await assert.rejects(fetchWithSsoLogin("/api/entries/", { method: "POST", body: "{}" }));
  const [url, init] = globalThis.fetch.mock.calls[1].arguments;
  assert.equal(url, "/api/entries/");
  assert.equal(init.method, undefined);
  assert.equal(init.body, undefined);
  assert.equal(init.redirect, "manual");
});

for (const [name, probe] of [
  ["offline or with the server down", networkError],
  ["when the server answers the probe", { type: "basic" }],
]) {
  test(`keeps the original error ${name}`, async () => {
    mockFetch(probe);
    await assert.rejects(fetchWithSsoLogin("/api/modules/"), networkError);
    assert.deepEqual(page.steps, []);
    assert.equal(page.asked, 0);
  });
}

test("does not probe after an aborted request", async () => {
  const aborted = new DOMException("Aborted", "AbortError");
  globalThis.fetch = mock.fn(async () => { throw aborted; });
  await assert.rejects(fetchWithSsoLogin("/api/modules/"), aborted);
  assert.equal(globalThis.fetch.mock.callCount(), 1);
});

test("does not probe an API on another origin", async () => {
  await assert.rejects(fetchWithSsoLogin("https://api.example/api/modules/"), networkError);
  assert.equal(globalThis.fetch.mock.callCount(), 1);
});

test("returns a successful response without a probe", async () => {
  const response = { type: "basic", ok: true };
  globalThis.fetch = mock.fn(async () => response);
  assert.equal(await fetchWithSsoLogin("/api/modules/"), response);
  assert.equal(globalThis.fetch.mock.callCount(), 1);
});

test("does not loop when the login does not help", async () => {
  void fetchWithSsoLogin("/api/modules/");
  await settle();
  assert.deepEqual(page.steps, ["unregister", "reload"]);
  openPage("/app/areas", page.storage);
  await assert.rejects(fetchWithSsoLogin("/api/modules/"));
  assert.deepEqual(page.steps, []);
  assert.equal(page.asked, 1);
});

test("asks when the session storage is not available", async () => {
  window.sessionStorage.setItem = () => { throw new Error("denied"); };
  await assert.rejects(fetchWithSsoLogin("/api/modules/"));
  assert.deepEqual(page.steps, []);
  assert.equal(page.asked, 1);
});

test("treats a login page on another origin as a missing session", async () => {
  // The login allows cross-origin requests, so fetch() follows the redirect and returns the page.
  globalThis.fetch = mock.fn(async () => ({ ok: true, redirected: true, url: "https://login.example/auth" }));
  window.dispatchEvent(new Event("input"));
  await assert.rejects(fetchWithSsoLogin("/api/modules/"));
  assert.equal(page.asked, 1);
  assert.equal(globalThis.fetch.mock.callCount(), 1);
});

test("returns a response redirected within the app", async () => {
  const response = { ok: true, redirected: true, url: `${ORIGIN}/api/modules/` };
  globalThis.fetch = mock.fn(async () => response);
  assert.equal(await fetchWithSsoLogin("/api/modules"), response);
});

test("reloads without a service worker, for example over plain HTTP", async () => {
  Object.defineProperty(globalThis, "navigator", { configurable: true, value: {} });
  await startSsoLogin();
  assert.deepEqual(page.steps, ["reload"]);
});

test("reloads when unregistering the service worker fails", async () => {
  navigator.serviceWorker.getRegistration = async () => { throw new Error("denied"); };
  await startSsoLogin();
  assert.deepEqual(page.steps, ["reload"]);
});
