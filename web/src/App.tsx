import {
  QueryClient,
  QueryClientProvider,
  useInfiniteQuery,
} from "@tanstack/react-query";
import type { ReactNode } from "react";
import {
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { createApi } from "./api/client";
import { Page } from "./app/Page";
import {
  pushRoute,
  type Route,
  replaceRoute,
  resolveRoute,
} from "./app/routes";
import { Shell } from "./app/Shell";

const Agents = lazy(() =>
  import("./features/agents/Agents").then(({ Agents }) => ({
    default: Agents,
  })),
);
const Roles = lazy(() =>
  import("./features/agents/Roles").then(({ Roles }) => ({ default: Roles })),
);
const AppliedChangePlan = lazy(() =>
  import("./features/changePlans/AppliedChangePlans").then(
    ({ AppliedChangePlan }) => ({ default: AppliedChangePlan }),
  ),
);
const AppliedChangePlans = lazy(() =>
  import("./features/changePlans/AppliedChangePlans").then(
    ({ AppliedChangePlans }) => ({ default: AppliedChangePlans }),
  ),
);

import {
  appliedChangePlansOptions,
  supportsChangePlanReview,
} from "./features/changePlans/queries";

const Chat = lazy(() =>
  import("./features/chat/Chat").then(({ Chat }) => ({ default: Chat })),
);

import {
  Connection,
  type ConnectionInfo,
  clearConnection,
  consumeLoginFragment,
  useRequestStatus,
} from "./features/connection/Connection";

const Projects = lazy(() =>
  import("./features/projects/Projects").then(({ Projects }) => ({
    default: Projects,
  })),
);
const ProjectWorkspace = lazy(() =>
  import("./features/projects/ProjectWorkspace").then(
    ({ ProjectWorkspace }) => ({ default: ProjectWorkspace }),
  ),
);

import { projectWorkspaceId } from "./features/projects/useProjects";
import { Sessions } from "./features/sessions/Sessions";

const NewChat = lazy(() =>
  import("./features/sessions/NewChat").then(({ NewChat }) => ({
    default: NewChat,
  })),
);
const Skills = lazy(() =>
  import("./features/skills/Skills").then(({ Skills }) => ({
    default: Skills,
  })),
);
const System = lazy(() =>
  import("./features/system/System").then(({ System }) => ({
    default: System,
  })),
);

import { text as ui } from "./strings";

const client = new QueryClient({
  defaultOptions: { queries: { retry: false } },
});

type LandingStatus = "idle" | "resolving" | "failed";

export function App() {
  const [connection, setConnection] = useState<ConnectionInfo | null>(null);
  const [route, setRoute] = useState<Route>(() => {
    consumeLoginFragment();
    return resolveRoute(window.location.hash);
  });
  const [missingSession, setMissingSession] = useState("");
  const [authError, setAuthError] = useState("");
  const [autoConnect, setAutoConnect] = useState(true);
  const [landingStatus, setLandingStatus] = useState<LandingStatus>("idle");
  const landingRequest = useRef(0);
  const lastProjectWorkspace = useRef<string | null>(null);
  const connectionState = useRequestStatus();
  const unauthorized = useCallback(() => {
    setAuthError(ui.unauthorized);
    setConnection(null);
    setLandingStatus("idle");
    client.clear();
  }, []);
  const api = useMemo(
    () =>
      connection
        ? createApi(connection.baseUrl, connection.token, unauthorized)
        : null,
    [connection, unauthorized],
  );
  const appliedPlansQuery = useInfiniteQuery(
    appliedChangePlansOptions(api, connection),
  );
  useEffect(() => {
    const handler = () => setRoute(resolveRoute(window.location.hash));
    window.addEventListener("hashchange", handler);
    return () => window.removeEventListener("hashchange", handler);
  }, []);
  // Legacy Integrations bookmarks open the System Integrations tab. Replace the
  // history entry so Back returns to the page that preceded the bookmark instead
  // of re-opening the legacy hash.
  useEffect(() => {
    if (route.name === "integrations") {
      const next: Route = { name: "system", section: "integrations" };
      replaceRoute(next);
      setRoute(next);
    }
  }, [route.name]);
  useEffect(() => {
    const workspaceId = connection ? projectWorkspaceId(connection) : null;
    if (workspaceId === null) return;
    const previousWorkspaceId = lastProjectWorkspace.current;
    lastProjectWorkspace.current = workspaceId;
    if (
      previousWorkspaceId !== null &&
      previousWorkspaceId !== workspaceId &&
      route.name === "projects" &&
      route.projectId
    ) {
      const next: Route = { name: "projects" };
      replaceRoute(next);
      setRoute(next);
    }
  }, [connection, route]);
  // Resolve the startup landing route to the most recently updated session, or
  // to new chat. Generation counting keeps a slow lookup from redirecting after
  // the user navigated or the connection changed.
  const resolveLanding = useCallback(async () => {
    if (!api) return;
    const generation = ++landingRequest.current;
    setLandingStatus("resolving");
    try {
      const result = await api.GET("/sessions", {
        params: { query: { limit: 1 } },
      });
      if (generation !== landingRequest.current) return;
      if (result.data) {
        const latest = result.data.items[0];
        const next: Route = latest
          ? { name: "session", sessionId: latest.id }
          : { name: "new" };
        replaceRoute(next);
        setRoute(next);
        setLandingStatus("idle");
      } else if (result.response.status === 401) {
        // The global unauthorized handler has already returned to sign-in.
        setLandingStatus("idle");
      } else {
        setLandingStatus("failed");
      }
    } catch {
      if (generation === landingRequest.current) setLandingStatus("failed");
    }
  }, [api]);
  useEffect(() => {
    if (!connection || !api || route.name !== "landing") {
      setLandingStatus("idle");
      return;
    }
    void resolveLanding();
    return () => {
      landingRequest.current += 1;
    };
  }, [api, connection, resolveLanding, route.name]);
  if (!connection)
    return (
      <>
        {(route.name === "not-found" ||
          (route.name === "session" && route.sessionId === missingSession)) && (
          <div className="signed-out-notice">
            <h1>
              {route.name === "not-found"
                ? ui.pageNotFound
                : ui.sessionNotFound}
            </h1>
            <p>{ui.signInToContinue}</p>
          </div>
        )}
        <Connection
          autoConnect={autoConnect && !authError}
          onConnect={(info) => {
            setAuthError("");
            setLandingStatus("idle");
            setConnection(info);
          }}
          initialError={authError}
        />
      </>
    );
  const select = (id: string) => {
    const next: Route = id
      ? { name: "session", sessionId: id }
      : { name: "new" };
    pushRoute(next);
    setRoute(next);
  };
  const selectAgent = (agentId: string) => {
    const next: Route = { name: "agent", agentId };
    pushRoute(next);
    setRoute(next);
  };
  const clearAgentSelection = () => {
    const next: Route = { name: "agents" };
    pushRoute(next);
    setRoute(next);
  };
  const signOut = () => {
    setAutoConnect(false);
    setAuthError("");
    setLandingStatus("idle");
    clearConnection();
    client.clear();
    setConnection(null);
  };
  const changePlanReviewAvailable = supportsChangePlanReview(connection);
  let content: ReactNode;
  switch (route.name) {
    case "not-found":
      content = (
        <Page title={ui.pageNotFound}>
          <p>
            <a href="#/">{ui.backToSessions}</a>
          </p>
        </Page>
      );
      break;
    case "session":
      content = (
        <Chat
          key={route.sessionId}
          connection={connection}
          sessionId={route.sessionId}
          panelTab={route.panelTab}
          cardId={route.cardId}
          cardProjectId={route.cardProjectId}
          changeName={route.changeName}
          archived={route.archived}
          artifact={route.artifact}
          capability={route.capability}
          section={route.section}
          onUnauthorized={unauthorized}
          onMissing={setMissingSession}
        />
      );
      break;
    case "new":
      content = !connection.capabilities.includes("agents") ? (
        <Page title={ui.newChat}>
          <p>{ui.agentsUnavailable}</p>
        </Page>
      ) : (
        <NewChat
          connection={connection}
          initialProjectId={route.projectId}
          onCreated={select}
          onUnauthorized={unauthorized}
        />
      );
      break;
    case "agents":
    case "agent":
      content = connection.capabilities.includes("agents") ? (
        <Agents
          key={`${connection.baseUrl}:${connection.active_workspace_id ?? ""}`}
          connection={connection}
          onUnauthorized={unauthorized}
          selectedId={route.name === "agent" ? route.agentId : undefined}
          onSelect={selectAgent}
          onClearSelection={clearAgentSelection}
        />
      ) : (
        <Page title={ui.agents}>
          <p>{ui.agentsUnavailable}</p>
        </Page>
      );
      break;
    case "roles":
      content = connection.capabilities.includes("agent-roles") ? (
        <Roles
          connection={connection}
          onUnauthorized={unauthorized}
          selectedRoleId={route.roleId}
        />
      ) : (
        <Page title={ui.roles}>
          <p>{ui.rolesUnavailable}</p>
        </Page>
      );
      break;
    case "skills":
      content = connection.capabilities.includes("skills") ? (
        <Skills
          connection={connection}
          onUnauthorized={unauthorized}
          selected={route}
        />
      ) : (
        <Page title={ui.skills}>
          <p>{ui.skillsUnavailable}</p>
        </Page>
      );
      break;
    case "projects": {
      const workspaceId = projectWorkspaceId(connection);
      content = workspaceId ? (
        <Projects
          key={JSON.stringify([connection.baseUrl, workspaceId])}
          connection={connection}
          onUnauthorized={unauthorized}
          selectedProjectId={
            route.name === "projects" ? route.projectId : undefined
          }
        />
      ) : (
        <Page title={ui.projects}>
          <p>{ui.projectsUnavailable}</p>
        </Page>
      );
      break;
    }
    case "project-workspace":
      content = (
        <ProjectWorkspace
          key={JSON.stringify([
            connection.baseUrl,
            projectWorkspaceId(connection),
            route.projectId,
          ])}
          connection={connection}
          route={route}
          onUnauthorized={unauthorized}
        />
      );
      break;
    case "change-plans":
    case "change-plan":
      content = !changePlanReviewAvailable ? (
        <Page title={ui.appliedChangePlans}>
          <p>{ui.appliedChangePlansUnavailable}</p>
        </Page>
      ) : route.name === "change-plan" ? (
        <AppliedChangePlan
          connection={connection}
          planId={route.planId}
          onUnauthorized={unauthorized}
        />
      ) : (
        <AppliedChangePlans
          connection={connection}
          onUnauthorized={unauthorized}
        />
      );
      break;
    case "system":
    case "integrations": {
      const section =
        route.name === "integrations" ? "integrations" : route.section;
      content = (
        <System
          connection={connection}
          section={section}
          onUnauthorized={unauthorized}
        />
      );
      break;
    }
    case "backend":
      content = (
        <System
          connection={connection}
          section="backends"
          backendId={route.backendId}
        />
      );
      break;
    case "integration":
      content = (
        <System
          connection={connection}
          section="integrations"
          integrationId={route.integrationId}
          onUnauthorized={unauthorized}
        />
      );
      break;
    case "landing":
      content =
        landingStatus === "failed" ? (
          <NewChat
            connection={connection}
            onCreated={select}
            onUnauthorized={unauthorized}
            notice={ui.landingError}
            onRetry={() => void resolveLanding()}
          />
        ) : (
          <Page title={ui.conversation}>
            <p>{ui.openingSession}</p>
          </Page>
        );
      break;
  }
  return (
    <Shell
      connectionState={connectionState}
      onSignOut={signOut}
      route={route}
      agentsAvailable={connection.capabilities.includes("agents")}
      rolesAvailable={connection.capabilities.includes("agent-roles")}
      skillsAvailable={connection.capabilities.includes("skills")}
      projectsAvailable={projectWorkspaceId(connection) !== null}
      changePlanReviewAvailable={changePlanReviewAvailable}
      appliedPlansTopLinkAvailable={
        appliedPlansQuery.isError ||
        !appliedPlansQuery.data ||
        appliedPlansQuery.data.pages.some((page) => page.items.length > 0)
      }
      sidebar={(closeNavigation) => (
        <Sessions
          connection={connection}
          selected={route.name === "session" ? route.sessionId : ""}
          onSelect={(id) => {
            closeNavigation();
            select(id);
          }}
          onUnauthorized={unauthorized}
          agentsAvailable={connection.capabilities.includes("agents")}
          closeNavigation={closeNavigation}
        />
      )}
    >
      <Suspense fallback={<Page title={ui.loadingMessages} />}>
        {content}
      </Suspense>
    </Shell>
  );
}

export function Root() {
  return (
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>
  );
}
