import type { ConnectionInfo } from "../connection/Connection";

export function settingsWriteOptions(connection: ConnectionInfo) {
  return connection.capabilities.includes("memory-permissions-v2")
    ? { baseUrl: connection.baseUrl.replace(/\/v1\/?$/, "/v2") }
    : {};
}

export function visibleSettingKey(
  group: "skills" | "integrations" | "tools",
  key: string,
  connection: ConnectionInfo,
) {
  return (
    group !== "tools" ||
    !key.startsWith("memory_") ||
    (connection.capabilities.includes("agent-memory-tools") &&
      key !== "memory_search" &&
      key !== "memory_list")
  );
}
