import createClient from "openapi-fetch";
import {
  requestFailed,
  requestStarted,
  requestSucceeded,
} from "../features/connection/requestStatus";
import { text as ui } from "../strings";
import type { components, paths } from "./schema";

export type Problem = components["schemas"]["Problem"];
export type Info = components["schemas"]["Info"];

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly problem?: Problem,
  ) {
    super(problem?.detail || problem?.title || ui.httpStatus(status));
  }
}

export function apiBaseUrl(input: string, origin: string): string {
  const url = new URL(input || origin, origin);
  if (
    !["http:", "https:"].includes(url.protocol) ||
    url.username ||
    url.password ||
    url.search ||
    url.hash
  ) {
    throw new Error(ui.invalidUrl);
  }
  return `${url.href.replace(/\/+$/, "")}/v1`;
}

export async function responseError(response: Response): Promise<ApiError> {
  let problem: Problem | undefined;
  if (
    response.headers.get("content-type")?.includes("application/problem+json")
  ) {
    try {
      problem = (await response.json()) as Problem;
    } catch {
      /* Use status fallback. */
    }
  }
  return new ApiError(response.status, problem);
}

export function compatible(info: {
  version: string;
  capabilities: readonly string[];
}): boolean {
  return (
    /^1(?:\.|$)/.test(info.version) &&
    ["sessions", "turns", "backends", "turn-events-resume"].every((name) =>
      info.capabilities.includes(name),
    )
  );
}

export function createApi(
  baseUrl: string,
  token: string,
  onUnauthorized: () => void,
  { reportStatus = true } = {},
) {
  const headers: Record<string, string> = token
    ? { Authorization: `Bearer ${token}` }
    : {};
  const fetchApi: typeof fetch = async (request, init) => {
    if (reportStatus) requestStarted();
    try {
      const response = await fetch(request, init);
      const signal = request instanceof Request ? request.signal : init?.signal;
      if (response.status === 401 && !signal?.aborted) {
        onUnauthorized();
      }
      if (reportStatus) {
        if (response.ok) requestSucceeded();
        else requestFailed();
      }
      return response;
    } catch (e) {
      if (reportStatus) requestFailed();
      throw e;
    }
  };
  return createClient<paths>({ baseUrl, headers, fetch: fetchApi });
}

/** Create a client rooted at the versioned Memory write API. */
export function createMemoryWriteApi(
  baseUrl: string,
  token: string,
  onUnauthorized: () => void,
) {
  const v2BaseUrl = baseUrl.replace(/\/v1\/?$/, "/v2");
  if (v2BaseUrl === baseUrl) {
    throw new Error("Memory v2 client requires a /v1 API base URL");
  }
  return createApi(v2BaseUrl, token, onUnauthorized);
}

/** Create a client rooted at the server origin for explicit /v2 paths. */
export function createRootApi(
  baseUrl: string,
  token: string,
  onUnauthorized: () => void,
) {
  const rootUrl = baseUrl.replace(/\/v1\/?$/, "");
  if (rootUrl === baseUrl) {
    throw new Error("Root API client requires a /v1 API base URL");
  }
  return createApi(rootUrl, token, onUnauthorized);
}
