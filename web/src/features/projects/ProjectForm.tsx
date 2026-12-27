import { useMutation } from "@tanstack/react-query";
import { Save, X } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { ApiError, type createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { ActionButton, FormActions } from "../../components/actions";
import { ProblemNotice } from "../../components/ProblemNotice";
import { RelationshipList, Switch } from "../../components/ui";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import { useOpenSpecState } from "../openspec/queries";
import {
  useRelationshipProjectSessions,
  useRelationshipProjectSkills,
} from "../settings/useRelationshipCollections";
import type { Project } from "./useProjects";

export function ProjectForm({
  api,
  baseUrl,
  connection,
  workspaceId,
  project,
  boardSupported,
  openspecSupported,
  deleteAction,
  onCancel,
  onSaved,
}: {
  api: ReturnType<typeof createApi>;
  baseUrl: string;
  connection: ConnectionInfo;
  workspaceId: string;
  project: Project | null;
  boardSupported: boolean;
  openspecSupported: boolean;
  deleteAction?: ReactNode;
  onCancel: () => void;
  onSaved: (project: Project, sourceAddress: string) => Promise<void>;
}) {
  const sessions = useRelationshipProjectSessions(api, connection, project?.id);
  const skills = useRelationshipProjectSkills(api, connection, project?.id);
  const [name, setName] = useState(project?.name ?? "");
  const [directory, setDirectory] = useState(project?.directory ?? "");
  const [boardEnabled, setBoardEnabled] = useState(
    project?.board_enabled === true,
  );
  const [openspecEnabled, setOpenspecEnabled] = useState(
    project?.openspec_enabled === true,
  );
  const compatibility = useOpenSpecState(
    api,
    baseUrl,
    workspaceId,
    project?.id ?? "",
    openspecSupported && project?.openspec_enabled === true,
  );
  const nameInput = useRef<HTMLInputElement>(null);
  const submittedAddress = useRef(window.location.hash);
  useEffect(() => nameInput.current?.focus(), []);
  const submittedName = name.trim();
  const submittedDirectory = directory.trim() ? directory : null;
  const boardChanged =
    !!project &&
    boardSupported &&
    boardEnabled !== (project.board_enabled === true);
  const openspecChanged =
    !!project &&
    openspecSupported &&
    openspecEnabled !== (project.openspec_enabled === true);
  const changed =
    boardChanged ||
    openspecChanged ||
    !project ||
    submittedName !== project.name ||
    submittedDirectory !== project.directory;
  const save = useMutation({
    mutationFn: async () => {
      const path = { workspace_id: workspaceId };
      const patch: components["schemas"]["ProjectPatch"] = {};
      if (project && submittedName !== project.name) patch.name = submittedName;
      if (project && submittedDirectory !== project.directory)
        patch.directory = submittedDirectory;
      if (boardChanged) patch.board_enabled = boardEnabled;
      if (openspecChanged) patch.openspec_enabled = openspecEnabled;
      const result = project
        ? await api.PATCH("/workspaces/{workspace_id}/projects/{project_id}", {
            params: { path: { ...path, project_id: project.id } },
            headers: { "Content-Type": "application/merge-patch+json" },
            body: patch,
          })
        : await api.POST("/workspaces/{workspace_id}/projects", {
            params: { path },
            body: {
              name: submittedName,
              ...(submittedDirectory !== null && {
                directory: submittedDirectory,
              }),
            },
          });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
    onSuccess: (savedProject) =>
      onSaved(savedProject, submittedAddress.current),
  });
  return (
    <section className="catalog-form">
      <h2>{project ? ui.editProject : ui.createProject}</h2>
      {project && (
        <>
          {sessions.isError ? (
            <p role="alert">{ui.relationshipLoadError(ui.projectSessions)}</p>
          ) : (
            <RelationshipList
              heading={ui.projectSessions}
              sortByName={false}
              rows={(sessions.data ?? []).map((session) => ({
                id: session.id,
                label: session.title || ui.untitled,
              }))}
            />
          )}
          {skills.isError ? (
            <p role="alert">{ui.relationshipLoadError(ui.projectSkills)}</p>
          ) : (
            <RelationshipList
              heading={ui.projectSkills}
              rows={(skills.data ?? [])
                .filter(
                  (skill) =>
                    skill.origin === "project" && skill.scope_id === project.id,
                )
                .map((skill) => ({ id: skill.id, label: skill.name }))}
            />
          )}
        </>
      )}
      {save.isError && (
        <ProblemNotice
          problem={
            save.error instanceof ApiError ? save.error.problem : undefined
          }
          message={ui.projectSaveError}
        />
      )}
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (submittedName && changed && !save.isPending) {
            submittedAddress.current = window.location.hash;
            save.mutate();
          }
        }}
      >
        <label>
          {ui.projectName}
          <input
            ref={nameInput}
            value={name}
            onChange={(event) => setName(event.target.value)}
            disabled={save.isPending}
            required
          />
        </label>
        <label>
          {ui.projectDirectory}
          <input
            value={directory}
            onChange={(event) => setDirectory(event.target.value)}
            disabled={save.isPending}
          />
        </label>
        {project && boardSupported && (
          <Switch
            label={ui.projectBoardEnabled}
            checked={boardEnabled}
            onChange={setBoardEnabled}
            disabled={save.isPending}
            className="project-board-switch"
          />
        )}
        {project && openspecSupported && (
          <>
            <Switch
              label={ui.projectOpenSpecEnabled}
              checked={openspecEnabled}
              onChange={setOpenspecEnabled}
              disabled={save.isPending}
              className="project-board-switch"
            />
            {project.openspec_enabled && (
              <p className="project-openspec-version">
                {compatibility.isPending
                  ? ui.projectOpenSpecChecking
                  : compatibility.data
                    ? ui.openspecVersion(
                        compatibility.data.compatibility.version ?? "unknown",
                        compatibility.data.compatibility.supported_range,
                      )
                    : compatibility.error instanceof ApiError
                      ? (compatibility.error.problem?.detail ??
                        ui.projectOpenSpecUnavailable)
                      : ui.projectOpenSpecUnavailable}
              </p>
            )}
          </>
        )}
        <FormActions
          optOut={
            <ActionButton
              icon={<X size={16} />}
              onClick={onCancel}
              disabled={save.isPending}
            >
              {ui.cancel}
            </ActionButton>
          }
        >
          <ActionButton
            icon={<Save size={16} />}
            type="submit"
            variant="primary"
            disabled={!submittedName || !changed || save.isPending}
          >
            {save.isPending ? ui.saving : ui.save}
          </ActionButton>
          {deleteAction}
        </FormActions>
      </form>
    </section>
  );
}
