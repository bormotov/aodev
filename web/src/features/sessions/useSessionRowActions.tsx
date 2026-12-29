import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import type { createApi, Problem } from "../../api/client";
import type { components } from "../../api/schema";
import { ConfirmDialog, Menu } from "../../components/overlays";
import { ProblemNotice } from "../../components/ProblemNotice";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import { useProjects } from "../projects/useProjects";

export function useSessionRowActions(
  api: ReturnType<typeof createApi>,
  connection: ConnectionInfo,
  {
    onDeleted,
    onMoved,
  }: {
    onDeleted?: (id: string) => void;
    onMoved?: (id: string, destination: string | null) => void;
  },
) {
  const client = useQueryClient();
  const [error, setError] = useState("");
  const [problem, setProblem] = useState<Problem>();
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [deletionPreview, setDeletionPreview] = useState<{
    session_count: number;
    confirmation: string;
  }>();
  const [deletingId, setDeletingId] = useState("");
  const [movingId, setMovingId] = useState("");
  const movingSession = useRef("");
  const sessionMenuTriggers = useRef(new Map<string, HTMLButtonElement>());
  const projectChoices = useProjects(api, connection, false);
  useEffect(() => {
    const query = projectChoices.query;
    if (query.hasNextPage && !query.isFetchingNextPage && !query.isError)
      void query.fetchNextPage({ cancelRefetch: false });
  }, [projectChoices.query]);
  async function rename(id: string, oldTitle: string) {
    setError("");
    setProblem(undefined);
    const title = window.prompt(ui.sessionTitle, oldTitle);
    if (title === null) return;
    try {
      const result = await api.PATCH("/sessions/{session_id}", {
        params: { path: { session_id: id } },
        headers: { "Content-Type": "application/merge-patch+json" },
        body: { title },
      });
      if (!result.response.ok)
        result.error ? setProblem(result.error) : setError(ui.renameError);
      else client.invalidateQueries({ queryKey: ["sessions"] });
    } catch {
      setError(ui.renameError);
    }
  }
  async function remove(id: string, confirmation?: string) {
    setError("");
    setProblem(undefined);
    try {
      const result = await api.DELETE("/sessions/{session_id}", {
        params: {
          path: { session_id: id },
          ...(confirmation ? { query: { confirmation } } : {}),
        },
      });
      if (!result.response.ok)
        result.error?.code === "session_subtree_changed" ||
        result.error?.code === "session_active_assignments"
          ? setProblem(result.error)
          : result.response.status === 409
            ? setError(ui.busyDelete)
            : result.error
              ? setProblem(result.error)
              : setError(ui.deleteError);
      else {
        onDeleted?.(id);
        client.invalidateQueries({ queryKey: ["sessions"] });
        client.invalidateQueries({ queryKey: ["session-tasks"] });
        client.invalidateQueries({ queryKey: ["project-board"] });
      }
    } catch {
      setError(ui.deleteError);
    }
  }
  async function moveSession(id: string, destination: string | null) {
    if (
      !connection.capabilities.includes("session-project-move") ||
      movingSession.current
    )
      return;
    movingSession.current = id;
    setMovingId(id);
    setError("");
    setProblem(undefined);
    try {
      const result = await api.PATCH("/sessions/{session_id}", {
        params: { path: { session_id: id } },
        headers: { "Content-Type": "application/merge-patch+json" },
        body: { project_id: destination },
      });
      if (!result.response.ok) {
        if (result.error) setProblem(result.error);
        else setError(ui.sessionMoveError);
        void client.invalidateQueries({ queryKey: ["session", id] });
        void client.invalidateQueries({ queryKey: ["sessions"] });
        void client.invalidateQueries({ queryKey: ["session-tasks"] });
        void client.invalidateQueries({ queryKey: ["project-board"] });
        return;
      }
      if (result.data) client.setQueryData(["session", id], result.data);
      onMoved?.(id, destination);
      await Promise.all([
        client.invalidateQueries({ queryKey: ["session", id] }),
        client.invalidateQueries({ queryKey: ["sessions"] }),
        client.invalidateQueries({ queryKey: ["session-tasks"] }),
        client.invalidateQueries({ queryKey: ["project-board"] }),
      ]);
      window.setTimeout(() => sessionMenuTriggers.current.get(id)?.focus(), 0);
    } catch {
      setError(ui.sessionMoveError);
      void client.invalidateQueries({ queryKey: ["session", id] });
      void client.invalidateQueries({ queryKey: ["sessions"] });
      void client.invalidateQueries({ queryKey: ["session-tasks"] });
      void client.invalidateQueries({ queryKey: ["project-board"] });
    } finally {
      movingSession.current = "";
      setMovingId("");
    }
  }
  async function requestDelete(id: string) {
    setError("");
    setProblem(undefined);
    setDeletionPreview(undefined);
    if (connection.capabilities.includes("session-branching")) {
      try {
        const result = await api.GET(
          "/sessions/{session_id}/deletion-preview",
          {
            params: { path: { session_id: id } },
          },
        );
        if (!result.data) {
          if (result.error?.code === "session_active_assignments")
            setProblem(result.error);
          else if (result.response.status === 409) setError(ui.busyDelete);
          else if (result.error) setProblem(result.error);
          else setError(ui.deleteError);
          return;
        }
        setDeletionPreview(result.data);
      } catch {
        setError(ui.deleteError);
        return;
      }
    }
    setDeletingId(id);
    setConfirmOpen(true);
  }
  const menu = (item: components["schemas"]["Session"]) => (
    <div className="session-overflow">
      <Menu.Root>
        <Menu.Trigger asChild>
          <button
            ref={(node) => {
              if (node) sessionMenuTriggers.current.set(item.id, node);
              else sessionMenuTriggers.current.delete(item.id);
            }}
            title={`${ui.moreActions} ${item.title || item.id}`}
            type="button"
            className="icon-btn"
            aria-label={`${ui.moreActions} ${item.title || item.id}`}
          >
            <span aria-hidden="true">···</span>
          </button>
        </Menu.Trigger>
        <Menu.Content>
          {!item.assignment && (
            <Menu.Item onSelect={() => rename(item.id, item.title)}>
              {ui.rename}
            </Menu.Item>
          )}
          {connection.capabilities.includes("session-project-move") && (
            <Menu.Sub>
              <Menu.SubTrigger disabled={Boolean(movingId)}>
                {ui.moveTo}
              </Menu.SubTrigger>
              <Menu.SubContent>
                {projectChoices.query.isPending && (
                  <Menu.Item disabled>{ui.loadingProjects}</Menu.Item>
                )}
                {(projectChoices.query.isFetchingNextPage ||
                  projectChoices.query.hasNextPage) && (
                  <Menu.Item disabled>{ui.loadingProjects}</Menu.Item>
                )}
                {projectChoices.query.isError && (
                  <Menu.Item
                    onSelect={() => void projectChoices.query.refetch()}
                  >
                    {ui.projectsLoadError} {ui.retry}
                  </Menu.Item>
                )}
                {!projectChoices.query.isPending &&
                  !projectChoices.query.isFetchingNextPage &&
                  !projectChoices.query.hasNextPage &&
                  !projectChoices.query.isError &&
                  projectChoices.projects.map((project) => {
                    const current = item.project_id === project.id;
                    return (
                      <Menu.Item
                        key={project.id}
                        disabled={current || Boolean(movingId)}
                        onSelect={() => void moveSession(item.id, project.id)}
                      >
                        {current ? "✓ " : ""}
                        {project.name}
                      </Menu.Item>
                    );
                  })}
                <Menu.Item
                  disabled={!item.project_id || Boolean(movingId)}
                  onSelect={() => void moveSession(item.id, null)}
                >
                  {!item.project_id ? "✓ " : ""}
                  {ui.noProjectDestination}
                </Menu.Item>
              </Menu.SubContent>
            </Menu.Sub>
          )}
          <Menu.Item onSelect={() => requestDelete(item.id)}>
            {ui.delete}
          </Menu.Item>
        </Menu.Content>
      </Menu.Root>
    </div>
  );
  return {
    projectChoices,
    menu,
    notice: (
      <>
        {error && <p role="alert">{error}</p>}
        {problem && <ProblemNotice problem={problem} />}
      </>
    ),
    dialog: (
      <ConfirmDialog
        open={confirmOpen}
        onOpenChange={setConfirmOpen}
        title={ui.deleteConfirm}
        description={
          deletionPreview && deletionPreview.session_count > 1
            ? ui.deleteSessionTree(deletionPreview.session_count)
            : ui.deleteConversation
        }
        cancelLabel={ui.cancel}
        confirmLabel={ui.delete}
        onConfirm={() => {
          if (deletingId) {
            void remove(deletingId, deletionPreview?.confirmation);
            setDeletingId("");
          }
        }}
      />
    ),
  };
}
