import { createPrivateKey, sign } from "node:crypto";
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { validateConfig } from "./github_app_config.mjs";

const API = "https://api.github.com";
const PERMISSIONS = {
  contents: "read",
  metadata: "read",
  pull_requests: "read",
};
const EXPECTED_PERMISSION_KEYS = Object.keys(PERMISSIONS).sort().join(",");

function b64url(value) {
  return Buffer.from(value).toString("base64url");
}

function fail(code) {
  process.stderr.write(`github_app_issuer_blocked: ${code}\n`);
  process.exit(2);
}

try {
  const configPath = process.argv[2];
  if (!configPath || process.argv.length !== 3) fail("config_required");
  const config = validateConfig(JSON.parse(await readFile(resolve(configPath), "utf8")));
  const APP_ID = String(config.app_id);
  const INSTALLATION_ID = String(config.installation_id);
  const REPOSITORY = config.repository;
  const REPOSITORY_ID = config.repository_id;
  const KEY_PATH = config.key_path;

  const now = Math.floor(Date.now() / 1000);
  const header = b64url(JSON.stringify({ alg: "RS256", typ: "JWT" }));
  const claims = b64url(JSON.stringify({
    iat: now - 30,
    exp: now + 300,
    iss: APP_ID,
  }));
  const signingInput = `${header}.${claims}`;
  const privateKey = createPrivateKey(await readFile(KEY_PATH));
  const jwt = `${signingInput}.${sign("RSA-SHA256", Buffer.from(signingInput), privateKey).toString("base64url")}`;

  const response = await fetch(
    `${API}/app/installations/${INSTALLATION_ID}/access_tokens`,
    {
      method: "POST",
      headers: {
        Accept: "application/vnd.github+json",
        Authorization: `Bearer ${jwt}`,
        "Content-Type": "application/json",
        "X-GitHub-Api-Version": "2022-11-28",
      },
      body: JSON.stringify({
        repository_ids: [REPOSITORY_ID],
        permissions: PERMISSIONS,
      }),
      signal: AbortSignal.timeout(15000),
    },
  );
  if (!response.ok) fail("token_request_rejected");

  const payload = await response.json();
  const repos = payload.repositories;
  const actualPermissions = payload.permissions;
  if (
    typeof payload.token !== "string" ||
    !payload.token ||
    typeof payload.expires_at !== "string" ||
    !Array.isArray(repos) ||
    repos.length !== 1 ||
    repos[0]?.id !== REPOSITORY_ID ||
    repos[0]?.full_name?.toLowerCase() !== REPOSITORY ||
    !actualPermissions ||
    Object.keys(actualPermissions).sort().join(",") !== EXPECTED_PERMISSION_KEYS ||
    Object.entries(PERMISSIONS).some(([name, access]) => actualPermissions[name] !== access)
  ) {
    fail("token_scope_or_permissions_mismatch");
  }

  const providerExpiryMs = Date.parse(payload.expires_at);
  if (!Number.isFinite(providerExpiryMs) || providerExpiryMs <= Date.now()) {
    fail("token_expiry_invalid");
  }
  // Report a conservative deadline to tolerate small clock skew. The token's
  // actual provider expiry remains unchanged and can only be earlier than the
  // envelope deadline if GitHub returns an unexpected response.
  const envelopeExpiryMs = Math.min(providerExpiryMs - 120_000, Date.now() + 3_500_000);
  if (envelopeExpiryMs <= Date.now()) fail("token_expiry_invalid");

  process.stdout.write(JSON.stringify({
    provider: "local-github-app-issuer",
    token: payload.token,
    token_type: "installation",
    repository: REPOSITORY,
    repository_id: REPOSITORY_ID,
    permissions: PERMISSIONS,
    expires_at: new Date(envelopeExpiryMs).toISOString().replace(".000Z", "Z"),
  }));
} catch {
  fail("issuer_error");
}
