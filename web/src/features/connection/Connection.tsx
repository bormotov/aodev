import { type FormEvent, useEffect, useRef, useState } from "react";
import { apiBaseUrl, compatible, createApi } from "../../api/client";
import { text as ui } from "../../strings";

export interface ConnectionInfo {
  baseUrl: string;
  token: string;
  implementation: string;
  version: string;
  capabilities: string[];
}
const TOKEN_KEY = "aodev.token";
const URL_KEY = "aodev.url";

export function savedConnection() {
  return {
    url: window.localStorage.getItem(URL_KEY) || window.location.origin,
    token:
      window.sessionStorage.getItem(TOKEN_KEY) ||
      window.localStorage.getItem(TOKEN_KEY) ||
      "",
    remember: window.localStorage.getItem(TOKEN_KEY) !== null,
  };
}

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
  const [remember, setRemember] = useState(initial.remember);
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
      if (token)
        (remember ? window.localStorage : window.sessionStorage).setItem(
          TOKEN_KEY,
          token,
        );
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
    if (autoConnect && window.localStorage.getItem(URL_KEY))
      initialSubmit.current();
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
                setRemember(false);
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
        <label>
          <input
            type="checkbox"
            checked={remember}
            onChange={(e) => {
              setRemember(e.target.checked);
              if (!e.target.checked) window.localStorage.removeItem(TOKEN_KEY);
            }}
          />{" "}
          Remember on this device
        </label>
        {error && <p role="alert">{error}</p>}
        <button type="submit" disabled={loading}>
          {loading ? ui.connecting : ui.connect}
        </button>
      </form>
    </main>
  );
}
