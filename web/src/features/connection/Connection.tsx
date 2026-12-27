import { type FormEvent, useEffect, useRef, useState } from "react";
import { apiBaseUrl, compatible, createApi } from "../../api/client";
import { FormActions } from "../../components/actions";
import { Button } from "../../components/ui";
import { text as ui } from "../../strings";

export interface ConnectionInfo {
  baseUrl: string;
  token: string;
  implementation: string;
  version: string;
  capabilities: string[];
  active_workspace_id?: string | null;
}
const TOKEN_KEY = "aodev.token";
const URL_KEY = "aodev.url";

export function clearConnection() {
  window.localStorage.removeItem(URL_KEY);
  window.localStorage.removeItem(TOKEN_KEY);
  window.sessionStorage.removeItem(TOKEN_KEY);
}

export function consumeLoginFragment() {
  if (!window.location.hash.startsWith("#token=")) return;
  const token = new URLSearchParams(window.location.hash.slice(1)).get("token");
  window.history.replaceState(
    null,
    "",
    window.location.pathname + window.location.search,
  );
  if (token !== null) {
    window.localStorage.setItem(URL_KEY, window.location.origin);
    window.localStorage.setItem(TOKEN_KEY, token);
    window.sessionStorage.removeItem(TOKEN_KEY);
  }
}

export function savedConnection() {
  return {
    url: window.localStorage.getItem(URL_KEY) || window.location.origin,
    token: window.localStorage.getItem(TOKEN_KEY) || "",
  };
}

export type { RequestStatus } from "./requestStatus";
export { useRequestStatus } from "./useRequestStatus";

export function Connection({
  onConnect,
  initialError = "",
  autoConnect = false,
}: {
  onConnect: (connection: ConnectionInfo) => void;
  initialError?: string;
  autoConnect?: boolean;
}) {
  const initial = savedConnection();
  const [url, setUrl] = useState(initial.url);
  const [token, setToken] = useState(initial.token);
  const [error, setError] = useState(initialError);
  const [loading, setLoading] = useState(false);

  const initialSubmit = useRef<() => void>(() => {});
  async function connect() {
    setLoading(true);
    setError("");
    try {
      const baseUrl = apiBaseUrl(url, window.location.origin);
      const api = createApi(baseUrl, token, () => setError(ui.unauthorized));
      const result = await api.GET("/info");
      if (!result.data)
        throw new Error(
          result.response.status === 401 ? ui.unauthorized : ui.serverInfoError,
        );
      if (!compatible(result.data)) throw new Error(ui.unsupported);
      const secured = await api.GET("/sessions");
      if (!secured.response.ok)
        throw new Error(
          secured.response.status === 401 ? ui.unauthorized : ui.sessionsError,
        );
      window.localStorage.setItem(URL_KEY, url);
      window.localStorage.removeItem(TOKEN_KEY);
      window.sessionStorage.removeItem(TOKEN_KEY);
      if (token) window.localStorage.setItem(TOKEN_KEY, token);
      onConnect({ baseUrl, token, ...result.data });
    } catch (e) {
      setError(
        e instanceof TypeError
          ? ui.unreachable
          : e instanceof Error
            ? e.message
            : ui.connectionFailed,
      );
    } finally {
      setLoading(false);
    }
  }

  initialSubmit.current = () => {
    void connect();
  };
  useEffect(() => {
    if (autoConnect) initialSubmit.current();
  }, [autoConnect]);
  function submit(event: FormEvent) {
    event.preventDefault();
    void connect();
  }

  return (
    <main className="connect">
      <form onSubmit={submit}>
        <h1>{ui.connectTitle}</h1>
        <p>{ui.connectIntro}</p>
        <label>
          {ui.serverUrl}
          <input
            value={url}
            onChange={(e) => {
              setUrl(e.target.value);
              if (e.target.value !== initial.url) {
                setToken("");
                window.localStorage.removeItem(TOKEN_KEY);
                window.sessionStorage.removeItem(TOKEN_KEY);
              }
            }}
            required
          />
        </label>
        <label>
          {ui.token}
          <input
            type="password"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            autoComplete="off"
          />
        </label>
        <p>
          Find your token with <code>aodev token</code>.
        </p>
        {error && <p role="alert">{error}</p>}
        <FormActions>
          <Button type="submit" variant="primary" disabled={loading}>
            {loading ? ui.connecting : ui.connect}
          </Button>
        </FormActions>
      </form>
    </main>
  );
}
