import { useEffect, useMemo, useRef, useState } from "react";
import { ApiError, createApi } from "../../api/client";
import type { components } from "../../api/schema";
import type { OpenSpecArtifact, OpenSpecSelection } from "../../app/routes";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import { useBoardOpenSpecTasks } from "../projects/useProjectBoard";
import {
  projectWorkspaceId,
  supportsOpenSpec,
  supportsOpenSpecArtifactReferences,
  supportsProjectBoard,
} from "../projects/useProjects";
import {
  useOpenSpecArchive,
  useOpenSpecArtifact,
  useOpenSpecChange,
  useOpenSpecDelta,
  useOpenSpecReference,
  useOpenSpecState,
} from "./queries";

type Section = components["schemas"]["OpenSpecSection"];

export interface OpenSpecViewProps {
  connection: ConnectionInfo;
  onUnauthorized: () => void;
  workspaceId: string;
  projectId: string;
  changeName?: string;
  archived?: boolean;
  artifact?: OpenSpecArtifact;
  capability?: string;
  section?: string;
  changeHref: (name: string) => string;
  selectionHref?: (selection: OpenSpecSelection | null) => string;
  openspecHref: string;
  cardHref?: (cardId: string) => string;
}

export interface OpenSpecSectionIssue {
  kind: "missing" | "ambiguous";
  problem?: components["schemas"]["Problem"];
  candidates?: Section[];
}

