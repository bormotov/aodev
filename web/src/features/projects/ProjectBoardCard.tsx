import {
  type ReactNode,
  type Ref,
  useEffect,
  useId,
  useRef,
  useState,
} from "react";
import type { createApi } from "../../api/client";
import type { OpenSpecSelection } from "../../app/routes";
import { MaterialSymbol } from "../../components/MaterialSymbol";
import { Menu } from "../../components/overlays";
import { IconButton } from "../../components/ui";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import { BoardArtifactsSection } from "./BoardArtifacts";
import { type CardAction, useBoardCardLink } from "./BoardCardContent";
import { BoardBlockerStrip, BoardLinksSection } from "./BoardRelations";
import { BoardSessionPreview, boardSessionPreview } from "./BoardSessionLinks";
import { BoardTaker } from "./BoardTaker";
import { BoardResultsSection, BoardWorkStatus } from "./BoardWork";
import {
  type BoardCard,
  type BoardSnapshot,
  type BoardTaskType,
  boardActions,
  boardCapabilities,
  boardCardStalled,
  boardEligibleWorkers,
  boardIsBlocked,
  boardTypeSymbols,
} from "./boardPresentation";

export function ProjectBoardCard({
  api,
  connection,
  card,
  columnRole,
  workspaceId,
  projectId,
  transitions,
  columns = [],
  types,
  pending,
  move,
  onFinish,
  changeType,
  cardRef,
  href,
  cardHref,
  openspecHref,
  selected,
  extraActions,
  summaries,
  linkedSessions = false,
  renderHistory,
  renderLinkedSessions,
}: {
  api: ReturnType<typeof createApi>;
  connection: ConnectionInfo;
  card: BoardCard;
  columnRole: string;
  workspaceId: string;
  projectId: string;
  transitions: BoardSnapshot["transitions"];
  columns?: BoardSnapshot["columns"];
  types: readonly BoardTaskType[];
  pending: boolean;
  move: (id: string, action: CardAction) => void;
  onFinish?: (card: BoardCard, opener: HTMLButtonElement) => void;
  changeType?: (id: string, type: BoardTaskType) => void;
  cardRef?: Ref<HTMLElement>;
  href: string;
  cardHref: (id: string) => string;
  openspecHref?: (selection: OpenSpecSelection) => string;
  selected: boolean;
  extraActions?: ReactNode;
  summaries: boolean;
  linkedSessions?: boolean;
  renderHistory?: () => ReactNode;
  renderLinkedSessions?: () => ReactNode;
}) {
  const type = card.task_type ?? "task";
  const typeIcon = Object.hasOwn(boardTypeSymbols, type)
    ? boardTypeSymbols[type]
    : undefined;
  const options = boardCapabilities(connection.capabilities);
  const blocked = options.relations && boardIsBlocked(card);
  const actions: CardAction[] = options.taskResultHistory
    ? [
        "take",
        ...(boardEligibleWorkers(card).length > 0 ? (["finish"] as const) : []),
      ]
    : transitions
        .filter(
          ({ source_column_id, action }) =>
            source_column_id === card.column_id &&
            Object.hasOwn(boardActions, action),
        )
        .map(({ action }) => action);
  const { copy, feedback } = useBoardCardLink(href);
  const paragraph = useRef<HTMLParagraphElement>(null);
  const descriptionId = useId();
  const [expanded, setExpanded] = useState(false);
  const [clipped, setClipped] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [linkedOpen, setLinkedOpen] = useState(false);
  const historyId = useId();
  const linkedId = useId();
  const showDescriptionToggle = !!card.description && (clipped || expanded);
  const sessionPreview = boardSessionPreview(card, linkedSessions);
  const showSessionPreviews =
    sessionPreview.show && (sessionPreview.linked || summaries);
  const hasHistory =
    !!renderHistory && (!summaries || card.session_count !== 0);
  const hasLinkedSessions =
    !!renderLinkedSessions && sessionPreview.linked && showSessionPreviews;
  const toggleHistory = () => setHistoryOpen((value) => !value);
  const toggleLinked = () => setLinkedOpen((value) => !value);
  useEffect(() => {
    const text = paragraph.current;
    if (!card.description || !text || expanded) return;
    const measure = () => setClipped(text.scrollHeight > text.clientHeight + 1);
    measure();
    const observer =
      typeof ResizeObserver === "undefined"
        ? undefined
        : new ResizeObserver(measure);
    observer?.observe(text);
    return () => observer?.disconnect();
  }, [card.description, expanded]);
  return (
    <article
      className="board-card project-board-card"
      data-selected={selected || undefined}
      aria-label={card.title}
      tabIndex={-1}
      ref={cardRef}
    >
      <div className="project-board-card-heading">
        {typeIcon && (
          <span
            className="project-board-card-type"
            title={ui.boardTaskType(type)}
          >
            <MaterialSymbol name={typeIcon} />
            <span className="sr-only">{ui.boardTaskType(type)}</span>
          </span>
        )}
        <h3>{card.title}</h3>
        <div className="project-board-card-actions">
          {actions.map((action) => (
            <IconButton
              key={action}
              label={boardActions[action].label}
              variant={action === "finish" ? "primary" : "ghost"}
              disabled={
                pending ||
                (action === "take" && blocked) ||
                (action === "finish" && options.taskResultHistory && !onFinish)
              }
              onClick={(event) => {
                if (action === "finish" && options.taskResultHistory) {
                  onFinish?.(card, event.currentTarget);
                  return;
                }
                move(card.id, action);
              }}
            >
              <MaterialSymbol name={boardActions[action].icon} />
            </IconButton>
          ))}
          {extraActions}
          <Menu.Root>
            <Menu.Trigger asChild>
              <IconButton label={`${ui.moreActions} ${card.title}`}>
                <MaterialSymbol name="more_horiz" />
              </IconButton>
            </Menu.Trigger>
            <Menu.Content>
              <Menu.Item onSelect={() => void copy()}>
                <MaterialSymbol name="content_copy" /> {ui.copyBoardCardLink}
              </Menu.Item>
              {hasLinkedSessions && (
                <Menu.Item onSelect={toggleLinked}>
                  <MaterialSymbol name="description" />{" "}
                  {linkedOpen ? ui.hideLinkedSessions : ui.linkedSessions}
                </Menu.Item>
              )}
              {hasHistory && (
                <Menu.Item onSelect={toggleHistory}>
                  <MaterialSymbol name="description" />{" "}
                  {historyOpen ? ui.hideBoardRunHistory : ui.boardRunHistory}
                </Menu.Item>
              )}
              {changeType && (
                <Menu.Sub>
                  <Menu.SubTrigger disabled={pending}>
                    <MaterialSymbol name="edit" /> {ui.boardChangeType}
                  </Menu.SubTrigger>
                  <Menu.SubContent>
                    <Menu.RadioGroup
                      value={type}
                      onValueChange={(value) =>
                        changeType(card.id, value as BoardTaskType)
                      }
                    >
                      {types.map((option) => (
                        <Menu.RadioItem
                          key={option}
                          value={option}
                          disabled={type === option}
                        >
                          <MaterialSymbol name={boardTypeSymbols[option]} />{" "}
                          {ui.boardTaskType(option)}
                        </Menu.RadioItem>
                      ))}
                    </Menu.RadioGroup>
                  </Menu.SubContent>
                </Menu.Sub>
              )}
            </Menu.Content>
          </Menu.Root>
        </div>
      </div>
      {options.relations && (
        <BoardBlockerStrip card={card} cardHref={cardHref} />
      )}
      {card.description && (
        <p
          id={descriptionId}
          ref={paragraph}
          className={`board-card-description project-board-card-description${expanded ? " is-expanded" : ""}`}
        >
          {card.description}
        </p>
      )}
      {showDescriptionToggle && (
        <IconButton
          className="project-board-description-toggle"
          variant="secondary"
          label={
            expanded ? ui.collapseBoardDescription : ui.expandBoardDescription
          }
          aria-controls={descriptionId}
          aria-expanded={expanded}
          onClick={() => setExpanded((value) => !value)}
        >
          <MaterialSymbol name={expanded ? "expand_less" : "expand_more"} />
        </IconButton>
      )}
      {feedback}
      {options.taskResultHistory && (
        <BoardWorkStatus
          workers={card.active_workers}
          stalled={boardCardStalled(card, columnRole)}
        />
      )}
      {options.taskResultHistory && (
        <BoardResultsSection
          api={api}
          baseUrl={connection.baseUrl}
          workspaceId={workspaceId}
          projectId={projectId}
          card={card}
          cardHref={cardHref}
          openspecHref={openspecHref}
        />
      )}
      {options.relations && (
        <BoardLinksSection card={card} columns={columns} cardHref={cardHref} />
      )}
      {options.artifacts && (
        <BoardArtifactsSection
          artifacts={card.input_artifacts}
          openspecHref={openspecHref}
        />
      )}
      {hasLinkedSessions && (
        <section
          id={linkedId}
          aria-label={ui.linkedSessions}
          hidden={!linkedOpen}
        >
          {linkedOpen && renderLinkedSessions?.()}
        </section>
      )}
      {hasHistory && (
        <section
          id={historyId}
          aria-label={ui.boardRunHistory}
          hidden={!historyOpen}
        >
          {historyOpen && renderHistory?.()}
        </section>
      )}
      {(card.taker || showSessionPreviews) && (
        <div className="project-board-card-footer">
          {card.taker && (
            <BoardTaker
              taker={card.taker}
              api={api}
              connection={connection}
              historical={options.taskResultHistory}
            />
          )}
          {showSessionPreviews && (
            <BoardSessionPreview
              previews={sessionPreview.previews}
              count={sessionPreview.count}
              linked={sessionPreview.linked}
              expanded={sessionPreview.linked ? linkedOpen : historyOpen}
              controls={sessionPreview.linked ? linkedId : historyId}
              toggle={sessionPreview.linked ? toggleLinked : toggleHistory}
            />
          )}
        </div>
      )}
    </article>
  );
}
