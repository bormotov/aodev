import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { text as ui } from "../../strings";
import {
  type ArtifactReview,
  artifactReviewFromEvent,
  artifactReviewFromResolution,
  type BoardEditReview,
  isArtifactApproval,
  isBoardEditApproval,
  isRelationApproval,
  parseArtifactPreview,
  parseBoardEditPreview,
  parseRelationPreview,
  type RelationReview,
  relationReviewFromEvent,
  relationReviewFromResolution,
  reviewFromEvent,
  reviewFromResolution,
  type ToolApprovalRequest,
} from "./boardEdits";
import type { Event } from "./turnReducer";

type Api = ReturnType<typeof createApi>;
type ToolApprovalAnswer = components["schemas"]["ToolApprovalAnswer"];

export interface ToolApprovalsController {
  pending: ToolApprovalRequest[];
  reviews: BoardEditReview[];
  relationReviews: RelationReview[];
  artifactReviews: ArtifactReview[];
  busy: Record<string, boolean>;
  errors: Record<string, string>;
  historyError: string;
  discover: () => Promise<void>;
  reconcile: () => Promise<void>;
  answer: (
    requestId: string,
    decision: ToolApprovalAnswer["decision"],
  ) => Promise<void>;
  onEvent: (event: Event) => void;
}

/**
 * Pending approval discovery plus durable board edit review reconciliation.
 *
 * Pending listings remain authoritative. Stream events and answer responses
 * update the same request IDs immediately, while terminal board reviews merge
 * from the dedicated history resource so reload restores each decision once.
 */
