import { useQueryClient } from "@tanstack/react-query";
import { Download, RotateCcw, Save, Search, Trash2, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { ApiError, createApi, type Problem } from "../../api/client";
import type { components } from "../../api/schema";
import { Page } from "../../app/Page";
import {
  pushRoute,
  type Route,
  replaceRoute,
  routeHref,
} from "../../app/routes";
import { ActionButton, FormActions } from "../../components/actions";
import { MarkdownText } from "../../components/MarkdownText";
import { MaterialSymbol } from "../../components/MaterialSymbol";
import { ConfirmDialog, ReviewDialog } from "../../components/overlays";
import { ProblemNotice } from "../../components/ProblemNotice";
import { Button, EmptyState, RelationshipList } from "../../components/ui";
import { catalogSort, orderCatalog } from "../../lib/catalogOrdering";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import {
  useRelationshipAgents,
  useRelationshipIntegrations,
} from "../settings/useRelationshipCollections";
import { BackendsLayout } from "../system/BackendsLayout";
import type { Skill } from "./useSkills";
import { useDiskSkills, useProjectSkillCatalog, useSkills } from "./useSkills";

type SkillInstallTarget = components["schemas"]["SkillInstallTarget"];
type SkillInstallPreview = components["schemas"]["SkillInstallPreview"];
type SkillInstallOption =
  components["schemas"]["SkillInstallTargets"]["items"][number];

export function Skills({
  connection,
  onUnauthorized,
  selected,
}: {
  connection: ConnectionInfo;
  onUnauthorized: () => void;
  selected?: Extract<Route, { name: "skills" }>;
}) {
  const currentSelection = selected ?? { name: "skills" as const };
  const api = useMemo(
    () => createApi(connection.baseUrl, connection.token, onUnauthorized),
    [connection, onUnauthorized],
  );
  const cache = useQueryClient();
  const sort = catalogSort(connection.capabilities);
  const catalogue = useSkills(api, connection.baseUrl, [], true, sort);
  const diskSupported = connection.capabilities.includes("disk-skills");
  const builtInSupported = connection.capabilities.includes("built-in-skills");
  const diskCatalogue = useDiskSkills(
    api,
    connection.baseUrl,
    diskSupported,
    builtInSupported,
    sort,
    connection.active_workspace_id ?? null,
  );
  const projectCatalogue = useProjectSkillCatalog(api, connection);
  const skillRefsSupported =
    connection.capabilities.includes("skill-references");
  const installSupported =
    connection.capabilities.includes("skill-installation");
  const [editing, setEditing] = useState<Skill | null>(null);
  const skillAgents = useRelationshipAgents(
    api,
    connection,
    "skill",
    editing?.id,
  );
  const skillIntegrations = useRelationshipIntegrations(
    api,
    connection,
    editing?.id,
  );
  const [creating, setCreating] = useState(false);
  const [deleting, setDeleting] = useState<Skill | null>(null);
  const [problem, setProblem] = useState<Problem>();
  const [error, setError] = useState("");
  const [deletePending, setDeletePending] = useState(false);
  const [deleteSucceeded, setDeleteSucceeded] = useState(false);
  const deleteTrigger = useRef<HTMLButtonElement>(null);
  const createButton = useRef<HTMLButtonElement>(null);
  const detailRef = useRef<HTMLElement>(null);
  const installButton = useRef<HTMLButtonElement>(null);
  const installRequest = useRef(0);
  const [installOpen, setInstallOpen] = useState(false);
  const [installOptions, setInstallOptions] = useState<SkillInstallOption[]>(
    [],
  );
  const [installTarget, setInstallTarget] = useState<SkillInstallTarget>({
    kind: "system",
  });
  const [sourceUrl, setSourceUrl] = useState("");
  const [installPreview, setInstallPreview] =
    useState<SkillInstallPreview | null>(null);
  const [installPending, setInstallPending] = useState(false);
  const [installMessage, setInstallMessage] = useState("");
  const [filter, setFilter] = useState("");
  const incomingCatalog = currentSelection.catalog;
  const incomingKey = currentSelection.key;
  const [selection, setSelection] = useState(currentSelection);
  useEffect(() => {
    setSelection({
      name: "skills",
      ...(incomingCatalog && incomingKey
        ? { catalog: incomingCatalog, key: incomingKey }
        : {}),
    });
  }, [incomingCatalog, incomingKey]);
  const selectedCatalog = selection.catalog;
  const selectedKey = selection.key;
  const selectedManaged = catalogue.skills.find(
    (skill) => selectedCatalog === "managed" && skill.id === selectedKey,
  );
  const selectedProject = projectCatalogue.entries.find(
    (skill) => selectedCatalog === "project" && skill.id === selectedKey,
  );
  const selectedDisk = diskCatalogue.skills.find(
    (skill) => selectedCatalog === "disk" && skill.id === selectedKey,
  );
  const selectedManagedRef = useRef(selectedManaged);
  selectedManagedRef.current = selectedManaged;
  const selectedManagedId = selectedManaged?.id;

  useEffect(() => {
    if (selectedManagedRef.current?.id !== selectedManagedId) return;
    setCreating(false);
    setEditing((current) => {
      if (
        selectedCatalog === "managed" &&
        selectedKey &&
        !selectedManagedRef.current
      )
        return current?.id === selectedKey ? current : null;
      return current?.id === selectedManagedRef.current?.id
        ? current
        : (selectedManagedRef.current ?? null);
    });
    if (selectedCatalog && selectedKey) detailRef.current?.focus();
  }, [selectedCatalog, selectedKey, selectedManagedId]);

  useEffect(() => {
    if (!selectedKey && deleteSucceeded) createButton.current?.focus();
  }, [selectedKey, deleteSucceeded]);

  useEffect(() => {
    if (!selectedCatalog || !selectedKey) return;
    const source =
      selectedCatalog === "managed"
        ? catalogue.query
        : selectedCatalog === "project"
          ? projectCatalogue.query
          : diskCatalogue.query;
    const found =
      selectedManaged || selectedProject || selectedDisk || !source.isSuccess;
    if (
      found ||
      source.isError ||
      source.isFetchingNextPage ||
      !source.hasNextPage
    )
      return;
    void source.fetchNextPage();
  }, [
    selectedCatalog,
    selectedKey,
    selectedManaged,
    selectedProject,
    selectedDisk,
    catalogue.query,
    projectCatalogue.query,
    diskCatalogue.query,
  ]);

  function rememberProblem(value: Problem | undefined) {
    setProblem(value);
    setError(value?.detail || value?.title || ui.skillInstallError);
  }

  function invalidateSkillViews() {
    void cache.invalidateQueries({ queryKey: ["skills", connection.baseUrl] });
    void cache.invalidateQueries({
      queryKey: ["disk-skills", connection.baseUrl],
    });
    void cache.invalidateQueries({ queryKey: ["agents", connection.baseUrl] });
    void cache.invalidateQueries({
      queryKey: ["skill-catalog", connection.baseUrl],
    });
  }

  async function openInstaller() {
    setInstallOpen(true);
    setInstallPreview(null);
    setInstallMessage("");
    setError("");
    setProblem(undefined);
    setInstallPending(true);
    try {
      const result = await api.GET("/skill-install-targets");
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      setInstallOptions(result.data.items);
      const first = result.data.items[0];
      if (first) {
        setInstallTarget(
          first.kind === "system"
            ? { kind: "system" }
            : { kind: "workspace", workspace_id: first.workspace_id },
        );
      }
    } catch (cause) {
      if (cause instanceof ApiError && cause.problem)
        rememberProblem(cause.problem);
      else
        setError(cause instanceof Error ? cause.message : ui.skillInstallError);
    } finally {
      setInstallPending(false);
    }
  }

  async function requestReview(event: React.FormEvent) {
    event.preventDefault();
    if (installPending || !sourceUrl.trim()) return;
    const requestId = ++installRequest.current;
    setInstallPending(true);
    setError("");
    setProblem(undefined);
    try {
      const result = await api.POST("/skill-install-previews", {
        body: { source_url: sourceUrl.trim(), target: installTarget },
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      if (requestId !== installRequest.current) {
        void api.DELETE("/skill-install-previews/{preview_id}", {
          params: { path: { preview_id: result.data.id } },
        });
        return;
      }
      setInstallPreview(result.data);
    } catch (cause) {
      if (cause instanceof ApiError && cause.problem)
        rememberProblem(cause.problem);
      else
        setError(cause instanceof Error ? cause.message : ui.skillInstallError);
    } finally {
      setInstallPending(false);
    }
  }

  function dismissInstaller() {
    if (installPending && installPreview) return;
    installRequest.current += 1;
    const preview = installPreview;
    setInstallPreview(null);
    setInstallOpen(false);
    if (preview) {
      void api.DELETE("/skill-install-previews/{preview_id}", {
        params: { path: { preview_id: preview.id } },
      });
    }
  }

  function refreshInstallReview() {
    if (installPending) return;
    if (installPreview) {
      void api.DELETE("/skill-install-previews/{preview_id}", {
        params: { path: { preview_id: installPreview.id } },
      });
    }
    setInstallPreview(null);
    setProblem(undefined);
    setError("");
  }

  async function confirmInstall(action: "create" | "replace") {
    if (!installPreview || installPending) return;
    setInstallPending(true);
    setError("");
    setProblem(undefined);
    try {
      const result = await api.POST(
        "/skill-install-previews/{preview_id}/confirm",
        {
          params: { path: { preview_id: installPreview.id } },
          body: { action },
        },
      );
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      setInstallMessage(ui.skillInstallSucceeded(result.data.skill.name));
      setInstallOpen(false);
      setInstallPreview(null);
      invalidateSkillViews();
    } catch (cause) {
      if (cause instanceof ApiError && cause.problem)
        rememberProblem(cause.problem);
      else
        setError(cause instanceof Error ? cause.message : ui.skillInstallError);
    } finally {
      setInstallPending(false);
    }
  }

  const deleteSkill = selectedManaged && (
    <ActionButton
      ref={deleteTrigger}
      icon={<Trash2 size={16} />}
      variant="danger"
      disabled={deletePending}
      onClick={() => {
        setDeleteSucceeded(false);
        setDeleting(selectedManaged);
      }}
    >
      {ui.delete}
    </ActionButton>
  );

  return (
    <Page
      title={ui.skills}
      actions={
        <>
          <Button
            ref={createButton}
            variant="primary"
            onClick={() => {
              setEditing(null);
              setCreating(true);
            }}
          >
            {ui.createSkill}
          </Button>
          {installSupported && (
            <Button
              ref={installButton}
              onClick={() => void openInstaller()}
              disabled={installPending}
            >
              {ui.installFromLink}
            </Button>
          )}
        </>
      }
    >
      {error && <p role="alert">{error}</p>}
      {problem && <ProblemNotice problem={problem} />}
      {installMessage && <output>{installMessage}</output>}
      <BackendsLayout
        storageKey="aodev.skillListWidth"
        resizeLabel={ui.resizeSkillList}
        list={
          <div className="backend-list-pane">
            <label className="backend-list-filter">
              <span>{ui.filterSkills}</span>
              <input
                type="search"
                size={1}
                value={filter}
                onChange={(event) => setFilter(event.currentTarget.value)}
              />
            </label>
            {(() => {
              const needle = filter.trim().toLocaleLowerCase();
              const groups = [
                {
                  catalog: "managed" as const,
                  heading: ui.managedSkills,
                  entries: catalogue.skills.map((skill) => ({
                    id: skill.id,
                    name: skill.name,
                    scope: ui.globalScope,
                  })),
                  supported: true,
                  query: catalogue.query,
                  errorText: ui.skillsLoadError,
                  emptyText: ui.noSkills,
                  moreText: ui.loadMore,
                },
                {
                  catalog: "project" as const,
                  heading: ui.projectSkills,
                  entries: projectCatalogue.entries.map((skill) => ({
                    id: skill.id,
                    name: skill.name,
                    scope: skill.scope_label,
                  })),
                  supported: projectCatalogue.supported,
                  query: projectCatalogue.query,
                  errorText: ui.projectSkillsLoadError,
                  emptyText: ui.noProjectSkills,
                  moreText: ui.loadMoreProjectSkills,
                },
                {
                  catalog: "disk" as const,
                  heading: ui.diskSkills,
                  entries: diskCatalogue.skills.map((skill) => ({
                    id: skill.id,
                    name: skill.name,
                    scope:
                      skill.origin === "built-in"
                        ? ui.builtInScope
                        : skill.scope_label,
                  })),
                  supported: diskSupported,
                  query: diskCatalogue.query,
                  errorText: ui.diskSkillsLoadError,
                  emptyText: ui.noDiskSkills,
                  moreText: ui.loadMore,
                },
              ];
              return groups
                .filter((group) => group.supported)
                .map((group) => {
                  const visible = orderCatalog(
                    group.entries.filter((entry) =>
                      entry.name.toLocaleLowerCase().includes(needle),
                    ),
                  );
                  return (
                    <section
                      className="skill-nav-group"
                      key={group.catalog}
                      aria-labelledby={`${group.catalog}-skills-heading`}
                    >
                      <h2
                        id={`${group.catalog}-skills-heading`}
                        title={
                          group.catalog === "disk"
                            ? ui.diskSkillsSnapshot
                            : undefined
                        }
                      >
                        {group.heading}
                      </h2>
                      {group.query.isPending && <p>{ui.loadingSkills}</p>}
                      {group.query.isError && (
                        <p role="alert">
                          {group.errorText}{" "}
                          <Button
                            size="sm"
                            onClick={() =>
                              void (group.query.isFetchNextPageError
                                ? group.query.fetchNextPage()
                                : group.query.refetch())
                            }
                          >
                            {ui.retry}
                          </Button>
                        </p>
                      )}
                      {group.query.isSuccess && group.entries.length === 0 && (
                        <p className="muted">{group.emptyText}</p>
                      )}
                      {group.entries.length > 0 && visible.length === 0 && (
                        <p className="muted">{ui.skillsFilterEmpty}</p>
                      )}
                      <ul className="backend-list" aria-label={group.heading}>
                        {visible.map((entry) => (
                          <li className="backend-list-item" key={entry.id}>
                            <a
                              className="backend-list-link"
                              href={routeHref({
                                name: "skills",
                                catalog: group.catalog,
                                key: entry.id,
                              })}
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
                                const next = {
                                  name: "skills" as const,
                                  catalog: group.catalog,
                                  key: entry.id,
                                };
                                setSelection(next);
                                pushRoute(next);
                              }}
                              aria-current={
                                selectedCatalog === group.catalog &&
                                selectedKey === entry.id
                                  ? "true"
                                  : undefined
                              }
                            >
                              <strong>{entry.name}</strong>
                              <span className="muted">{entry.scope}</span>
                            </a>
                          </li>
                        ))}
                      </ul>
                      {group.query.hasNextPage && (
                        <Button
                          onClick={() => void group.query.fetchNextPage()}
                          disabled={group.query.isFetchingNextPage}
                        >
                          {group.query.isFetchingNextPage
                            ? ui.loadingSkills
                            : group.moreText}
                        </Button>
                      )}
                    </section>
                  );
                });
            })()}
          </div>
        }
      >
        <section className="skill-detail" ref={detailRef} tabIndex={-1}>
          {creating ? (
            <h2>{ui.createSkill}</h2>
          ) : selectedManaged ? (
            <>
              <h2>{selectedManaged.name}</h2>
              <p className="muted">{ui.globalScope}</p>
              {editing ? null : <p>{selectedManaged.description}</p>}
              {selectedManaged.provenance && (
                <p className="muted">
                  {ui.importedFrom}{" "}
                  <a
                    href={selectedManaged.provenance.source_url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    {selectedManaged.provenance.source_url}
                  </a>{" "}
                  <code>{selectedManaged.provenance.commit}</code>
                </p>
              )}
              {!editing && !creating && (
                <FormActions>
                  <ActionButton
                    icon={<MaterialSymbol name="edit" size={16} />}
                    variant="primary"
                    onClick={() => setEditing(selectedManaged)}
                  >
                    {ui.edit}
                  </ActionButton>
                  {deleteSkill}
                </FormActions>
              )}
            </>
          ) : selectedProject ? (
            <>
              <h2>{selectedProject.name}</h2>
              <p>{selectedProject.description}</p>
              <p className="muted">
                {ui.projectScope}: {selectedProject.scope_label}
              </p>
              <p className="muted">
                <code>{selectedProject.skill_ref}</code>
              </p>
              <span className="skill-readonly-tag">{ui.readOnly}</span>
            </>
          ) : selectedDisk ? (
            <>
              <h2>{selectedDisk.name}</h2>
              {selectedDisk.description && <p>{selectedDisk.description}</p>}
              <p className="muted">
                {selectedDisk.origin === "built-in"
                  ? ui.builtInScope
                  : ui.diskSkillScope(
                      selectedDisk.origin === "workspace"
                        ? ui.workspaceScope
                        : ui.projectScope,
                      selectedDisk.scope_label,
                    )}
              </p>
              <p className="muted">
                {ui.diskSkillSource(
                  selectedDisk.source_layout === "flat"
                    ? ui.flatSkillSource
                    : ui.packageSkillSource,
                  selectedDisk.file_path,
                )}{" "}
                (skill_id: {selectedDisk.id})
              </p>
              <span className="skill-readonly-tag">{ui.readOnly}</span>
            </>
          ) : selectedCatalog && selectedKey ? (
            (selectedCatalog === "project" && !projectCatalogue.supported) ||
            (selectedCatalog === "disk" && !diskSupported) ? (
              <h2>{ui.skillNotInCatalog}</h2>
            ) : selectedCatalog === "managed" && catalogue.query.isError ? (
              <p role="alert">
                {ui.skillsLoadError}{" "}
                <Button
                  size="sm"
                  onClick={() => void catalogue.query.refetch()}
                >
                  {ui.retry}
                </Button>
              </p>
            ) : selectedCatalog === "project" &&
              projectCatalogue.query.isError ? (
              <p role="alert">
                {ui.projectSkillsLoadError}{" "}
                <Button
                  size="sm"
                  onClick={() => void projectCatalogue.query.refetch()}
                >
                  {ui.retry}
                </Button>
              </p>
            ) : selectedCatalog === "disk" && diskCatalogue.query.isError ? (
              <p role="alert">
                {ui.diskSkillsLoadError}{" "}
                <Button
                  size="sm"
                  onClick={() => void diskCatalogue.query.refetch()}
                >
                  {ui.retry}
                </Button>
              </p>
            ) : !catalogue.query.isSuccess && selectedCatalog === "managed" ? (
              <p>{ui.loadingSkills}</p>
            ) : !projectCatalogue.query.isSuccess &&
              selectedCatalog === "project" ? (
              <p>{ui.loadingSkills}</p>
            ) : !diskCatalogue.query.isSuccess && selectedCatalog === "disk" ? (
              <p>{ui.loadingSkills}</p>
            ) : (
              <h2>{ui.skillNotInCatalog}</h2>
            )
          ) : (
            <EmptyState title={ui.skillsSelectPrompt} headingLevel={2} />
          )}
          {(creating || editing) && (
            <SkillForm
              key={editing?.id ?? "new"}
              skill={editing}
              deleteAction={editing ? deleteSkill : null}
              api={api}
              relationshipAgents={skillAgents.data ?? []}
              relationshipAgentsError={skillAgents.isError}
              skillRefsSupported={skillRefsSupported}
              relationshipIntegrations={skillIntegrations.data ?? []}
              relationshipIntegrationsError={skillIntegrations.isError}
              onCancel={() => {
                setCreating(false);
                setEditing(selectedManaged ?? null);
              }}
              onSaved={(saved) => {
                setCreating(false);
                setEditing(saved);
                setFilter("");
                setProblem(undefined);
                setError("");
                pushRoute({
                  name: "skills",
                  catalog: "managed",
                  key: saved.id,
                });
                invalidateSkillViews();
              }}
              onProblem={(value) => {
                setProblem(value);
                setError("");
              }}
            />
          )}
        </section>
      </BackendsLayout>
      <ReviewDialog
        open={installOpen}
        onOpenChange={(open) => {
          if (!open) dismissInstaller();
        }}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          installButton.current?.focus();
        }}
        className="skill-install-dialog"
        title={installPreview ? ui.reviewSkillInstall : ui.installFromLink}
        description={
          installPreview
            ? ui.reviewSkillInstallDescription
            : ui.skillInstallDescription
        }
        optOut={
          <ActionButton
            icon={<X size={16} />}
            data-dialog-cancel
            onClick={dismissInstaller}
            disabled={installPending}
          >
            {ui.cancel}
          </ActionButton>
        }
        actions={
          installPreview ? (
            <>
              {installPreview.conflict?.replaceable ? (
                <ActionButton
                  icon={<Download size={16} />}
                  variant="danger-fill"
                  onClick={() => void confirmInstall("replace")}
                  disabled={installPending}
                >
                  {installPending ? ui.installing : ui.replaceSkill}
                </ActionButton>
              ) : !installPreview.conflict ? (
                <ActionButton
                  icon={<Download size={16} />}
                  variant="primary"
                  onClick={() => void confirmInstall("create")}
                  disabled={installPending}
                >
                  {installPending ? ui.installing : ui.installSkill}
                </ActionButton>
              ) : null}
              {(problem?.code === "skill_install_conflict" ||
                problem?.code === "skill_install_preview_gone") && (
                <ActionButton
                  icon={<RotateCcw size={16} />}
                  onClick={refreshInstallReview}
                  disabled={installPending}
                >
                  {ui.installRefreshReview}
                </ActionButton>
              )}
            </>
          ) : (
            <ActionButton
              icon={<Search size={16} />}
              variant="primary"
              type="submit"
              form="skill-install-form"
              disabled={installPending || installOptions.length === 0}
            >
              {installPending ? ui.loadingReview : ui.reviewSkillInstall}
            </ActionButton>
          )
        }
      >
        {installPreview ? (
          <div className="skill-install-review">
            {error && <p role="alert">{error}</p>}
            <dl>
              <div>
                <dt>{ui.skillName}</dt>
                <dd>{installPreview.name}</dd>
              </div>
              <div>
                <dt>{ui.skillDescription}</dt>
                <dd>{installPreview.description}</dd>
              </div>
              <div>
                <dt>{ui.installSource}</dt>
                <dd>
                  <a
                    href={installPreview.provenance.source_url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    {installPreview.provenance.source_url}
                  </a>
                </dd>
              </div>
              <div>
                <dt>{ui.installCommit}</dt>
                <dd>
                  <code>{installPreview.provenance.commit}</code>
                </dd>
              </div>
              <div>
                <dt>{ui.installDestination}</dt>
                <dd>
                  {installPreview.target.kind === "system"
                    ? ui.systemSkillsTarget
                    : ui.workspaceSkillsTarget}
                </dd>
              </div>
            </dl>
            <h3>{ui.installFiles}</h3>
            <ul>
              {installPreview.files.map((file) => (
                <li key={file}>
                  <code>{file}</code>
                </li>
              ))}
            </ul>
            {installPreview.warnings.length > 0 && (
              <>
                <h3>{ui.installWarnings}</h3>
                <ul>
                  {installPreview.warnings.map((warning) => (
                    <li key={`${warning.reference}-${warning.reason}`}>
                      <code>{warning.reference}</code>: {warning.reason}
                    </li>
                  ))}
                </ul>
              </>
            )}
            {installPreview.conflict && (
              <>
                <h3>{ui.installConflict}</h3>
                <ul>
                  {installPreview.conflict.matches.map((match) => (
                    <li key={match.id}>
                      {match.name}
                      {match.path ? ` · ${match.path}` : ""}
                    </li>
                  ))}
                </ul>
                {installPreview.conflict.affected_paths.length > 0 && (
                  <ul>
                    {installPreview.conflict.affected_paths.map((path) => (
                      <li key={path}>
                        <code>{path}</code>
                      </li>
                    ))}
                  </ul>
                )}
                {!installPreview.conflict.replaceable && (
                  <p role="alert">{ui.installConflictCannotReplace}</p>
                )}
              </>
            )}
            <h3>{ui.skillBody}</h3>
            <div className="skill-install-body">
              <MarkdownText value={installPreview.body} />
            </div>
          </div>
        ) : (
          <form
            id="skill-install-form"
            onSubmit={(event) => void requestReview(event)}
          >
            {error && <p role="alert">{error}</p>}
            <label>
              {ui.installLink}
              <input
                type="url"
                required
                value={sourceUrl}
                onChange={(event) => setSourceUrl(event.target.value)}
                placeholder="https://github.com/owner/repository"
              />
            </label>
            <label>
              {ui.installTarget}
              <select
                value={
                  installTarget.kind === "system"
                    ? "system"
                    : installTarget.workspace_id
                }
                onChange={(event) => {
                  const selected = installOptions.find((item) =>
                    item.kind === "system"
                      ? event.target.value === "system"
                      : item.workspace_id === event.target.value,
                  );
                  if (selected) {
                    setInstallTarget(
                      selected.kind === "system"
                        ? { kind: "system" }
                        : {
                            kind: "workspace",
                            workspace_id: selected.workspace_id,
                          },
                    );
                  }
                }}
                disabled={installPending || installOptions.length === 0}
              >
                {installOptions.map((option) => (
                  <option
                    key={
                      option.kind === "system" ? "system" : option.workspace_id
                    }
                    value={
                      option.kind === "system" ? "system" : option.workspace_id
                    }
                  >
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
          </form>
        )}
      </ReviewDialog>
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
              replaceRoute({ name: "skills" });
              createButton.current?.focus();
              invalidateSkillViews();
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
  deleteAction,
  api,
  onCancel,
  onSaved,
  onProblem,
  relationshipAgents,
  relationshipAgentsError,
  skillRefsSupported,
  relationshipIntegrations,
  relationshipIntegrationsError,
}: {
  skill: Skill | null;
  deleteAction: React.ReactNode;
  api: ReturnType<typeof createApi>;
  onCancel: () => void;
  onSaved: (skill: Skill) => void;
  onProblem: (problem: Problem) => void;
  relationshipAgents: readonly components["schemas"]["Agent"][];
  relationshipAgentsError: boolean;
  skillRefsSupported: boolean;
  relationshipIntegrations: readonly components["schemas"]["Integration"][];
  relationshipIntegrationsError: boolean;
}) {
  const headingRef = useRef<HTMLHeadingElement>(null);
  const [name, setName] = useState(skill?.name ?? "");
  const [description, setDescription] = useState(skill?.description ?? "");
  const [body, setBody] = useState(skill?.body ?? "");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    const heading = headingRef.current;
    heading?.focus();
    heading?.scrollIntoView?.({ behavior: "smooth", block: "start" });
  }, []);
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
      <h2 ref={headingRef} tabIndex={-1}>
        {skill ? ui.editSkill : ui.createSkill}
      </h2>
      {skill && (
        <>
          {relationshipAgentsError ? (
            <p role="alert">{ui.relationshipLoadError(ui.skillAgents)}</p>
          ) : (
            <RelationshipList
              heading={ui.skillAgents}
              rows={relationshipAgents
                .filter((agent) =>
                  skillRefsSupported
                    ? agent.skill_refs?.includes(skill.skill_ref ?? "")
                    : agent.skill_ids?.includes(skill.id),
                )
                .map((agent) => ({
                  id: agent.id,
                  label: agent.name,
                  status: agent.archived ? ("archived" as const) : undefined,
                }))}
            />
          )}
          {relationshipIntegrationsError ? (
            <p role="alert">{ui.relationshipLoadError(ui.skillIntegrations)}</p>
          ) : (
            <RelationshipList
              heading={ui.skillIntegrations}
              rows={relationshipIntegrations
                .filter((integration) => integration.skill_id === skill.id)
                .map((integration) => ({
                  id: integration.id,
                  label: integration.name,
                  status:
                    integration.status === "credential_unavailable" ||
                    integration.status === "needs_api_key"
                      ? ("unavailable" as const)
                      : undefined,
                }))}
            />
          )}
        </>
      )}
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
        <FormActions
          optOut={
            <ActionButton
              icon={<X size={16} />}
              onClick={onCancel}
              disabled={pending}
            >
              {ui.cancel}
            </ActionButton>
          }
        >
          <ActionButton
            icon={<Save size={16} />}
            type="submit"
            variant="primary"
            disabled={pending}
          >
            {pending ? ui.saving : ui.save}
          </ActionButton>
          {deleteAction}
        </FormActions>
      </form>
    </section>
  );
}
