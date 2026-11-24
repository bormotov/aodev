import { useMutation } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { ApiError, type createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { ProblemNotice } from "../../components/ProblemNotice";
import { Button } from "../../components/ui";
import { text as ui } from "../../strings";
import type { Project } from "./useProjects";

export function ProjectForm({
  api,
  workspaceId,
  project,
  onCancel,
  onSaved,
}: {
  api: ReturnType<typeof createApi>;
  workspaceId: string;
  project: Project | null;
  onCancel: () => void;
  onSaved: (project: Project) => Promise<void>;
}) {
  const [name, setName] = useState(project?.name ?? "");
  const [directory, setDirectory] = useState(project?.directory ?? "");
  const nameInput = useRef<HTMLInputElement>(null);
  useEffect(() => nameInput.current?.focus(), []);
  const submittedName = name.trim();
  const submittedDirectory = directory.trim() ? directory : null;
  const changed =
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
    onSuccess: onSaved,
  });
  return (
    <section className="project-form">
      <h2>{project ? ui.editProject : ui.createProject}</h2>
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
          if (submittedName && changed && !save.isPending) save.mutate();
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
        <div className="project-actions">
          <Button
            type="submit"
            variant="primary"
            disabled={!submittedName || !changed || save.isPending}
          >
            {save.isPending ? ui.saving : ui.save}
          </Button>
          <Button onClick={onCancel} disabled={save.isPending}>
            {ui.cancel}
          </Button>
        </div>
      </form>
    </section>
  );
}
