import { useEffect, useMemo, useRef, useState } from "react";
import { createApi } from "../../api/client";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import { projectWorkspaceId, supportsOpenSpec } from "../projects/useProjects";
import {
  useOpenSpecArchive,
  useOpenSpecArtifact,
  useOpenSpecChange,
  useOpenSpecDelta,
  useOpenSpecState,
} from "./queries";

type Artifact = "proposal" | "specs" | "design" | "tasks";

export interface OpenSpecViewProps {
  connection: ConnectionInfo;
  onUnauthorized: () => void;
  workspaceId: string;
  projectId: string;
  changeName?: string;
  changeHref: (name: string) => string;
  openspecHref: string;
}

export function useOpenSpecView({
  connection,
  onUnauthorized,
  workspaceId,
  projectId,
  changeName,
  changeHref,
}: OpenSpecViewProps) {
  const api = useMemo(
    () => createApi(connection.baseUrl, connection.token, onUnauthorized),
    [connection, onUnauthorized],
  );
  const enabled =
    supportsOpenSpec(connection) &&
    projectWorkspaceId(connection) === workspaceId;
  const state = useOpenSpecState(
    api,
    connection.baseUrl,
    workspaceId,
    projectId,
    enabled,
  );
  const [archivedName, setArchivedName] = useState<string | null>(null);
  const [artifact, setArtifact] = useState<Artifact>("proposal");
  const [capability, setCapability] = useState<string | null>(null);
  const [announcement, setAnnouncement] = useState("");

  const previousChangeName = useRef(changeName);
  useEffect(() => {
    if (previousChangeName.current === changeName) return;
    previousChangeName.current = changeName;
    setArchivedName(null);
  }, [changeName]);

  const change = useOpenSpecChange(
    api,
    connection.baseUrl,
    workspaceId,
    projectId,
    changeName,
    false,
    enabled,
  );
  const archive = useOpenSpecArchive(
    api,
    connection.baseUrl,
    workspaceId,
    projectId,
    enabled,
  );
  const archived = useOpenSpecChange(
    api,
    connection.baseUrl,
    workspaceId,
    projectId,
    archivedName ?? undefined,
    true,
    enabled && archivedName !== null,
  );
  const selectedChange = archivedName ? archived : change;
  const detail = selectedChange.data;
  const selectedCapability = detail
    ? capability !== null && detail.delta_capabilities.includes(capability)
      ? capability
      : (detail.delta_capabilities[0] ?? null)
    : null;
  useEffect(() => {
    if (detail && selectedCapability !== capability)
      setCapability(selectedCapability);
  }, [detail, selectedCapability, capability]);
  const isArchived = archivedName !== null;
  const selectedArtifact: "proposal" | "design" | "tasks" | undefined =
    artifact === "specs" ? undefined : artifact;
  const selectedEntry = detail?.artifacts.find(
    (entry) => entry.id === selectedArtifact,
  );
  const artifactPresent =
    selectedArtifact === undefined ? true : selectedEntry?.present === true;
  const artifactText = useOpenSpecArtifact(
    api,
    connection.baseUrl,
    workspaceId,
    projectId,
    detail?.name,
    selectedArtifact,
    isArchived,
    enabled && !!detail && selectedArtifact !== undefined && artifactPresent,
  );
  const deltaEnabled =
    enabled &&
    !!detail &&
    artifact === "specs" &&
    !detail.skip_specs &&
    selectedCapability !== null &&
    detail.delta_capabilities.includes(selectedCapability);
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

  const refresh = () => {
    void state.refetch();
    if (changeName) void change.refetch();
    if (archivedName) void archived.refetch();
    if (detail && selectedArtifact && artifactPresent)
      void artifactText.refetch();
    if (detail && deltaEnabled) void delta.refetch();
    void archive.refetch();
  };

  const copyLink = async (name: string) => {
    try {
      const base = window.location.href.split("#")[0];
      await navigator.clipboard.writeText(`${base}${changeHref(name)}`);
      setAnnouncement(ui.openspecLinkCopied);
    } catch {
      /* Clipboard access is optional; the link stays visible in the address. */
    }
  };

  return {
    enabled,
    state,
    archive,
    change,
    archived,
    selectedChange,
    hasSelection: Boolean(changeName || archivedName),
    changeName,
    archivedName,
    isArchived,
    setArchivedName,
    artifact,
    setArtifact,
    capability: selectedCapability,
    setCapability,
    artifactText,
    delta,
    refresh,
    copyLink,
    announcement,
  };
}

export type OpenSpecView = ReturnType<typeof useOpenSpecView>;
