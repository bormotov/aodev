import { createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";

export type BackendCheckResult = { ok: boolean; detail: string };

const CHECK_PATH = "/backends/{backend_id}/check";

/**
 * Run the readiness probe for a backend and map the response into either the
 * readiness result (shown as ready/not-ready) or a human-readable error. Shared
 * by the backend card and the detail page so both behave identically: a failed
 * check is never reported as success, and request failures are shown as errors.
 */
export async function checkBackend(
  connection: ConnectionInfo,
  backend: components["schemas"]["Backend"],
): Promise<{ result?: BackendCheckResult; error?: string }> {
  const api = createApi(connection.baseUrl, connection.token, () => {});
  try {
    const r = await api.POST(CHECK_PATH, {
      params: { path: { backend_id: backend.id } },
    });
    if (r.data) return { result: r.data };
    return {
      error: r.error
        ? `${ui.checkError}: ${r.error.detail ?? ui.httpStatus(r.response.status)}`
        : ui.checkError,
    };
  } catch {
    return { error: ui.checkError };
  }
}
