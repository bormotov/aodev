import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { Chat } from "./features/chat/Chat";
import {
  Connection,
  type ConnectionInfo,
} from "./features/connection/Connection";
import { Sessions } from "./features/sessions/Sessions";
import { text as ui } from "./strings";

const client = new QueryClient({
  defaultOptions: { queries: { retry: false } },
});
function currentSession() {
  return decodeURIComponent(
    location.hash.match(/^#\/sessions\/(.+)$/)?.[1] || "",
  );
}
export function App() {
  const [connection, setConnection] = useState<ConnectionInfo | null>(null);
  const [session, setSession] = useState(currentSession);
  const [authError, setAuthError] = useState("");
  const [drawer, setDrawer] = useState(false);
  const [autoConnect, setAutoConnect] = useState(true);
  const menuButton = useRef<HTMLButtonElement>(null);
  const sidebar = useRef<HTMLDivElement>(null);
  const unauthorized = useCallback(() => {
    setAuthError(ui.unauthorized);
    setConnection(null);
    client.clear();
  }, []);
  useEffect(() => {
    const handler = () => setSession(currentSession());
    window.addEventListener("hashchange", handler);
    return () => window.removeEventListener("hashchange", handler);
  }, []);
  useEffect(() => {
    if (!drawer) return;
    sidebar.current?.querySelector<HTMLElement>("summary, button")?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setDrawer(false);
        menuButton.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [drawer]);
  if (!connection)
    return (
      <Connection
        autoConnect={autoConnect && !authError}
        onConnect={(info) => {
          setAuthError("");
          setConnection(info);
        }}
        initialError={authError}
      />
    );
  const select = (id: string) => {
    location.hash = id ? `/sessions/${encodeURIComponent(id)}` : "";
    setSession(id);
    setDrawer(false);
  };
  return (
    <div className="shell">
      <header>
        <button
          type="button"
          ref={menuButton}
          className="menu"
          onClick={() => setDrawer(!drawer)}
          aria-expanded={drawer}
          aria-controls="session-drawer"
        >
          {ui.sessions}
        </button>
        <h1>aodev</h1>
        <small>
          {connection.implementation} · {connection.version} ·{" "}
          {connection.capabilities.join(", ")}
        </small>
        <button
          type="button"
          onClick={() => {
            setAutoConnect(false);
            setConnection(null);
          }}
        >
          {ui.connection}
        </button>
      </header>
      <div className="panes">
        <div
          ref={sidebar}
          id="session-drawer"
          className={`sidebar ${drawer ? "open" : ""}`}
        >
          <Sessions
            connection={connection}
            selected={session}
            onSelect={select}
            onUnauthorized={unauthorized}
          />
        </div>
        {session ? (
          <Chat
            key={session}
            connection={connection}
            sessionId={session}
            onUnauthorized={unauthorized}
          />
        ) : (
          <main className="empty">
            <h2>{ui.conversations}</h2>
            <p>{ui.getStarted}</p>
          </main>
        )}
      </div>
    </div>
  );
}

export function Root() {
  return (
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>
  );
}
