import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import type { createApi } from "../../api/client";
import { text as ui } from "../../strings";
import type { Event } from "./turnReducer";
import type { AnswerInput, QuestionDraft, UserInputRequest } from "./userInput";

type Api = ReturnType<typeof createApi>;

const NO_DRAFTS: Record<string, QuestionDraft> = {};

export interface UserInputController {
  /** The pending request whose controls are open, or `null`. */
  pendingRequest: UserInputRequest | null;
  /** Drafts of the pending request, keyed by question id. */
  drafts: Record<string, QuestionDraft>;
  setDraft: (questionId: string, draft: QuestionDraft) => void;
  busy: boolean;
  error: string;
  loadError: string;
  announcement: string;
  discover: () => Promise<void>;
  submit: (request: UserInputRequest, answers: AnswerInput[]) => Promise<void>;
  dismiss: (request: UserInputRequest) => Promise<void>;
  /** Reconcile one turn event: refresh on request, close on resolution. */
  onEvent: (event: Event) => void;
}

/**
 * Capability-gated discovery and resolution of structured input requests.
 *
 * Discovery is the authoritative source of the open controls: repeat
 * responses keep their drafts because drafts are keyed by request id, stale
 * responses are ignored through a refresh sequence, and a confirmed
 * resolution keeps its own request closed even if a late response
 * describes it again. The turn event stream only signals when to refresh.
 */
