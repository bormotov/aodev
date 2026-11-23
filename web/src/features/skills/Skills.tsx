import { useQueryClient } from "@tanstack/react-query";
import { useMemo, useRef, useState } from "react";
import { ApiError, createApi, type Problem } from "../../api/client";
import type { components } from "../../api/schema";
import { Page } from "../../app/Page";
import { ConfirmDialog } from "../../components/overlays";
import { ProblemNotice } from "../../components/ProblemNotice";
import { Button, EmptyState } from "../../components/ui";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import type { Skill } from "./useSkills";
import { useDiskSkills, useSkills } from "./useSkills";

export function Skills({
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
  const cache = useQueryClient();
  const catalogue = useSkills(api, connection.baseUrl);
  const diskSupported = connection.capabilities.includes("disk-skills");
  const diskCatalogue = useDiskSkills(api, connection.baseUrl, diskSupported);
  const [editing, setEditing] = useState<Skill | null>(null);
  const [creating, setCreating] = useState(false);
  const [deleting, setDeleting] = useState<Skill | null>(null);
  const [problem, setProblem] = useState<Problem>();
  const [error, setError] = useState("");
  const [deletePending, setDeletePending] = useState(false);
  const [deleteSucceeded, setDeleteSucceeded] = useState(false);
  const deleteTrigger = useRef<HTMLButtonElement>(null);
  const createButton = useRef<HTMLButtonElement>(null);

  return (
    <Page
      title={ui.skills}
      actions={
        <Button
          ref={createButton}
          onClick={() => {
            setEditing(null);
            setCreating(true);
          }}
        >
          {ui.createSkill}
        </Button>
      }
    >
      {error && <p role="alert">{error}</p>}
      {problem && <ProblemNotice problem={problem} />}
      <section aria-labelledby="managed-skills-heading">
        <h2 id="managed-skills-heading">{ui.managedSkills}</h2>
        {catalogue.query.isPending && <p>{ui.loadingSkills}</p>}
        {catalogue.query.isError && (
          <p role="alert">
            {ui.skillsLoadError}{" "}
            <Button size="sm" onClick={() => void catalogue.query.refetch()}>
              {ui.retry}
            </Button>
          </p>
        )}
        {!catalogue.query.isPending &&
          !catalogue.query.isError &&
          catalogue.skills.length === 0 && (
            <EmptyState title={ui.noSkills} headingLevel={3} />
          )}
        <ul className="skill-list">
          {catalogue.skills.map((skill) => (
            <li className="skill-row" key={skill.id}>
              <div>
                <strong>{skill.name}</strong>
                <p>{skill.description}</p>
              </div>
              <div className="skill-actions">
                <Button
                  size="sm"
                  onClick={() => {
                    setEditing(skill);
                    setCreating(false);
                  }}
                >
                  {ui.edit}
                </Button>
                <Button
                  size="sm"
                  variant="danger"
                  disabled={deletePending}
                  onClick={(event) => {
                    deleteTrigger.current = event.currentTarget;
                    setDeleteSucceeded(false);
                    setDeleting(skill);
                  }}
                >
                  {ui.delete}
                </Button>
              </div>
            </li>
          ))}
        </ul>
        {catalogue.query.hasNextPage && (
          <Button
            onClick={() => void catalogue.query.fetchNextPage()}
            disabled={catalogue.query.isFetchingNextPage}
          >
            {catalogue.query.isFetchingNextPage
              ? ui.loadingSkills
              : ui.loadMore}
          </Button>
        )}
      </section>
      {diskSupported && (
        <section className="disk-skills" aria-labelledby="disk-skills-heading">
          <h2 id="disk-skills-heading">{ui.diskSkills}</h2>
          <p className="muted">{ui.diskSkillsSnapshot}</p>
          {diskCatalogue.query.isPending && <p>{ui.loadingSkills}</p>}
          {diskCatalogue.query.isError && (
            <p role="alert">
              {ui.diskSkillsLoadError}{" "}
              <Button
                size="sm"
                onClick={() => void diskCatalogue.query.refetch()}
              >
                {ui.retry}
              </Button>
            </p>
          )}
          {!diskCatalogue.query.isPending &&
            !diskCatalogue.query.isError &&
            diskCatalogue.skills.length === 0 && (
              <EmptyState title={ui.noDiskSkills} headingLevel={3} />
            )}
          <ul className="skill-list">
            {diskCatalogue.skills.map((skill) => (
              <li className="skill-row" key={skill.id}>
                <div className="disk-skill-details">
                  <strong>{skill.name}</strong>
                  {skill.description && <p>{skill.description}</p>}
                  <p className="muted">
                    {ui.diskSkillScope(
                      skill.origin === "workspace"
                        ? ui.workspaceScope
                        : ui.projectScope,
                      skill.scope_label,
                    )}
                  </p>
                  <p className="muted">
                    {ui.diskSkillSource(
                      skill.source_layout === "flat"
                        ? ui.flatSkillSource
                        : ui.packageSkillSource,
                      skill.file_path,
                    )}
                  </p>
                </div>
                <span className="skill-readonly-tag">{ui.readOnly}</span>
              </li>
            ))}
          </ul>
          {diskCatalogue.query.hasNextPage && (
            <Button
              onClick={() => void diskCatalogue.query.fetchNextPage()}
              disabled={diskCatalogue.query.isFetchingNextPage}
            >
              {diskCatalogue.query.isFetchingNextPage
                ? ui.loadingSkills
                : ui.loadMore}
            </Button>
          )}
        </section>
      )}
      {(creating || editing) && (
        <SkillForm
          key={editing?.id ?? "new"}
          skill={editing}
          api={api}
          onCancel={() => {
            setCreating(false);
            setEditing(null);
          }}
          onSaved={(saved) => {
            setCreating(false);
            setEditing(null);
            setProblem(undefined);
            setError("");
            void saved;
            void cache.invalidateQueries({
              queryKey: ["skills", connection.baseUrl],
            });
          }}
          onProblem={(value) => {
            setProblem(value);
            setError("");
          }}
        />
      )}
      <ConfirmDialog
        open={!!deleting}
        onOpenChange={(open) => {
          if (!open && !deletePending) setDeleting(null);
        }}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          if (deleteSucceeded) createButton.current?.focus();
          else deleteTrigger.current?.focus();
        }}
        title={ui.deleteSkill}
        description={ui.deleteSkillDescription(deleting?.name ?? "")}
        cancelLabel={ui.cancel}
        confirmLabel={deletePending ? ui.deleting : ui.delete}
        onConfirm={() => {
          if (!deleting || deletePending) return;
          setDeletePending(true);
          void api
            .DELETE("/skills/{skill_id}", {
              params: { path: { skill_id: deleting.id } },
            })
            .then((result) => {
              if (!result.response.ok) {
                setProblem(result.error);
                setError(
                  result.error?.code === "skill_in_use"
                    ? ui.skillInUse
                    : result.error?.detail || ui.skillDeleteError,
                );
                setDeleting(null);
                return;
              }
              setDeleting(null);
              setProblem(undefined);
              setDeleteSucceeded(true);
              createButton.current?.focus();
              void cache.invalidateQueries({
                queryKey: ["skills", connection.baseUrl],
              });
            })
            .catch((e: unknown) => {
              setError(e instanceof Error ? e.message : ui.skillDeleteError);
            })
            .finally(() => setDeletePending(false));
        }}
      />
    </Page>
  );
}