export function useOpenSpecView(props: OpenSpecViewProps) {
  const { connection, onUnauthorized, workspaceId, projectId, changeName } =
    props;
  const api = useMemo(
    () => createApi(connection.baseUrl, connection.token, onUnauthorized),
    [connection, onUnauthorized],
  );
  const enabled =
    supportsOpenSpec(connection) &&
    projectWorkspaceId(connection) === workspaceId;
  const references = enabled && supportsOpenSpecArtifactReferences(connection);
  const selectionHref =
    props.selectionHref ??
    ((selection: OpenSpecSelection | null) =>
      selection ? props.changeHref(selection.changeName) : props.openspecHref);

  const routeSelection: OpenSpecSelection | null = changeName
    ? {
        changeName,
        ...(props.archived ? { archived: true } : {}),
        ...(props.artifact ? { artifact: props.artifact } : {}),
        ...(props.capability ? { capability: props.capability } : {}),
        ...(props.section ? { section: props.section } : {}),
      }
    : null;

  const state = useOpenSpecState(
    api,
    connection.baseUrl,
    workspaceId,
    projectId,
    enabled,
  );
  const archive = useOpenSpecArchive(
    api,
    connection.baseUrl,
    workspaceId,
    projectId,
    enabled,
  );
  const resolution = useOpenSpecReference(
    api,
    connection.baseUrl,
    workspaceId,
    projectId,
    routeSelection,
    references && routeSelection !== null,
  );
  const resolutionProblem =
    resolution.error instanceof ApiError ? resolution.error.problem : undefined;
  const resolutionCode = resolutionProblem
    ? String(resolutionProblem.code)
    : undefined;

  const [localArchivedName, setLocalArchivedName] = useState<string | null>(
    null,
  );
  const [localArtifact, setLocalArtifact] =
    useState<OpenSpecArtifact>("proposal");
  const [localCapability, setLocalCapability] = useState<string | null>(null);
  const [announcement, setAnnouncement] = useState("");

  const previousChangeName = useRef(changeName);
  useEffect(() => {
    if (previousChangeName.current === changeName) return;
    previousChangeName.current = changeName;
    setLocalArchivedName(null);
  }, [changeName]);

  const sectionProblemOnResolve =
    references &&
    routeSelection?.section !== undefined &&
    (resolutionCode === "openspec_section_not_found" ||
      (resolutionCode === "openspec_reference_ambiguous" &&
        !!resolutionProblem?.section_candidates?.length));
  const documentProblem =
    references && resolutionCode === "openspec_file_not_found"
      ? resolutionProblem
      : undefined;
  const artifactRecoverable =
    references && (documentProblem !== undefined || sectionProblemOnResolve);
  const detailEnabled =
    enabled &&
    (!references || resolution.data !== undefined || artifactRecoverable);
  const referenceError =
    references && resolution.isError && !artifactRecoverable
      ? resolution.error
      : null;
  const referenceProblem =
    referenceError instanceof ApiError
      ? referenceError.problem
      : resolutionProblem;

  const targetArchived = references
    ? (resolution.data?.reference.archived ?? props.archived === true)
    : localArchivedName !== null;
  const canonicalChangeName = references
    ? (resolution.data?.reference.change ?? changeName)
    : targetArchived
      ? (localArchivedName ?? undefined)
      : changeName;

  const target = canonicalChangeName
    ? { changeName: canonicalChangeName, archived: targetArchived }
    : null;
  const linkedTasksEnabled =
    enabled &&
    supportsProjectBoard(connection) &&
    connection.capabilities.includes("task-artifact-references") &&
    !!props.cardHref &&
    target !== null;
  const linkedTasks = useBoardOpenSpecTasks(
    api,
    connection.baseUrl,
    workspaceId,
    projectId,
    target?.changeName ?? "",
    target?.archived ?? false,
    linkedTasksEnabled,
  );

  const change = useOpenSpecChange(
    api,
    connection.baseUrl,
    workspaceId,
    projectId,
    !targetArchived && detailEnabled ? canonicalChangeName : undefined,
    false,
    detailEnabled && !targetArchived,
  );
  const archived = useOpenSpecChange(
    api,
    connection.baseUrl,
    workspaceId,
    projectId,
    targetArchived && detailEnabled ? canonicalChangeName : undefined,
    true,
    detailEnabled && targetArchived,
  );
  const selectedChange = targetArchived ? archived : change;
  const detail = selectedChange.data;

  const isArchived = targetArchived;
  const archivedName = targetArchived ? (canonicalChangeName ?? null) : null;
  const hasSelection = references
    ? routeSelection !== null
    : Boolean(changeName || localArchivedName);

  const artifact: OpenSpecArtifact = references
    ? (props.artifact ?? "proposal")
    : localArtifact;
  const selectedArtifact: Exclude<OpenSpecArtifact, "specs"> | undefined =
    artifact === "specs" ? undefined : artifact;
  const selectedEntry = detail?.artifacts.find(
    (entry) => entry.id === selectedArtifact,
  );
  const artifactPresent =
    selectedArtifact === undefined ? true : selectedEntry?.present === true;
  const explicitArtifactUnavailable =
    references &&
    props.artifact !== undefined &&
    props.artifact !== "specs" &&
    detail !== undefined &&
    !artifactPresent;

  const artifactText = useOpenSpecArtifact(
    api,
    connection.baseUrl,
    workspaceId,
    projectId,
    detail?.name,
    selectedArtifact,
    isArchived,
    enabled &&
      detail !== undefined &&
      selectedArtifact !== undefined &&
      artifactPresent &&
      documentProblem === undefined,
  );

  const selectedCapability = (() => {
    if (!detail) return null;
    if (references) {
      if (props.capability) return props.capability;
      return detail.delta_capabilities[0] ?? null;
    }
    return localCapability !== null &&
      detail.delta_capabilities.includes(localCapability)
      ? localCapability
      : (detail.delta_capabilities[0] ?? null);
  })();
  useEffect(() => {
    if (!references && detail && selectedCapability !== localCapability)
      setLocalCapability(selectedCapability);
  }, [references, detail, selectedCapability, localCapability]);

  const explicitCapabilityUnavailable =
    references &&
    !!props.capability &&
    detail !== undefined &&
    !detail.delta_capabilities.includes(props.capability);
  const deltaEnabled =
    enabled &&
    detail !== undefined &&
    artifact === "specs" &&
    !detail.skip_specs &&
    selectedCapability !== null &&
    detail.delta_capabilities.includes(selectedCapability) &&
    documentProblem === undefined;

  const delta = useOpenSpecDelta(
    api,
    connection.baseUrl,
    workspaceId,
    projectId,
    detail?.name,
    selectedCapability ?? undefined,
    isArchived,
    deltaEnabled,
  );

  const routeSection = references ? props.section : undefined;
  const sections =
    artifact === "tasks" ? (artifactText.data?.sections ?? []) : [];
  let sectionIssue: OpenSpecSectionIssue | null = null;
  if (references && routeSection && artifact === "tasks") {
    if (resolutionCode === "openspec_section_not_found") {
      sectionIssue = { kind: "missing", problem: resolutionProblem };
    } else if (
      resolutionCode === "openspec_reference_ambiguous" &&
      resolutionProblem?.section_candidates?.length
    ) {
      sectionIssue = {
        kind: "ambiguous",
        problem: resolutionProblem,
        candidates: resolutionProblem.section_candidates,
      };
    } else if (resolution.data && artifactText.data) {
      const matching = (artifactText.data.sections ?? []).filter(
        (entry) => entry.key === routeSection,
      );
      if (matching.length === 0) sectionIssue = { kind: "missing" };
      else if (matching.length > 1)
        sectionIssue = { kind: "ambiguous", candidates: matching };
    }
  }
  const activeSection =
    references && routeSection && artifact === "tasks" && !sectionIssue
      ? (sections.find((entry) => entry.key === routeSection) ??
        resolution.data?.section)
      : undefined;

  const refresh = () => {
    void state.refetch();
    void archive.refetch();
    if (references && routeSelection) void resolution.refetch();
    if (detail !== undefined) void selectedChange.refetch();
    if (
      detail &&
      selectedArtifact &&
      artifactPresent &&
      documentProblem === undefined
    )
      void artifactText.refetch();
    if (detail && deltaEnabled) void delta.refetch();
    if (linkedTasksEnabled) void linkedTasks.refetch();
  };

  const navigate = (selection: OpenSpecSelection | null) => {
    const href = selectionHref(selection);
    if (window.location.hash === href) return;
    window.location.hash = href;
  };

  const openChange = (name: string, archiveEntry = false) => {
    if (references) {
      navigate(
        archiveEntry
          ? { changeName: name, archived: true }
          : { changeName: name },
      );
    } else if (archiveEntry) {
      setLocalArchivedName(name);
    } else {
      setLocalArchivedName(null);
    }
  };

  const setArchivedName = (name: string | null) => {
    if (references)
      navigate(name ? { changeName: name, archived: true } : null);
    else setLocalArchivedName(name);
  };

  const setArtifact = (next: OpenSpecArtifact) => {
    if (references && routeSelection) {
      const selection: OpenSpecSelection = {
        changeName: routeSelection.changeName,
        ...(routeSelection.archived ? { archived: true } : {}),
        artifact: next,
      };
      navigate(selection);
    } else {
      setLocalArtifact(next);
    }
  };

  const setCapability = (name: string) => {
    if (references && routeSelection) {
      const selection: OpenSpecSelection = {
        changeName: routeSelection.changeName,
        ...(routeSelection.archived ? { archived: true } : {}),
        artifact: "specs",
        capability: name,
      };
      navigate(selection);
    } else {
      setLocalCapability(name);
    }
  };

  const selectSection = (key: string) => {
    if (references && routeSelection) {
      const selection: OpenSpecSelection = {
        changeName: routeSelection.changeName,
        ...(routeSelection.archived ? { archived: true } : {}),
        artifact: "tasks",
        section: key,
      };
      navigate(selection);
    }
  };

  const copyLink = async (name?: string) => {
    try {
      const base = window.location.href.split("#")[0];
      const href = references
        ? routeSelection
          ? selectionHref(routeSelection)
          : props.openspecHref
        : props.changeHref(name ?? changeName ?? "");
      await navigator.clipboard.writeText(`${base}${href}`);
      setAnnouncement(ui.openspecLinkCopied);
    } catch {
      /* Clipboard access is optional; the link stays visible in the address. */
    }
  };

  return {
    enabled,
    references,
    state,
    archive,
    resolution,
    resolutionProblem,
    referenceError,
    referenceProblem,
    documentProblem,
    change,
    archived,
    selectedChange,
    hasSelection,
    changeName: targetArchived ? undefined : canonicalChangeName,
    archivedName,
    isArchived,
    target,
    linkedTasks,
    linkedTasksEnabled,
    cardHref: props.cardHref,
    openChange,
    setArchivedName,
    artifact,
    setArtifact,
    capability: selectedCapability,
    setCapability,
    selectSection,
    section: routeSection,
    sections,
    activeSection,
    sectionIssue,
    explicitArtifactUnavailable,
    explicitCapabilityUnavailable,
    artifactText,
    delta,
    refresh,
    copyLink,
    announcement,
    selectionHref,
  };
}

export type OpenSpecView = ReturnType<typeof useOpenSpecView>;
