import { isAbsolute } from "node:path";

const CONFIG_KEYS = [
  "app_id", "installation_id", "repository", "repository_id", "pr",
  "source", "base", "key_path", "project_path",
].sort();

export function validateConfig(config) {
  if (
    !config || typeof config !== "object" || Array.isArray(config) ||
    Object.keys(config).sort().join(",") !== CONFIG_KEYS.join(",") ||
    !Number.isSafeInteger(config.app_id) || config.app_id <= 0 ||
    !Number.isSafeInteger(config.installation_id) || config.installation_id <= 0 ||
    !Number.isSafeInteger(config.repository_id) || config.repository_id <= 0 ||
    !Number.isSafeInteger(config.pr) || config.pr <= 0 ||
    typeof config.repository !== "string" ||
    !/^[A-Za-z0-9-]+\/[A-Za-z0-9._-]+$/.test(config.repository) ||
    typeof config.source !== "string" || !config.source ||
    typeof config.base !== "string" || !config.base || config.base === config.source ||
    typeof config.key_path !== "string" || !isAbsolute(config.key_path) ||
    typeof config.project_path !== "string" || !isAbsolute(config.project_path)
  ) {
    throw new Error("config_invalid");
  }
  return config;
}