export function useToolApprovals({
  api,
  sessionId,
  enabled,
  boardEditEnabled,
}: {
  api: Api;
  sessionId: string;
  enabled: boolean;
  boardEditEnabled: boolean;
}): ToolApprovalsController {
  const cache = useQueryClient();
  const [pending, setPendingState] = useState<ToolApprovalRequest[]>([]);
  const [localReviews, setLocalReviews] = useState<
    Record<string, BoardEditReview>
  >({});
  const [localRelationReviews, setLocalRelationReviews] = useState<
    Record<string, RelationReview>
  >({});
  const [localArtifactReviews, setLocalArtifactReviews] = useState<
    Record<string, ArtifactReview>
  >({});
  const [history, setHistory] = useState<BoardEditReview[]>([]);
  const [busy, setBusy] = useState<Record<string, boolean>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [historyError, setHistoryError] = useState("");

  const pendingRef = useRef<ToolApprovalRequest[]>([]);
  const localReviewsRef = useRef<Map<string, BoardEditReview>>(new Map());
  const localRelationReviewsRef = useRef<Map<string, RelationReview>>(
    new Map(),
  );
  const localArtifactReviewsRef = useRef<Map<string, ArtifactReview>>(
    new Map(),
  );
  const historyRef = useRef<BoardEditReview[]>([]);
  const busyRef = useRef<Set<string>>(new Set());
  const closedRef = useRef<Set<string>>(new Set());
  const pendingSeq = useRef(0);
  const historySeq = useRef(0);

  const setPending = useCallback((items: ToolApprovalRequest[]) => {
    pendingRef.current = items;
    setPendingState(items);
  }, []);

  const setError = useCallback((requestId: string, message: string) => {
    setErrors((previous) => {
      if (!message && !(requestId in previous)) return previous;
      if (!message) {
        const next = { ...previous };
        delete next[requestId];
        return next;
      }
      return { ...previous, [requestId]: message };
    });
  }, []);

  const setBusyFor = useCallback((requestId: string, value: boolean) => {
    if (value) busyRef.current.add(requestId);
    else busyRef.current.delete(requestId);
    setBusy((previous) => {
      if (value) return { ...previous, [requestId]: true };
      const next = { ...previous };
      delete next[requestId];
      return next;
    });
  }, []);

  const closeRequest = useCallback(
    (requestId: string) => {
      closedRef.current.add(requestId);
      setError(requestId, "");
      setPending(pendingRef.current.filter((item) => item.id !== requestId));
    },
    [setError, setPending],
  );

  const rememberReview = useCallback(
    (review: BoardEditReview) => {
      closedRef.current.add(review.request_id);
      localReviewsRef.current.set(review.request_id, review);
      setLocalReviews((previous) => ({
        ...previous,
        [review.request_id]: review,
      }));
      setPending(
        pendingRef.current.filter((item) => item.id !== review.request_id),
      );
    },
    [setPending],
  );

  const rememberRelationReview = useCallback(
    (review: RelationReview) => {
      closedRef.current.add(review.request_id);
      localRelationReviewsRef.current.set(review.request_id, review);
      setLocalRelationReviews((previous) => ({
        ...previous,
        [review.request_id]: review,
      }));
      setPending(
        pendingRef.current.filter((item) => item.id !== review.request_id),
      );
    },
    [setPending],
  );

  const rememberArtifactReview = useCallback(
    (review: ArtifactReview) => {
      closedRef.current.add(review.request_id);
      localArtifactReviewsRef.current.set(review.request_id, review);
      setLocalArtifactReviews((previous) => ({
        ...previous,
        [review.request_id]: review,
      }));
      setPending(
        pendingRef.current.filter((item) => item.id !== review.request_id),
      );
    },
    [setPending],
  );

  const loadHistory = useCallback(async () => {
    if (!boardEditEnabled) return;
    const seq = ++historySeq.current;
    try {
      const all: BoardEditReview[] = [];
      let cursor: string | undefined;
      do {
        const result = await api.GET(
          "/sessions/{session_id}/board-edit-reviews",
          {
            params: {
              path: { session_id: sessionId },
              query: cursor ? { cursor } : {},
            },
          },
        );
        if (!result.data) throw new Error(ui.loadBoardEditHistoryError);
        all.push(...result.data.items);
        cursor = result.data.next_cursor || undefined;
      } while (cursor);
      if (seq !== historySeq.current) return;
      historyRef.current = all;
      setHistory(all);
      setHistoryError("");
      const terminalIds = new Set([
        ...all.map((item) => item.request_id),
        ...localReviewsRef.current.keys(),
        ...localRelationReviewsRef.current.keys(),
        ...localArtifactReviewsRef.current.keys(),
        ...closedRef.current,
      ]);
      setPending(
        pendingRef.current.filter((item) => !terminalIds.has(item.id)),
      );
    } catch {
      if (seq === historySeq.current) {
        setHistoryError(ui.loadBoardEditHistoryError);
      }
    }
  }, [api, boardEditEnabled, sessionId, setPending]);

  const discover = useCallback(async () => {
    if (!enabled) {
      setPending([]);
      return;
    }
    const seq = ++pendingSeq.current;
    try {
      const result = await api.GET(
        "/sessions/{session_id}/tool-approval-requests",
        { params: { path: { session_id: sessionId } } },
      );
      if (seq !== pendingSeq.current) return;
      if (!result.data) return;
      const items = result.data.items;
      const terminalIds = new Set([
        ...historyRef.current.map((item) => item.request_id),
        ...localReviewsRef.current.keys(),
        ...localRelationReviewsRef.current.keys(),
        ...localArtifactReviewsRef.current.keys(),
        ...closedRef.current,
      ]);
      const next = items.filter((item) => !terminalIds.has(item.id));
      const previous = pendingRef.current;
      const nextIds = new Set(next.map((item) => item.id));
      const disappeared = previous.some(
        (item) => !nextIds.has(item.id) && !closedRef.current.has(item.id),
      );
      setPending(next);
      if (disappeared && boardEditEnabled) void loadHistory();
    } catch {
      // Keep the current review visible; retry on the next signal.
    }
  }, [api, boardEditEnabled, enabled, loadHistory, sessionId, setPending]);

  const reconcile = useCallback(async () => {
    await Promise.all([discover(), loadHistory()]);
  }, [discover, loadHistory]);

  const answer = useCallback(
    async (requestId: string, decision: ToolApprovalAnswer["decision"]) => {
      const request = pendingRef.current.find((item) => item.id === requestId);
      if (!request || busyRef.current.has(requestId)) return;
      const edit = isBoardEditApproval(request);
      const relation = isRelationApproval(request);
      const artifact = isArtifactApproval(request);
      let body: ToolApprovalAnswer;
      if (artifact) {
        if (decision === "allow_in_session") {
          setError(requestId, ui.boardArtifactReusableUnavailable);
          return;
        }
        const preview = parseArtifactPreview(request.artifact_preview);
        if (!preview) {
          setError(requestId, ui.boardArtifactPreviewUnavailable);
          return;
        }
        body = { decision, preview_id: preview.preview_id };
      } else if (relation) {
        const preview = parseRelationPreview(request.relation_preview);
        if (decision === "allow_in_session") {
          setError(requestId, ui.boardEditReusableUnavailable);
          return;
        }
        if (!preview) {
          setError(requestId, ui.boardRelationPreviewUnavailable);
          return;
        }
        body = { decision, preview_id: preview.preview_id };
      } else if (edit) {
        const preview = parseBoardEditPreview(request.preview);
        if (decision === "allow_in_session") {
          setError(requestId, ui.boardEditReusableUnavailable);
          return;
        }
        if (decision === "allow_once") {
          if (!preview) {
            setError(requestId, ui.boardEditPreviewUnavailable);
            return;
          }
          body = { decision, preview_id: preview.preview_id };
        } else {
          body = { decision };
        }
      } else {
        body = { decision };
      }
      setBusyFor(requestId, true);
      setError(requestId, "");
      try {
        const result = await api.POST(
          "/sessions/{session_id}/tool-approvals/{request_id}/answer",
          {
            params: { path: { session_id: sessionId, request_id: requestId } },
            body,
          },
        );
        if (result.data) {
          closeRequest(requestId);
          if (edit) {
            const review = reviewFromResolution(request, result.data, decision);
            if (review) rememberReview(review);
            await loadHistory();
          } else if (relation) {
            const review = relationReviewFromResolution(
              request,
              result.data,
              decision,
            );
            if (review) rememberRelationReview(review);
          } else if (artifact) {
            const review = artifactReviewFromResolution(
              request,
              result.data,
              decision,
            );
            if (review) rememberArtifactReview(review);
          }
          void cache.invalidateQueries({
            queryKey: ["tool-approvals", sessionId],
          });
          void discover();
          return;
        }
        if (
          result.response?.status === 409 ||
          result.response?.status === 404
        ) {
          if (
            !edit &&
            result.response.status === 409 &&
            result.error?.code === "tool_approval_ineligible"
          ) {
            setError(
              requestId,
              result.error.detail || ui.toolApprovalSubmitFailed,
            );
            void discover();
            return;
          }
          closeRequest(requestId);
          if (edit) await loadHistory();
          void discover();
          setError(
            requestId,
            result.error?.detail || ui.toolApprovalAlreadyResolved,
          );
          return;
        }
        if (edit || relation || artifact) {
          // A lost or ambiguous response may still follow a committed decision.
          // Read pending and terminal state before presenting a retry.
          await Promise.all([discover(), ...(edit ? [loadHistory()] : [])]);
          if (
            localReviewsRef.current.has(requestId) ||
            localRelationReviewsRef.current.has(requestId) ||
            localArtifactReviewsRef.current.has(requestId) ||
            historyRef.current.some((review) => review.request_id === requestId)
          ) {
            return;
          }
        }
        setError(
          requestId,
          result.error?.detail ||
            (edit || relation || artifact
              ? ui.boardEditSubmitFailed
              : ui.toolApprovalSubmitFailed),
        );
      } catch {
        if (edit || relation || artifact) {
          await Promise.all([discover(), ...(edit ? [loadHistory()] : [])]);
          if (
            localReviewsRef.current.has(requestId) ||
            localRelationReviewsRef.current.has(requestId) ||
            localArtifactReviewsRef.current.has(requestId) ||
            historyRef.current.some((review) => review.request_id === requestId)
          ) {
            return;
          }
        }
        setError(
          requestId,
          edit || relation || artifact
            ? ui.boardEditSubmitFailed
            : ui.toolApprovalSubmitFailed,
        );
      } finally {
        setBusyFor(requestId, false);
      }
    },
    [
      api,
      cache,
      closeRequest,
      discover,
      loadHistory,
      rememberArtifactReview,
      rememberRelationReview,
      rememberReview,
      sessionId,
      setBusyFor,
      setError,
    ],
  );

  const onEvent = useCallback(
    (event: Event) => {
      if (!enabled) return;
      if (event.type === "tool_approval.requested" && event.approval_request) {
        const request = event.approval_request;
        if (
          (isBoardEditApproval(request) ||
            isRelationApproval(request) ||
            isArtifactApproval(request)) &&
          !closedRef.current.has(request.id) &&
          !localReviewsRef.current.has(request.id) &&
          !localRelationReviewsRef.current.has(request.id) &&
          !localArtifactReviewsRef.current.has(request.id) &&
          !historyRef.current.some(
            (review) => review.request_id === request.id,
          ) &&
          !pendingRef.current.some((item) => item.id === request.id)
        ) {
          setPending([...pendingRef.current, request]);
        }
        void discover();
        return;
      }
      if (event.type === "tool_approval.resolved" && event.approval_request) {
        const request = event.approval_request;
        if (isBoardEditApproval(request)) {
          closeRequest(request.id);
          const review = reviewFromEvent(event, request);
          if (review) rememberReview(review);
          void loadHistory();
        } else if (isRelationApproval(request)) {
          closeRequest(request.id);
          const review = relationReviewFromEvent(event, request);
          if (review) rememberRelationReview(review);
        } else if (isArtifactApproval(request)) {
          closeRequest(request.id);
          const review = artifactReviewFromEvent(event, request);
          if (review) rememberArtifactReview(review);
        }
        void discover();
      }
    },
    [
      closeRequest,
      discover,
      enabled,
      loadHistory,
      rememberArtifactReview,
      rememberRelationReview,
      rememberReview,
      setPending,
    ],
  );

  // biome-ignore lint/correctness/useExhaustiveDependencies: reset local state whenever the API client or session scope changes.
  useEffect(() => {
    pendingSeq.current += 1;
    historySeq.current += 1;
    pendingRef.current = [];
    localReviewsRef.current = new Map();
    localRelationReviewsRef.current = new Map();
    localArtifactReviewsRef.current = new Map();
    historyRef.current = [];
    busyRef.current = new Set();
    closedRef.current = new Set();
    setPendingState([]);
    setLocalReviews({});
    setLocalRelationReviews({});
    setLocalArtifactReviews({});
    setHistory([]);
    setBusy({});
    setErrors({});
    setHistoryError("");
  }, [api, sessionId]);

  useEffect(() => {
    void discover();
    if (boardEditEnabled) void loadHistory();
    return () => {
      pendingSeq.current += 1;
      historySeq.current += 1;
    };
  }, [boardEditEnabled, discover, loadHistory]);

  const reviews = useMemo(() => {
    const merged = new Map<string, BoardEditReview>();
    for (const review of Object.values(localReviews)) {
      merged.set(review.request_id, review);
    }
    for (const review of history) {
      merged.set(review.request_id, review);
    }
    return [...merged.values()];
  }, [history, localReviews]);

  const relationReviews = useMemo(() => {
    return [...Object.values(localRelationReviews)].sort((left, right) =>
      `${left.resolved_at}\u0000${left.request_id}`.localeCompare(
        `${right.resolved_at}\u0000${right.request_id}`,
      ),
    );
  }, [localRelationReviews]);

  const artifactReviews = useMemo(() => {
    return [...Object.values(localArtifactReviews)].sort((left, right) =>
      `${left.resolved_at}\u0000${left.request_id}`.localeCompare(
        `${right.resolved_at}\u0000${right.request_id}`,
      ),
    );
  }, [localArtifactReviews]);

  return {
    pending,
    reviews,
    relationReviews,
    artifactReviews,
    busy,
    errors,
    historyError,
    discover,
    reconcile,
    answer,
    onEvent,
  };
}
