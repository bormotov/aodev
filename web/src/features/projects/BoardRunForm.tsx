import { useInfiniteQuery } from "@tanstack/react-query";
import { Play, X } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { ApiError, type createApi } from "../../api/client";
import type { components } from "../../api/schema";
import {
  ActionButton,
  FormActions,
  InlineActions,
} from "../../components/actions";
import { Button } from "../../components/ui";
import { text as ui } from "../../strings";

import { useBoardResults } from "./useProjectBoard";

type Api = ReturnType<typeof createApi>;
type Session = components["schemas"]["Session"];
type Member = {
  key: string;
  agent_id: string;
  display_name?: string;
  session_role_ids?: string[];
};

function validName(value: string): boolean {
  const name = value.trim();
  const folded = name
    .toLocaleLowerCase()
    .replaceAll("ß", "ss")
    .replaceAll("ς", "σ")
    .replaceAll("ſ", "s");
  return (
    /^[\p{L}\p{Nd}][\p{L}\p{Nd}\p{M}_-]{0,63}$/u.test(name) &&
    folded !== "user" &&
    folded !== "all"
  );
}

export function BoardRunForm({
  api,
  session,
  description,
  taskType,
  pending,
  resultScope,
  onCancel,
  onRun,
}: {
  api: Api;
  session: Session;
  description: string | null;
  taskType: components["schemas"]["ProjectBoardTaskType"];
  pending: boolean;
  resultScope?: { workspaceId: string; projectId: string };
  onCancel: () => void;
  onRun: (body: components["schemas"]["ProjectBoardCardRunCreate"]) => void;
}) {
  const agents = useInfiniteQuery({
    queryKey: ["board-run-agents", session.id],
    initialPageParam: "",
    queryFn: async ({ pageParam }) => {
      const result = await api.GET("/agents", {
        params: {
          query: { limit: 100, ...(pageParam ? { cursor: pageParam } : {}) },
        },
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
        (item) => !item.archived,
      ),
    [agents.data],
  );
  const [members, setMembers] = useState<Member[]>(() =>
    session.session_participants.flatMap((item) =>
      item.kind === "agent" && item.agent_id
        ? [
            {
              key: item.id,
              agent_id: item.agent_id,
              display_name: item.display_name,
              session_role_ids: item.session_role_ids,
            },
          ]
        : [],
    ),
  );
  const [holderKey, setHolderKey] = useState<string | null>(
    () =>
      session.session_participants.find(
        (item) => item.kind === "agent" && item.agent_id,
      )?.id ?? null,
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
  const attempt = useRef<{ key: string; id: string } | null>(null);
  const memberName = (member: Member, index: number) =>
    member.display_name ??
    active.find((agent) => agent.id === member.agent_id)?.name ??
    `Member ${index + 1}`;
  const valid =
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
        (members.length === 1 || validName(member.display_name ?? agent.name))
      );
    }) &&
    new Set(
      members.map((member) => {
        const name =
          member.display_name ??
          active.find((agent) => agent.id === member.agent_id)?.name ??
          "";
        return name.trim().toLocaleLowerCase();
      }),
    ).size === members.length;
  const launch = () => {
    if (!valid || pending || !description?.trim()) return;
    const key = JSON.stringify([
      taskType,
      members,
      ideas ? limitNumber : null,
      review ? holderIndex : null,
      needsRoundLimit ? roundsNumber : null,
      inputResultId,
    ]);
    if (attempt.current?.key !== key) {
      attempt.current = {
        key,
        id: Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) =>
          byte.toString(16).padStart(2, "0"),
        ).join(""),
      };
    }
    const id = attempt.current.id;
    const attachment =
      resultScope && inputResultId ? { input_result_id: inputResultId } : {};

    onRun(
      members.length === 1
        ? {
            launch_id: id,
            task_type: taskType,
            ...attachment,
            agent_id: members[0].agent_id,
            ...(members[0].session_role_ids?.length
              ? { session_role_ids: members[0].session_role_ids }
              : {}),
          }
        : {
            launch_id: id,
            task_type: taskType,
            ...attachment,
            ...(ideas ? { max_proposals: limitNumber } : {}),
            ...(review ? { holder_index: holderIndex } : {}),
            ...(needsRoundLimit ? { max_rounds: roundsNumber } : {}),
            agent_participants: members.map((member, index) => ({
              agent_id: member.agent_id,
              display_name:
                member.display_name ??
                active.find((agent) => agent.id === member.agent_id)?.name ??
                `Member ${index + 1}`,
              ...(member.session_role_ids?.length
                ? { session_role_ids: member.session_role_ids }
                : {}),
            })),
          },
    );
  };
  return (
    <section className="board-form board-run-form" aria-label={ui.boardRun}>
      {!description?.trim() && (
        <output>{ui.boardRunDescriptionRequired}</output>
      )}
      {agents.isLoading ? (
        <p>{ui.loadingAgents}</p>
      ) : agents.isError ? (
        <p role="alert">{ui.agentLoadError}</p>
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
              <InlineActions>
                <Button
                  size="sm"
                  disabled={pending || members.length <= 1}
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
          <FormActions
            optOut={
              <ActionButton
                icon={<X size={16} />}
                disabled={pending}
                onClick={onCancel}
              >
                {ui.cancel}
              </ActionButton>
            }
          >
            <ActionButton
              icon={<Play size={16} />}
              variant="primary"
              disabled={pending || !valid || !description?.trim()}
              onClick={launch}
            >
              {ui.boardRun}
            </ActionButton>
          </FormActions>
        </>
      )}
    </section>
  );
}