export function useUserInput({
  api,
  sessionId,
  enabled,
  turnId,
}: {
  api: Api;
  sessionId: string;
  enabled: boolean;
  turnId: string;
}): UserInputController {
  const cache = useQueryClient();
  const [pendingState, setPendingState] = useState<UserInputRequest | null>(
    null,
  );
  const [drafts, setDrafts] = useState<
    Record<string, Record<string, QuestionDraft>>
  >({});
  const [busyState, setBusyState] = useState(false);
  const [error, setError] = useState("");
  const [loadError, setLoadError] = useState("");
  const [announcement, setAnnouncement] = useState("");

  const pendingRef = useRef<UserInputRequest | null>(null);
  const busyRef = useRef(false);
  const closedRef = useRef<Set<string>>(new Set());
  const refreshSeq = useRef(0);
  const scopeRef = useRef(sessionId);
  const enabledRef = useRef(enabled);
  enabledRef.current = enabled;

  const setPending = useCallback((next: UserInputRequest | null) => {
    if (pendingRef.current?.id !== next?.id) setError("");
    pendingRef.current = next;
    setPendingState(next);
  }, []);
  const setBusy = useCallback((value: boolean) => {
    busyRef.current = value;
    setBusyState(value);
  }, []);
  const close = useCallback(
    (requestId: string) => {
      closedRef.current.add(requestId);
      if (pendingRef.current?.id === requestId) setPending(null);
    },
    [setPending],
  );
  const invalidate = useCallback(
    (keys: string[][]): Promise<unknown> =>
      Promise.all(
        keys.map((queryKey) => cache.invalidateQueries({ queryKey })),
      ),
    [cache],
  );
  const refreshAfterResolution = useCallback(
    () =>
      invalidate([
        ["messages", sessionId],
        ["session", sessionId],
        ["sessions"],
      ]),
    [invalidate, sessionId],
  );

  const discover = useCallback(async () => {
    if (!enabledRef.current) return;
    const seq = ++refreshSeq.current;
    try {
      const result = await api.GET("/sessions/{session_id}/user-input", {
        params: { path: { session_id: sessionId } },
      });
      if (seq !== refreshSeq.current || scopeRef.current !== sessionId) return;
      if (!result.data) {
        setLoadError(ui.questionLoadFailed);
        return;
      }
      const item = result.data.items[0] ?? null;
      if (item && closedRef.current.has(item.id)) return;
      setLoadError("");
      setPending(item);
    } catch {
      if (seq === refreshSeq.current) setLoadError(ui.questionLoadFailed);
    }
  }, [api, sessionId, setPending]);

  const setDraft = useCallback((questionId: string, draft: QuestionDraft) => {
    const requestId = pendingRef.current?.id;
    if (!requestId) return;
    setDrafts((previous) => ({
      ...previous,
      [requestId]: { ...previous[requestId], [questionId]: draft },
    }));
  }, []);

  const submit = useCallback(
    async (request: UserInputRequest, answers: AnswerInput[]) => {
      if (busyRef.current || closedRef.current.has(request.id)) return;
      setBusy(true);
      setError("");
      try {
        const result = await api.POST(
          "/sessions/{session_id}/user-input/{request_id}/answer",
          {
            params: {
              path: { session_id: sessionId, request_id: request.id },
            },
            body: { answers },
          },
        );
        if (closedRef.current.has(request.id)) return;
        if (result.data) {
          close(request.id);
          setAnnouncement(ui.questionAnswerSent);
          await refreshAfterResolution();
        } else if (
          result.response.status === 409 ||
          result.response.status === 404
        ) {
          // The request was resolved or cancelled elsewhere: reconcile with
          // the confirmed state instead of presenting the answer as accepted.
          close(request.id);
          setError(ui.questionAlreadyResolved);
          await refreshAfterResolution();
        } else {
          setError(result.error?.detail || ui.questionSubmitFailed);
        }
      } catch {
        setError(ui.questionSubmitFailed);
      } finally {
        setBusy(false);
      }
    },
    [api, close, refreshAfterResolution, sessionId, setBusy],
  );

  const dismiss = useCallback(
    async (request: UserInputRequest) => {
      if (busyRef.current || closedRef.current.has(request.id)) return;
      setBusy(true);
      setError("");
      try {
        const result = await api.POST(
          "/sessions/{session_id}/user-input/{request_id}/dismiss",
          {
            params: {
              path: { session_id: sessionId, request_id: request.id },
            },
          },
        );
        if (closedRef.current.has(request.id)) return;
        if (result.data) {
          close(request.id);
          setAnnouncement(ui.questionDismissedSent);
          await refreshAfterResolution();
        } else if (
          result.response.status === 409 ||
          result.response.status === 404
        ) {
          close(request.id);
          setError(ui.questionAlreadyResolved);
          await refreshAfterResolution();
        } else {
          setError(result.error?.detail || ui.questionDismissFailed);
        }
      } catch {
        setError(ui.questionDismissFailed);
      } finally {
        setBusy(false);
      }
    },
    [api, close, refreshAfterResolution, sessionId, setBusy],
  );

  const onEvent = useCallback(
    (event: Event) => {
      if (!enabledRef.current) return;
      if (event.type === "user_input.requested") {
        // The event signals a refresh; the pending response is authoritative.
        void discover();
        void invalidate([["session", sessionId], ["sessions"]]);
        return;
      }
      if (event.type === "user_input.resolved" && event.request) {
        close(event.request.id);
        setAnnouncement(
          event.outcome === "dismissed"
            ? ui.questionDismissedSent
            : ui.questionAnswerSent,
        );
        void refreshAfterResolution();
        return;
      }
      if (
        event.type === "turn.finished" ||
        event.type === "turn.failed" ||
        event.type === "turn.cancelled"
      ) {
        if (pendingRef.current) {
          closedRef.current.add(pendingRef.current.id);
          setPending(null);
        }
      }
    },
    [
      close,
      discover,
      invalidate,
      refreshAfterResolution,
      sessionId,
      setPending,
    ],
  );

  // Reset per-session state and supersede in-flight responses first, so the
  // discovery below starts from a clean sequence for the new session.
  useEffect(() => {
    scopeRef.current = sessionId;
    setPending(null);
    closedRef.current = new Set();
    setDrafts({});
    setError("");
    setLoadError("");
    return () => {
      refreshSeq.current += 1;
    };
  }, [sessionId, setPending]);

  // Discover a wait whenever this chat attaches to an active turn.
  useEffect(() => {
    if (enabled && turnId) void discover();
  }, [enabled, turnId, discover]);

  const pendingDrafts = (pendingState && drafts[pendingState.id]) || NO_DRAFTS;
  return {
    pendingRequest: pendingState,
    drafts: pendingDrafts,
    setDraft,
    busy: busyState,
    error,
    loadError,
    announcement,
    discover,
    submit,
    dismiss,
    onEvent,
  };
}
