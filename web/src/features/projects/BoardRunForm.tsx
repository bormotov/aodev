import { useInfiniteQuery } from "@tanstack/react-query";
import { X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { ApiError, type createApi } from "../../api/client";
import type { components } from "../../api/schema";
import {
  ActionButton,
  FormActions,
  InlineActions,
} from "../../components/actions";
import { MaterialSymbol } from "../../components/MaterialSymbol";
import { Button } from "../../components/ui";
import { text as ui } from "../../strings";

import { useBoardResults } from "./useProjectBoard";

type Api = ReturnType<typeof createApi>;
type RunInput = components["schemas"]["ProjectBoardCardRunCreate"];
export type InitialBoardRunMember = components["schemas"]["SessionParticipant"];
type Member = {
  key: string;
  agent_id: string;
  display_name?: string;
  session_role_ids?: string[];
};

function foldName(value: string): string {
  return value
    .trim()
    .toLowerCase()
    .replaceAll("ß", "ss")
    .replaceAll("ς", "σ")
    .replaceAll("ſ", "s");
}

function validName(value: string): boolean {
  const name = value.trim();
  const folded = foldName(name);
  return (
    /^[\p{L}\p{Nd}][\p{L}\p{Nd}\p{M}_-]{0,63}$/u.test(name) &&
    folded !== "user" &&
    folded !== "all"
  );
}

export function BoardRunForm({
  api,
  initialMembers = [],
  baseUrl,
  workspaceId,
  sessionRoles,
  blocked,
  description,
  taskType,
  pending,
  resultScope,
  onCancel,
  onRun,
}: {
  api: Api;
  initialMembers?: readonly InitialBoardRunMember[];
  baseUrl: string;
  workspaceId: string;
  sessionRoles: boolean;
  blocked: boolean;
  description: string | null;
  taskType: components["schemas"]["ProjectBoardTaskType"];
  pending: boolean;
  resultScope?: { workspaceId: string; projectId: string };
  onCancel: () => void;
  onRun: (body: RunInput) => void;
}) {
  const agents = useInfiniteQuery({
    queryKey: ["board-run-agents", baseUrl, workspaceId],
    initialPageParam: "",
    queryFn: async ({ pageParam, signal }) => {
      const result = await api.GET("/agents", {
        params: {
          query: { limit: 100, ...(pageParam ? { cursor: pageParam } : {}) },
        },
        signal,
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
    getNextPageParam: (page) => page.next_cursor || undefined,
  });
  const active = useMemo(
    () =>
      (agents.data?.pages.flatMap((page) => page.items) ?? []).filter(
        (item) =>
          !item.archived &&
          (!item.workspace_id || item.workspace_id === workspaceId),
      ),
    [agents.data, workspaceId],
  );
  const roles = useInfiniteQuery({
    queryKey: ["board-run-roles", baseUrl, workspaceId],
    enabled: sessionRoles,
    initialPageParam: "",
    queryFn: async ({ pageParam, signal }) => {
      const result = await api.GET("/roles", {
        params: {
          query: { limit: 100, ...(pageParam ? { cursor: pageParam } : {}) },
        },
        signal,
      });
      if (!result.data)
        throw new ApiError(result.response.status, result.error);
      return result.data;
    },
    getNextPageParam: (page) => page.next_cursor || undefined,
  });
  useEffect(() => {
    if (agents.hasNextPage && !agents.isFetching && !agents.isError)
      void agents.fetchNextPage({ cancelRefetch: false });
  }, [agents]);
  useEffect(() => {
    if (
      sessionRoles &&
      roles.hasNextPage &&
      !roles.isFetching &&
      !roles.isError
    )
      void roles.fetchNextPage({ cancelRefetch: false });
  }, [roles, sessionRoles]);
  const activeRoles = (
    roles.data?.pages.flatMap((page) => page.items) ?? []
  ).filter((role) => !role.archived);
  const [members, setMembers] = useState<Member[]>(() =>
    initialMembers.flatMap((item) =>
      item.kind === "agent" && item.agent_id
        ? [
            {
              key: item.id,
              agent_id: item.agent_id,
              display_name: item.display_name,
              session_role_ids: sessionRoles
                ? item.session_role_ids
                : undefined,
            },
          ]
        : [],
    ),
  );
  const [holderKey, setHolderKey] = useState<string | null>(
    () =>
      initialMembers.find((item) => item.kind === "agent" && item.agent_id)
        ?.id ?? null,
  );
  const ideas = taskType === "ideas";
  const review = taskType === "review";
  const debate = taskType === "debate";
  const needsRoundLimit = review || debate;
  const [limit, setLimit] = useState("3");
  const [rounds, setRounds] = useState("3");
  const [inputResultId, setInputResultId] = useState("");
  const results = useBoardResults(
    api,
    resultScope?.workspaceId ?? "",
    resultScope?.projectId ?? "",
    !!resultScope,
  );
  const limitNumber = Number(limit);
  const roundsNumber = Number(rounds);
  const holderIndex = members.findIndex((member) => member.key === holderKey);
  const inputAvailable =
    !inputResultId ||
    Boolean(results.data?.items.some((item) => item.id === inputResultId));
  const attempts = useRef(new Map<string, string>());
  const memberName = (member: Member, index: number) =>
    member.display_name ??
    active.find((agent) => agent.id === member.agent_id)?.name ??
    `Member ${index + 1}`;
  const valid =
    !agents.isError &&
    !agents.hasNextPage &&
    members.length >= (ideas || review || debate ? 2 : 1) &&
    (!ideas ||
      (Number.isInteger(limitNumber) &&
        limitNumber >= 1 &&
        limitNumber <= 10)) &&
    (!review || holderIndex >= 0) &&
    (!needsRoundLimit ||
      (Number.isInteger(roundsNumber) &&
        roundsNumber >= 1 &&
        roundsNumber <= 10)) &&
    inputAvailable &&
    members.length <= 4 &&
    members.every((member) => {
      const agent = active.find((item) => item.id === member.agent_id);
      return (
        agent &&
        (!member.session_role_ids?.length ||
          (!roles.isError &&
            !roles.hasNextPage &&
            member.session_role_ids.every((id) =>
              activeRoles.some((role) => role.id === id),
            ))) &&
        (members.length === 1 || validName(member.display_name ?? agent.name))
      );
    }) &&
    new Set(
      members.map((member) => {
        const name =
          member.display_name ??
          active.find((agent) => agent.id === member.agent_id)?.name ??
          "";
        return foldName(name);
      }),
    ).size === members.length;
  const launch = () => {
    if (!valid || pending || blocked || !description?.trim()) return;
    const payload: Omit<RunInput, "launch_id"> = {
      task_type: taskType,
      ...(resultScope && inputResultId
        ? { input_result_id: inputResultId }
        : {}),
      ...(members.length === 1
        ? {
            agent_id: members[0].agent_id,
            ...(members[0].session_role_ids?.length
              ? { session_role_ids: members[0].session_role_ids }
              : {}),
          }
        : {
            ...(ideas ? { max_proposals: limitNumber } : {}),
            ...(review ? { holder_index: holderIndex } : {}),
            ...(needsRoundLimit ? { max_rounds: roundsNumber } : {}),
            agent_participants: members.map((member, index) => ({
              agent_id: member.agent_id,
              display_name: memberName(member, index).trim(),
              ...(member.session_role_ids?.length
                ? { session_role_ids: member.session_role_ids }
                : {}),
            })),
          }),
    };
    const key = JSON.stringify(payload);
    let id = attempts.current.get(key);
    if (!id) {
      id = Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) =>
        byte.toString(16).padStart(2, "0"),
      ).join("");
      attempts.current.set(key, id);
    }
    onRun({ ...payload, launch_id: id });
  };
  return (
    <section className="board-form board-run-form" aria-label={ui.boardRun}>
      {!description?.trim() && (
        <output>{ui.boardRunDescriptionRequired}</output>
      )}
      {agents.isLoading || (agents.hasNextPage && !agents.isError) ? (
        <p>{ui.loadingAgents}</p>
      ) : agents.isError ? (
        <div role="alert">
          {ui.agentLoadError}{" "}
          <Button
            size="sm"
            onClick={() =>
              void (agents.isFetchNextPageError
                ? agents.fetchNextPage()
                : agents.refetch())
            }
          >
            {ui.retry}
          </Button>
        </div>
      ) : (
        <>
          {members.map((member, index) => (
            <div className="board-run-member" key={member.key}>
              <label>
                {ui.agent}
                <select
                  value={member.agent_id}
                  disabled={pending}
                  onChange={(event) =>
                    setMembers((current) =>
                      current.map((item, position) =>
                        position === index
                          ? {
                              ...item,
                              agent_id: event.target.value,
                            }
                          : item,
                      ),
                    )
                  }
                >
                  {!active.some((agent) => agent.id === member.agent_id) && (
                    <option value={member.agent_id} disabled>
                      {member.display_name ?? member.agent_id} (
                      {ui.boardAgentUnavailable})
                    </option>
                  )}
                  {active.map((agent) => (
                    <option key={agent.id} value={agent.id}>
                      {agent.name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                {ui.agentName}
                <input
                  value={memberName(member, index)}
                  disabled={pending}
                  onChange={(event) =>
                    setMembers((current) =>
                      current.map((item, position) =>
                        position === index
                          ? { ...item, display_name: event.target.value }
                          : item,
                      ),
                    )
                  }
                />
              </label>
              {sessionRoles && (
                <details className="board-run-member-roles">
                  <summary>{ui.roles}</summary>
                  {roles.isPending && <output>{ui.loadingRoles}</output>}
                  {roles.isError && (
                    <div role="alert">
                      {ui.rolesLoadError}{" "}
                      <Button
                        size="sm"
                        onClick={() =>
                          void (roles.isFetchNextPageError
                            ? roles.fetchNextPage()
                            : roles.refetch())
                        }
                      >
                        {ui.retry}
                      </Button>
                    </div>
                  )}
                  {!roles.isPending &&
                    !roles.isError &&
                    [
                      ...activeRoles.map((role) => ({
                        id: role.id,
                        name: role.name,
                      })),
                      ...(member.session_role_ids ?? [])
                        .filter(
                          (id) => !activeRoles.some((role) => role.id === id),
                        )
                        .map((id) => ({
                          id,
                          name: `${id} (${ui.boardAgentUnavailable})`,
                        })),
                    ].map((role) => (
                      <label key={role.id}>
                        <input
                          type="checkbox"
                          disabled={pending}
                          checked={
                            member.session_role_ids?.includes(role.id) ?? false
                          }
                          onChange={(event) => {
                            const roleIds = member.session_role_ids ?? [];
                            const next = event.target.checked
                              ? [...roleIds, role.id]
                              : roleIds.filter((id) => id !== role.id);
                            setMembers((current) =>
                              current.map((item) =>
                                item.key === member.key
                                  ? { ...item, session_role_ids: next }
                                  : item,
                              ),
                            );
                          }}
                        />
                        {role.name}
                      </label>
                    ))}
                </details>
              )}
              <InlineActions>
                <Button
                  size="sm"
                  disabled={
                    pending ||
                    (initialMembers.length > 0 && members.length <= 1)
                  }
                  onClick={() => {
                    setMembers((current) =>
                      current.filter((_, position) => position !== index),
                    );
                    if (member.key === holderKey) setHolderKey(null);
                  }}
                >
                  {ui.removeBoardRunAgent}
                </Button>
              </InlineActions>
            </div>
          ))}
          <InlineActions>
            <Button
              size="sm"
              disabled={pending || members.length >= 4 || active.length === 0}
              onClick={() => {
                const agent = active[0];
                if (agent)
                  setMembers((current) => [
                    ...current,
                    {
                      agent_id: agent.id,
                      key: crypto.randomUUID(),
                      display_name: undefined,
                    },
                  ]);
              }}
            >
              {ui.addBoardRunAgent}
            </Button>
          </InlineActions>
          {review && (
            <label>
              {ui.reviewHolder}
              <select
                value={holderKey ?? ""}
                disabled={pending}
                onChange={(event) => setHolderKey(event.target.value || null)}
              >
                <option value="">{ui.reviewSelectHolder}</option>
                {members.map((member, index) => (
                  <option key={member.key} value={member.key}>
                    {memberName(member, index)}
                  </option>
                ))}
              </select>
            </label>
          )}
          {needsRoundLimit && (
            <label>
              {review ? ui.reviewRoundLimit : ui.debateRoundLimit}
              <input
                type="number"
                min={1}
                max={10}
                step={1}
                value={rounds}
                disabled={pending}
                onChange={(event) => setRounds(event.target.value)}
              />
            </label>
          )}
          {ideas && (
            <label>
              {ui.ideasProposalLimit}
              <input
                type="number"
                min={1}
                max={10}
                step={1}
                value={limit}
                disabled={pending}
                onChange={(event) => setLimit(event.target.value)}
              />
            </label>
          )}
          {resultScope && (
            <label>
              {ui.ideasAttachment}
              <select
                value={inputResultId}
                disabled={pending}
                onChange={(event) => setInputResultId(event.target.value)}
              >
                <option value="">{ui.ideasNoAttachment}</option>
                {!inputAvailable && (
                  <option value={inputResultId}>
                    {ui.ideasResultUnavailable}
                  </option>
                )}
                {results.data?.items.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.title ?? item.launch_id} ·{" "}
                    {new Date(item.created_at).toLocaleString()}
                  </option>
                ))}
              </select>
              {results.isError && <output>{ui.ideasResultUnavailable}</output>}
            </label>
          )}
        </>
      )}
      <FormActions
        optOut={
          <ActionButton
            icon={<X size={16} />}
            disabled={pending}
            onClick={onCancel}
            data-dialog-cancel
          >
            {ui.cancel}
          </ActionButton>
        }
      >
        <ActionButton
          icon={<MaterialSymbol name="play_arrow" size={16} />}
          variant="primary"
          disabled={pending || blocked || !valid || !description?.trim()}
          onClick={launch}
        >
          {ui.boardRun}
        </ActionButton>
      </FormActions>
    </section>
  );
}
