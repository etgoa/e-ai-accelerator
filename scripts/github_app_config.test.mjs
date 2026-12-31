import test from "node:test";
import assert from "node:assert/strict";
import { resolve } from "node:path";
import { validateConfig } from "./github_app_config.mjs";

const valid = {
  app_id: 123,
  installation_id: 456,
  repository: "owner/repo",
  repository_id: 789,
  pr: 1,
  source: "topic",
  base: "main",
  key_path: resolve("private/app.pem"),
  project_path: resolve("work/repo"),
};

test("accepts a complete absolute-path target configuration", () => {
  assert.equal(validateConfig(valid), valid);
});

test("rejects unknown keys and missing values", () => {
  assert.throws(() => validateConfig({ ...valid, token: "must-not-be-configured" }), /config_invalid/);
  const missing = { ...valid };
  delete missing.repository_id;
  assert.throws(() => validateConfig(missing), /config_invalid/);
});

test("rejects invalid target identities and branch values", () => {
  for (const change of [
    { repository: "https://github.com/owner/repo" },
    { repository_id: 0 },
    { pr: -1 },
    { source: "main" },
    { base: "" },
  ]) {
    assert.throws(() => validateConfig({ ...valid, ...change }), /config_invalid/);
  }
});

test("rejects relative paths for the key and project", () => {
  assert.throws(() => validateConfig({ ...valid, key_path: "key.pem" }), /config_invalid/);
  assert.throws(() => validateConfig({ ...valid, project_path: "repo" }), /config_invalid/);
});