function SkillForm({
  skill,
  api,
  onCancel,
  onSaved,
  onProblem,
}: {
  skill: Skill | null;
  api: ReturnType<typeof createApi>;
  onCancel: () => void;
  onSaved: (skill: Skill) => void;
  onProblem: (problem: Problem) => void;
}) {
  const [name, setName] = useState(skill?.name ?? "");
  const [description, setDescription] = useState(skill?.description ?? "");
  const [body, setBody] = useState(skill?.body ?? "");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    setPending(true);
    try {
      if (skill) {
        const patch: components["schemas"]["SkillPatch"] = {};
        if (name !== skill.name) patch.name = name;
        if (description !== skill.description) patch.description = description;
        if (body !== skill.body) patch.body = body;
        const result = await api.PATCH("/skills/{skill_id}", {
          params: { path: { skill_id: skill.id } },
          headers: { "Content-Type": "application/merge-patch+json" },
          body: patch,
        });
        if (!result.data)
          throw new ApiError(result.response.status, result.error);
        onSaved(result.data);
      } else {
        const result = await api.POST("/skills", {
          body: { name, description, body, project_label: null },
        });
        if (!result.data)
          throw new ApiError(result.response.status, result.error);
        onSaved(result.data);
      }
    } catch (e) {
      if (e instanceof ApiError && e.problem) onProblem(e.problem);
      else setError(e instanceof Error ? e.message : ui.skillSaveError);
    } finally {
      setPending(false);
    }
  }
  return (
    <section className="skill-form">
      <h2>{skill ? ui.editSkill : ui.createSkill}</h2>
      {error && <p role="alert">{error}</p>}
      <form onSubmit={(event) => void submit(event)}>
        <label>
          {ui.skillName}
          <input
            value={name}
            onChange={(event) => setName(event.target.value)}
            required
          />
        </label>
        <label>
          {ui.skillDescription}
          <input
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            required
          />
        </label>
        <label>
          {ui.skillBody}
          <textarea
            value={body}
            onChange={(event) => setBody(event.target.value)}
          />
        </label>
        <Button type="submit" disabled={pending}>
          {pending ? ui.saving : ui.save}
        </Button>{" "}
        <Button type="button" onClick={onCancel} disabled={pending}>
          {ui.cancel}
        </Button>
      </form>
    </section>
  );
}
