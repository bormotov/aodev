import {
  type InfiniteData,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { ApiError, createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { Page } from "../../app/Page";
import { routeHref } from "../../app/routes";
import { ConfirmDialog } from "../../components/overlays";
import { ProblemNotice } from "../../components/ProblemNotice";
import { Button, EmptyState } from "../../components/ui";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import { ProjectForm } from "./ProjectForm";
import { boardKey } from "./useProjectBoard";
import {
  type Project,
  projectDetailKey,
  projectListKey,
  projectWorkspaceId,
  supportsProjectBoard,
  useProjects,
} from "./useProjects";

export function Projects({
  connection,
  onUnauthorized,
}: {
  connection: ConnectionInfo;
  onUnauthorized: () => void;
}) {
  const api = useMemo(
    () => createApi(connection.baseUrl, connection.token, onUnauthorized),
    [connection, onUnauthorized],
  );
  const { query, projects } = useProjects(api, connection);
  const cache = useQueryClient();
  const workspaceId = projectWorkspaceId(connection);
  const boardSupported = supportsProjectBoard(connection);
  const listKey = projectListKey(connection.baseUrl, workspaceId);
  const [editor, setEditor] = useState<{ project: Project | null } | null>(
    null,
  );
  const editTrigger = useRef<HTMLButtonElement>(null);
  const createButton = useRef<HTMLButtonElement>(null);
  const deleteTrigger = useRef<HTMLButtonElement>(null);
  const [deleting, setDeleting] = useState<Project | null>(null);
  useEffect(() => {
    if (!editor) {
      editTrigger.current?.focus();
      editTrigger.current = null;
    }
  }, [editor]);

  async function refreshProjects() {
    await cache.invalidateQueries({
      queryKey: listKey,
      exact: true,
    });
    await cache.invalidateQueries({
      queryKey: ["skill-catalog", connection.baseUrl, workspaceId],
    });
  }

  async function saved(project: Project) {
    const detail = projectDetailKey(
      connection.baseUrl,
      workspaceId,
      project.id,
    );
    await cache.cancelQueries({ queryKey: detail, exact: true });
    cache.setQueryData(detail, project);
    if (boardSupported && !project.board_enabled) {
      cache.removeQueries({
        queryKey: boardKey(
          connection.baseUrl,
          project.workspace_id,
          project.id,
        ),
      });
    }
    await refreshProjects();
    setEditor(null);
  }

  const remove = useMutation({
    mutationFn: async ({
      id,
      workspaceId,
    }: {
      id: string;
      workspaceId: string;
    }) => {
      const result = await api.DELETE(
        "/workspaces/{workspace_id}/projects/{project_id}",
        { params: { path: { workspace_id: workspaceId, project_id: id } } },
      );
      if (!result.response.ok)
        throw new ApiError(result.response.status, result.error);
    },
    onSuccess: async (_, { id, workspaceId }) => {
      await cache.cancelQueries({ queryKey: listKey, exact: true });
      if (
        deleteTrigger.current?.closest("li")?.contains(document.activeElement)
      )
        createButton.current?.focus();
      cache.setQueryData<
        InfiniteData<components["schemas"]["ProjectPage"], string>
      >(
        listKey,
        (current) =>
          current && {
            ...current,
            pages: current.pages.map((page) => ({
              ...page,
              items: page.items.filter((project) => project.id !== id),
            })),
          },
      );
      cache.removeQueries({
        queryKey: projectDetailKey(connection.baseUrl, workspaceId, id),
        exact: true,
      });
      cache.removeQueries({
        queryKey: boardKey(connection.baseUrl, workspaceId, id),
      });
      await refreshProjects();
    },
  });
  const deleteProblem =
    remove.error instanceof ApiError ? remove.error.problem : undefined;

  return (
    <Page
      title={ui.projects}
      actions={
        <Button
          ref={createButton}
          variant="primary"
          disabled={!!editor}
          aria-disabled={remove.isPending || undefined}
          onClick={(event) => {
            if (remove.isPending) return;
            editTrigger.current = event.currentTarget;
            setEditor({ project: null });
          }}
        >
          {ui.createProject}
        </Button>
      }
    >
      {editor && workspaceId && (
        <ProjectForm
          api={api}
          workspaceId={workspaceId}
          project={editor.project}
          boardSupported={boardSupported}
          onCancel={() => setEditor(null)}
          onSaved={saved}
        />
      )}
      {remove.isPending && <output>{ui.deleting}</output>}
      {remove.isError &&
        (deleteProblem?.code === "project_in_use" ? (
          <ProblemNotice message={ui.projectInUse} />
        ) : (
          <ProblemNotice
            problem={deleteProblem}
            message={ui.projectDeleteError}
          />
        ))}
      {query.isPending && <output>{ui.loadingProjects}</output>}
      {query.isError && (
        <p role="alert">
          {ui.projectsLoadError}{" "}
          <Button
            size="sm"
            disabled={query.isFetching}
            onClick={() =>
              void (query.isFetchNextPageError
                ? query.fetchNextPage()
                : query.refetch())
            }
          >
            {ui.retry}
          </Button>
        </p>
      )}
      {query.isSuccess && projects.length === 0 && (
        <EmptyState title={ui.noProjects} headingLevel={2} />
      )}
      {projects.length > 0 && (
        <ul className="project-list">
          {projects.map((project) => (
            <li className="project-row" key={project.id}>
              <div>
                <strong>{project.name}</strong>
                {project.directory !== null && (
                  <div className="session-meta">
                    <code>{project.directory}</code>
                  </div>
                )}
              </div>
              <div className="project-actions">
                {boardSupported && project.board_enabled && workspaceId && (
                  <a
                    className="btn btn-secondary btn-sm"
                    aria-label={ui.openNamedProjectBoard(project.name)}
                    href={routeHref({
                      name: "project-board",
                      workspaceId,
                      projectId: project.id,
                    })}
                  >
                    {ui.openProjectBoard}
                  </a>
                )}
                <Button
                  size="sm"
                  aria-label={ui.editNamedProject(project.name)}
                  disabled={!!editor || remove.isPending}
                  onClick={(event) => {
                    editTrigger.current = event.currentTarget;
                    setEditor({ project });
                  }}
                >
                  {ui.edit}
                </Button>
                <Button
                  size="sm"
                  variant="danger"
                  aria-label={ui.deleteNamedProject(project.name)}
                  aria-disabled={remove.isPending || undefined}
                  disabled={!!editor}
                  onClick={(event) => {
                    if (remove.isPending) return;
                    remove.reset();
                    deleteTrigger.current = event.currentTarget;
                    setDeleting(project);
                  }}
                >
                  {ui.delete}
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}
      {query.hasNextPage && !query.isFetchNextPageError && (
        <Button
          disabled={query.isFetching}
          onClick={() => void query.fetchNextPage()}
        >
          {query.isFetchingNextPage ? ui.loadingProjects : ui.loadMore}
        </Button>
      )}
      <ConfirmDialog
        open={!!deleting}
        onOpenChange={(open) => {
          if (!open) setDeleting(null);
        }}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          const trigger = deleteTrigger.current;
          (trigger?.isConnected ? trigger : createButton.current)?.focus();
        }}
        title={ui.deleteProject}
        description={ui.deleteProjectDescription(deleting?.name ?? "")}
        confirmLabel={ui.delete}
        cancelLabel={ui.cancel}
        onConfirm={() => {
          if (deleting && workspaceId && !remove.isPending)
            remove.mutate({ id: deleting.id, workspaceId });
        }}
      />
    </Page>
  );
}
