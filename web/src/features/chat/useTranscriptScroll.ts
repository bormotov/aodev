import {
  type RefObject,
  useEffectEvent,
  useLayoutEffect,
  useRef,
  useState,
} from "react";

function scrollLimit(pane: HTMLElement) {
  return Math.max(0, pane.scrollHeight - pane.clientHeight);
}

function isAtBottom(pane: HTMLElement) {
  return scrollLimit(pane) - pane.scrollTop <= 1;
}

export function useTranscriptScroll(
  contentRef: RefObject<HTMLDivElement | null>,
  transcriptRef: RefObject<HTMLDivElement | null>,
  available: boolean,
  onPause: () => void,
  onResume: (pane: HTMLDivElement) => void,
) {
  const [following, setFollowing] = useState(true);
  const [dividerVisited, setDividerVisited] = useState(false);
  const followingRef = useRef(true);
  const lastPosition = useRef<{ top: number; limit: number } | null>(null);

  function resume(pane: HTMLDivElement) {
    followingRef.current = true;
    setFollowing(true);
    setDividerVisited(false);
    onResume(pane);
  }

  function rememberPosition(pane: HTMLDivElement) {
    lastPosition.current = { top: pane.scrollTop, limit: scrollLimit(pane) };
    return lastPosition.current;
  }

  function readPosition(pane: HTMLDivElement) {
    const previous = lastPosition.current;
    const { top, limit } = rememberPosition(pane);
    if (!previous) return;

    const bottom = isAtBottom(pane);
    if (followingRef.current && top < previous.top && !bottom) {
      onPause();
      followingRef.current = false;
      setFollowing(false);
    } else if (
      !followingRef.current &&
      bottom &&
      top > previous.top &&
      limit === previous.limit
    ) {
      resume(pane);
    }
  }

  function jumpToLatest(divider: HTMLElement | null) {
    const pane = contentRef.current;
    if (!pane || followingRef.current) return;
    if (dividerVisited || !divider) {
      pane.scrollTo({ top: scrollLimit(pane), behavior: "instant" });
    } else {
      const dividerOffset =
        divider.getBoundingClientRect().top -
        pane.getBoundingClientRect().top -
        pane.clientTop;
      pane.scrollTo({
        top: Math.min(scrollLimit(pane), pane.scrollTop + dividerOffset),
        behavior: "instant",
      });
    }
    rememberPosition(pane);
    if (isAtBottom(pane)) resume(pane);
    else setDividerVisited(true);
  }

  const scrollWithKeyboard = useEffectEvent(
    (pane: HTMLDivElement, event: KeyboardEvent) => {
      if (
        event.target !== pane ||
        event.defaultPrevented ||
        event.altKey ||
        event.ctrlKey ||
        event.metaKey ||
        (event.shiftKey && event.key !== " ")
      )
        return;
      const page = pane.clientHeight * 0.875;
      const positions: Partial<Record<string, number>> = {
        ArrowUp: pane.scrollTop - 40,
        ArrowDown: pane.scrollTop + 40,
        PageUp: pane.scrollTop - page,
        PageDown: pane.scrollTop + page,
        Home: 0,
        End: scrollLimit(pane),
        " ": pane.scrollTop + (event.shiftKey ? -page : page),
      };
      const top = positions[event.key];
      if (typeof top !== "number") return;
      // A native animated key scroll can continue after an explicit jump and
      // move the reader away from the bottom again.
      event.preventDefault();
      pane.scrollTo({ top, behavior: "instant" });
      readPosition(pane);
    },
  );

  const onPaneScroll = useEffectEvent((pane: HTMLDivElement) => {
    readPosition(pane);
  });

  const followLayout = useEffectEvent(() => {
    const pane = contentRef.current;
    if (!pane) return;
    // Input can move the pane before its scroll event is delivered. Check the
    // position before following an update delivered in the same frame.
    readPosition(pane);
    if (followingRef.current) {
      pane.scrollTop = scrollLimit(pane);
      rememberPosition(pane);
    }
  });

  useLayoutEffect(() => {
    followLayout();
  });

  useLayoutEffect(() => {
    const pane = contentRef.current;
    const transcript = transcriptRef.current;
    if (!available || !pane || !transcript) return;
    const onScroll = () => onPaneScroll(pane);
    const onKeyDown = (event: KeyboardEvent) => scrollWithKeyboard(pane, event);
    pane.addEventListener("scroll", onScroll);
    pane.addEventListener("keydown", onKeyDown);
    const observer =
      typeof ResizeObserver !== "undefined"
        ? new ResizeObserver(() => followLayout())
        : undefined;
    observer?.observe(pane);
    observer?.observe(transcript);
    return () => {
      pane.removeEventListener("scroll", onScroll);
      pane.removeEventListener("keydown", onKeyDown);
      observer?.disconnect();
    };
  }, [available, contentRef, transcriptRef]);

  return {
    following,
    jumpToLatest,
    dividerVisited,
  };
}
