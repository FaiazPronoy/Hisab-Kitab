import assert from "node:assert/strict";
import { test } from "node:test";
import { readCookie, sameSite, sessionCookie } from "../lib/cookie";

test("the session cookie is out of reach of page scripts and other sites", () => {
  const c = sessionCookie("abc.def", true, 60);
  assert.match(c, /HttpOnly/);
  assert.match(c, /SameSite=Strict/);
  assert.match(c, /Secure/);
  assert.ok(!sessionCookie("abc", false, 60).includes("Secure"));
});

test("the cookie is found among others", () => {
  assert.equal(readCookie("a=1; hk_session=abc.def=="), "abc.def==");
  assert.equal(readCookie("xhk_session=no"), null);
  assert.equal(readCookie("hk_session="), null);
  assert.equal(readCookie(null), null);
});

test("a change must come from this site", () => {
  assert.ok(sameSite("http://localhost:3000", "localhost:3000", "same-origin"));
  assert.ok(!sameSite("https://evil.example", "localhost:3000", "cross-site"));
  assert.ok(!sameSite("https://evil.example", "localhost:3000", null));
  assert.ok(!sameSite("null", "localhost:3000", null));
  assert.ok(sameSite(null, "localhost:3000", null));
});
