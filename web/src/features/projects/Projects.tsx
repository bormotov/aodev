import {
  type InfiniteData,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { ApiError, createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { Page } from "../../app/Page";
import { pushRoute, replaceRoute, routeHref } from "../../app/routes";
import { ConfirmDialog } from "../../components/overlays";
import { ProblemNotice } from "../../components/ProblemNotice";
import { Button, EmptyState } from "../../components/ui";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import { openspecKey } from "../openspec/queries";
import { BackendsLayout } from "../system/BackendsLayout";
import { ProjectForm } from "./ProjectForm";
import { boardKey } from "./useProjectBoard";
import {
  type Project,
  projectDetailKey,
  projectListKey,
  projectWorkspaceId,
  supportsOpenSpec,
  supportsProjectBoard,
  useProjects,
} from "./useProjects";

export function Projects({
  connection,
  onUnauthorized,
  selectedProjectId,
}: {
  connection: ConnectionInfo;
  onUnauthorized: () => void;
  selectedProjectId?: string;
}) {
  const api = useMemo(
    () => createApi(connection.baseUrl, connection.token, onUnauthorized),
    [connection, onUnauthorized],
  );
  const { query, projects } = useProjects(api, connection);
  const cache = useQueryClient();
  const workspaceId = projectWorkspaceId(connection);
  const boardSupported = supportsProjectBoard(connection);
  const openspecSupported = supportsOpenSpec(connection);
  const listKey = projectListKey(connection.baseUrl, workspaceId);
  const [creating, setCreating] = useState(false);
  const [filter, setFilter] = useState("");
  const [selection, setSelection] = useState(selectedProjectId);
  const [formRevision, setFormRevision] = useState(0);
  const createButton = useRef<HTMLButtonElement>(null);
  const deleteTrigger = useRef<HTMLButtonElement>(null);
  const [deleting, setDeleting] = useState<Project | null>(null);
  const selectedProject = projects.find((item) => item.id === selection);
  const detailRef = useRef<HTMLElement>(null);
  useEffect(() => {
    if (
      !selectedProjectId ||
      selectedProject ||
      query.isError ||
      query.isPending
    )
      return;
    if (query.hasNextPage && !query.isFetchingNextPage)
      void query.fetchNextPage();
  }, [selectedProjectId, selectedProject, query]);
  useEffect(() => {
    setSelection(selectedProjectId);
  }, [selectedProjectId]);
  useEffect(() => {
    setCreating(false);
    if (selection) detailRef.current?.focus();
  }, [selection]);

  function clearSelection() {
    setSelection(undefined);
    replaceRoute({ name: "projects" });
  }

  async function refreshProjects() {
    await cache.invalidateQueries({
      queryKey: listKey,
      exact: true,
    });
    await cache.invalidateQueries({
      queryKey: ["skill-catalog", connection.baseUrl, workspaceId],
    });
  }

  async function saved(project: Project, sourceAddress: string) {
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
    if (openspecSupported && !project.openspec_enabled) {
      cache.removeQueries({
        queryKey: openspecKey(
          connection.baseUrl,
          project.workspace_id,
          project.id,
        ),
      });
    }
    await refreshProjects();
    if (window.location.hash !== sourceAddress) return;
    setCreating(false);
    setSelection(project.id);
    setFormRevision((revision) => revision + 1);
    pushRoute({ name: "projects", projectId: project.id });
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
      if (selection === id) createButton.current?.focus();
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
      if (selection === id) clearSelection();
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
          aria-disabled={remove.isPending || undefined}
          onClick={() => {
            if (remove.isPending) return;
            setCreating(true);
          }}
        >
          {ui.createProject}
        </Button>
      }
    >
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
      <BackendsLayout
        storageKey="aodev.projectListWidth"
        resizeLabel={ui.resizeProjectList}
        list={
          <div className="backend-list-pane">
            <label className="backend-list-filter">
              <span>{ui.filterProjects}</span>
              <input
                type="search"
                size={1}
                value={filter}
                onChange={(event) => setFilter(event.currentTarget.value)}
              />
            </label>
            {query.isPending && <output>{ui.loadingProjects}</output>}
            {query.isError && (
              <p role="alert">
                {ui.projectsLoadError}{" "}
                <Button
                  size="sm"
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
              <p className="muted">{ui.noProjects}</p>
            )}
            {projects.length > 0 && (
              <ul className="backend-list" aria-label={ui.projects}>
                {projects
                  .filter((project) =>
                    `${project.name} ${project.directory ?? ""}`
                      .toLocaleLowerCase()
                      .includes(filter.trim().toLocaleLowerCase()),
                  )
                  .map((project) => (
                    <li className="backend-list-item" key={project.id}>
                      <a
                        className="backend-list-link"
                        href={routeHref({
                          name: "projects",
                          projectId: project.id,
                        })}
                        aria-current={
                          project.id === selection ? "true" : undefined
                        }
                        onClick={(event) => {
                          if (
                            event.button !== 0 ||
                            event.metaKey ||
                            event.ctrlKey ||
                            event.shiftKey ||
                            event.altKey
                          )
                            return;
                          event.preventDefault();
                          setSelection(project.id);
                          pushRoute({
                            name: "projects",
                            projectId: project.id,
                          });
                        }}
                      >
                        <strong>{project.name}</strong>
                      </a>
                    </li>
                  ))}
              </ul>
            )}
            {projects.length > 0 &&
              filter &&
              !projects.some((project) =>
                `${project.name} ${project.directory ?? ""}`
                  .toLocaleLowerCase()
                  .includes(filter.trim().toLocaleLowerCase()),
              ) && <p className="muted">{ui.projectsFilterEmpty}</p>}
            {query.hasNextPage && !query.isFetchNextPageError && (
              <Button
                disabled={query.isFetching}
                onClick={() => void query.fetchNextPage()}
              >
                {query.isFetchingNextPage ? ui.loadingProjects : ui.loadMore}
              </Button>
            )}
          </div>
        }
      >
        <section className="project-detail" ref={detailRef} tabIndex={-1}>
          {creating && workspaceId ? (
            <ProjectForm
              key="new"
              api={api}
              baseUrl={connection.baseUrl}
              connection={connection}
              workspaceId={workspaceId}
              project={null}
              boardSupported={boardSupported}
              openspecSupported={openspecSupported}
              onCancel={() => setCreating(false)}
              onSaved={saved}
            />
          ) : selectedProject && workspaceId ? (
            <>
              <ProjectForm
                key={`${selectedProject.id}:${formRevision}`}
                api={api}
                baseUrl={connection.baseUrl}
                connection={connection}
                workspaceId={workspaceId}
                project={selectedProject}
                boardSupported={boardSupported}
                openspecSupported={openspecSupported}
                onCancel={clearSelection}
                onSaved={saved}
              />
              <Button
                ref={deleteTrigger}
                variant="danger"
                disabled={remove.isPending}
                aria-label={ui.deleteNamedProject(selectedProject.name)}
                onClick={(event) => {
                  remove.reset();
                  deleteTrigger.current = event.currentTarget;
                  setDeleting(selectedProject);
                }}
              >
                {ui.delete}
              </Button>
            </>
          ) : selection ? (
            <>
              <h2>
                {query.isError ? ui.projectsLoadError : ui.projectNotFound}
              </h2>
              {query.isPending || query.isFetchingNextPage ? (
                <p>{ui.loadingProjects}</p>
              ) : null}
            </>
          ) : (
            <EmptyState title={ui.projectsSelectPrompt} headingLevel={2} />
          )}
        </section>
      </BackendsLayout>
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
