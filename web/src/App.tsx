import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { Chat } from "./features/chat/Chat";
import {
  Connection,
  type ConnectionInfo,
  clearConnection,
  consumeLoginFragment,
} from "./features/connection/Connection";
import { Sessions } from "./features/sessions/Sessions";
import { text as ui } from "./strings";

const client = new QueryClient({
  defaultOptions: { queries: { retry: false } },
});
function currentRoute(): { session: string; unknown: boolean } {
  const hash = window.location.hash;
  if (hash === "" || hash === "#/" || hash === "#/sessions")
    return { session: "", unknown: false };
  const match = hash.match(/^#\/sessions\/([^/]+)$/);
  try {
    return match
      ? { session: decodeURIComponent(match[1]), unknown: false }
      : { session: "", unknown: true };
  } catch {
    return { session: "", unknown: true };
  }
}
export function App() {
  const [connection, setConnection] = useState<ConnectionInfo | null>(null);
  const [route, setRoute] = useState(() => {
    consumeLoginFragment();
    return currentRoute();
  });
  const session = route.session;
  const [missingSession, setMissingSession] = useState("");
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
    const handler = () => setRoute(currentRoute());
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
      <>
        {(route.unknown || (session && session === missingSession)) && (
          <main className="empty">
            <h1>{route.unknown ? ui.pageNotFound : ui.sessionNotFound}</h1>
            <p>{ui.signInToContinue}</p>
          </main>
        )}
        <Connection
          autoConnect={autoConnect && !authError}
          onConnect={(info) => {
            setAuthError("");
            setConnection(info);
          }}
          initialError={authError}
        />
      </>
    );
  const select = (id: string) => {
    location.hash = id ? `/sessions/${encodeURIComponent(id)}` : "";
    setRoute({ session: id, unknown: false });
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
            setAuthError("");
            clearConnection();
            client.clear();
            setConnection(null);
          }}
        >
          {ui.signOut}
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
        {route.unknown ? (
          <main className="empty">
            <h2>{ui.pageNotFound}</h2>
            <a href="#/">{ui.backToSessions}</a>
          </main>
        ) : session ? (
          <Chat
            key={session}
            connection={connection}
            sessionId={session}
            onUnauthorized={unauthorized}
            onMissing={setMissingSession}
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
