"""SQLite session storage for the single-host MVP."""

from __future__ import annotations

import asyncio
import fcntl
import hashlib
import json
import os
import sqlite3
from collections.abc import (
    AsyncIterator,
    Callable,
    Collection,
    Iterable,
    Iterator,
    Mapping,
    Sequence,
)
from contextlib import asynccontextmanager, contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import asdict, replace
from datetime import UTC, datetime
from itertools import groupby
from pathlib import Path
from typing import Any, cast

import aiosqlite
from aodev_core.agent_roles import (
    AgentRole,
    AgentRoleReference,
    AgentRoleSettings,
    AgentSettingValues,
    RoleId,
    SettingOrder,
)
from aodev_core.authors import (
    HUMAN_KIND,
    agent_author,
    builtin_tool_author,
    local_human_author,
    unknown_author,
)
from aodev_core.board_artifacts import (
    ArtifactBatch,
    ArtifactInput,
    ArtifactMove,
    ArtifactReconciliation,
    BoardArtifact,
    BoardWorkArtifact,
    PreparedArtifact,
    duplicate_artifact,
    require_prepared_artifacts,
)
from aodev_core.board_edits import (
    BoardEditChange,
    BoardEditField,
    BoardEditOutcome,
    BoardEditPreview,
    BoardEditReceipt,
    BoardEditResolution,
    BoardEditReview,
    StaleBoardEdit,
    validate_board_edit_decision,
)
from aodev_core.board_relations import (
    BoardDependencyBlocked,
    BoardDependencyCycle,
    BoardRelation,
    BoardRelationGraph,
    BoardWorkRelation,
    CardReference,
    RelationAddition,
    RelationApprovalResolution,
    RelationChange,
    RelationDirection,
    RelationInput,
    RelationKind,
    RelationOutcome,
    RelationResolution,
    RelationReview,
    snapshot_relations,
    validate_relation,
    validate_relation_decision,
)
from aodev_core.board_result_summary import scenario_result_summary
from aodev_core.board_results import (
    BoardCollectionPreview,
    BoardResult,
    BoardResultPreview,
    BoardResultSource,
    BoardWorkFinishReceipt,
    BoardWorkResultPage,
)
from aodev_core.catalog_order import name_id_page
from aodev_core.change_plans import (
    ChangePlanApproval,
    ChangePlanDetail,
    ChangePlanEvent,
    ChangePlanMetadata,
    ChangePlanStatus,
    ConfigurationSnapshot,
    DirectoryIdentity,
    PendingChangePlan,
    PlanItemState,
    PlanJournalEntry,
    RegisteredWorkspace,
)
from aodev_core.command_history import (
    CommandEvent,
    CommandInvocation,
    CommandResult,
    CommandSessionEvent,
    SessionFeedEvent,
    command_status,
)
from aodev_core.debate import (
    DebateAssignment,
    DebateContinuation,
    DebateProgress,
    advance_debate,
    debate_assignments,
    debate_stop_reason,
    settle_debate_batch,
)
from aodev_core.delegation import (
    AssignmentDisposition,
    AssignmentOutcome,
    AssignmentStatus,
    DelegatedAssignment,
    DelegationExecutor,
    DelegationSettings,
)
from aodev_core.domain import (
    Agent,
    AgentConfig,
    AssistantMessage,
    Author,
    BackendErrorHistoryEntry,
    CommandDisplay,
    DeferredSystemInput,
    MemorySaveActivity,
    Message,
    Page,
    ParticipantState,
    Project,
    Session,
    SessionAgentMemberConfig,
    SessionCompaction,
    SessionLineage,
    SessionParticipant,
    SessionSummary,
    Skill,
    SkillFile,
    SkillMetadata,
    SkillProvenance,
    SystemMessage,
    TextPart,
    ToolApproval,
    ToolCall,
    ToolMessage,
    Turn,
    TurnExecution,
    Usage,
    UserMessage,
)
from aodev_core.error_reporting import report_server_error
from aodev_core.errors import (
    AgentArchived,
    AgentConflict,
    AgentNameConflict,
    AgentNotFound,
    AmbiguousSessionId,
    ParticipantReferenceError,
    ProjectConflict,
    ProjectInUse,
    ProjectNameConflict,
    ProjectNotFound,
    RoleArchived,
    RoleInUse,
    RoleNameConflict,
    RoleNotFound,
    SessionBranchError,
    SessionBusy,
    SessionConflict,
    SessionNotFound,
    SkillConflict,
    SkillNameConflict,
    SkillNotFound,
    StorageError,
    ToolApprovalDecisionConflict,
    ToolArgumentError,
)
from aodev_core.integrations import IntegrationSettings
from aodev_core.kanban import (
    DEFAULT_COLUMNS,
    BoardAction,
    BoardAssignment,
    BoardCard,
    BoardCardNotFound,
    BoardColumn,
    BoardColumnNotFound,
    BoardCreationConflict,
    BoardDebateConflict,
    BoardDebateContinuation,
    BoardDebateNotFound,
    BoardDebateTurn,
    BoardRequestedSkill,
    BoardResultNotFound,
    BoardReviewCommentConflict,
    BoardReviewCommentNotFound,
    BoardReviewTurn,
    BoardRunAdmission,
    BoardRunConflict,
    BoardRunHistoryRef,
    BoardRunLaunch,
    BoardRunSkillResolver,
    BoardRunSkillUnavailable,
    BoardSessionLaunch,
    BoardSessionState,
    BoardTaker,
    BoardTaskType,
    BoardTaskTypeConflict,
    BoardUnavailable,
    BoardWork,
    BoardWorker,
    BoardWorkerConflict,
    BoardWorkerMember,
    BoardWorkerOrigin,
    BoardWorkOutcome,
    BoardWorkRequestConflict,
    BoardWorkSnapshot,
    BoardWorkStartReceipt,
    ColumnRole,
    ProjectBoard,
    board_agent_membership,
    board_destination,
    board_run_opening_message,
    board_take_assignment,
)
from aodev_core.mentions import mention_eligible
from aodev_core.openspec import OpenSpecSessionEvent
from aodev_core.protocols import Clock, IdGenerator, ResolveLegacySettings, ResolveSkillAttachments
from aodev_core.review import (
    ReviewDecision,
    ReviewMember,
    ReviewOutcome,
    ReviewProgress,
    ReviewReply,
    ReviewThread,
    ReviewValidationError,
    build_review_result,
    require_review_submission,
    validate_review_comments,
    validate_review_decisions,
    validate_review_revision,
)
from aodev_core.runtime import SystemClock, Uuid4IdGenerator
from aodev_core.scenario_runs import ScenarioPhase, ScenarioProgress, ScenarioStatus
from aodev_core.session_panel import BoardSessionEvent, SessionPanel
from aodev_core.skill_refs import SkillAttachment, SkillRef, managed_skill_paths
from aodev_core.task_session_links import (
    CardAddress,
    LinkedTaskState,
    TaskChatAdmission,
    TaskChatProjectMismatch,
    TaskChatReceipt,
    TaskChatRequest,
    TaskChatRequestConflict,
    TaskLinkEvent,
    TaskLinkOrigin,
    TaskLinkSource,
    TaskSessionLink,
    task_chat_text,
    validate_task_chat_admission,
)
from aodev_core.tool_approvals import (
    ToolApprovalRequest,
    ToolApprovalRequestStatus,
    settle_artifact_decision,
    validate_artifact_decision,
)
from aodev_core.user_input import (
    ChoiceMode,
    OptionAnswer,
    QuestionOption,
    TextAnswer,
    UserInputAnswer,
    UserInputCheckpoint,
    UserInputOutcome,
    UserInputPhase,
    UserInputRequest,
    UserInputResolutionRecord,
    UserQuestion,
    parse_user_input_submission,
    render_user_input_answer,
    render_user_input_declined,
)
from loguru import logger

from aodev_store.backend_error_history import (
    decode_failure_cursor,
    encode_failure_cursor,
    failure_key,
    history_entry,
    legacy_failure_timestamp,
)
from aodev_store.board_artifacts import (
    encode_artifact,
    encode_artifact_preview,
    read_artifact,
    read_artifact_preview,
    requested_artifacts,
)
from aodev_store.board_relations import (
    StoredRelationReview,
    make_review,
    new_relation,
    read_relation_review,
)
from aodev_store.board_work import (
    read_card,
    read_result,
    read_work,
    read_work_artifacts,
    read_worker,
    worker_roster,
)
from aodev_store.debate_codec import decode_debate_progress, encode_debate_result
from aodev_store.mcp import McpRecord, McpRecordInUse, McpRecordNotFound, McpRevisionConflict
from aodev_store.message_codec import (
    author_to_json,
    bind_turn_input,
    generation_to_json,
    link_interrupted_message,
    parts_to_json,
    row_to_message,
    stored_message,
)

AGENT_SCHEMA_VERSION = 6
CHANGE_PLAN_LIFECYCLE_SCHEMA_VERSION = 19
COMMAND_HISTORY_SCHEMA_VERSION = 20
COMPACTION_SCHEMA_VERSION = 21
COMMAND_INVOCATION_SCHEMA_VERSION = 22
COMMAND_DISPLAY_SCHEMA_VERSION = 23
COMPLETION_DIAGNOSTIC_SCHEMA_VERSION = 24
KANBAN_SCHEMA_VERSION = 25
SESSION_PANEL_SCHEMA_VERSION = 26
OPENSPEC_SCHEMA_VERSION = 27
BRANCH_SCHEMA_VERSION = 28
DELEGATION_SCHEMA_VERSION = 29
BACKEND_ERROR_HISTORY_SCHEMA_VERSION = 30
AGENT_ROLE_SCHEMA_VERSION = 31
PROPOSAL_PERMISSION_SCHEMA_VERSION = 32
CONFIGURATION_OUTCOMES_SCHEMA_VERSION = 33
MEMORY_PERMISSIONS_SCHEMA_VERSION = 34
MCP_SCHEMA_VERSION = 35
SESSION_ROLES_SCHEMA_VERSION = 36
SESSION_PARTICIPANTS_SCHEMA_VERSION = 37
TURN_PARTICIPANT_STATE_SCHEMA_VERSION = 38
TOOL_APPROVAL_SCHEMA_VERSION = 39
GROUP_MEMBERSHIP_SCHEMA_VERSION = 40
GROUP_TURN_QUEUE_SCHEMA_VERSION = 41
DEFERRED_SYSTEM_INPUT_SCHEMA_VERSION = 42
GROUP_MENTIONS_SCHEMA_VERSION = 43
PROJECT_BOARD_RUNS_SCHEMA_VERSION = 44
SCENARIO_RUNS_SCHEMA_VERSION = 45
MCP_CALL_TIMEOUT_SCHEMA_VERSION = 46
REVIEW_SCHEMA_VERSION = 47
DEBATE_SCHEMA_VERSION = 48
BOARD_EDIT_SCHEMA_VERSION = 49
TASK_SESSION_LINK_SCHEMA_VERSION = 50
BOARD_RESULT_SCHEMA_VERSION = 51
BOARD_WORK_SCHEMA_VERSION = 52
BOARD_RELATIONS_SCHEMA_VERSION = 53
BOARD_RUN_SKILL_SCHEMA_VERSION = 54
LOADED_SKILL_SCHEMA_VERSION = 55
BOARD_ARTIFACT_SCHEMA_VERSION = 56
BOARD_ARTIFACT_REVIEW_SCHEMA_VERSION = 57
SCHEMA_VERSION = BOARD_ARTIFACT_REVIEW_SCHEMA_VERSION
_SQLITE_MAX_INTEGER = (1 << 63) - 1
_BOARD_CARD_SELECT = """
    SELECT *
    FROM project_board_cards
    WHERE project_id = ?
"""
_BOARD_APPROVAL_SELECT = """
    SELECT request.*, edit.workspace_id, edit.project_id, edit.card_id, edit.revision,
           edit.intended_user_kind, edit.intended_user_id, edit.preview_json,
           edit.edit_outcome, edit.receipt_json
    FROM tool_approval_requests AS request
    LEFT JOIN project_board_edit_requests AS edit ON edit.request_id = request.id
"""
_BOARD_RELATION_APPROVAL_SELECT = """
    SELECT request.*, edit.workspace_id, edit.project_id, edit.card_id, edit.revision,
           edit.intended_user_kind, edit.intended_user_id, edit.preview_json,
           edit.edit_outcome, edit.receipt_json,
           relation.review_json AS relation_review_json,
           relation.resolution_json AS relation_resolution_json
    FROM tool_approval_requests AS request
    LEFT JOIN project_board_edit_requests AS edit ON edit.request_id = request.id
    LEFT JOIN project_board_relation_reviews AS relation ON relation.id = request.id
"""
_COMMAND_PROVENANCE = """
    (SELECT json_object('invocation_id', invocation.id, 'name', invocation.name,
                        'source', invocation.source, 'display', json(invocation.display_json))
     FROM command_invocations AS invocation
     WHERE invocation.session_id = messages.session_id
       AND invocation.user_message_id = messages.id) AS command_json
"""
_SESSION_FEED = """
    SELECT e.sequence, e.recorded_at, e.plan_id, e.status AS plan_status,
           e.participant_id AS event_participant_id,
           NULL AS invocation_id, NULL AS type, NULL AS board_project_id,
           NULL AS openspec_project_id, e.session_id AS origin_session_id
    FROM command_ancestry AS ancestry JOIN change_plan_events AS e ON e.session_id = ancestry.id
    WHERE reviewer_id = ? AND (ancestry.events IS NULL OR e.sequence <= ancestry.events)
    UNION ALL
    SELECT e.sequence, e.recorded_at, NULL, NULL, NULL, e.invocation_id, e.type,
           NULL, NULL, e.session_id
    FROM command_ancestry AS ancestry
    JOIN command_session_events AS e ON e.session_id = ancestry.id
    WHERE ancestry.events IS NULL OR e.sequence <= ancestry.events
    UNION ALL
    SELECT event.sequence, event.recorded_at, NULL, NULL, NULL, NULL, NULL,
           event.project_id, NULL, session.id
    FROM project_board_events AS event
    JOIN sessions AS session ON session.id = ? AND session.project_id = event.project_id
    UNION ALL
    SELECT event.sequence, event.recorded_at, NULL, NULL, NULL, NULL, NULL,
           NULL, event.project_id, session.id
    FROM project_openspec_events AS event
    JOIN sessions AS session ON session.id = ? AND session.project_id = event.project_id
"""
_PROJECT_FIELDS = "id, workspace_id, name, directory, legacy_scope_id"
_PROJECT_SELECT = f"SELECT {_PROJECT_FIELDS} FROM projects "
_PROJECT_BOARD_SELECT = f"""
    SELECT {_PROJECT_FIELDS}, COALESCE(
        (SELECT enabled FROM project_boards WHERE project_id = projects.id), 0
    ) AS board_enabled FROM projects
"""
_CHANGE_PLAN_COMPLETE = """
    json_type(change_plans.payload_json, '$.items') = 'array'
    AND json_array_length(change_plans.payload_json, '$.items') > 0
    AND NOT EXISTS (
        SELECT 1 FROM json_each(change_plans.payload_json, '$.items') AS item
        WHERE NOT EXISTS (
            SELECT 1 FROM change_plan_items AS outcome
            WHERE outcome.plan_id = change_plans.id
              AND outcome.item_key = json_extract(change_plans.payload_json, item.fullkey || '.key')
              AND outcome.state <> 'in_progress'
        )
    )
"""

# The schema version that added message authors. Databases below it are
# backfilled with an author identity when they are upgraded.
AUTHOR_SCHEMA_VERSION = 4

# Ordered migrations, one entry per schema version. A migration is applied when
# the database's PRAGMA user_version is below its version. Migrations run inside
# a single transaction at open.
MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        1,
        """
        CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY,
            agent_id TEXT NOT NULL,
            agent TEXT NOT NULL,
            title TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS messages (
            session_id TEXT NOT NULL,
            seq INTEGER NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            tool_calls TEXT NOT NULL,
            tool_call_id TEXT,
            created_at TEXT NOT NULL,
            PRIMARY KEY (session_id, seq),
            FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
        );
        """,
    ),
    (
        2,
        """
        ALTER TABLE messages ADD COLUMN id TEXT;
        UPDATE messages SET id = session_id || '-' || seq WHERE id IS NULL;
        CREATE TABLE IF NOT EXISTS turns (
            id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL,
            status TEXT NOT NULL,
            reason TEXT,
            error_kind TEXT,
            detail TEXT,
            backend_id TEXT,
            input_message_id TEXT,
            started_at TEXT,
            finished_at TEXT
        );
        CREATE UNIQUE INDEX IF NOT EXISTS turns_one_running
            ON turns(session_id) WHERE status = 'running';
        """,
    ),
    (
        3,
        """
        CREATE TABLE messages_new (
            session_id TEXT NOT NULL,
            seq INTEGER NOT NULL,
            role TEXT NOT NULL,
            content_json TEXT NOT NULL,
            tool_calls TEXT NOT NULL,
            tool_call_id TEXT,
            created_at TEXT NOT NULL,
            id TEXT,
            generation_json TEXT,
            PRIMARY KEY (session_id, seq),
            FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
        );
        INSERT INTO messages_new
            (session_id, seq, role, content_json, tool_calls, tool_call_id, created_at, id)
        SELECT session_id, seq,
            CASE WHEN role NOT IN ('user', 'assistant', 'tool') OR
                (role = 'tool' AND (tool_call_id IS NULL OR tool_call_id = ''))
                THEN 'user' ELSE role END,
            json_array(json_object('type', 'text', 'text', content)),
            CASE WHEN role = 'assistant' THEN tool_calls ELSE '[]' END,
            CASE WHEN role = 'tool' AND tool_call_id IS NOT NULL AND tool_call_id != ''
                THEN tool_call_id ELSE NULL END,
            created_at, id
        FROM messages;
        DROP TABLE messages;
        ALTER TABLE messages_new RENAME TO messages;
        """,
    ),
    (
        4,
        """
        ALTER TABLE messages ADD COLUMN author_json TEXT;
        """,
    ),
    (
        5,
        """
        ALTER TABLE turns ADD COLUMN source_kind TEXT;
        ALTER TABLE turns ADD COLUMN source_id TEXT;
        """,
    ),
    (
        AGENT_SCHEMA_VERSION,
        """
        CREATE TABLE agents (
            id TEXT PRIMARY KEY NOT NULL,
            config TEXT NOT NULL,
            project_label TEXT,
            archived INTEGER NOT NULL CHECK (archived IN (0, 1)),
            inline_predecessor TEXT
        );
        CREATE UNIQUE INDEX agents_active_inline_successor
            ON agents(inline_predecessor) WHERE archived = 0;
        ALTER TABLE sessions ADD COLUMN agent_ref TEXT REFERENCES agents(id) ON DELETE RESTRICT;
        CREATE INDEX sessions_agent_ref ON sessions(agent_ref);
        """,
    ),
    (
        7,
        """
        CREATE TABLE skills (
            id TEXT PRIMARY KEY NOT NULL,
            name TEXT NOT NULL,
            description TEXT NOT NULL,
            body TEXT NOT NULL,
            project_label TEXT
        );
        CREATE TABLE agent_skills (
            agent_id TEXT NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
            skill_id TEXT NOT NULL REFERENCES skills(id) ON DELETE RESTRICT,
            position INTEGER NOT NULL,
            PRIMARY KEY (agent_id, skill_id),
            UNIQUE (agent_id, position)
        );
        CREATE INDEX agent_skills_by_skill ON agent_skills(skill_id);
        """,
    ),
    (
        8,
        """
        ALTER TABLE sessions DROP COLUMN agent;
        """,
    ),
    (
        9,
        """
        ALTER TABLE agents ADD COLUMN workspace_id TEXT;
        ALTER TABLE agents ADD COLUMN skill_names_json TEXT NOT NULL DEFAULT '[]';
        """,
    ),
    (
        10,
        """
        CREATE TABLE agent_skill_attachments (
            agent_id TEXT NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
            position INTEGER NOT NULL,
            kind TEXT NOT NULL,
            skill_id TEXT REFERENCES skills(id) ON DELETE RESTRICT,
            reference TEXT,
            PRIMARY KEY (agent_id, position),
            CHECK (
                (kind IN ('managed', 'legacy-managed') AND skill_id IS NOT NULL
                    AND reference IS NULL)
                OR (kind IN ('disk', 'legacy-name') AND skill_id IS NULL
                    AND reference IS NOT NULL)
            )
        );
        CREATE INDEX agent_skill_attachments_by_skill ON agent_skill_attachments(skill_id);
        INSERT INTO agent_skill_attachments (agent_id, position, kind, reference)
            SELECT agents.id, names.key, 'legacy-name', names.value
            FROM agents, json_each(agents.skill_names_json) AS names;
        INSERT INTO agent_skill_attachments (agent_id, position, kind, skill_id)
            SELECT old.agent_id, json_array_length(agents.skill_names_json) + old.position,
                   'legacy-managed', old.skill_id
            FROM agent_skills AS old JOIN agents ON agents.id = old.agent_id;
        DROP TABLE agent_skills;
        ALTER TABLE agents DROP COLUMN skill_names_json;
        """,
    ),
    (
        11,
        """
        ALTER TABLE skills ADD COLUMN provenance_json TEXT;
        CREATE TABLE skill_files (
            skill_id TEXT NOT NULL REFERENCES skills(id) ON DELETE CASCADE,
            path TEXT NOT NULL,
            content TEXT NOT NULL,
            PRIMARY KEY (skill_id, path)
        );
        """,
    ),
    (
        12,
        """
        CREATE TABLE projects (
            id TEXT PRIMARY KEY NOT NULL,
            workspace_id TEXT NOT NULL,
            name TEXT NOT NULL,
            directory TEXT
        );
        ALTER TABLE sessions ADD COLUMN project_id TEXT REFERENCES projects(id) ON DELETE RESTRICT;
        """,
    ),
    (
        13,
        "ALTER TABLE projects ADD COLUMN legacy_scope_id TEXT;\n"
        "CREATE UNIQUE INDEX projects_legacy_scope_id ON projects(legacy_scope_id) "
        "WHERE legacy_scope_id IS NOT NULL;",
    ),
    (
        14,
        """
        CREATE TABLE integration_settings (
            id TEXT PRIMARY KEY NOT NULL,
            endpoint TEXT NOT NULL,
            skill_id TEXT REFERENCES skills(id) ON DELETE RESTRICT,
            credential BLOB
        );
        CREATE INDEX integration_settings_skill_id ON integration_settings(skill_id);
        """,
    ),
    (
        15,
        """
        ALTER TABLE sessions ADD COLUMN memory_save_seq INTEGER NOT NULL DEFAULT 0;
        CREATE INDEX messages_session_message_id ON messages(session_id, id);
        """,
    ),
    (
        16,
        """
        CREATE TABLE user_input_checkpoints (
            turn_id TEXT PRIMARY KEY NOT NULL,
            session_id TEXT NOT NULL,
            request_id TEXT NOT NULL,
            call_id TEXT NOT NULL,
            phase TEXT NOT NULL,
            request_json TEXT NOT NULL,
            answer_json TEXT,
            actor_kind TEXT NOT NULL,
            actor_id TEXT NOT NULL,
            history_position INTEGER NOT NULL,
            continuation_json TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX user_input_checkpoints_session ON user_input_checkpoints(session_id);
        """,
    ),
    (
        17,
        """
        CREATE TABLE user_input_resolutions (
            session_id TEXT NOT NULL,
            request_id TEXT NOT NULL,
            turn_id TEXT NOT NULL,
            actor_kind TEXT NOT NULL,
            actor_id TEXT NOT NULL,
            outcome TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (session_id, request_id),
            FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
        );
        CREATE INDEX user_input_resolutions_turn ON user_input_resolutions(turn_id);
        CREATE TABLE user_input_event_marks (
            turn_id TEXT PRIMARY KEY NOT NULL,
            session_id TEXT NOT NULL,
            last_event_id INTEGER NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
        );
        INSERT INTO user_input_resolutions
            (session_id, request_id, turn_id, actor_kind, actor_id, outcome, created_at)
        SELECT session_id, request_id, turn_id, actor_kind, actor_id,
               CASE WHEN answer_json IS NULL THEN 'dismissed' ELSE 'answered' END,
               updated_at
        FROM user_input_checkpoints WHERE phase = 'ready';
        """,
    ),
    (
        18,
        """
        CREATE TABLE registered_workspaces (
            id TEXT PRIMARY KEY NOT NULL,
            name TEXT NOT NULL UNIQUE,
            directory TEXT NOT NULL,
            parent_path TEXT NOT NULL,
            parent_device TEXT NOT NULL,
            parent_inode TEXT NOT NULL,
            directory_device TEXT NOT NULL,
            directory_inode TEXT NOT NULL,
            UNIQUE (parent_device, parent_inode, directory)
        );
        CREATE TABLE change_plans (
            id TEXT PRIMARY KEY NOT NULL,
            session_id TEXT NOT NULL,
            turn_id TEXT NOT NULL,
            proposer_id TEXT NOT NULL,
            reviewer_id TEXT NOT NULL,
            payload_json TEXT NOT NULL CHECK (json_valid(payload_json)),
            created_at TEXT NOT NULL,
            UNIQUE (id, reviewer_id)
        );
        CREATE INDEX change_plans_session ON change_plans(session_id, created_at, id);
        CREATE TABLE change_plan_approvals (
            plan_id TEXT PRIMARY KEY NOT NULL,
            reviewer_id TEXT NOT NULL,
            approved_at TEXT NOT NULL,
            FOREIGN KEY (plan_id, reviewer_id) REFERENCES change_plans(id, reviewer_id)
        );
        CREATE TABLE change_plan_items (
            plan_id TEXT NOT NULL REFERENCES change_plan_approvals(plan_id),
            item_key TEXT NOT NULL,
            sequence INTEGER NOT NULL CHECK (sequence >= 0),
            state TEXT NOT NULL CHECK (
                state IN ('in_progress', 'created', 'conflict', 'failed', 'skipped_dependency')
            ),
            details_json TEXT NOT NULL CHECK (json_valid(details_json)),
            PRIMARY KEY (plan_id, item_key, sequence)
        );
        CREATE UNIQUE INDEX change_plan_items_terminal ON change_plan_items(plan_id, item_key)
            WHERE state <> 'in_progress';
        """,
    ),
    (
        CHANGE_PLAN_LIFECYCLE_SCHEMA_VERSION,
        f"""
        ALTER TABLE change_plans ADD COLUMN status TEXT NOT NULL DEFAULT 'pending_review'
            CHECK (status IN ('pending_review', 'applying', 'applied', 'declined'));
        ALTER TABLE change_plans ADD COLUMN sort_created_at TEXT NOT NULL DEFAULT '';
        UPDATE change_plans
        SET status = CASE WHEN {_CHANGE_PLAN_COMPLETE} THEN 'applied' ELSE 'applying' END
        WHERE id IN (SELECT plan_id FROM change_plan_approvals);
        CREATE INDEX change_plans_by_reviewer
            ON change_plans(reviewer_id, status, sort_created_at DESC, id DESC);
        CREATE INDEX change_plans_by_reviewer_session
            ON change_plans(reviewer_id, session_id, status, sort_created_at DESC, id DESC);
        CREATE TABLE change_plan_events (
            sequence INTEGER PRIMARY KEY AUTOINCREMENT,
            plan_id TEXT NOT NULL REFERENCES change_plans(id),
            session_id TEXT NOT NULL,
            reviewer_id TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('pending_review', 'applied', 'declined')),
            recorded_at TEXT NOT NULL,
            UNIQUE (plan_id, status)
        );
        CREATE INDEX change_plan_events_scope
            ON change_plan_events(session_id, reviewer_id, sequence);
        """,
    ),
    (
        COMMAND_HISTORY_SCHEMA_VERSION,
        """
        CREATE TABLE command_events (
            sequence INTEGER PRIMARY KEY,
            id TEXT NOT NULL UNIQUE,
            session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            created_at TEXT NOT NULL,
            result_json TEXT NOT NULL
        );
        CREATE INDEX command_events_by_session ON command_events(session_id, sequence);
        """,
    ),
    (
        COMPACTION_SCHEMA_VERSION,
        """
        ALTER TABLE sessions ADD COLUMN compaction_summary TEXT;
        ALTER TABLE sessions ADD COLUMN compaction_boundary_id TEXT;
        ALTER TABLE sessions ADD COLUMN compaction_created_at TEXT;
        CREATE TABLE compaction_reservations (
            session_id TEXT PRIMARY KEY NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
            token TEXT NOT NULL,
            boundary_message_id TEXT NOT NULL,
            expected_message_count INTEGER NOT NULL CHECK (expected_message_count >= 0),
            previous_boundary_id TEXT,
            claimed_at TEXT NOT NULL
        );
        """,
    ),
    (
        COMMAND_INVOCATION_SCHEMA_VERSION,
        """
        CREATE TABLE command_invocations (
            sequence INTEGER PRIMARY KEY AUTOINCREMENT,
            id TEXT NOT NULL UNIQUE,
            session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            source TEXT NOT NULL,
            created_at TEXT NOT NULL,
            turn_id TEXT,
            user_message_id TEXT,
            status TEXT CHECK (status IN ('running', 'done', 'failed')),
            result_json TEXT,
            owner TEXT
        );
        CREATE INDEX command_invocations_session ON command_invocations(session_id, sequence);
        CREATE UNIQUE INDEX command_invocation_message
            ON command_invocations(session_id, user_message_id) WHERE user_message_id IS NOT NULL;
        CREATE UNIQUE INDEX command_running_compaction
            ON command_invocations(session_id) WHERE name = 'compact' AND status = 'running';
        INSERT INTO command_invocations
            (id, session_id, name, source, created_at, status, result_json)
        SELECT id, session_id, name, 'system', created_at,
            CASE WHEN json_extract(result_json, '$.code') IN ('ok', 'empty', 'noop')
                 THEN 'done' ELSE 'failed' END, result_json
        FROM command_events ORDER BY sequence;
        CREATE TRIGGER legacy_command_invocation AFTER INSERT ON command_events
        WHEN NOT EXISTS (SELECT 1 FROM command_invocations WHERE id = NEW.id)
        BEGIN
            INSERT INTO command_invocations
                (id, session_id, name, source, created_at, status, result_json)
            VALUES (NEW.id, NEW.session_id, NEW.name, 'system', NEW.created_at,
                CASE WHEN json_extract(NEW.result_json, '$.code') IN ('ok', 'empty', 'noop')
                     THEN 'done' ELSE 'failed' END, NEW.result_json);
        END;
        CREATE TABLE session_event_sequence (value INTEGER NOT NULL);
        INSERT INTO session_event_sequence
        SELECT COALESCE((SELECT seq FROM sqlite_sequence WHERE name = 'change_plan_events'), 0);
        CREATE TABLE command_session_events (
            sequence INTEGER PRIMARY KEY,
            invocation_id TEXT NOT NULL REFERENCES command_invocations(id) ON DELETE CASCADE,
            session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
            type TEXT NOT NULL
                CHECK (type IN ('command.invoked', 'command.completed', 'command.failed')),
            recorded_at TEXT NOT NULL,
            UNIQUE (invocation_id, type)
        );
        CREATE INDEX command_session_events_session ON command_session_events(session_id, sequence);
        """,
    ),
    (
        COMMAND_DISPLAY_SCHEMA_VERSION,
        "ALTER TABLE command_invocations ADD COLUMN display_json TEXT;",
    ),
    (
        COMPLETION_DIAGNOSTIC_SCHEMA_VERSION,
        """
        CREATE TABLE completion_diagnostics (
            session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
            turn_id TEXT NOT NULL,
            step INTEGER NOT NULL,
            empty_text INTEGER NOT NULL,
            empty_reasoning INTEGER NOT NULL,
            prompt_tokens INTEGER,
            completion_tokens INTEGER,
            PRIMARY KEY (session_id, turn_id, step)
        );
        """,
    ),
    (
        KANBAN_SCHEMA_VERSION,
        """
        CREATE TABLE project_boards (
            project_id TEXT PRIMARY KEY NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            enabled INTEGER NOT NULL CHECK (enabled IN (0, 1))
        );
        CREATE TABLE project_board_columns (
            project_id TEXT NOT NULL REFERENCES project_boards(project_id) ON DELETE CASCADE,
            id TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('backlog', 'in_progress', 'done')),
            label TEXT NOT NULL,
            PRIMARY KEY (project_id, id),
            UNIQUE (project_id, role)
        );
        CREATE TABLE project_board_cards (
            project_id TEXT NOT NULL,
            id TEXT NOT NULL,
            column_id TEXT NOT NULL,
            creation_id TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT,
            taker_kind TEXT,
            taker_id TEXT,
            PRIMARY KEY (project_id, id),
            UNIQUE (project_id, creation_id),
            FOREIGN KEY (project_id, column_id)
                REFERENCES project_board_columns(project_id, id) ON DELETE CASCADE,
            CHECK ((taker_kind IS NULL) = (taker_id IS NULL))
        );
        CREATE INDEX project_board_cards_column ON project_board_cards(project_id, column_id);
        """,
    ),
    (
        SESSION_PANEL_SCHEMA_VERSION,
        """
        ALTER TABLE sessions ADD COLUMN panel_open INTEGER NOT NULL DEFAULT 0
            CHECK (panel_open IN (0, 1));
        ALTER TABLE sessions ADD COLUMN panel_tab TEXT;
        CREATE TABLE project_board_events (
            sequence INTEGER PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            recorded_at TEXT NOT NULL
        );
        CREATE INDEX project_board_events_project
            ON project_board_events(project_id, sequence);
        """,
    ),
    (
        OPENSPEC_SCHEMA_VERSION,
        """
        ALTER TABLE projects ADD COLUMN openspec_enabled INTEGER NOT NULL DEFAULT 0
            CHECK (openspec_enabled IN (0, 1));
        CREATE TABLE project_openspec_events (
            sequence INTEGER PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            recorded_at TEXT NOT NULL
        );
        CREATE INDEX project_openspec_events_project
            ON project_openspec_events(project_id, sequence);
        """,
    ),
    (
        BRANCH_SCHEMA_VERSION,
        """
        CREATE TABLE session_lineage (
            session_id TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
            parent_session_id TEXT NOT NULL REFERENCES sessions(id),
            kind TEXT NOT NULL,
            message_position INTEGER NOT NULL CHECK (message_position >= 0),
            event_position INTEGER NOT NULL CHECK (event_position >= 0),
            invocation_position INTEGER NOT NULL CHECK (invocation_position >= 0),
            result_position INTEGER NOT NULL CHECK (result_position >= 0)
        );
        CREATE INDEX session_lineage_parent ON session_lineage(parent_session_id);
        CREATE TABLE session_branch_receipts (
            source_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
            actor_kind TEXT NOT NULL,
            actor_id TEXT NOT NULL,
            operation_id TEXT NOT NULL,
            payload_hash TEXT NOT NULL,
            branch_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
            turn_id TEXT NOT NULL REFERENCES turns(id) ON DELETE CASCADE,
            PRIMARY KEY (source_id, actor_kind, actor_id, operation_id)
        );
        CREATE TABLE session_branch_dispatch (
            turn_id TEXT PRIMARY KEY REFERENCES turns(id) ON DELETE CASCADE
        );
        """,
    ),
    (
        DELEGATION_SCHEMA_VERSION,
        """
        ALTER TABLE messages ADD COLUMN delegation_json TEXT
            CHECK (delegation_json IS NULL OR (role = 'user' AND json_valid(delegation_json)));
        CREATE TABLE delegated_assignments (
            id TEXT PRIMARY KEY,
            child_session_id TEXT NOT NULL UNIQUE REFERENCES sessions(id) ON DELETE CASCADE,
            parent_session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
            executor_id TEXT NOT NULL REFERENCES agents(id),
            depth INTEGER NOT NULL CHECK (depth >= 1),
            depth_ceiling INTEGER NOT NULL CHECK (depth_ceiling >= depth),
            status TEXT NOT NULL CHECK (status IN ('active', 'completed', 'failed', 'cancelled')),
            result TEXT,
            reason TEXT,
            CHECK ((status = 'completed') = (result IS NOT NULL)),
            CHECK ((status IN ('failed', 'cancelled')) = (reason IS NOT NULL))
        );
        CREATE INDEX delegated_assignments_parent_status
            ON delegated_assignments(parent_session_id, status);
        CREATE TABLE delegation_launch_receipts (
            launch_turn_id TEXT NOT NULL REFERENCES turns(id) ON DELETE CASCADE,
            launch_call_id TEXT NOT NULL,
            launch_hash TEXT NOT NULL,
            first_turn_id TEXT NOT NULL,
            assignment_json TEXT NOT NULL CHECK (json_valid(assignment_json)),
            PRIMARY KEY (launch_turn_id, launch_call_id)
        );
        CREATE TABLE delegation_results (
            sequence INTEGER PRIMARY KEY AUTOINCREMENT,
            parent_session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
            assignment_id TEXT NOT NULL UNIQUE,
            outcome_json TEXT NOT NULL CHECK (json_valid(outcome_json)),
            delivered_at TEXT
        );
        CREATE INDEX delegation_results_pending
            ON delegation_results(parent_session_id, sequence) WHERE delivered_at IS NULL;
        CREATE TABLE delegation_turn_dispatch (
            turn_id TEXT PRIMARY KEY REFERENCES turns(id) ON DELETE CASCADE
        );
        """,
    ),
    (
        BACKEND_ERROR_HISTORY_SCHEMA_VERSION,
        """
        ALTER TABLE turns ADD COLUMN backend_error_sequence INTEGER;
        ALTER TABLE turns ADD COLUMN after_message_id TEXT;
        CREATE INDEX turns_backend_error_history
            ON turns(session_id, status, reason, backend_error_sequence, finished_at, id);
        """,
    ),
    (
        AGENT_ROLE_SCHEMA_VERSION,
        """
        CREATE TABLE agent_roles (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0, 1)),
            overrides TEXT NOT NULL CHECK (json_valid(overrides))
        );
        CREATE UNIQUE INDEX agent_roles_active_name
            ON agent_roles(name COLLATE BINARY) WHERE archived = 0;
        ALTER TABLE agents ADD COLUMN role_id TEXT REFERENCES agent_roles(id);
        ALTER TABLE agents ADD COLUMN role_settings TEXT CHECK (
            role_settings IS NULL OR json_valid(role_settings)
        );
        ALTER TABLE agents ADD COLUMN role_settings_pending INTEGER NOT NULL DEFAULT 0;
        UPDATE agents SET role_settings_pending = 1;
        CREATE INDEX agents_role_references ON agents(role_id, id) WHERE role_id IS NOT NULL;
        """,
    ),
    (
        PROPOSAL_PERMISSION_SCHEMA_VERSION,
        """
        UPDATE agents
        SET role_settings = json_set(
            role_settings, '$.overrides.change_plans',
            json(CASE json_type(config, '$.change_plans_enabled')
                WHEN 'true' THEN 'true' ELSE 'false' END)
        )
        WHERE role_settings IS NOT NULL
          AND json_type(role_settings, '$.overrides.change_plans') IS NULL
          AND json_type(config, '$.change_plans_enabled') IN ('true', 'false');
        ALTER TABLE change_plans ADD COLUMN review_json TEXT
            CHECK (review_json IS NULL OR json_valid(review_json));
        ALTER TABLE change_plans ADD COLUMN revisions_json TEXT
            CHECK ((review_json IS NULL AND revisions_json IS NULL)
                   OR (review_json IS NOT NULL AND revisions_json IS NOT NULL
                       AND json_valid(revisions_json)));
        """,
    ),
    (
        CONFIGURATION_OUTCOMES_SCHEMA_VERSION,
        """
        ALTER TABLE change_plan_items RENAME TO old_change_plan_items;
        CREATE TABLE change_plan_items (
            plan_id TEXT NOT NULL REFERENCES change_plan_approvals(plan_id),
            item_key TEXT NOT NULL,
            sequence INTEGER NOT NULL CHECK (sequence >= 0),
            state TEXT NOT NULL CHECK (
                state IN ('in_progress', 'created', 'updated', 'conflict',
                          'failed', 'skipped_dependency')
            ),
            details_json TEXT NOT NULL CHECK (json_valid(details_json)),
            PRIMARY KEY (plan_id, item_key, sequence)
        );
        INSERT INTO change_plan_items SELECT * FROM old_change_plan_items;
        DROP TABLE old_change_plan_items;
        CREATE UNIQUE INDEX change_plan_items_terminal ON change_plan_items(plan_id, item_key)
            WHERE state <> 'in_progress';
        """,
    ),
    (MEMORY_PERMISSIONS_SCHEMA_VERSION, ""),
    (
        MCP_SCHEMA_VERSION,
        """
        CREATE TABLE mcp_integrations (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            transport TEXT NOT NULL CHECK (json_valid(transport)),
            idle_timeout_seconds INTEGER NOT NULL CHECK (idle_timeout_seconds > 0),
            skill_id TEXT REFERENCES skills(id),
            credentials BLOB,
            revision INTEGER NOT NULL CHECK (revision > 0),
            status TEXT NOT NULL,
            diagnostic TEXT,
            discovered_at TEXT,
            snapshot_revision INTEGER,
            snapshot TEXT NOT NULL CHECK (json_valid(snapshot))
        );
        CREATE INDEX mcp_integrations_skill ON mcp_integrations(skill_id);
        CREATE TABLE mcp_retired_ids (id TEXT PRIMARY KEY);
        """,
    ),
    (
        SESSION_ROLES_SCHEMA_VERSION,
        """
        CREATE TABLE session_roles (
            session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
            role_id TEXT NOT NULL REFERENCES agent_roles(id) ON DELETE RESTRICT,
            position INTEGER NOT NULL CHECK (position >= 0),
            PRIMARY KEY (session_id, role_id),
            UNIQUE (session_id, position)
        );
        CREATE INDEX session_roles_role ON session_roles(role_id, session_id);
        """,
    ),
    (
        SESSION_PARTICIPANTS_SCHEMA_VERSION,
        """
        CREATE TABLE session_participants (
            session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
            id TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('user', 'agent')),
            agent_id TEXT REFERENCES agents(id) ON DELETE RESTRICT,
            position INTEGER NOT NULL CHECK (position >= 0),
            PRIMARY KEY (session_id, id),
            UNIQUE (id),
            UNIQUE (session_id, kind),
            UNIQUE (session_id, position),
            CHECK ((kind = 'agent') = (agent_id IS NOT NULL))
        );
        CREATE INDEX session_participants_agent ON session_participants(agent_id)
            WHERE agent_id IS NOT NULL;

        INSERT INTO session_participants (session_id, id, kind, agent_id, position)
            SELECT id, id || '-user', 'user', NULL, 0 FROM sessions;
        INSERT INTO session_participants (session_id, id, kind, agent_id, position)
            SELECT id, id || '-agent', 'agent', agent_ref, 1 FROM sessions;

        CREATE TABLE session_participant_roles (
            session_id TEXT NOT NULL,
            participant_id TEXT NOT NULL,
            role_id TEXT NOT NULL REFERENCES agent_roles(id) ON DELETE RESTRICT,
            position INTEGER NOT NULL CHECK (position >= 0),
            PRIMARY KEY (session_id, participant_id, role_id),
            UNIQUE (session_id, participant_id, position),
            FOREIGN KEY (session_id, participant_id)
                REFERENCES session_participants(session_id, id) ON DELETE CASCADE
        );
        CREATE INDEX session_participant_roles_role
            ON session_participant_roles(role_id, session_id);

        INSERT INTO session_participant_roles (session_id, participant_id, role_id, position)
            SELECT role.session_id, participant.id, role.role_id, role.position
            FROM session_roles AS role
            JOIN session_participants AS participant
              ON participant.session_id = role.session_id AND participant.kind = 'agent';

        -- Abort the transaction unless both memberships exist for every
        -- session, each agent membership references the stored agent, and the
        -- ordered role selection moved without loss before retiring the old
        -- ownership table.
        CREATE TABLE session_participant_migration_guard (
            ok INTEGER NOT NULL CHECK (ok = 1)
        );
        INSERT INTO session_participant_migration_guard
            SELECT CASE WHEN
                (SELECT COUNT(*) FROM session_participants)
                    = 2 * (SELECT COUNT(*) FROM sessions)
                AND NOT EXISTS (
                    SELECT 1 FROM sessions AS session
                    WHERE NOT EXISTS (
                        SELECT 1 FROM session_participants AS participant
                        WHERE participant.session_id = session.id
                          AND participant.kind = 'agent'
                          AND participant.agent_id = session.agent_ref
                    )
                )
                AND (SELECT COUNT(*) FROM session_participant_roles)
                    = (SELECT COUNT(*) FROM session_roles)
                AND NOT EXISTS (
                    SELECT session_id, role_id, position FROM session_roles
                    EXCEPT
                    SELECT session_id, role_id, position FROM session_participant_roles
                )
            THEN 1 ELSE 0 END;
        DROP TABLE session_participant_migration_guard;
        DROP TABLE session_roles;

        ALTER TABLE messages ADD COLUMN participant_id TEXT
            REFERENCES session_participants(id) ON DELETE SET NULL;
        ALTER TABLE command_invocations ADD COLUMN participant_id TEXT
            REFERENCES session_participants(id) ON DELETE SET NULL;
        ALTER TABLE change_plan_events ADD COLUMN participant_id TEXT
            REFERENCES session_participants(id) ON DELETE SET NULL;

        -- Backfill only where evidence identifies the responsible local
        -- member. Unknown, automated, delegated and cross-session records stay
        -- unassigned.
        UPDATE messages SET participant_id = (
            SELECT participant.id FROM session_participants AS participant
            WHERE participant.session_id = messages.session_id
              AND participant.kind = 'user'
        )
        WHERE role = 'user'
          AND json_extract(author_json, '$.kind') = 'human'
          AND json_extract(author_json, '$.id') = 'local-human'
          AND delegation_json IS NULL;

        UPDATE messages SET participant_id = (
            SELECT participant.id FROM session_participants AS participant
            JOIN sessions AS session ON session.id = participant.session_id
            WHERE participant.session_id = messages.session_id
              AND participant.kind = 'agent'
              AND participant.agent_id = session.agent_ref
        )
        WHERE role = 'assistant'
          AND json_extract(author_json, '$.kind') = 'agent'
          AND json_extract(author_json, '$.id') = (
              SELECT session.agent_ref FROM sessions AS session
              WHERE session.id = messages.session_id
          );

        -- A tool result belongs to the invoker only when exactly one earlier
        -- call in the same visible history carries its call ID.
        UPDATE messages AS result SET participant_id = (
            SELECT call_message.participant_id
            FROM messages AS call_message,
                 json_each(call_message.tool_calls) AS call
            WHERE call_message.session_id = result.session_id
              AND call_message.seq < result.seq
              AND call_message.role = 'assistant'
              AND json_extract(call.value, '$.id') = result.tool_call_id
              AND call_message.participant_id IS NOT NULL
        )
        WHERE result.role = 'tool'
          AND result.tool_call_id IS NOT NULL
          AND (
              SELECT COUNT(*)
              FROM messages AS call_message,
                   json_each(call_message.tool_calls) AS call
              WHERE call_message.session_id = result.session_id
                AND call_message.seq < result.seq
                AND call_message.role = 'assistant'
                AND json_extract(call.value, '$.id') = result.tool_call_id
          ) = 1;

        UPDATE messages
        SET tool_calls = (
            SELECT json_group_array(
                json_set(call.value, '$.participant_id', messages.participant_id)
            )
            FROM json_each(messages.tool_calls) AS call
        )
        WHERE role = 'assistant'
          AND participant_id IS NOT NULL
          AND json_array_length(tool_calls) > 0;

        UPDATE command_invocations SET participant_id = (
            SELECT message.participant_id
            FROM messages AS message
            WHERE message.session_id = command_invocations.session_id
              AND message.id = command_invocations.user_message_id
        )
        WHERE user_message_id IS NOT NULL;

        UPDATE change_plan_events SET participant_id = (
            SELECT CASE
                WHEN change_plan_events.status = 'pending_review' THEN agent.id
                ELSE user.id
            END
            FROM change_plans AS plan
            JOIN session_participants AS agent
              ON agent.session_id = plan.session_id AND agent.kind = 'agent'
            JOIN session_participants AS user
              ON user.session_id = plan.session_id AND user.kind = 'user'
            WHERE plan.id = change_plan_events.plan_id
        );
        """,
    ),
    (
        TURN_PARTICIPANT_STATE_SCHEMA_VERSION,
        """
        CREATE TABLE participant_state (
            session_id TEXT NOT NULL,
            participant_id TEXT NOT NULL,
            compaction_summary TEXT,
            compaction_boundary_id TEXT,
            compaction_created_at TEXT,
            prompt_tokens INTEGER CHECK (prompt_tokens >= 0),
            completion_tokens INTEGER CHECK (completion_tokens >= 0),
            context_size_bytes INTEGER CHECK (context_size_bytes >= 0),
            PRIMARY KEY (session_id, participant_id),
            FOREIGN KEY (session_id, participant_id)
                REFERENCES session_participants(session_id, id) ON DELETE CASCADE
        );

        CREATE TABLE participant_model_steps (
            session_id TEXT NOT NULL,
            participant_id TEXT NOT NULL,
            turn_id TEXT NOT NULL,
            step INTEGER NOT NULL CHECK (step >= 1),
            PRIMARY KEY (session_id, participant_id, turn_id, step),
            FOREIGN KEY (session_id, participant_id)
                REFERENCES session_participants(session_id, id) ON DELETE CASCADE
        );

        INSERT INTO participant_state (
            session_id, participant_id, compaction_summary,
            compaction_boundary_id, compaction_created_at
        )
            SELECT session.id, participant.id, session.compaction_summary,
                   session.compaction_boundary_id, session.compaction_created_at
            FROM sessions AS session
            JOIN session_participants AS participant
              ON participant.session_id = session.id AND participant.kind = 'agent'
            WHERE session.compaction_summary IS NOT NULL
               OR session.compaction_boundary_id IS NOT NULL
               OR session.compaction_created_at IS NOT NULL;

        UPDATE sessions
        SET compaction_summary = NULL, compaction_boundary_id = NULL, compaction_created_at = NULL
        WHERE compaction_summary IS NOT NULL OR compaction_boundary_id IS NOT NULL
           OR compaction_created_at IS NOT NULL;

        ALTER TABLE turns ADD COLUMN execution_json TEXT;
        -- Origin links can name a turn in another session after branching.
        ALTER TABLE messages ADD COLUMN turn_id TEXT;
        """,
    ),
    (
        TOOL_APPROVAL_SCHEMA_VERSION,
        """
        CREATE TABLE tool_approvals (
            id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL,
            participant_id TEXT NOT NULL,
            tool_id TEXT NOT NULL,
            tool_name TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE (session_id, participant_id, tool_id),
            FOREIGN KEY (session_id, participant_id)
                REFERENCES session_participants(session_id, id) ON DELETE CASCADE
        );
        CREATE INDEX tool_approvals_session ON tool_approvals(session_id, created_at, id);

        CREATE TABLE tool_approval_requests (
            id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL,
            turn_id TEXT NOT NULL REFERENCES turns(id) ON DELETE CASCADE,
            participant_id TEXT NOT NULL,
            tool_call_id TEXT NOT NULL,
            tool_id TEXT NOT NULL,
            tool_name TEXT NOT NULL,
            eligible_for_reuse INTEGER NOT NULL CHECK (eligible_for_reuse IN (0, 1)),
            status TEXT NOT NULL CHECK (
                status IN ('pending', 'answered', 'cancelled', 'failed', 'expired')
            ),
            decision TEXT CHECK (
                decision IS NULL OR decision IN ('allow_once', 'allow_in_session', 'deny')
            ),
            approval_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (turn_id, tool_call_id),
            FOREIGN KEY (session_id, participant_id)
                REFERENCES session_participants(session_id, id) ON DELETE CASCADE
        );
        CREATE INDEX tool_approval_requests_pending
            ON tool_approval_requests(session_id, created_at, id) WHERE status = 'pending';
        """,
    ),
    (
        GROUP_MEMBERSHIP_SCHEMA_VERSION,
        """
        DROP INDEX session_participants_agent;
        ALTER TABLE session_participants RENAME TO session_participants_v39;
        CREATE TABLE session_participants (
            session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
            id TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('user', 'agent')),
            agent_id TEXT REFERENCES agents(id) ON DELETE RESTRICT,
            position INTEGER NOT NULL CHECK (position >= 0),
            display_name TEXT,
            PRIMARY KEY (session_id, id),
            UNIQUE (id),
            UNIQUE (session_id, position),
            CHECK ((kind = 'agent') = (agent_id IS NOT NULL)),
            CHECK (kind = 'agent' OR display_name IS NULL)
        );
        INSERT INTO session_participants
            (session_id, id, kind, agent_id, position, display_name)
        SELECT session_id, id, kind, agent_id, position, NULL
        FROM session_participants_v39;
        DROP TABLE session_participants_v39;
        CREATE INDEX session_participants_agent ON session_participants(agent_id)
            WHERE agent_id IS NOT NULL;
        CREATE UNIQUE INDEX session_participant_display_names
            ON session_participants(session_id, display_name COLLATE NOCASE)
            WHERE display_name IS NOT NULL;
        """,
    ),
    (
        GROUP_TURN_QUEUE_SCHEMA_VERSION,
        """
        ALTER TABLE turns ADD COLUMN participant_id TEXT;
        ALTER TABLE turns ADD COLUMN max_steps_override INTEGER
            CHECK (max_steps_override IS NULL OR max_steps_override > 0);
        ALTER TABLE sessions ADD COLUMN selected_participant_ids_json TEXT
            NOT NULL DEFAULT '[]' CHECK (json_valid(selected_participant_ids_json));
        CREATE TABLE session_group_turn_queue (
            session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
            message_id TEXT NOT NULL,
            turn_id TEXT NOT NULL UNIQUE REFERENCES turns(id) ON DELETE CASCADE,
            participant_id TEXT NOT NULL,
            position INTEGER NOT NULL CHECK (position >= 0),
            PRIMARY KEY (session_id, message_id, position),
            UNIQUE (session_id, message_id, participant_id),
            FOREIGN KEY (session_id, participant_id)
                REFERENCES session_participants(session_id, id) ON DELETE CASCADE
        );
        CREATE INDEX session_group_turn_queue_order
            ON session_group_turn_queue(session_id, message_id, position);
        """,
    ),
    (
        DEFERRED_SYSTEM_INPUT_SCHEMA_VERSION,
        """
        CREATE TABLE deferred_system_inputs (
            sequence INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
            delivery_id TEXT NOT NULL,
            content TEXT NOT NULL,
            author_kind TEXT NOT NULL,
            author_id TEXT NOT NULL,
            received_at TEXT NOT NULL,
            delivered_at TEXT,
            UNIQUE (session_id, delivery_id)
        );
        CREATE INDEX deferred_system_inputs_pending
            ON deferred_system_inputs(session_id, sequence) WHERE delivered_at IS NULL;
        """,
    ),
    (
        GROUP_MENTIONS_SCHEMA_VERSION,
        """
        ALTER TABLE session_participants ADD COLUMN role_labels_json TEXT
            CHECK (role_labels_json IS NULL OR json_valid(role_labels_json));
        UPDATE session_participants AS participant
        SET role_labels_json = (
            SELECT json_group_array(name) FROM (
                SELECT role.name AS name, 0 AS ordering
                FROM agents JOIN agent_roles AS role ON role.id = agents.role_id
                WHERE agents.id = participant.agent_id AND role.archived = 0
                UNION ALL
                SELECT role.name AS name, member_role.position + 1 AS ordering
                FROM session_participant_roles AS member_role
                JOIN agent_roles AS role ON role.id = member_role.role_id
                WHERE member_role.session_id = participant.session_id
                  AND member_role.participant_id = participant.id
                  AND role.archived = 0
                ORDER BY ordering
            )
        )
        WHERE participant.kind = 'agent' AND participant.display_name IS NOT NULL;
        ALTER TABLE messages ADD COLUMN addressed_participant_ids_json TEXT
            CHECK (
                addressed_participant_ids_json IS NULL
                OR json_valid(addressed_participant_ids_json)
            );
        ALTER TABLE messages ADD COLUMN mentions_applied INTEGER
            CHECK (mentions_applied IS NULL OR mentions_applied IN (0, 1));
        ALTER TABLE messages ADD COLUMN needs_user_attention INTEGER
            CHECK (needs_user_attention IS NULL OR needs_user_attention IN (0, 1));
        """,
    ),
    (
        PROJECT_BOARD_RUNS_SCHEMA_VERSION,
        """
        ALTER TABLE project_board_cards ADD COLUMN task_type TEXT NOT NULL DEFAULT 'task'
            CHECK (task_type IN ('task', 'bug', 'feature', 'improvement'));
        ALTER TABLE project_board_cards ADD COLUMN creation_task_type TEXT NOT NULL DEFAULT 'task'
            CHECK (creation_task_type IN ('task', 'bug', 'feature', 'improvement'));
        CREATE TABLE project_board_runs (
            project_id TEXT NOT NULL,
            card_id TEXT NOT NULL,
            launch_id TEXT NOT NULL,
            request_digest TEXT NOT NULL,
            task_type TEXT NOT NULL CHECK (task_type IN ('task', 'bug', 'feature', 'improvement')),
            session_id TEXT NOT NULL,
            turn_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (project_id, card_id, launch_id),
            FOREIGN KEY (project_id, card_id)
                REFERENCES project_board_cards(project_id, id) ON DELETE CASCADE
        );
        CREATE INDEX project_board_runs_card_created
            ON project_board_runs(project_id, card_id, created_at DESC, launch_id DESC);
        """,
    ),
    (
        SCENARIO_RUNS_SCHEMA_VERSION,
        """
        DROP INDEX project_board_cards_column;
        DROP INDEX project_board_runs_card_created;
        ALTER TABLE project_board_runs RENAME TO project_board_runs_v44;
        ALTER TABLE project_board_cards RENAME TO project_board_cards_v44;

        CREATE TABLE project_board_cards (
            project_id TEXT NOT NULL,
            id TEXT NOT NULL,
            column_id TEXT NOT NULL,
            creation_id TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT,
            taker_kind TEXT,
            taker_id TEXT,
            task_type TEXT NOT NULL DEFAULT 'task'
                CHECK (task_type IN ('task', 'bug', 'feature', 'improvement', 'ideas')),
            creation_task_type TEXT NOT NULL DEFAULT 'task'
                CHECK (creation_task_type IN ('task', 'bug', 'feature', 'improvement', 'ideas')),
            PRIMARY KEY (project_id, id),
            UNIQUE (project_id, creation_id),
            FOREIGN KEY (project_id, column_id)
                REFERENCES project_board_columns(project_id, id) ON DELETE CASCADE,
            CHECK ((taker_kind IS NULL) = (taker_id IS NULL))
        );
        INSERT INTO project_board_cards
            (project_id, id, column_id, creation_id, title, description, taker_kind, taker_id,
             task_type, creation_task_type)
        SELECT project_id, id, column_id, creation_id, title, description, taker_kind, taker_id,
               task_type, creation_task_type
        FROM project_board_cards_v44;

        CREATE TABLE project_board_runs (
            project_id TEXT NOT NULL,
            card_id TEXT NOT NULL,
            launch_id TEXT NOT NULL,
            request_digest TEXT NOT NULL,
            task_type TEXT NOT NULL
                CHECK (task_type IN ('task', 'bug', 'feature', 'improvement', 'ideas')),
            session_id TEXT NOT NULL,
            turn_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            max_proposals INTEGER CHECK (max_proposals IS NULL OR max_proposals BETWEEN 1 AND 10),
            input_result_id TEXT,
            input_snapshot_json TEXT CHECK (
                input_snapshot_json IS NULL OR json_valid(input_snapshot_json)
            ),
            scenario_status TEXT CHECK (
                scenario_status IS NULL OR
                scenario_status IN ('running', 'completed', 'failed', 'cancelled')
            ),
            scenario_phase TEXT CHECK (
                scenario_phase IS NULL OR
                scenario_phase IN ('proposal', 'grouping', 'scoring', 'publication')
            ),
            scenario_completed_steps INTEGER CHECK (
                scenario_completed_steps IS NULL OR scenario_completed_steps >= 0
            ),
            scenario_total_steps INTEGER CHECK (
                scenario_total_steps IS NULL OR scenario_total_steps >= 1
            ),
            scenario_failure_count INTEGER NOT NULL DEFAULT 0 CHECK (scenario_failure_count >= 0),
            PRIMARY KEY (project_id, card_id, launch_id),
            FOREIGN KEY (project_id, card_id)
                REFERENCES project_board_cards(project_id, id) ON DELETE CASCADE,
            CHECK (
                (task_type = 'ideas' AND max_proposals BETWEEN 1 AND 10) OR
                (task_type <> 'ideas' AND max_proposals IS NULL)
            ),
            CHECK (
                (scenario_status IS NULL AND scenario_phase IS NULL AND
                 scenario_completed_steps IS NULL AND scenario_total_steps IS NULL) OR
                (task_type = 'ideas' AND scenario_status IS NOT NULL AND
                 scenario_phase IS NOT NULL AND scenario_completed_steps IS NOT NULL AND
                 scenario_total_steps IS NOT NULL)
            )
        );
        INSERT INTO project_board_runs
            (project_id, card_id, launch_id, request_digest, task_type, session_id, turn_id,
             created_at)
        SELECT project_id, card_id, launch_id, request_digest, task_type, session_id, turn_id,
               created_at
        FROM project_board_runs_v44;

        CREATE TABLE project_board_run_private (
            project_id TEXT NOT NULL,
            card_id TEXT NOT NULL,
            launch_id TEXT NOT NULL,
            phase TEXT NOT NULL CHECK (phase IN ('proposal', 'grouping', 'scoring', 'publication')),
            membership_id TEXT NOT NULL,
            response_json TEXT NOT NULL CHECK (json_valid(response_json)),
            PRIMARY KEY (project_id, card_id, launch_id, phase, membership_id),
            FOREIGN KEY (project_id, card_id, launch_id)
                REFERENCES project_board_runs(project_id, card_id, launch_id) ON DELETE CASCADE
        );

        CREATE TABLE project_board_results (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            card_id TEXT NOT NULL,
            launch_id TEXT NOT NULL,
            session_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            document_json TEXT NOT NULL CHECK (json_valid(document_json)),
            UNIQUE (project_id, id),
            UNIQUE (project_id, card_id, launch_id),
            FOREIGN KEY (project_id, card_id, launch_id)
                REFERENCES project_board_runs(project_id, card_id, launch_id) ON DELETE CASCADE
        );
        CREATE INDEX project_board_cards_column ON project_board_cards(project_id, column_id);
        CREATE INDEX project_board_runs_card_created
            ON project_board_runs(project_id, card_id, created_at DESC, launch_id DESC);
        CREATE INDEX project_board_results_project_created
            ON project_board_results(project_id, created_at DESC, id DESC);

        DROP TABLE project_board_runs_v44;
        DROP TABLE project_board_cards_v44;
        """,
    ),
    (
        MCP_CALL_TIMEOUT_SCHEMA_VERSION,
        """
        ALTER TABLE mcp_integrations ADD COLUMN call_timeout_seconds INTEGER NOT NULL DEFAULT 330
            CHECK (
                typeof(call_timeout_seconds) = 'integer'
                AND call_timeout_seconds BETWEEN 1 AND 86400
            );
        """,
    ),
    (
        REVIEW_SCHEMA_VERSION,
        """
        DROP INDEX project_board_cards_column;
        DROP INDEX project_board_runs_card_created;
        ALTER TABLE project_board_runs RENAME TO project_board_runs_v46;
        ALTER TABLE project_board_cards RENAME TO project_board_cards_v46;

        CREATE TABLE project_board_cards (
            project_id TEXT NOT NULL,
            id TEXT NOT NULL,
            column_id TEXT NOT NULL,
            creation_id TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT,
            taker_kind TEXT,
            taker_id TEXT,
            task_type TEXT NOT NULL DEFAULT 'task'
                CHECK (task_type IN ('task', 'bug', 'feature', 'improvement', 'ideas', 'review')),
            creation_task_type TEXT NOT NULL DEFAULT 'task'
                CHECK (
                    creation_task_type IN (
                        'task', 'bug', 'feature', 'improvement', 'ideas', 'review'
                    )
                ),
            PRIMARY KEY (project_id, id),
            UNIQUE (project_id, creation_id),
            FOREIGN KEY (project_id, column_id)
                REFERENCES project_board_columns(project_id, id) ON DELETE CASCADE,
            CHECK ((taker_kind IS NULL) = (taker_id IS NULL))
        );

        CREATE TABLE project_board_runs (
            project_id TEXT NOT NULL,
            card_id TEXT NOT NULL,
            launch_id TEXT NOT NULL,
            request_digest TEXT NOT NULL,
            task_type TEXT NOT NULL
                CHECK (task_type IN ('task', 'bug', 'feature', 'improvement', 'ideas', 'review')),
            session_id TEXT NOT NULL,
            turn_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            max_proposals INTEGER CHECK (max_proposals IS NULL OR max_proposals BETWEEN 1 AND 10),
            input_result_id TEXT,
            input_snapshot_json TEXT CHECK (
                input_snapshot_json IS NULL OR json_valid(input_snapshot_json)
            ),
            scenario_status TEXT CHECK (
                scenario_status IS NULL OR
                scenario_status IN ('running', 'completed', 'failed', 'cancelled')
            ),
            scenario_phase TEXT CHECK (
                scenario_phase IS NULL OR
                scenario_phase IN (
                    'proposal', 'grouping', 'scoring', 'review', 'revision', 'decision',
                    'publication'
                )
            ),
            scenario_completed_steps INTEGER CHECK (
                scenario_completed_steps IS NULL OR scenario_completed_steps >= 0
            ),
            scenario_total_steps INTEGER CHECK (
                scenario_total_steps IS NULL OR scenario_total_steps >= 1
            ),
            scenario_failure_count INTEGER NOT NULL DEFAULT 0 CHECK (scenario_failure_count >= 0),
            PRIMARY KEY (project_id, card_id, launch_id),
            FOREIGN KEY (project_id, card_id)
                REFERENCES project_board_cards(project_id, id) ON DELETE CASCADE,
            CHECK (
                (task_type = 'ideas' AND max_proposals BETWEEN 1 AND 10) OR
                (task_type <> 'ideas' AND max_proposals IS NULL)
            ),
            CHECK (
                (task_type <> 'review' AND scenario_status IS NULL AND scenario_phase IS NULL AND
                 scenario_completed_steps IS NULL AND scenario_total_steps IS NULL) OR
                (task_type IN ('ideas', 'review') AND scenario_status IS NOT NULL AND
                 scenario_phase IS NOT NULL AND scenario_completed_steps IS NOT NULL AND
                 scenario_total_steps IS NOT NULL)
            ),
            CHECK (
                scenario_phase IS NULL OR scenario_phase = 'publication' OR
                (task_type = 'ideas' AND scenario_phase IN ('proposal', 'grouping', 'scoring')) OR
                (task_type = 'review' AND scenario_phase IN ('review', 'revision', 'decision'))
            )
        );

        INSERT INTO project_board_cards
            (project_id, id, column_id, creation_id, title, description, taker_kind, taker_id,
             task_type, creation_task_type)
        SELECT project_id, id, column_id, creation_id, title, description, taker_kind, taker_id,
               task_type, creation_task_type
        FROM project_board_cards_v46;
        INSERT INTO project_board_runs
            (project_id, card_id, launch_id, request_digest, task_type, session_id, turn_id,
             created_at, max_proposals, input_result_id, input_snapshot_json, scenario_status,
             scenario_phase, scenario_completed_steps, scenario_total_steps, scenario_failure_count)
        SELECT project_id, card_id, launch_id, request_digest, task_type, session_id, turn_id,
               created_at, max_proposals, input_result_id, input_snapshot_json, scenario_status,
               scenario_phase, scenario_completed_steps, scenario_total_steps,
               scenario_failure_count
        FROM project_board_runs_v46;
        DROP TABLE project_board_runs_v46;
        DROP TABLE project_board_cards_v46;

        CREATE INDEX project_board_cards_column ON project_board_cards(project_id, column_id);
        CREATE INDEX project_board_runs_card_created
            ON project_board_runs(project_id, card_id, created_at DESC, launch_id DESC);
        CREATE UNIQUE INDEX project_board_review_session
            ON project_board_runs(session_id) WHERE task_type = 'review';

        CREATE TABLE project_board_review (
            project_id TEXT NOT NULL,
            card_id TEXT NOT NULL,
            launch_id TEXT NOT NULL,
            holder_index INTEGER NOT NULL CHECK (holder_index BETWEEN 0 AND 3),
            members_json TEXT NOT NULL CHECK (json_valid(members_json)),
            round_number INTEGER NOT NULL DEFAULT 1,
            max_rounds INTEGER NOT NULL CHECK (max_rounds BETWEEN 1 AND 10),
            draft TEXT NOT NULL,
            threads_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(threads_json)),
            failures_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(failures_json)),
            turn_id TEXT NOT NULL,
            assigned_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(assigned_json)),
            valid_reviews INTEGER NOT NULL DEFAULT 0 CHECK (valid_reviews BETWEEN 0 AND 3),
            PRIMARY KEY (project_id, card_id, launch_id),
            FOREIGN KEY (project_id, card_id, launch_id)
                REFERENCES project_board_runs(project_id, card_id, launch_id) ON DELETE CASCADE,
            CHECK (round_number BETWEEN 1 AND max_rounds)
        );

        CREATE TABLE project_board_review_decisions (
            project_id TEXT NOT NULL,
            card_id TEXT NOT NULL,
            launch_id TEXT NOT NULL,
            comment_id TEXT NOT NULL,
            outcome TEXT NOT NULL CHECK (outcome IN ('resolved', 'accepted_risk')),
            actor_id TEXT NOT NULL,
            actor_name TEXT NOT NULL,
            round_number INTEGER NOT NULL CHECK (round_number BETWEEN 1 AND 10),
            PRIMARY KEY (project_id, card_id, launch_id, comment_id),
            FOREIGN KEY (project_id, card_id, launch_id)
                REFERENCES project_board_review(project_id, card_id, launch_id) ON DELETE CASCADE
        );
        """,
    ),
    (
        DEBATE_SCHEMA_VERSION,
        """
        DROP INDEX project_board_cards_column;
        DROP INDEX project_board_runs_card_created;
        DROP INDEX project_board_review_session;
        ALTER TABLE project_board_runs RENAME TO project_board_runs_v47;
        ALTER TABLE project_board_cards RENAME TO project_board_cards_v47;

        CREATE TABLE project_board_cards (
            project_id TEXT NOT NULL,
            id TEXT NOT NULL,
            column_id TEXT NOT NULL,
            creation_id TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT,
            taker_kind TEXT,
            taker_id TEXT,
            task_type TEXT NOT NULL DEFAULT 'task'
                CHECK (task_type IN (
                    'task', 'bug', 'feature', 'improvement', 'ideas', 'review', 'debate'
                )),
            creation_task_type TEXT NOT NULL DEFAULT 'task'
                CHECK (
                    creation_task_type IN (
                        'task', 'bug', 'feature', 'improvement', 'ideas', 'review', 'debate'
                    )
                ),
            PRIMARY KEY (project_id, id),
            UNIQUE (project_id, creation_id),
            FOREIGN KEY (project_id, column_id)
                REFERENCES project_board_columns(project_id, id) ON DELETE CASCADE,
            CHECK ((taker_kind IS NULL) = (taker_id IS NULL))
        );

        CREATE TABLE project_board_runs (
            project_id TEXT NOT NULL,
            card_id TEXT NOT NULL,
            launch_id TEXT NOT NULL,
            request_digest TEXT NOT NULL,
            task_type TEXT NOT NULL
                CHECK (task_type IN (
                    'task', 'bug', 'feature', 'improvement', 'ideas', 'review', 'debate'
                )),
            session_id TEXT NOT NULL,
            turn_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            max_proposals INTEGER CHECK (max_proposals IS NULL OR max_proposals BETWEEN 1 AND 10),
            input_result_id TEXT,
            input_snapshot_json TEXT CHECK (
                input_snapshot_json IS NULL OR json_valid(input_snapshot_json)
            ),
            scenario_status TEXT CHECK (
                scenario_status IS NULL OR
                scenario_status IN ('running', 'completed', 'failed', 'cancelled')
            ),
            scenario_phase TEXT CHECK (
                scenario_phase IS NULL OR
                scenario_phase IN (
                    'proposal', 'grouping', 'scoring', 'review', 'revision', 'decision',
                    'seed', 'critique', 'reply', 'verdict', 'new_ideas', 'waiting', 'publication'
                )
            ),
            scenario_completed_steps INTEGER CHECK (
                scenario_completed_steps IS NULL OR scenario_completed_steps >= 0
            ),
            scenario_total_steps INTEGER CHECK (
                scenario_total_steps IS NULL OR scenario_total_steps >= 1
            ),
            scenario_failure_count INTEGER NOT NULL DEFAULT 0 CHECK (scenario_failure_count >= 0),
            PRIMARY KEY (project_id, card_id, launch_id),
            FOREIGN KEY (project_id, card_id)
                REFERENCES project_board_cards(project_id, id) ON DELETE CASCADE,
            CHECK (
                (task_type = 'ideas' AND max_proposals BETWEEN 1 AND 10) OR
                (task_type <> 'ideas' AND max_proposals IS NULL)
            ),
            CHECK (
                (task_type NOT IN ('review', 'debate') AND scenario_status IS NULL AND
                 scenario_phase IS NULL AND
                 scenario_completed_steps IS NULL AND scenario_total_steps IS NULL) OR
                (task_type IN ('ideas', 'review', 'debate') AND scenario_status IS NOT NULL AND
                 scenario_phase IS NOT NULL AND scenario_completed_steps IS NOT NULL AND
                 scenario_total_steps IS NOT NULL)
            ),
            CHECK (
                scenario_phase IS NULL OR scenario_phase = 'publication' OR
                (task_type = 'ideas' AND scenario_phase IN ('proposal', 'grouping', 'scoring')) OR
                (task_type = 'review' AND scenario_phase IN ('review', 'revision', 'decision')) OR
                (task_type = 'debate' AND scenario_phase IN (
                    'seed', 'critique', 'reply', 'verdict', 'new_ideas', 'waiting'
                ))
            )
        );

        INSERT INTO project_board_cards
            (project_id, id, column_id, creation_id, title, description, taker_kind, taker_id,
             task_type, creation_task_type)
        SELECT project_id, id, column_id, creation_id, title, description, taker_kind, taker_id,
               task_type, creation_task_type
        FROM project_board_cards_v47;
        INSERT INTO project_board_runs
            (project_id, card_id, launch_id, request_digest, task_type, session_id, turn_id,
             created_at, max_proposals, input_result_id, input_snapshot_json, scenario_status,
             scenario_phase, scenario_completed_steps, scenario_total_steps, scenario_failure_count)
        SELECT project_id, card_id, launch_id, request_digest, task_type, session_id, turn_id,
               created_at, max_proposals, input_result_id, input_snapshot_json, scenario_status,
               scenario_phase, scenario_completed_steps, scenario_total_steps,
               scenario_failure_count
        FROM project_board_runs_v47;
        DROP TABLE project_board_runs_v47;
        DROP TABLE project_board_cards_v47;

        CREATE INDEX project_board_cards_column ON project_board_cards(project_id, column_id);
        CREATE INDEX project_board_runs_card_created
            ON project_board_runs(project_id, card_id, created_at DESC, launch_id DESC);
        CREATE UNIQUE INDEX project_board_review_session
            ON project_board_runs(session_id) WHERE task_type = 'review';

        CREATE UNIQUE INDEX project_board_debate_session
            ON project_board_runs(session_id) WHERE task_type = 'debate';

        CREATE TABLE project_board_debate (
            project_id TEXT NOT NULL,
            card_id TEXT NOT NULL,
            launch_id TEXT NOT NULL,
            message_id TEXT NOT NULL,
            members_json TEXT NOT NULL CHECK (json_valid(members_json)),
            round_number INTEGER NOT NULL DEFAULT 1,
            max_rounds INTEGER NOT NULL CHECK (max_rounds BETWEEN 1 AND 10),
            progress_json TEXT NOT NULL CHECK (json_valid(progress_json)),
            responses_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(responses_json)),
            turn_id TEXT,
            PRIMARY KEY (project_id, card_id, launch_id),
            FOREIGN KEY (project_id, card_id, launch_id)
                REFERENCES project_board_runs(project_id, card_id, launch_id) ON DELETE CASCADE,
            CHECK (round_number BETWEEN 1 AND max_rounds)
        );

        CREATE TABLE project_board_debate_continuations (
            project_id TEXT NOT NULL,
            card_id TEXT NOT NULL,
            launch_id TEXT NOT NULL,
            round_number INTEGER NOT NULL CHECK (round_number BETWEEN 1 AND 10),
            actor_id TEXT NOT NULL,
            request_json TEXT NOT NULL CHECK (json_valid(request_json)),
            PRIMARY KEY (project_id, card_id, launch_id, round_number),
            FOREIGN KEY (project_id, card_id, launch_id)
                REFERENCES project_board_debate(project_id, card_id, launch_id) ON DELETE CASCADE
        );
        """,
    ),
    (
        BOARD_EDIT_SCHEMA_VERSION,
        """
        ALTER TABLE project_board_cards ADD COLUMN revision INTEGER NOT NULL DEFAULT 1
            CHECK (revision >= 1);
        ALTER TABLE project_board_cards ADD COLUMN creation_title TEXT NOT NULL DEFAULT '';
        ALTER TABLE project_board_cards ADD COLUMN creation_description TEXT;
        UPDATE project_board_cards SET creation_title = title, creation_description = description;

        CREATE TABLE project_board_edit_requests (
            request_id TEXT PRIMARY KEY REFERENCES tool_approval_requests(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            card_id TEXT NOT NULL,
            revision INTEGER NOT NULL CHECK (revision >= 1),
            intended_user_kind TEXT NOT NULL,
            intended_user_id TEXT NOT NULL,
            preview_json TEXT NOT NULL CHECK (json_valid(preview_json)),
            edit_outcome TEXT CHECK (edit_outcome IN ('applied', 'denied', 'stale')),
            receipt_json TEXT CHECK (receipt_json IS NULL OR json_valid(receipt_json))
        );
        CREATE INDEX project_board_edit_requests_card_revision
            ON project_board_edit_requests(project_id, card_id, revision)
            WHERE edit_outcome IS NULL;
        """,
    ),
    (
        TASK_SESSION_LINK_SCHEMA_VERSION,
        """
        CREATE TABLE session_resource_ids (
            kind TEXT NOT NULL CHECK (kind IN ('project', 'session', 'card', 'event')),
            id TEXT NOT NULL,
            PRIMARY KEY (kind, id)
        );
        INSERT INTO session_resource_ids
            SELECT 'project', id FROM projects
            UNION SELECT 'session', id FROM sessions
            UNION SELECT 'session', session_id FROM project_board_runs
            UNION SELECT 'card', id FROM project_board_cards;

        CREATE TABLE project_board_card_aliases (
            project_id TEXT NOT NULL,
            alias_id TEXT NOT NULL,
            card_id TEXT NOT NULL,
            PRIMARY KEY (project_id, alias_id),
            FOREIGN KEY (project_id, card_id)
                REFERENCES project_board_cards(project_id, id) ON DELETE CASCADE
        );

        ALTER TABLE sessions ADD COLUMN task_title_eligible INTEGER NOT NULL DEFAULT 0
            CHECK (task_title_eligible IN (0, 1));
        UPDATE sessions SET task_title_eligible = 1
        WHERE title = '' AND NOT EXISTS (
            SELECT 1 FROM project_board_runs AS run WHERE run.session_id = sessions.id
        );

        CREATE TABLE task_session_links (
            project_id TEXT NOT NULL,
            card_id TEXT NOT NULL,
            session_id TEXT NOT NULL,
            first_at TEXT NOT NULL,
            latest_at TEXT NOT NULL,
            PRIMARY KEY (card_id, session_id),
            FOREIGN KEY (project_id, card_id)
                REFERENCES project_board_cards(project_id, id) ON DELETE CASCADE
        );
        CREATE INDEX task_session_links_by_session
            ON task_session_links(session_id, latest_at DESC, card_id);
        CREATE INDEX task_session_links_by_card
            ON task_session_links(card_id, latest_at DESC, session_id);
        CREATE INDEX task_session_links_owner
            ON task_session_links(project_id, card_id);

        CREATE TABLE task_session_events (
            id TEXT PRIMARY KEY NOT NULL,
            card_id TEXT NOT NULL,
            session_id TEXT NOT NULL,
            origin TEXT NOT NULL CHECK (origin IN ('run', 'creation', 'take', 'take_into_chat')),
            operation_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            message_id TEXT,
            UNIQUE (card_id, session_id, origin, operation_id),
            FOREIGN KEY (card_id, session_id)
                REFERENCES task_session_links(card_id, session_id) ON DELETE CASCADE
        );
        CREATE INDEX task_session_events_by_pair
            ON task_session_events(card_id, session_id, created_at DESC, id);

        CREATE TABLE task_chat_receipts (
            session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
            actor_kind TEXT NOT NULL,
            actor_id TEXT NOT NULL,
            request_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            card_id TEXT NOT NULL,
            recipient_ids TEXT NOT NULL,
            turn_json TEXT NOT NULL,
            PRIMARY KEY (session_id, actor_kind, actor_id, request_id),
            FOREIGN KEY (project_id, card_id)
                REFERENCES project_board_cards(project_id, id) ON DELETE CASCADE
        );
        CREATE INDEX task_chat_receipts_by_card ON task_chat_receipts(project_id, card_id);
        """,
    ),
    (
        BOARD_RESULT_SCHEMA_VERSION,
        """
        ALTER TABLE project_board_results RENAME TO project_board_results_v50;
        CREATE TABLE project_board_results (
            id TEXT PRIMARY KEY NOT NULL,
            project_id TEXT NOT NULL,
            card_id TEXT NOT NULL,
            launch_id TEXT,
            session_id TEXT,
            created_at TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (trim(kind) <> ''),
            author_json TEXT CHECK (author_json IS NULL OR json_valid(author_json)),
            summary TEXT CHECK (summary IS NULL OR trim(summary, char(9,10,11,12,13,32)) <> ''),
            document_json TEXT CHECK (
                CASE WHEN document_json IS NULL THEN 1
                     WHEN json_valid(document_json) THEN
                         json_type(document_json) = 'object' AND json(document_json) <> '{}'
                     ELSE 0 END
            ),
            CHECK (document_json IS NOT NULL OR summary IS NOT NULL),
            CHECK (
                (launch_id IS NULL AND session_id IS NULL) OR
                (launch_id IS NOT NULL AND session_id IS NOT NULL AND
                 trim(launch_id, char(9,10,11,12,13,32)) <> '' AND
                 trim(session_id, char(9,10,11,12,13,32)) <> '')
            ),
            CHECK (
                kind NOT IN ('ideas', 'review', 'debate') OR
                (document_json IS NOT NULL AND launch_id IS NOT NULL AND session_id IS NOT NULL)
            ),
            UNIQUE (project_id, id),
            UNIQUE (project_id, card_id, launch_id),
            FOREIGN KEY (project_id, card_id)
                REFERENCES project_board_cards(project_id, id) ON DELETE CASCADE,
            FOREIGN KEY (project_id, card_id, launch_id)
                REFERENCES project_board_runs(project_id, card_id, launch_id) ON DELETE CASCADE
        );
        INSERT INTO project_board_results
            (id, project_id, card_id, launch_id, session_id, created_at, kind, document_json)
        SELECT id, project_id, card_id, launch_id, session_id, created_at,
               CASE
                   WHEN json_type(document_json, '$.kind') IS NULL THEN 'ideas'
                   WHEN json_extract(document_json, '$.kind') IN ('ideas', 'review', 'debate')
                       THEN json_extract(document_json, '$.kind')
               END,
               document_json
        FROM project_board_results_v50;
        DROP TABLE project_board_results_v50;
        CREATE INDEX project_board_results_project_created
            ON project_board_results(project_id, created_at DESC, id DESC);
        """,
    ),
    (
        BOARD_WORK_SCHEMA_VERSION,
        """
        ALTER TABLE project_board_results ADD COLUMN sequence INTEGER CHECK (sequence > 0);
        ALTER TABLE project_board_results ADD COLUMN outcome TEXT NOT NULL DEFAULT 'completed'
            CHECK (outcome IN ('completed', 'failed', 'cancelled'));
        ALTER TABLE project_board_results ADD COLUMN worker_id TEXT
            CHECK (worker_id IS NULL OR trim(worker_id) <> '');
        ALTER TABLE project_board_results ADD COLUMN worker_json TEXT CHECK (
            (worker_id IS NULL AND worker_json IS NULL AND outcome = 'completed') OR
            (worker_id IS NOT NULL AND worker_json IS NOT NULL AND json_valid(worker_json)
             AND json_extract(worker_json, '$.id') IS worker_id AND summary IS NOT NULL
             AND (outcome = 'completed' OR (kind = 'text' AND document_json IS NULL)))
        );
        WITH ordered AS (
            SELECT id, row_number() OVER (
                PARTITION BY project_id, card_id ORDER BY created_at, id
            ) AS sequence
            FROM project_board_results
        )
        UPDATE project_board_results
        SET sequence = (SELECT sequence FROM ordered WHERE ordered.id = project_board_results.id);
        CREATE UNIQUE INDEX project_board_results_card_sequence
            ON project_board_results(project_id, card_id, sequence DESC);
        CREATE UNIQUE INDEX project_board_results_worker
            ON project_board_results(worker_id) WHERE worker_id IS NOT NULL;
        CREATE TRIGGER project_board_result_sequence_required
        BEFORE INSERT ON project_board_results
        WHEN new.sequence IS NULL
        BEGIN
            SELECT raise(ABORT, 'board result sequence is required');
        END;

        ALTER TABLE project_board_runs ADD COLUMN worker_id TEXT;
        ALTER TABLE task_chat_receipts ADD COLUMN worker_id TEXT;

        CREATE TABLE project_board_workers (
            id TEXT PRIMARY KEY NOT NULL CHECK (trim(id) <> ''),
            project_id TEXT NOT NULL,
            card_id TEXT NOT NULL,
            session_id TEXT,
            launch_id TEXT,
            turn_id TEXT,
            input_message_id TEXT,
            worker_json TEXT NOT NULL CHECK (
                json_valid(worker_json) AND json_extract(worker_json, '$.id') IS id
                AND json_extract(worker_json, '$.session_id') IS session_id
                AND json_extract(worker_json, '$.launch_id') IS launch_id
            ),
            title TEXT NOT NULL,
            description TEXT,
            result_ceiling INTEGER NOT NULL CHECK (result_ceiling >= 0),
            UNIQUE (project_id, card_id, launch_id),
            FOREIGN KEY (project_id, card_id)
                REFERENCES project_board_cards(project_id, id) ON DELETE CASCADE,
            FOREIGN KEY (project_id, card_id, launch_id)
                REFERENCES project_board_runs(project_id, card_id, launch_id) ON DELETE CASCADE,
            CHECK (session_id IS NOT NULL OR (
                launch_id IS NULL AND turn_id IS NULL AND input_message_id IS NULL
            ))
        );
        CREATE INDEX project_board_workers_card ON project_board_workers(project_id, card_id);
        CREATE INDEX project_board_workers_turn ON project_board_workers(session_id, turn_id);
        CREATE INDEX project_board_workers_input
            ON project_board_workers(session_id, input_message_id);
        CREATE TABLE project_board_work_receipts (
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            actor_kind TEXT NOT NULL,
            actor_id TEXT NOT NULL,
            operation TEXT NOT NULL
                CHECK (operation IN ('take', 'agent_take', 'finish', 'agent_finish')),
            request_id TEXT NOT NULL CHECK (trim(request_id) <> ''),
            input_json TEXT NOT NULL CHECK (json_valid(input_json)),
            receipt_json TEXT NOT NULL CHECK (json_valid(receipt_json)),
            PRIMARY KEY (project_id, actor_kind, actor_id, operation, request_id)
        );
        """,
    ),
    (
        BOARD_RELATIONS_SCHEMA_VERSION,
        """
        ALTER TABLE project_board_workers
            ADD COLUMN relations_json TEXT NOT NULL DEFAULT '[]'
            CHECK (
                json_valid(relations_json) AND json_type(relations_json) = 'array'
            );

        ALTER TABLE project_board_cards
            ADD COLUMN creation_relations_json TEXT NOT NULL DEFAULT '[]'
            CHECK (
                json_valid(creation_relations_json) AND json_type(creation_relations_json) = 'array'
            );

        CREATE TABLE project_board_relation_ids (
            id TEXT PRIMARY KEY NOT NULL
        );
        CREATE TABLE project_board_relations (
            id TEXT PRIMARY KEY NOT NULL REFERENCES project_board_relation_ids(id),
            project_id TEXT NOT NULL,
            subject_id TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('derived_from', 'depends_on', 'related_to')),
            object_id TEXT NOT NULL,
            reason TEXT NOT NULL CHECK (trim(reason) <> ''),
            created_at TEXT NOT NULL,
            origin_json TEXT CHECK (origin_json IS NULL OR json_valid(origin_json)),
            source_worker_id TEXT,
            source_result_id TEXT REFERENCES project_board_results(id) ON DELETE CASCADE,
            occurrence TEXT GENERATED ALWAYS AS (
                CASE
                    WHEN source_worker_id IS NOT NULL THEN 'worker:' || source_worker_id
                    WHEN source_result_id IS NOT NULL THEN 'result:' || source_result_id
                    ELSE ''
                END
            ) STORED,
            CHECK (subject_id <> object_id),
            CHECK (kind <> 'related_to' OR subject_id < object_id),
            CHECK (
                kind = 'derived_from' OR (source_worker_id IS NULL AND source_result_id IS NULL)
            ),
            UNIQUE (project_id, subject_id, kind, object_id, occurrence),
            FOREIGN KEY (project_id, subject_id)
                REFERENCES project_board_cards(project_id, id) ON DELETE CASCADE,
            FOREIGN KEY (project_id, object_id)
                REFERENCES project_board_cards(project_id, id) ON DELETE CASCADE
        );
        CREATE INDEX project_board_relations_object
            ON project_board_relations(project_id, object_id);
        CREATE INDEX project_board_relations_worker
            ON project_board_relations(source_worker_id, project_id, object_id)
            WHERE source_result_id IS NULL AND source_worker_id IS NOT NULL;

        CREATE TABLE project_board_relation_reviews (
            id TEXT PRIMARY KEY NOT NULL,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
            review_json TEXT NOT NULL CHECK (json_valid(review_json)),
            decision TEXT CHECK (decision IN ('allow_once', 'deny')),
            resolution_json TEXT CHECK (resolution_json IS NULL OR json_valid(resolution_json)),
            CHECK ((decision IS NULL) = (resolution_json IS NULL))
        );
        CREATE INDEX project_board_relation_reviews_session
            ON project_board_relation_reviews(session_id);
        """,
    ),
    (
        BOARD_RUN_SKILL_SCHEMA_VERSION,
        """
        ALTER TABLE project_board_runs ADD COLUMN skill_ref TEXT;
        ALTER TABLE project_board_runs ADD COLUMN skill_name TEXT
            CHECK (
                (skill_ref IS NULL AND skill_name IS NULL)
                OR (skill_ref IS NOT NULL AND skill_name IS NOT NULL
                    AND length(skill_ref) > 1 AND length(skill_name) > 0)
            );
        """,
    ),
    (
        LOADED_SKILL_SCHEMA_VERSION,
        """
        ALTER TABLE messages ADD COLUMN loaded_skill_id TEXT
            CHECK (loaded_skill_id IS NULL OR (role = 'tool' AND length(loaded_skill_id) > 0));
        """,
    ),
    (
        BOARD_ARTIFACT_SCHEMA_VERSION,
        """
        ALTER TABLE project_board_cards ADD COLUMN creation_artifacts_json
            TEXT NOT NULL DEFAULT '[]'
            CHECK (json_valid(creation_artifacts_json)
                   AND json_type(creation_artifacts_json) = 'array');

        CREATE UNIQUE INDEX project_board_results_artifact_owner
            ON project_board_results(project_id, card_id, id);

        CREATE TABLE project_board_artifact_ids (id TEXT PRIMARY KEY NOT NULL);

        CREATE TABLE project_board_artifacts (
            id TEXT PRIMARY KEY NOT NULL,
            project_id TEXT NOT NULL,
            card_id TEXT NOT NULL,
            result_id TEXT,
            archived INTEGER NOT NULL CHECK (archived IN (0, 1)),
            change_name TEXT NOT NULL,
            link_json TEXT NOT NULL CHECK (
                json_valid(link_json)
                AND json_extract(link_json, '$.id') IS id
                AND json_extract(link_json, '$.project_id') IS project_id
                AND json_extract(link_json, '$.card_id') IS card_id
                AND json_extract(link_json, '$.result_id') IS result_id
                AND json_extract(link_json, '$.reference.archived') IS archived
                AND json_extract(link_json, '$.reference.change') IS change_name
            ),
            FOREIGN KEY (project_id, card_id)
                REFERENCES project_board_cards(project_id, id) ON DELETE CASCADE,
            FOREIGN KEY (project_id, card_id, result_id)
                REFERENCES project_board_results(project_id, card_id, id) ON DELETE CASCADE
        );

        CREATE INDEX project_board_artifacts_owner
            ON project_board_artifacts(project_id, card_id, result_id);
        CREATE INDEX project_board_artifacts_change
            ON project_board_artifacts(project_id, archived, change_name);

        CREATE TABLE project_board_artifact_attach_receipts (
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            session_id TEXT NOT NULL,
            operation_id TEXT NOT NULL,
            input_json TEXT NOT NULL CHECK (json_valid(input_json)),
            receipt_json TEXT NOT NULL CHECK (json_valid(receipt_json)),
            PRIMARY KEY (project_id, session_id, operation_id)
        );
        """,
    ),
    (
        BOARD_ARTIFACT_REVIEW_SCHEMA_VERSION,
        """
        ALTER TABLE project_board_workers ADD COLUMN artifacts_json TEXT NOT NULL DEFAULT '[]'
            CHECK (json_valid(artifacts_json) AND json_type(artifacts_json) = 'array');
        ALTER TABLE tool_approval_requests ADD COLUMN artifact_preview_json TEXT
            CHECK (artifact_preview_json IS NULL OR json_valid(artifact_preview_json));
        ALTER TABLE tool_approval_requests ADD COLUMN artifact_outcome TEXT
            CHECK (artifact_outcome IN ('applied', 'denied', 'stale'));
        """,
    ),
)

# Child rows use composed sequence positions, so the same cursor works across
# every ancestor cut and the local suffix.
_BRANCH_HISTORY = """
    WITH RECURSIVE ancestry(id, ceiling) AS (
        SELECT ?, NULL
        UNION ALL
        SELECT edge.parent_session_id, MIN(COALESCE(ancestry.ceiling, edge.message_position),
                                           edge.message_position)
        FROM ancestry JOIN session_lineage AS edge ON edge.session_id = ancestry.id
    ),
    visible_messages AS (
        SELECT m.* FROM ancestry JOIN messages AS m ON m.session_id = ancestry.id
        WHERE ancestry.ceiling IS NULL OR m.seq <= ancestry.ceiling
    )
"""


_BRANCH_COMMAND_HISTORY = """
    WITH RECURSIVE command_ancestry(id, events, invocations, results) AS (
        SELECT ?, NULL, NULL, NULL
        UNION ALL
        SELECT edge.parent_session_id,
               MIN(COALESCE(parent.events, edge.event_position), edge.event_position),
               MIN(COALESCE(parent.invocations, edge.invocation_position),
                   edge.invocation_position),
               MIN(COALESCE(parent.results, edge.result_position), edge.result_position)
        FROM command_ancestry AS parent
        JOIN session_lineage AS edge ON edge.session_id = parent.id
    )
"""


_BRANCH_PARTICIPANTS = """
    WITH RECURSIVE ancestry(id) AS (
        SELECT ?
        UNION ALL
        SELECT edge.parent_session_id
        FROM ancestry JOIN session_lineage AS edge ON edge.session_id = ancestry.id
    )
    SELECT participant.session_id, participant.id, participant.kind, participant.agent_id,
           participant.position
    FROM ancestry JOIN session_participants AS participant
      ON participant.session_id = ancestry.id
"""


_MESSAGE_IS_VISIBLE = """
(
    role != 'assistant'
    OR EXISTS (
        SELECT 1 FROM json_each(content_json) AS part
        WHERE COALESCE(json_extract(part.value, '$.type'), '')
            NOT IN ('text', 'reasoning')
            OR length(trim(
                COALESCE(json_extract(part.value, '$.text'), ''),
                char(9) || char(10) || char(11) || char(12) || char(13) || ' '
            )) > 0
    )
    OR json_array_length(COALESCE(tool_calls, '[]')) > 0
    OR COALESCE(json_extract(generation_json, '$.usage.prompt_tokens'), 0) > 0
    OR COALESCE(
        json_extract(generation_json, '$.usage.completion_tokens'), 0
    ) > 0
    OR (
        NULLIF(
            trim(
                json_extract(generation_json, '$.finish_reason'),
                char(9) || char(10) || char(11) || char(12) || char(13) || ' '
            ),
            ''
        ) IS NOT NULL
        AND trim(
            json_extract(generation_json, '$.finish_reason'),
            char(9) || char(10) || char(11) || char(12) || char(13) || ' '
        ) != 'stop'
    )
)
"""


def _message_history() -> str:
    if SCHEMA_VERSION < BRANCH_SCHEMA_VERSION:
        return "WITH visible_messages AS (SELECT * FROM messages WHERE session_id = ?) "
    return _BRANCH_HISTORY


_SKILL_SELECT = """
    SELECT s.id, s.name, s.description, s.body, s.project_label,
        COALESCE((SELECT json_group_array(json_object('path', f.path, 'content', f.content))
                  FROM skill_files AS f WHERE f.skill_id = s.id), '[]') AS files_json,
        s.provenance_json
    FROM skills AS s
"""


def _agent_select() -> str:
    settings = (
        """role_id, role_settings,
        (SELECT json_array(id, name, overrides, archived) FROM agent_roles
         WHERE id = agents.role_id) AS selected_role,"""
        if SCHEMA_VERSION >= AGENT_ROLE_SCHEMA_VERSION
        else "NULL AS role_id, NULL AS role_settings, NULL AS selected_role,"
    )
    return f"""
    SELECT id, config, project_label, archived, workspace_id, {settings}
        (SELECT json_group_array(json_array(kind, skill_id, reference)) FROM (
            SELECT kind, skill_id, reference FROM agent_skill_attachments
            WHERE agent_id = agents.id ORDER BY position
        )) AS skill_attachments
    FROM agents
"""


_OLD_MEMORY_READ_KEYS = ("memory_read", "memory_search")
_OLD_MEMORY_READ_DEFAULTS = dict.fromkeys(_OLD_MEMORY_READ_KEYS, True)


def _collapse_memory_read_order(names: Iterable[str]) -> tuple[str, ...]:
    return tuple(
        dict.fromkeys("memory_read" if key in _OLD_MEMORY_READ_KEYS else key for key in names)
    )


def _collapse_memory_read_overrides(values: dict, parent: Mapping[str, bool]) -> bool:
    tools = values.get("tools", {})
    if not any(key in tools for key in _OLD_MEMORY_READ_KEYS):
        return False
    enabled = any(tools.get(key, parent[key]) for key in _OLD_MEMORY_READ_KEYS)
    tools.pop("memory_search", None)
    tools["memory_read"] = enabled
    return True


def _load_role_settings(role_id: str | None, payload: str | None) -> AgentRoleSettings | None:
    if payload is None:
        return None
    data = json.loads(payload)
    return AgentRoleSettings(
        role_id=RoleId(role_id) if role_id is not None else None,
        overrides=AgentSettingValues(**data["overrides"]),
        order=SettingOrder(**{key: tuple(value) for key, value in data["order"].items()}),
    )


def _load_selected_role(payload: str | None) -> AgentRole | None:
    if payload is None:
        return None
    role_id, name, overrides, archived = json.loads(payload)
    return AgentRole(
        RoleId(role_id), name, AgentSettingValues(**json.loads(overrides)), bool(archived)
    )


def _dump_role_settings(settings: AgentRoleSettings) -> str:
    return json.dumps(
        {"overrides": settings.overrides.to_dict(), "order": asdict(settings.order)},
        ensure_ascii=False,
    )


def _agent_to_json(agent: Agent | AgentConfig) -> str:
    data = {
        "id": agent.id,
        "name": agent.name,
        "system_prompt": agent.system_prompt,
        "max_steps": agent.max_steps,
        "backend_id": agent.backend_id,
        "model": agent.model,
        "workspace_id": getattr(agent, "workspace_id", None),
    }
    if agent.integration_ids:
        data["integration_ids"] = list(agent.integration_ids)
    if agent.memory_tools:
        data["memory_tools"] = list(agent.memory_tools)
    if agent.memory_save_on_events is not None:
        data["memory_save_on_events"] = agent.memory_save_on_events
    if agent.system_information_enabled:
        data["system_information_enabled"] = True
    if agent.change_plans_enabled:
        data["change_plans_enabled"] = True
    if agent.capability_ceiling is not None:
        data["capability_ceiling"] = list(agent.capability_ceiling)
    if agent.delegation != DelegationSettings():
        data["delegation"] = asdict(agent.delegation)
    if isinstance(agent, AgentConfig):
        data["skill_names"] = list(agent.skill_names)
        if agent.skills:
            data["skills"] = [asdict(skill) for skill in agent.skills]
    return json.dumps(data, ensure_ascii=False)


def _agent_from_json(text: str | None) -> AgentConfig | None:
    if not text:
        return None
    data = json.loads(text)
    agent_id = data.get("id")
    if not isinstance(agent_id, str) or not agent_id:
        # A snapshot without a usable id identifies no agent, so legacy history
        # that carries one cannot name an author.
        return None
    try:
        max_steps = int(data.get("max_steps", 100))
    except (TypeError, ValueError):
        max_steps = 100
    ceiling = data.get("capability_ceiling")
    if ceiling is not None and not isinstance(ceiling, list):
        raise StorageError("invalid stored agent capability ceiling")
    delegation = data.get("delegation", {})
    return AgentConfig(
        delegation=DelegationSettings(
            executors=tuple(DelegationExecutor(**item) for item in delegation.get("executors", ())),
            max_active=delegation.get("max_active", 3),
            max_depth=delegation.get("max_depth", 2),
        ),
        id=agent_id,
        name=data.get("name", ""),
        system_prompt=data.get("system_prompt", ""),
        max_steps=max_steps,
        backend_id=data.get("backend_id", "stub"),
        model=data.get("model"),
        skills=tuple(Skill(**skill) for skill in data.get("skills", ())),
        workspace_id=data.get("workspace_id"),
        skill_names=tuple(data.get("skill_names", ())),
        integration_ids=tuple(data.get("integration_ids", ())),
        memory_tools=_collapse_memory_read_order(data.get("memory_tools", ())),
        memory_save_on_events=data.get("memory_save_on_events"),
        system_information_enabled=data.get("system_information_enabled") is True,
        change_plans_enabled=data.get("change_plans_enabled") is True,
        capability_ceiling=tuple(ceiling) if ceiling is not None else None,
    )


def _stored_agent_id(text: str | None) -> str | None:
    """Read the agent id from a stored agent snapshot, if it is recoverable."""
    agent = _agent_from_json(text)
    return agent.id if agent is not None else None


def _tool_calls_to_json(tool_calls: tuple[ToolCall, ...]) -> str:
    calls = []
    for call in tool_calls:
        data = {"id": call.id, "name": call.name, "arguments": dict(call.arguments)}
        if call.label is not None:
            data["label"] = call.label
        if call.participant_id is not None:
            data["participant_id"] = call.participant_id
        if call.approval_id is not None:
            data["approval_id"] = call.approval_id
        calls.append(data)
    return json.dumps(calls, ensure_ascii=False)


def _tool_calls_from_json(text: str | None) -> tuple[ToolCall, ...]:
    if not text:
        return ()
    data = json.loads(text)
    return tuple(
        ToolCall(
            id=item["id"],
            name=item["name"],
            arguments=item.get("arguments", {}),
            label=item.get("label"),
            participant_id=item.get("participant_id"),
            approval_id=item.get("approval_id"),
        )
        for item in data
    )


def _request_to_json(request: UserInputRequest) -> str:
    return json.dumps(
        {
            "id": request.id,
            "questions": [
                {
                    "id": question.id,
                    "text": question.text,
                    "mode": question.mode.value,
                    "options": [
                        {
                            "id": option.id,
                            "label": option.label,
                            "description": option.description,
                        }
                        for option in question.options
                    ],
                }
                for question in request.questions
            ],
        },
        ensure_ascii=False,
    )


def _request_from_json(text: str) -> UserInputRequest:
    data = json.loads(text)
    return UserInputRequest(
        id=data["id"],
        questions=tuple(
            UserQuestion(
                id=question["id"],
                text=question["text"],
                mode=ChoiceMode(question["mode"]),
                options=tuple(
                    QuestionOption(
                        id=option["id"],
                        label=option["label"],
                        description=option.get("description"),
                    )
                    for option in question["options"]
                ),
            )
            for question in data["questions"]
        ),
    )


def _answer_to_json(answer: UserInputAnswer) -> str:
    return json.dumps(
        {
            "request_id": answer.request_id,
            "answers": [
                {"question_id": item.question_id, "option_ids": list(item.option_ids)}
                if isinstance(item, OptionAnswer)
                else {"question_id": item.question_id, "text": item.text}
                for item in answer.answers
            ],
        },
        ensure_ascii=False,
    )


def _answer_from_json(text: str | None) -> UserInputAnswer | None:
    if not text:
        return None
    data = json.loads(text)
    return UserInputAnswer(
        request_id=data["request_id"],
        answers=tuple(
            OptionAnswer(question_id=item["question_id"], option_ids=tuple(item["option_ids"]))
            if "option_ids" in item
            else TextAnswer(question_id=item["question_id"], text=item["text"])
            for item in data["answers"]
        ),
    )


_USER_INPUT_COLUMNS = (
    "turn_id, session_id, request_id, call_id, phase, request_json, answer_json, "
    "actor_kind, actor_id, history_position, continuation_json, created_at, updated_at"
)


def _row_to_user_input(row) -> UserInputCheckpoint:
    phase = UserInputPhase(row["phase"])
    answer = _answer_from_json(row["answer_json"])
    # A ready continuation records its typed outcome; a dismissal carries no
    # answer text, so the row derives the outcome from the accepted answer.
    outcome = None
    if phase is UserInputPhase.ready:
        outcome = UserInputOutcome.answered if answer is not None else UserInputOutcome.dismissed
    return UserInputCheckpoint(
        turn_id=row["turn_id"],
        session_id=row["session_id"],
        request_id=row["request_id"],
        call_id=row["call_id"],
        request=_request_from_json(row["request_json"]),
        phase=phase,
        actor=Author(kind=row["actor_kind"], id=row["actor_id"]),
        history_position=int(row["history_position"]),
        answer=answer,
        outcome=outcome,
        continuation=json.loads(row["continuation_json"]) if row["continuation_json"] else None,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _requested_board_skill(row: aiosqlite.Row) -> BoardRequestedSkill | None:
    if "skill_ref" in row.keys() and row["skill_ref"] is not None:
        return BoardRequestedSkill(row["skill_ref"], row["skill_name"])
    return None


def _board_result_select() -> str:
    if SCHEMA_VERSION < BOARD_RUN_SKILL_SCHEMA_VERSION:
        return "SELECT result.* FROM project_board_results AS result"
    return """
        SELECT result.*, run.skill_ref, run.skill_name
        FROM project_board_results AS result
        LEFT JOIN project_board_runs AS run
          ON (run.project_id, run.card_id, run.launch_id) =
             (result.project_id, result.card_id, result.launch_id)
         AND run.worker_id = result.worker_id AND run.session_id = result.session_id
    """


def _board_result_document_join() -> str:
    if SCHEMA_VERSION >= BOARD_WORK_SCHEMA_VERSION:
        return "AND result.outcome = 'completed' AND result.kind IN ('ideas', 'review', 'debate')"
    if SCHEMA_VERSION >= BOARD_RESULT_SCHEMA_VERSION:
        return "AND result.kind IN ('ideas', 'review', 'debate')"
    return ""


def _parse_cursor(cursor: str) -> tuple[str, str]:
    """Parse an opaque cursor into (updated_at_iso, id)."""
    try:
        cursor_updated, cursor_id = cursor.split("|", 1)
    except ValueError as exc:
        raise StorageError(f"invalid cursor: {cursor}") from exc
    # Validate the timestamp portion is parseable ISO 8601.
    datetime.fromisoformat(cursor_updated)
    return cursor_updated, cursor_id


def _sortable_timestamp(value: str) -> str:
    timestamp = datetime.fromisoformat(value)
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=UTC)
    return timestamp.astimezone(UTC).isoformat(timespec="microseconds")


def _stored_change_plan(row: aiosqlite.Row) -> PendingChangePlan:
    return PendingChangePlan(
        id=row["id"],
        session_id=row["session_id"],
        turn_id=row["turn_id"],
        proposer_id=row["proposer_id"],
        reviewer_id=row["reviewer_id"],
        payload_json=row["payload_json"],
        created_at=row["created_at"],
        review_json=row["review_json"],
        revisions_json=row["revisions_json"],
    )


def _plan_journal_entry(row: aiosqlite.Row) -> PlanJournalEntry:
    return PlanJournalEntry(
        row["plan_id"],
        row["item_key"],
        row["sequence"],
        PlanItemState(row["state"]),
        row["details_json"],
    )


class SqliteSessionStore:
    """Durable session storage backed by SQLite.

    Each operation opens its own connection, so no background worker thread is
    kept alive for the lifetime of the store.
    """

    def __init__(
        self,
        path: str | Path,
        clock: Clock | None = None,
        ids: IdGenerator | None = None,
    ) -> None:
        self._path = Path(path)
        self._clock = clock or SystemClock()
        self._ids = ids or Uuid4IdGenerator()
        self._setup_lock = asyncio.Lock()
        self._configuration_connection: ContextVar[
            tuple[asyncio.Task, aiosqlite.Connection] | None
        ] = ContextVar("configuration_connection", default=None)

    def _active_configuration_connection(self) -> aiosqlite.Connection | None:
        active = self._configuration_connection.get()
        return active[1] if active is not None and active[0] is asyncio.current_task() else None

    @asynccontextmanager
    async def configuration_transaction(self) -> AsyncIterator[None]:
        """Serialize reviewed database changes and their journal in one transaction."""
        if (active := self._active_configuration_connection()) is not None:
            await active.execute("SAVEPOINT configuration_item")
            try:
                yield
            except BaseException:
                await active.execute("ROLLBACK TO configuration_item")
                raise
            finally:
                await active.execute("RELEASE configuration_item")
            return
        async with self._agent_transaction() as conn:
            task = asyncio.current_task()
            assert task is not None
            token = self._configuration_connection.set((task, conn))
            try:
                yield
            finally:
                self._configuration_connection.reset(token)

    @property
    def db_path(self) -> Path:
        """The session database file path."""
        return self._path

    @asynccontextmanager
    async def _connect(self) -> AsyncIterator[aiosqlite.Connection]:
        active = self._active_configuration_connection()
        if active is not None:
            yield active
            return
        try:
            self._ensure_permissions()
            conn = await aiosqlite.connect(str(self._path), timeout=5.0)
            conn.row_factory = aiosqlite.Row
            try:
                async with self._setup_lock:
                    await self._apply_settings(conn)
                    await self._apply_migrations(conn)
                yield conn
            finally:
                await conn.close()
        except (StorageError, OSError, sqlite3.Error) as exc:
            report_server_error("storage", "session_database", error=exc)
            raise

    @asynccontextmanager
    async def _agent_transaction(self) -> AsyncIterator[aiosqlite.Connection]:
        active = self._active_configuration_connection()
        if active is not None:
            yield active
            return
        async with self._connect() as conn:
            await conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
                await conn.commit()
            except BaseException:
                await conn.rollback()
                raise

    def _ensure_permissions(self) -> None:
        parent = self._path.parent
        parent.mkdir(parents=True, exist_ok=True)
        os.chmod(parent, 0o700)
        created = not self._path.exists()
        if created:
            # Create the empty file with restrictive permissions before SQLite
            # opens it with the default umask.
            self._path.touch(mode=0o600)
        os.chmod(self._path, 0o600)

    @staticmethod
    async def _has_table(conn: aiosqlite.Connection, name: str) -> bool:
        cursor = await conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
        )
        return await cursor.fetchone() is not None

    @staticmethod
    async def _has_column(conn: aiosqlite.Connection, table: str, column: str) -> bool:
        async with conn.execute(f"PRAGMA table_info({table})") as cursor:
            return any(row["name"] == column for row in await cursor.fetchall())

    async def _apply_settings(self, conn: aiosqlite.Connection) -> None:
        mode = await (await conn.execute("PRAGMA journal_mode")).fetchone()
        if mode is None or str(mode[0]).lower() != "wal":
            await conn.execute("PRAGMA journal_mode=WAL")
        await conn.execute("PRAGMA foreign_keys=ON")
        await conn.execute("PRAGMA busy_timeout=5000")
        await conn.commit()

    async def _apply_migrations(self, conn: aiosqlite.Connection) -> None:
        version_cursor = await conn.execute("PRAGMA user_version")
        version_row = await version_cursor.fetchone()
        initial_version = int(version_row[0]) if version_row is not None else 0
        migration_pragmas_changed = initial_version < SCHEMA_VERSION
        if migration_pragmas_changed:
            # Version 40 rebuilds the membership parent table. Keep child FK
            # declarations pointing at its replacement and verify all rows
            # before the migration transaction commits.
            await conn.execute("PRAGMA foreign_keys=OFF")
            await conn.execute("PRAGMA legacy_alter_table=ON")
        await conn.execute("BEGIN IMMEDIATE")
        try:
            cursor = await conn.execute("PRAGMA user_version")
            row = await cursor.fetchone()
            user_version = int(row[0]) if row is not None else 0
            if user_version > SCHEMA_VERSION:
                raise StorageError(
                    f"database schema version {user_version} is newer than this code understands "
                    f"(max {SCHEMA_VERSION})"
                )
            if 0 < user_version < SCHEMA_VERSION:
                await self._backup_before_migration(user_version)
            for version, sql in MIGRATIONS:
                if version > user_version:
                    if version == TURN_PARTICIPANT_STATE_SCHEMA_VERSION:
                        await self._verify_participant_state_owners(conn)
                    if version == 8:
                        await self._mark_unresolved_agent_configurations(conn)
                    if version == 3:
                        count_cursor = await conn.execute(
                            "SELECT COUNT(*) FROM messages "
                            "WHERE role NOT IN ('user', 'assistant', 'tool') "
                            "OR (role = 'tool' AND (tool_call_id IS NULL OR tool_call_id = '')) "
                            "OR (role != 'assistant' AND json_array_length(tool_calls) > 0) "
                            "OR (role != 'tool' AND tool_call_id IS NOT NULL)"
                        )
                        count = (await count_cursor.fetchone())[0]
                        if count:
                            logger.warning(
                                "legacy message migration converts {} incompatible rows", count
                            )
                    statement = ""
                    for fragment in sql.split(";")[:-1]:
                        statement += fragment + ";"
                        if sqlite3.complete_statement(statement):
                            await conn.execute(statement)
                            statement = ""
                    remainder = statement + sql.rsplit(";", 1)[-1]
                    if remainder.strip():
                        await conn.execute(remainder)
                    await conn.execute(f"PRAGMA user_version = {version}")
                    user_version = version
                    if version == AUTHOR_SCHEMA_VERSION:
                        # Backfill before later migrations can remove legacy
                        # inputs such as the serialized session configuration.
                        await self._backfill_authors(conn)
                    if version == AGENT_SCHEMA_VERSION:
                        await self._backfill_agents(conn)
                    if version == CHANGE_PLAN_LIFECYCLE_SCHEMA_VERSION:
                        await self._backfill_change_plan_sort_keys(conn)
                    if version == TASK_SESSION_LINK_SCHEMA_VERSION:
                        await self._migrate_task_session_links(conn)
                    if version == MEMORY_PERMISSIONS_SCHEMA_VERSION:
                        await self._migrate_memory_permissions(conn)
                    if version == BOARD_WORK_SCHEMA_VERSION:
                        await self._migrate_running_board_workers(conn)
            if migration_pragmas_changed:
                violation = await (await conn.execute("PRAGMA foreign_key_check")).fetchone()
                if violation is not None:
                    raise StorageError("session migration left an invalid foreign-key reference")
            await conn.commit()
        except BaseException:
            await conn.rollback()
            raise
        finally:
            if migration_pragmas_changed:
                await conn.execute("PRAGMA legacy_alter_table=OFF")
                await conn.execute("PRAGMA foreign_keys=ON")

    async def _migrate_running_board_workers(self, conn: aiosqlite.Connection) -> None:
        rows = await (
            await conn.execute(
                """SELECT run.project_id, run.card_id, run.launch_id, run.session_id, run.turn_id,
                          run.created_at, card.title, card.description, turn.input_message_id,
                          COALESCE(review.members_json, debate.members_json) AS roster_json
                   FROM project_board_runs AS run
                   JOIN project_board_cards AS card ON (card.project_id, card.id) =
                                                       (run.project_id, run.card_id)
                   LEFT JOIN turns AS turn ON turn.id = run.turn_id
                   LEFT JOIN project_board_review AS review
                     ON (review.project_id, review.card_id, review.launch_id) =
                        (run.project_id, run.card_id, run.launch_id)
                   LEFT JOIN project_board_debate AS debate
                     ON (debate.project_id, debate.card_id, debate.launch_id) =
                        (run.project_id, run.card_id, run.launch_id)
                   WHERE run.scenario_status = 'running'
                   ORDER BY run.created_at, run.project_id, run.card_id, run.launch_id"""
            )
        ).fetchall()
        for row in rows:
            members = await self._session_participants(conn, (row["session_id"],))
            roster = worker_roster(members.get(row["session_id"], ()))
            if not roster and row["roster_json"] is not None:
                roster = tuple(
                    BoardWorkerMember(**entry) for entry in json.loads(row["roster_json"])
                )
            worker = BoardWorker(
                self._ids.new_id(),
                BoardWorkerOrigin.RUN,
                row["created_at"],
                actor=None if roster else Author("runtime", "board-migration"),
                roster=roster,
                session_id=row["session_id"],
                launch_id=row["launch_id"],
                scenario_controlled=True,
            )
            scope = (row["project_id"], row["card_id"])
            work = BoardWork(
                worker,
                BoardWorkSnapshot(
                    row["title"], row["description"], await self._board_result_ceiling(conn, *scope)
                ),
                row["turn_id"],
                row["input_message_id"],
            )
            await self._insert_board_worker(conn, *scope, work, include_relations=False)
            await conn.execute(
                """UPDATE project_board_runs SET worker_id = ?
                   WHERE (project_id, card_id, launch_id) = (?, ?, ?)""",
                (worker.id, *scope, worker.launch_id),
            )
            await conn.execute(
                """UPDATE project_board_cards SET column_id = (
                       SELECT id FROM project_board_columns
                       WHERE project_id = ? AND role = 'in_progress'
                   ) WHERE (project_id, id) = (?, ?)""",
                (scope[0], *scope),
            )

    async def _migrate_task_session_links(self, conn: aiosqlite.Connection) -> None:
        collisions = await (
            await conn.execute(
                """SELECT project_id, id FROM project_board_cards WHERE id IN (
                       SELECT id FROM project_board_cards GROUP BY id HAVING COUNT(*) > 1
                   ) ORDER BY id, project_id"""
            )
        ).fetchall()
        for project_id, old_id in collisions:
            canonical = await self._allocate_resource_id(conn, "card")
            await conn.execute(
                "UPDATE project_board_cards SET id = ? WHERE project_id = ? AND id = ?",
                (canonical, project_id, old_id),
            )
            for table in (
                "project_board_runs",
                "project_board_results",
                "project_board_run_private",
                "project_board_review",
                "project_board_review_decisions",
                "project_board_debate",
                "project_board_debate_continuations",
                "project_board_edit_requests",
            ):
                # These tables all use the old qualified pair. Snapshots and
                # approval previews retain the IDs the original caller saw.
                await conn.execute(
                    f"UPDATE {table} SET card_id = ? WHERE project_id = ? AND card_id = ?",
                    (canonical, project_id, old_id),
                )
            await conn.execute(
                "INSERT INTO project_board_card_aliases VALUES (?, ?, ?)",
                (project_id, old_id, canonical),
            )
        await conn.execute(
            "CREATE UNIQUE INDEX project_board_cards_global_id ON project_board_cards(id)"
        )
        await conn.execute(
            """INSERT INTO task_session_links
               SELECT project_id, card_id, session_id, MIN(created_at), MAX(created_at)
               FROM project_board_runs GROUP BY project_id, card_id, session_id"""
        )
        await conn.execute(
            """INSERT INTO task_session_events
               SELECT lower(hex(randomblob(16))), run.card_id, run.session_id,
                      'run', run.launch_id, run.created_at,
                      (SELECT message.id FROM messages AS message
                       WHERE message.session_id = run.session_id
                         AND message.id = turn.input_message_id
                       LIMIT 1)
               FROM project_board_runs AS run
               LEFT JOIN turns AS turn
                 ON turn.id = run.turn_id AND turn.session_id = run.session_id"""
        )

        await conn.execute(
            "INSERT INTO session_resource_ids SELECT 'event', id FROM task_session_events"
        )

    async def _allocate_resource_id(self, conn: aiosqlite.Connection, kind: str) -> str:
        if SCHEMA_VERSION < TASK_SESSION_LINK_SCHEMA_VERSION:
            return self._ids.new_id()
        for _ in range(8):
            candidate = self._ids.new_id()
            cursor = await conn.execute(
                "INSERT INTO session_resource_ids VALUES (?, ?) ON CONFLICT DO NOTHING",
                (kind, candidate),
            )
            if cursor.rowcount:
                return candidate
        raise StorageError(f"could not allocate an unused {kind} identifier")

    @staticmethod
    async def _verify_participant_state_owners(conn: aiosqlite.Connection) -> None:
        cursor = await conn.execute(
            """
            SELECT 1 FROM sessions AS session
            WHERE (SELECT COUNT(*) FROM session_participants AS participant
                   WHERE participant.session_id = session.id
                     AND participant.kind = 'agent'
                     AND participant.agent_id = session.agent_ref) != 1
            LIMIT 1
            """
        )
        if await cursor.fetchone() is not None:
            raise StorageError("participant state migration requires one matching agent membership")

    @staticmethod
    async def _migrate_memory_permissions(conn: aiosqlite.Connection) -> None:
        old_role_read = {}
        async with conn.execute("SELECT id, overrides FROM agent_roles") as cursor:
            for row in await cursor.fetchall():
                overrides = json.loads(row["overrides"])
                tools = overrides.get("tools", {})
                old_role_read[row["id"]] = {
                    key: tools.get(key, default)
                    for key, default in _OLD_MEMORY_READ_DEFAULTS.items()
                }
                if _collapse_memory_read_overrides(overrides, _OLD_MEMORY_READ_DEFAULTS):
                    await conn.execute(
                        "UPDATE agent_roles SET overrides = ? WHERE id = ?",
                        (json.dumps(overrides, ensure_ascii=False), row["id"]),
                    )
        async with conn.execute("SELECT id, config, role_id, role_settings FROM agents") as cursor:
            for row in await cursor.fetchall():
                config = json.loads(row["config"])
                previous = tuple(config.get("memory_tools", ()))
                selection = _collapse_memory_read_order(previous)
                if selection != previous:
                    config["memory_tools"] = selection
                    await conn.execute(
                        "UPDATE agents SET config = ? WHERE id = ?",
                        (json.dumps(config, ensure_ascii=False), row["id"]),
                    )
                if row["role_settings"] is None:
                    continue
                settings = json.loads(row["role_settings"])
                parent = old_role_read.get(row["role_id"], _OLD_MEMORY_READ_DEFAULTS)
                changed = _collapse_memory_read_overrides(settings["overrides"], parent)
                order = settings["order"]
                previous_order = tuple(order.get("tools", ()))
                selection_order = _collapse_memory_read_order(previous_order)
                if selection_order != previous_order:
                    order["tools"] = selection_order
                    changed = True
                if changed:
                    await conn.execute(
                        "UPDATE agents SET role_settings = ? WHERE id = ?",
                        (json.dumps(settings, ensure_ascii=False), row["id"]),
                    )

    @staticmethod
    async def _backfill_change_plan_sort_keys(conn: aiosqlite.Connection) -> None:
        # Keep the original provenance timestamp and index a uniform UTC representation.
        async with conn.execute("SELECT id, created_at FROM change_plans") as cursor:
            async for row in cursor:
                await conn.execute(
                    "UPDATE change_plans SET sort_created_at = ? WHERE id = ?",
                    (_sortable_timestamp(row["created_at"]), row["id"]),
                )

    async def _mark_unresolved_agent_configurations(self, conn: aiosqlite.Connection) -> None:
        """Keep legacy recovery records from appearing as usable agent settings."""
        cursor = await conn.execute("SELECT agent_ref, agent FROM sessions")
        rows = await cursor.fetchall()
        recoverable = {
            snapshot.id for row in rows if (snapshot := _agent_from_json(row["agent"])) is not None
        }
        unresolved = {
            row["agent_ref"]
            for row in rows
            if _agent_from_json(row["agent"]) is None and row["agent_ref"] not in recoverable
        }
        for agent_id in unresolved:
            cursor = await conn.execute("SELECT config FROM agents WHERE id = ?", (agent_id,))
            row = await cursor.fetchone()
            agent = _agent_from_json(row["config"]) if row is not None else None
            if agent is None or agent.name == "Legacy agent":
                await conn.execute(
                    "UPDATE agents SET inline_predecessor = ? "
                    "WHERE id = ? AND inline_predecessor IS NULL",
                    (f"__legacy_unresolved__:{agent_id}", agent_id),
                )

    async def _backfill_agents(self, conn: aiosqlite.Connection) -> None:
        # Preserve the original agent_id column for existing list filters, including
        # rows whose serialized snapshot did not identify a transcript author.
        cursor = await conn.execute(
            "SELECT id, agent_id, agent FROM sessions ORDER BY created_at, id"
        )
        seeded: set[str] = set()
        without_snapshot: list[tuple[str, str]] = []
        for row in await cursor.fetchall():
            snapshot = _agent_from_json(row["agent"])
            if snapshot is None:
                without_snapshot.append((row["id"], row["agent_id"]))
                continue
            if snapshot.id not in seeded:
                await self._insert_agent(conn, Agent.from_snapshot(snapshot))
                seeded.add(snapshot.id)
            await conn.execute(
                "UPDATE sessions SET agent_ref = ? WHERE id = ?", (snapshot.id, row["id"])
            )

        recovery_id = "legacy-recovery"
        # Avoid colliding with an opaque ID already issued before the migration.
        occupied_ids = seeded | {agent_id for _, agent_id in without_snapshot}
        suffix = 0
        while recovery_id in occupied_ids:
            suffix += 1
            recovery_id = f"legacy-recovery-{suffix}"
        for session_id, legacy_id in without_snapshot:
            agent_id = legacy_id or recovery_id
            if agent_id not in seeded:
                await self._insert_agent(
                    conn,
                    Agent(
                        id=agent_id,
                        name="Legacy agent",
                        archived=not legacy_id,
                    ),
                )
                seeded.add(agent_id)
            await conn.execute(
                "UPDATE sessions SET agent_ref = ? WHERE id = ?", (agent_id, session_id)
            )

        missing = await conn.execute("SELECT 1 FROM sessions WHERE agent_ref IS NULL LIMIT 1")
        violations = await conn.execute("PRAGMA foreign_key_check(sessions)")
        if await missing.fetchone() is not None or await violations.fetchone() is not None:
            raise StorageError("agent migration left invalid session references")
        # Adding a foreign key column to a populated table requires a NULL
        # default. Once backfilled, enforce presence without rebuilding sessions.
        await conn.execute(
            """
            CREATE TRIGGER sessions_require_agent_ref
            BEFORE INSERT ON sessions WHEN NEW.agent_ref IS NULL
            BEGIN
                SELECT RAISE(ABORT, 'session requires an agent reference');
            END
            """
        )
        await conn.execute(
            """
            CREATE TRIGGER sessions_keep_agent_ref
            BEFORE UPDATE OF agent_ref ON sessions WHEN NEW.agent_ref IS NOT OLD.agent_ref
            BEGIN
                SELECT RAISE(ABORT, 'session agent reference is immutable');
            END
            """
        )

    async def _backfill_authors(self, conn: aiosqlite.Connection) -> None:
        """Assign an author to every message stored before the author schema.

        User messages identify the implicit local human. Assistant messages
        identify the session's stored agent when it is recoverable. A tool
        result identifies the tool named in the nearest preceding matching
        assistant call. Anything that cannot be recovered keeps its data and
        carries a reserved identity marking its original author as unknown.
        """

        agent_ids: dict[str, str | None] = {}
        sessions = await conn.execute("SELECT id, agent FROM sessions")
        for row in await sessions.fetchall():
            agent_ids[row["id"]] = _stored_agent_id(row["agent"])

        cursor = await conn.execute(
            "SELECT session_id, seq, role, tool_calls, tool_call_id FROM messages "
            "ORDER BY session_id, seq"
        )
        rows = await cursor.fetchall()

        # Call names seen so far in the current session, so a tool result
        # resolves against the nearest preceding matching assistant call.
        calls: dict[str, str] = {}
        current_session: str | None = None
        backfilled = 0
        for row in rows:
            if row["session_id"] != current_session:
                current_session = row["session_id"]
                calls = {}
            role = row["role"]
            if role == "assistant":
                for call in json.loads(row["tool_calls"] or "[]"):
                    calls[call["id"]] = call["name"]
            author = self._legacy_author(
                role=role,
                agent_id=agent_ids.get(row["session_id"]),
                call_name=calls.get(row["tool_call_id"]) if role == "tool" else None,
            )
            await conn.execute(
                "UPDATE messages SET author_json = ? WHERE session_id = ? AND seq = ?",
                (author_to_json(author), row["session_id"], row["seq"]),
            )
            backfilled += 1
        if backfilled:
            logger.info("backfilled authors for {} legacy messages", backfilled)

    @staticmethod
    def _legacy_author(
        *,
        role: str,
        agent_id: str | None,
        call_name: str | None,
    ) -> Author:
        """Resolve the author of a legacy message from what history supports."""
        if role == "user":
            return local_human_author()
        if role == "assistant":
            if agent_id:
                return agent_author(agent_id)
            return unknown_author("assistant")
        if role == "tool":
            if call_name:
                return builtin_tool_author(call_name)
            return unknown_author("tool")
        return unknown_author(role)

    async def _backup_before_migration(self, version: int) -> None:
        backup = self._path.with_name(f"{self._path.name}.bak-{version}")
        created = False
        try:
            try:
                fd = os.open(backup, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                async with aiosqlite.connect(
                    backup.resolve().as_uri() + "?mode=ro", uri=True
                ) as copy:
                    await self._verify_migration_backup(copy, version)
                return
            created = True
            os.close(fd)
            async with aiosqlite.connect(str(self._path)) as source:
                async with aiosqlite.connect(str(backup)) as destination:
                    await source.backup(destination)
                    await self._verify_migration_backup(destination, version)
        except Exception as exc:
            if created:
                backup.unlink(missing_ok=True)
            raise StorageError(f"cannot create pre-migration backup: {exc}") from exc

    @staticmethod
    async def _verify_migration_backup(conn: aiosqlite.Connection, version: int) -> None:
        row = await (await conn.execute("PRAGMA integrity_check")).fetchone()
        current = await (await conn.execute("PRAGMA user_version")).fetchone()
        if row is None or row[0] != "ok" or current is None or current[0] != version:
            raise StorageError("pre-migration backup verification failed")

    @staticmethod
    async def _require_skill(conn: aiosqlite.Connection, skill_id: str) -> Skill:
        tables = {
            row["name"]
            for row in await (
                await conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            ).fetchall()
        }
        query = (
            _SKILL_SELECT + " WHERE s.id = ?"
            if "skill_files" in tables
            else "SELECT * FROM skills WHERE id = ?"
        )
        cursor = await conn.execute(
            query,
            (skill_id,),
        )
        row = await cursor.fetchone()
        if row is None:
            raise SkillNotFound(skill_id)
        return SqliteSessionStore._skill_from_row(row)

    @staticmethod
    def _skill_from_row(row: aiosqlite.Row | tuple) -> Skill:
        keys = row.keys() if hasattr(row, "keys") else ()
        files = tuple(
            SkillFile(**item)
            for item in json.loads(row["files_json"] if "files_json" in keys else "[]")
        )
        provenance_json = row["provenance_json"] if "provenance_json" in keys else None
        provenance_data = json.loads(provenance_json) if provenance_json else None
        provenance = SkillProvenance(**provenance_data) if provenance_data else None
        return Skill(
            row["id"],
            row["name"],
            row["description"],
            row["body"],
            row["project_label"],
            files=files,
            provenance=provenance,
        )

    @staticmethod
    async def _insert_skill(conn: aiosqlite.Connection, skill: Skill) -> None:
        tables = {
            row["name"]
            for row in await (
                await conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            ).fetchall()
        }
        if "skill_files" not in tables:
            cursor = await conn.execute(
                "INSERT INTO skills (id, name, description, body, project_label) "
                "VALUES (?, ?, ?, ?, ?) ON CONFLICT(id) DO NOTHING",
                (skill.id, skill.name, skill.description, skill.body, skill.project_label),
            )
            if cursor.rowcount == 0:
                raise SkillConflict(skill.id, "identity already exists")
            return
        cursor = await conn.execute(
            "INSERT INTO skills (id, name, description, body, project_label, provenance_json) "
            "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO NOTHING",
            (
                skill.id,
                skill.name,
                skill.description,
                skill.body,
                skill.project_label,
                json.dumps(
                    {"source_url": skill.provenance.source_url, "commit": skill.provenance.commit},
                    ensure_ascii=False,
                )
                if skill.provenance
                else None,
            ),
        )
        if cursor.rowcount == 0:
            raise SkillConflict(skill.id, "identity already exists")
        await conn.executemany(
            "INSERT INTO skill_files (skill_id, path, content) VALUES (?, ?, ?)",
            [(skill.id, item.path, item.content) for item in skill.files],
        )

    async def create_skill(self, skill: Skill) -> Skill:
        async with self._agent_transaction() as conn:
            await self._insert_skill(conn, skill)
        return skill

    @staticmethod
    async def _require_available_skill_name(conn: aiosqlite.Connection, skill: Skill) -> None:
        cursor = await conn.execute("SELECT name FROM skills WHERE id <> ?", (skill.id,))
        if any(row[0].strip() == skill.name for row in await cursor.fetchall()):
            raise SkillNameConflict(skill.id)

    async def create_managed_skill(self, skill: Skill) -> Skill:
        skill = replace(skill, name=skill.name.strip())
        async with self._agent_transaction() as conn:
            await self._require_available_skill_name(conn, skill)
            await self._insert_skill(conn, skill)
        return skill

    async def install_managed_skill(self, skill: Skill, *, expected: Skill | None = None) -> Skill:
        skill = replace(skill, name=skill.name.strip())
        async with self._agent_transaction() as conn:
            if expected is None:
                await self._require_available_skill_name(conn, skill)
                await self._insert_skill(conn, skill)
            else:
                current = await self._require_skill(conn, expected.id)
                if skill.id != expected.id or current != expected:
                    raise SkillConflict(expected.id, "changed since installation preview")
                skill = replace(skill, project_label=current.project_label)
                await self._require_available_skill_name(conn, skill)
                await self._write_imported_skill(conn, skill)
        return skill

    @staticmethod
    async def _write_imported_skill(conn: aiosqlite.Connection, skill: Skill) -> None:
        cursor = await conn.execute(
            "UPDATE skills SET name = ?, description = ?, body = ?, project_label = ?, "
            "provenance_json = ? WHERE id = ?",
            (
                skill.name,
                skill.description,
                skill.body,
                skill.project_label,
                json.dumps(
                    {"source_url": skill.provenance.source_url, "commit": skill.provenance.commit},
                    ensure_ascii=False,
                )
                if skill.provenance
                else None,
                skill.id,
            ),
        )
        if cursor.rowcount == 0:
            raise SkillNotFound(skill.id)
        await conn.execute("DELETE FROM skill_files WHERE skill_id = ?", (skill.id,))
        await conn.executemany(
            "INSERT INTO skill_files (skill_id, path, content) VALUES (?, ?, ?)",
            [(skill.id, item.path, item.content) for item in skill.files],
        )

    async def patch_skill(self, skill_id: str, update: Callable[[Skill], Skill]) -> Skill:
        async with self._agent_transaction() as conn:
            current = await self._require_skill(conn, skill_id)
            updated = update(current)
            if updated.id != current.id:
                raise ValueError("a skill edit cannot change its ID")
            updated = replace(updated, name=updated.name.strip())
            if current.name.strip() != updated.name:
                await self._require_available_skill_name(conn, updated)
            await conn.execute(
                "UPDATE skills SET name = ?, description = ?, body = ?, project_label = ? "
                "WHERE id = ?",
                (updated.name, updated.description, updated.body, updated.project_label, skill_id),
            )
        return updated

    async def list_skill_metadata(self) -> tuple[SkillMetadata, ...]:
        async with self._connect() as conn:
            result = await conn.execute("SELECT id, name, description FROM skills")
            return tuple(SkillMetadata(*row) for row in await result.fetchall())

    async def list_skills_page(
        self, limit: int = 50, cursor: str | None = None, *, sort: str | None = None
    ) -> Page[Skill]:
        if not 1 <= limit <= 200:
            raise ValueError("skill page limit must be between 1 and 200")
        after = cursor if cursor is not None else ""
        async with self._connect() as conn:
            if sort == "name":
                if not conn.in_transaction:
                    await conn.execute("BEGIN")
                result = await conn.execute("SELECT id, name FROM skills")
                page = name_id_page(
                    ((row["id"], row["name"]) for row in await result.fetchall()), limit, cursor
                )
                return Page(
                    tuple([await self._require_skill(conn, id_) for id_ in page.items]), page.cursor
                )
            cursor_result = await conn.execute(
                _SKILL_SELECT + " WHERE s.id > ? ORDER BY s.id LIMIT ?",
                (after, limit + 1),
            )
            skills = tuple(self._skill_from_row(row) for row in await cursor_result.fetchall())
        return Page(
            items=skills[:limit],
            cursor=skills[limit - 1].id if len(skills) > limit else None,
        )

    async def get_skill(self, skill_id: str) -> Skill:
        async with self._connect() as conn:
            return await self._require_skill(conn, skill_id)

    async def list_skills(self) -> tuple[Skill, ...]:
        async with self._connect() as conn:
            return await self._all_skills(conn)

    @staticmethod
    async def _all_skills(conn: aiosqlite.Connection) -> tuple[Skill, ...]:
        cursor = await conn.execute(_SKILL_SELECT + " ORDER BY s.id")
        return tuple(SqliteSessionStore._skill_from_row(row) for row in await cursor.fetchall())

    async def update_skill(self, skill: Skill) -> Skill:
        async with self._agent_transaction() as conn:
            current = await self._require_skill(conn, skill.id)
            skill = replace(
                skill,
                files=skill.files or current.files,
                provenance=skill.provenance or current.provenance,
            )
            cursor = await conn.execute(
                "UPDATE skills SET name = ?, description = ?, body = ?, project_label = ? "
                "WHERE id = ?",
                (skill.name, skill.description, skill.body, skill.project_label, skill.id),
            )
            if cursor.rowcount == 0:
                raise SkillNotFound(skill.id)
        return skill

    async def replace_imported_skill(self, skill: Skill) -> Skill:
        async with self._agent_transaction() as conn:
            current = await self._require_skill(conn, skill.id)
            if skill.project_label is None:
                skill = replace(skill, project_label=current.project_label)
            await self._write_imported_skill(conn, skill)
        return skill

    async def get_integrations(
        self, ids: tuple[str, ...], *, include_skills: bool = False
    ) -> dict[str, tuple[IntegrationSettings, Skill | None]]:
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            captured = {}
            for integration_id in ids:
                settings = await self._get_integration(conn, integration_id)
                if settings is None:
                    continue
                skill = (
                    await self._require_skill(conn, settings.skill_id)
                    if include_skills and settings.skill_id is not None
                    else None
                )
                captured[integration_id] = (settings, skill)
            return captured

    @staticmethod
    async def _get_integration(
        conn: aiosqlite.Connection, integration_id: str
    ) -> IntegrationSettings | None:
        async with conn.execute(
            "SELECT endpoint, skill_id, credential FROM integration_settings WHERE id = ?",
            (integration_id,),
        ) as cursor:
            row = await cursor.fetchone()
        return IntegrationSettings(**dict(row)) if row is not None else None

    async def patch_integration(
        self,
        integration_id: str,
        update: Callable[[IntegrationSettings | None], IntegrationSettings],
    ) -> IntegrationSettings:
        async with self._agent_transaction() as conn:
            current = await self._get_integration(conn, integration_id)
            settings = await asyncio.to_thread(update, current)
            if settings.skill_id is not None:
                await self._require_skill(conn, settings.skill_id)
            await conn.execute(
                """
                INSERT INTO integration_settings (id, endpoint, skill_id, credential)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET endpoint = excluded.endpoint,
                    skill_id = excluded.skill_id, credential = excluded.credential
                """,
                (integration_id, settings.endpoint, settings.skill_id, settings.credential),
            )
            return settings

    async def patch_integration_body(
        self, integration_id: str, update: Callable, body: str | None, skill_name: str
    ) -> tuple[IntegrationSettings, Skill | None]:
        async with self._agent_transaction() as conn:
            current = await self._get_integration(conn, integration_id)
            settings = await asyncio.to_thread(update, current)
            skill = None
            if body is None or not body.strip():
                settings = replace(settings, skill_id=None)
            elif settings.skill_id is not None:
                skill = await self._require_skill(conn, settings.skill_id)
                skill = replace(skill, body=body)
                await conn.execute("UPDATE skills SET body = ? WHERE id = ?", (body, skill.id))
            else:
                skill = Skill(self._ids.new_id(), skill_name, skill_name, body)
                await self._require_available_skill_name(conn, skill)
                await self._insert_skill(conn, skill)
                settings = replace(settings, skill_id=skill.id)
            await conn.execute(
                "INSERT INTO integration_settings (id, endpoint, skill_id, credential) "
                "VALUES (?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET "
                "endpoint=excluded.endpoint, skill_id=excluded.skill_id, "
                "credential=excluded.credential",
                (integration_id, settings.endpoint, settings.skill_id, settings.credential),
            )
            return settings, skill

    @staticmethod
    def _mcp_record(row: aiosqlite.Row) -> McpRecord:
        fields = dict(row)
        fields["transport"] = json.loads(fields["transport"])
        fields["snapshot"] = tuple(json.loads(fields["snapshot"]))
        return McpRecord(**fields)

    async def list_mcp_integrations(self) -> tuple[McpRecord, ...]:
        async with self._connect() as conn:
            rows = await (
                await conn.execute("SELECT * FROM mcp_integrations ORDER BY id")
            ).fetchall()
            return tuple(self._mcp_record(row) for row in rows)

    async def _require_mcp(self, conn: aiosqlite.Connection, integration_id: str) -> McpRecord:
        row = await (
            await conn.execute("SELECT * FROM mcp_integrations WHERE id = ?", (integration_id,))
        ).fetchone()
        if row is None:
            raise McpRecordNotFound(integration_id)
        return self._mcp_record(row)

    async def get_mcp_integration(self, integration_id: str) -> McpRecord:
        async with self._connect() as conn:
            return await self._require_mcp(conn, integration_id)

    async def _save_mcp(self, conn: aiosqlite.Connection, record: McpRecord) -> None:
        if record.skill_id is not None:
            await self._require_skill(conn, record.skill_id)
        await conn.execute(
            """
            INSERT INTO mcp_integrations
                (id, name, transport, idle_timeout_seconds, skill_id, credentials, revision,
                 status, diagnostic, discovered_at, snapshot_revision, snapshot,
                 call_timeout_seconds)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name=excluded.name, transport=excluded.transport,
                idle_timeout_seconds=excluded.idle_timeout_seconds, skill_id=excluded.skill_id,
                credentials=excluded.credentials, revision=excluded.revision,
                status=excluded.status, diagnostic=excluded.diagnostic,
                discovered_at=excluded.discovered_at, snapshot_revision=excluded.snapshot_revision,
                snapshot=excluded.snapshot, call_timeout_seconds=excluded.call_timeout_seconds
            """,
            (
                record.id,
                record.name,
                json.dumps(record.transport),
                record.idle_timeout_seconds,
                record.skill_id,
                record.credentials,
                record.revision,
                record.status,
                record.diagnostic,
                record.discovered_at,
                record.snapshot_revision,
                json.dumps(record.snapshot),
                record.call_timeout_seconds,
            ),
        )

    async def create_mcp_integration(
        self, record: McpRecord, *, body: str | None = None
    ) -> McpRecord:
        async with self._agent_transaction() as conn:
            existing = await (
                await conn.execute(
                    "SELECT id FROM mcp_integrations WHERE id = ? UNION ALL "
                    "SELECT id FROM mcp_retired_ids WHERE id = ?",
                    (record.id, record.id),
                )
            ).fetchone()
            if existing is not None:
                raise McpRevisionConflict(record.id)
            if body is not None:
                record = await self._mcp_skill_body(conn, record, body)
            await self._save_mcp(conn, record)
            return record

    async def _mcp_skill_body(
        self, conn: aiosqlite.Connection, record: McpRecord, body: str | None
    ) -> McpRecord:
        if body is None or not body.strip():
            return replace(record, skill_id=None)
        if record.skill_id is not None:
            skill = await self._require_skill(conn, record.skill_id)
            await conn.execute("UPDATE skills SET body = ? WHERE id = ?", (body, skill.id))
            return record
        name = f"{record.name} Instructions"
        skill = Skill(self._ids.new_id(), name, name, body)
        await self._require_available_skill_name(conn, skill)
        await self._insert_skill(conn, skill)
        return replace(record, skill_id=skill.id)

    async def patch_mcp_integration(
        self,
        integration_id: str,
        update: Callable[[McpRecord], McpRecord],
        *,
        expected_revision: int | None = None,
        edit_body: bool = False,
        body: str | None = None,
    ) -> McpRecord:
        async with self._agent_transaction() as conn:
            current = await self._require_mcp(conn, integration_id)
            if expected_revision is not None and current.revision != expected_revision:
                raise McpRevisionConflict(integration_id)
            updated = await asyncio.to_thread(update, current)
            if updated.id != integration_id:
                raise ValueError("MCP identity cannot change")
            if edit_body:
                updated = await self._mcp_skill_body(conn, updated, body)
            await self._save_mcp(conn, updated)
            return updated

    async def delete_mcp_integration(self, integration_id: str) -> None:
        async with self._agent_transaction() as conn:
            await self._require_mcp(conn, integration_id)
            reference = await (
                await conn.execute(
                    "SELECT 1 FROM agents, json_each(agents.config, '$.integration_ids') "
                    "WHERE agents.role_settings IS NULL AND json_each.value = ? "
                    "UNION ALL SELECT 1 FROM agents, "
                    "json_each(agents.role_settings, '$.overrides.integrations') "
                    "WHERE json_each.key = ? "
                    "UNION ALL SELECT 1 FROM agent_roles, "
                    "json_each(agent_roles.overrides, '$.integrations') "
                    "WHERE json_each.key = ? LIMIT 1",
                    (integration_id, integration_id, integration_id),
                )
            ).fetchone()
            if reference is not None:
                raise McpRecordInUse(integration_id)
            await conn.execute("DELETE FROM mcp_integrations WHERE id = ?", (integration_id,))
            await conn.execute("INSERT INTO mcp_retired_ids VALUES (?)", (integration_id,))

    @staticmethod
    async def _validate_mcp_references(
        conn: aiosqlite.Connection, integration_ids: Iterable[str]
    ) -> None:
        if SCHEMA_VERSION < MCP_SCHEMA_VERSION or not await SqliteSessionStore._has_table(
            conn, "mcp_retired_ids"
        ):
            return
        for integration_id in integration_ids:
            retired = await (
                await conn.execute("SELECT 1 FROM mcp_retired_ids WHERE id = ?", (integration_id,))
            ).fetchone()
            if retired is not None:
                raise McpRecordNotFound(integration_id)

    async def delete_skill(self, skill_id: str) -> None:
        async with self._agent_transaction() as conn:
            cursor = await conn.execute(
                "SELECT 1 FROM agent_skill_attachments WHERE skill_id = ? LIMIT 1", (skill_id,)
            )
            if await cursor.fetchone() is not None:
                raise SkillConflict(skill_id, "still attached to an agent")
            if SCHEMA_VERSION >= AGENT_ROLE_SCHEMA_VERSION:
                managed_key = str(SkillRef("managed", managed_id=skill_id))
                display_key = managed_skill_paths(await self._all_skills(conn)).get(skill_id)
                cursor = await conn.execute(
                    "SELECT 1 FROM agents, json_each(agents.role_settings, '$.overrides.skills') "
                    "WHERE json_each.key IN (?, ?) AND json_each.type = 'true' "
                    "UNION ALL "
                    "SELECT 1 FROM agent_roles, json_each(agent_roles.overrides, '$.skills') "
                    "WHERE json_each.key IN (?, ?) AND json_each.type = 'true' LIMIT 1",
                    (managed_key, display_key, managed_key, display_key),
                )
                if await cursor.fetchone() is not None:
                    raise SkillConflict(skill_id, "still selected by an agent or role")
            cursor = await conn.execute(
                "SELECT 1 FROM integration_settings WHERE skill_id = ? LIMIT 1", (skill_id,)
            )
            if await cursor.fetchone() is not None:
                raise SkillConflict(skill_id, "still attached to an integration")
            if SCHEMA_VERSION >= MCP_SCHEMA_VERSION:
                cursor = await conn.execute(
                    "SELECT 1 FROM mcp_integrations WHERE skill_id = ?", (skill_id,)
                )
                if await cursor.fetchone() is not None:
                    raise SkillConflict(skill_id, "still attached to an integration")
            cursor = await conn.execute("DELETE FROM skills WHERE id = ?", (skill_id,))
            if cursor.rowcount == 0:
                raise SkillNotFound(skill_id)

    @staticmethod
    async def _replace_skill_attachments(conn: aiosqlite.Connection, agent: Agent) -> None:
        for skill_id in agent.skill_ids:
            cursor = await conn.execute("SELECT 1 FROM skills WHERE id = ?", (skill_id,))
            if await cursor.fetchone() is None:
                raise SkillNotFound(skill_id)
        rows = []
        for position, attachment in enumerate(agent.ordered_skill_attachments):
            ref = attachment.ref
            if ref is None:
                kind = "legacy-managed" if attachment.legacy_managed else "managed"
                reference = None
            else:
                kind = "legacy-name" if ref.legacy else "disk"
                reference = ref.name if ref.legacy else str(ref)
            rows.append((agent.id, position, kind, attachment.managed_id, reference))
        await conn.execute("DELETE FROM agent_skill_attachments WHERE agent_id = ?", (agent.id,))
        await conn.executemany(
            "INSERT INTO agent_skill_attachments (agent_id, position, kind, skill_id, reference) "
            "VALUES (?, ?, ?, ?, ?)",
            rows,
        )

    async def _validate_new_skill_selections(
        self,
        conn: aiosqlite.Connection,
        previous: AgentSettingValues,
        updated: AgentSettingValues,
    ) -> None:
        managed_paths: set[str] | None = None
        for key in updated.enabled("skills"):
            if previous.skills.get(key) is True:
                continue
            ref = SkillRef.parse(key)
            if ref.managed_id is not None:
                await self._require_skill(conn, ref.managed_id)
            elif ref.workspace_id is None and not ref.built_in and not ref.legacy:
                if managed_paths is None:
                    managed_paths = set(managed_skill_paths(await self._all_skills(conn)).values())
                if key not in managed_paths:
                    raise SkillNotFound(ref.name)

    async def _insert_agent(
        self, conn: aiosqlite.Connection, agent: Agent, inline_predecessor: str | None = None
    ) -> None:
        if agent.role_settings is None:
            await self._validate_mcp_references(conn, agent.integration_ids)
        columns = await (await conn.execute("PRAGMA table_info(agents)")).fetchall()
        names = {row["name"] for row in columns}
        if "skill_names_json" in names:
            cursor = await conn.execute(
                "INSERT INTO agents (id, config, project_label, archived, inline_predecessor, "
                "workspace_id, skill_names_json) VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO NOTHING",
                (
                    agent.id,
                    _agent_to_json(agent),
                    agent.project_label,
                    agent.archived,
                    inline_predecessor,
                    agent.workspace_id,
                    json.dumps(agent.skill_names, ensure_ascii=False),
                ),
            )
        elif "workspace_id" in names:
            cursor = await conn.execute(
                "INSERT INTO agents (id, config, project_label, archived, inline_predecessor, "
                "workspace_id) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO NOTHING",
                (
                    agent.id,
                    _agent_to_json(agent),
                    agent.project_label,
                    agent.archived,
                    inline_predecessor,
                    agent.workspace_id,
                ),
            )
        else:
            cursor = await conn.execute(
                "INSERT INTO agents (id, config, project_label, archived, inline_predecessor) "
                "VALUES (?, ?, ?, ?, ?) ON CONFLICT(id) DO NOTHING",
                (
                    agent.id,
                    _agent_to_json(agent),
                    agent.project_label,
                    agent.archived,
                    inline_predecessor,
                ),
            )
        if cursor.rowcount == 0:
            raise AgentConflict(agent.id, "identity already exists")
        if "workspace_id" in names and "skill_names_json" not in names:
            if agent.ordered_skill_attachments:
                await self._replace_skill_attachments(conn, agent)
        elif agent.skill_ids:
            for skill_id in agent.skill_ids:
                await self._require_skill(conn, skill_id)
            await conn.executemany(
                "INSERT INTO agent_skills (agent_id, skill_id, position) VALUES (?, ?, ?)",
                [(agent.id, skill_id, pos) for pos, skill_id in enumerate(agent.skill_ids)],
            )

    @staticmethod
    def _agent_from_row(row: aiosqlite.Row) -> Agent:
        agent_id = row["id"]
        snapshot = _agent_from_json(row["config"])
        if snapshot is None or snapshot.id != agent_id:
            raise StorageError(f"invalid configuration for agent {agent_id!r}")
        agent = replace(
            Agent.from_snapshot(snapshot),
            project_label=row["project_label"],
            archived=bool(row["archived"]),
            workspace_id=row["workspace_id"],
            role_settings=_load_role_settings(row["role_id"], row["role_settings"]),
            role=_load_selected_role(row["selected_role"]),
        )
        attachments = []
        for kind, skill_id, reference in json.loads(row["skill_attachments"]):
            if skill_id is not None:
                attachment = SkillAttachment(
                    managed_id=skill_id, legacy_managed=kind == "legacy-managed"
                )
            elif kind == "legacy-name":
                attachment = SkillAttachment(ref=SkillRef(reference.strip(), legacy=True))
            else:
                attachment = SkillAttachment(ref=SkillRef.parse(reference))
            attachments.append(attachment)
        return agent.with_skill_attachments(tuple(attachments))

    async def _require_agent(self, conn: aiosqlite.Connection, agent_id: str) -> Agent:
        cursor = await conn.execute(_agent_select() + "WHERE id = ?", (agent_id,))
        row = await cursor.fetchone()
        if row is None:
            raise AgentNotFound(agent_id)
        return self._agent_from_row(row)

    async def create_agent(
        self, agent: Agent, *, resolve_attachments: ResolveSkillAttachments | None = None
    ) -> Agent:
        agent = replace(agent, name=agent.name.strip())
        async with self._agent_transaction() as conn:
            if resolve_attachments is not None:
                agent = resolve_attachments(agent, await self._all_skills(conn))
            await self._require_available_agent_name(conn, agent)
            if agent.role_settings is not None:
                await self._validate_new_skill_selections(
                    conn, AgentSettingValues(), agent.role_settings.overrides
                )
            await self._insert_agent(conn, agent)
            await self._write_role_settings(conn, agent)
            return await self._require_agent(conn, agent.id) if agent.role_settings else agent

    @staticmethod
    async def _require_available_agent_name(conn: aiosqlite.Connection, agent: Agent) -> None:
        if agent.archived:
            return
        async with conn.execute(
            "SELECT json_extract(config, '$.name') FROM agents WHERE archived = 0 AND id <> ?",
            (agent.id,),
        ) as rows:
            async for (name,) in rows:
                if isinstance(name, str) and name.strip() == agent.name:
                    raise AgentNameConflict(agent.id)

    async def get_agent(self, agent_id: str) -> Agent:
        async with self._connect() as conn:
            return await self._require_agent(conn, agent_id)

    async def list_agents(
        self,
        limit: int = 50,
        cursor: str | None = None,
        *,
        workspace_id: str | None = None,
        sort: str | None = None,
    ) -> Page[Agent]:
        if not 1 <= limit <= 200:
            raise ValueError("agent page limit must be between 1 and 200")
        after = cursor if cursor is not None else ""
        async with self._connect() as conn:
            if sort == "name":
                if not conn.in_transaction:
                    await conn.execute("BEGIN")
                result = await conn.execute(
                    "SELECT id, json_extract(config, '$.name') AS name FROM agents "
                    "WHERE workspace_id IS NULL OR workspace_id = ?",
                    (workspace_id,),
                )
                page = name_id_page(
                    ((row["id"], row["name"]) for row in await result.fetchall()), limit, cursor
                )
                return Page(
                    tuple([await self._require_agent(conn, id_) for id_ in page.items]), page.cursor
                )
            result = await conn.execute(
                _agent_select() + "WHERE id > ? AND (workspace_id IS NULL OR workspace_id = ?) "
                "ORDER BY id LIMIT ?",
                (after, workspace_id, limit + 1),
            )
            rows = await result.fetchall()
        return Page(
            items=tuple(self._agent_from_row(row) for row in rows[:limit]),
            cursor=rows[limit - 1]["id"] if len(rows) > limit else None,
        )

    async def update_agent(self, agent: Agent) -> Agent:
        async with self._agent_transaction() as conn:
            current = await self._require_agent(conn, agent.id)
            return await self._replace_agent(
                conn, current, replace(agent, archived=current.archived)
            )

    async def patch_agent(
        self,
        agent_id: str,
        update: Callable[[Agent], Agent],
        *,
        resolve_attachments: ResolveSkillAttachments | None = None,
    ) -> Agent:
        async with self._agent_transaction() as conn:
            current = await self._require_agent(conn, agent_id)
            if current.archived:
                raise AgentArchived(agent_id)
            proposed = current
            if resolve_attachments is not None:
                proposed = resolve_attachments(current, await self._all_skills(conn))
            return await self._replace_agent(conn, current, update(proposed))

    async def _replace_agent(
        self, conn: aiosqlite.Connection, current: Agent, updated: Agent
    ) -> Agent:
        if updated.id != current.id or updated.archived != current.archived:
            raise ValueError("an agent edit cannot change its ID or archival state")
        if updated.role_settings is None:
            await self._validate_mcp_references(conn, updated.integration_ids)
        if updated.name != current.name:
            updated = replace(updated, name=updated.name.strip())
            if updated.name != current.name.strip():
                await self._require_available_agent_name(conn, updated)
        if updated.ordered_skill_attachments != current.ordered_skill_attachments:
            await self._replace_skill_attachments(conn, updated)
        await conn.execute(
            "UPDATE agents SET config = ?, project_label = ?, workspace_id = ? WHERE id = ?",
            (
                _agent_to_json(updated),
                updated.project_label,
                updated.workspace_id,
                updated.id,
            ),
        )
        if updated.role_settings != current.role_settings:
            if updated.role_settings is not None:
                await self._validate_new_skill_selections(
                    conn,
                    current.role_settings.overrides
                    if current.role_settings
                    else AgentSettingValues(),
                    updated.role_settings.overrides,
                )
            await self._write_role_settings(conn, updated)
            return await self._require_agent(conn, updated.id)
        return updated

    async def _write_role_settings(self, conn: aiosqlite.Connection, agent: Agent) -> None:
        settings = agent.role_settings
        if settings is None and SCHEMA_VERSION < AGENT_ROLE_SCHEMA_VERSION:
            return
        if settings is not None:
            await self._validate_mcp_references(conn, settings.overrides.integrations)
        role_id = settings.role_id if settings is not None else None
        if role_id is not None and (await self._require_role(conn, role_id)).archived:
            raise RoleArchived(role_id)
        await conn.execute(
            "UPDATE agents SET role_id = ?, role_settings = ?, role_settings_pending = 0 "
            "WHERE id = ?",
            (role_id, _dump_role_settings(settings) if settings is not None else None, agent.id),
        )

    async def migrate_agent_role_settings(self, resolve: ResolveLegacySettings) -> None:
        """Migrate pending pre-role agents in one write transaction."""
        async with self._agent_transaction() as conn:
            rows = await (
                await conn.execute(_agent_select() + "WHERE role_settings_pending = 1 ORDER BY id")
            ).fetchall()
            if not rows:
                return
            skills = await self._all_skills(conn)
            select = await self._project_select(conn, include_board=True)
            projects = tuple(
                self._row_to_project(row)
                for row in await (await conn.execute(select + "ORDER BY id")).fetchall()
            )
            for row in rows:
                agent = self._agent_from_row(row)
                settings = await resolve(agent, skills, projects)
                if settings.role_id is not None:
                    raise ValueError("Upgraded agents cannot be assigned a role")
                await self._write_role_settings(conn, replace(agent, role_settings=settings))

    @staticmethod
    def _row_to_role(row: aiosqlite.Row) -> AgentRole:
        return AgentRole(
            RoleId(row["id"]),
            row["name"],
            AgentSettingValues(**json.loads(row["overrides"])),
            bool(row["archived"]),
        )

    async def _require_role(self, conn: aiosqlite.Connection, role_id: RoleId) -> AgentRole:
        row = await (
            await conn.execute("SELECT * FROM agent_roles WHERE id = ?", (role_id,))
        ).fetchone()
        if row is None:
            raise RoleNotFound(role_id)
        return self._row_to_role(row)

    @staticmethod
    async def _write_role(
        conn: aiosqlite.Connection, role: AgentRole, *, create: bool
    ) -> AgentRole:
        await SqliteSessionStore._validate_mcp_references(conn, role.overrides.integrations)
        data = (
            role.name,
            int(role.archived),
            json.dumps(role.overrides.to_dict(), ensure_ascii=False),
            role.id,
        )
        try:
            if create:
                await conn.execute(
                    "INSERT INTO agent_roles(name, archived, overrides, id) VALUES (?, ?, ?, ?)",
                    data,
                )
            else:
                await conn.execute(
                    "UPDATE agent_roles SET name = ?, archived = ?, overrides = ? WHERE id = ?",
                    data,
                )
        except sqlite3.IntegrityError as exc:
            if "agent_roles.name" in str(exc) or "agent_roles_active_name" in str(exc):
                raise RoleNameConflict() from exc
            raise
        return role

    async def create_role(self, role: AgentRole) -> AgentRole:
        async with self._agent_transaction() as conn:
            await self._validate_new_skill_selections(conn, AgentSettingValues(), role.overrides)
            return await self._write_role(conn, role, create=True)

    async def get_role(self, role_id: RoleId) -> AgentRole:
        async with self._connect() as conn:
            return await self._require_role(conn, role_id)

    async def list_roles(
        self,
        limit: int,
        cursor: str | None,
        *,
        include_archived: bool = False,
        sort: str | None = None,
    ) -> Page[AgentRole]:
        if not 1 <= limit <= 200:
            raise ValueError("Role page limit must be between 1 and 200")
        async with self._connect() as conn:
            if sort == "name":
                if not conn.in_transaction:
                    await conn.execute("BEGIN")
                result = await conn.execute(
                    "SELECT id, name FROM agent_roles WHERE ? OR archived = 0", (include_archived,)
                )
                page = name_id_page(
                    ((row["id"], row["name"]) for row in await result.fetchall()), limit, cursor
                )
                return Page(
                    tuple([await self._require_role(conn, id_) for id_ in page.items]), page.cursor
                )
            result = await conn.execute(
                "SELECT * FROM agent_roles WHERE id > ? AND (? OR archived = 0) "
                "ORDER BY id LIMIT ?",
                (cursor or "", include_archived, limit + 1),
            )
            rows = await result.fetchall()
        return Page(
            tuple(self._row_to_role(row) for row in rows[:limit]),
            rows[limit - 1]["id"] if len(rows) > limit else None,
        )

    async def patch_role(
        self, role_id: RoleId, update: Callable[[AgentRole], AgentRole]
    ) -> AgentRole:
        async with self._agent_transaction() as conn:
            current = await self._require_role(conn, role_id)
            if current.archived:
                raise RoleArchived(role_id)
            updated = update(current)
            if updated.id != role_id or updated.archived:
                raise ValueError("A role edit cannot change its ID or archive state")
            await self._validate_new_skill_selections(conn, current.overrides, updated.overrides)
            return await self._write_role(conn, updated, create=False)

    async def duplicate_role(self, role_id: RoleId, new_id: RoleId, name: str) -> AgentRole:
        async with self._agent_transaction() as conn:
            current = await self._require_role(conn, role_id)
            return await self._write_role(
                conn, AgentRole(new_id, name, current.overrides), create=True
            )

    async def archive_role(self, role_id: RoleId) -> AgentRole:
        async with self._agent_transaction() as conn:
            role = await self._require_role(conn, role_id)
            result = await conn.execute(
                "SELECT 1 FROM agents WHERE role_id = ? LIMIT 1", (role_id,)
            )
            if await result.fetchone() is not None:
                raise RoleInUse(role_id)
            return await self._write_role(conn, replace(role, archived=True), create=False)

    async def restore_role(self, role_id: RoleId, name: str | None = None) -> AgentRole:
        async with self._agent_transaction() as conn:
            role = await self._require_role(conn, role_id)
            if not role.archived:
                return role
            return await self._write_role(
                conn,
                replace(role, name=role.name if name is None else name, archived=False),
                create=False,
            )

    async def list_role_agents(
        self, role_id: RoleId, limit: int, cursor: str | None, *, sort: str | None = None
    ) -> Page[AgentRoleReference]:
        if not 1 <= limit <= 200:
            raise ValueError("Reference page limit must be between 1 and 200")
        async with self._connect() as conn:
            await self._require_role(conn, role_id)
            if sort == "name":
                if not conn.in_transaction:
                    await conn.execute("BEGIN")
                result = await conn.execute(
                    "SELECT id, json_extract(config, '$.name') AS name, workspace_id, archived "
                    "FROM agents WHERE role_id = ?",
                    (role_id,),
                )
                rows = {row["id"]: row for row in await result.fetchall()}
                page = name_id_page(
                    ((id_, row["name"]) for id_, row in rows.items()), limit, cursor
                )
                return Page(
                    tuple(
                        AgentRoleReference(
                            id_,
                            rows[id_]["name"],
                            rows[id_]["workspace_id"],
                            bool(rows[id_]["archived"]),
                        )
                        for id_ in page.items
                    ),
                    page.cursor,
                )
            result = await conn.execute(
                "SELECT id, json_extract(config, '$.name') AS name, workspace_id, archived "
                "FROM agents WHERE role_id = ? AND id > ? ORDER BY id LIMIT ?",
                (role_id, cursor or "", limit + 1),
            )
            rows = await result.fetchall()
        return Page(
            tuple(
                AgentRoleReference(
                    row["id"], row["name"], row["workspace_id"], bool(row["archived"])
                )
                for row in rows[:limit]
            ),
            rows[limit - 1]["id"] if len(rows) > limit else None,
        )

    async def archive_agent(self, agent_id: str) -> Agent:
        async with self._agent_transaction() as conn:
            current = await self._require_agent(conn, agent_id)
            await conn.execute("UPDATE agents SET archived = 1 WHERE id = ?", (agent_id,))
            return replace(current, archived=True)

    async def delete_agent(self, agent_id: str) -> None:
        async with self._agent_transaction() as conn:
            references = await conn.execute(
                "SELECT 1 FROM sessions WHERE agent_ref = ? LIMIT 1", (agent_id,)
            )
            if await references.fetchone() is not None:
                raise AgentConflict(agent_id, "still has sessions")
            cursor = await conn.execute("DELETE FROM agents WHERE id = ?", (agent_id,))
            if cursor.rowcount == 0:
                raise AgentNotFound(agent_id)

    async def create_registered_workspace(self, workspace: RegisteredWorkspace) -> bool:
        async with self._agent_transaction() as conn:
            result = await conn.execute(
                """
                INSERT INTO registered_workspaces (
                    id, name, directory, parent_path, parent_device, parent_inode,
                    directory_device, directory_inode
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING
                """,
                (
                    workspace.id,
                    workspace.name.strip(),
                    workspace.directory,
                    workspace.parent_path,
                    str(workspace.parent_identity.device),
                    str(workspace.parent_identity.inode),
                    str(workspace.directory_identity.device),
                    str(workspace.directory_identity.inode),
                ),
            )
            return result.rowcount == 1

    async def list_registered_workspaces(self) -> tuple[RegisteredWorkspace, ...]:
        async with self._connect() as conn:
            return await self._registered_workspaces(conn)

    async def rename_registered_workspace(self, workspace_id: str, name: str) -> None:
        async with self._agent_transaction() as conn:
            cursor = await conn.execute(
                "UPDATE registered_workspaces SET name = ? WHERE id = ?",
                (name.strip(), workspace_id),
            )
            if cursor.rowcount != 1:
                raise ValueError("workspace unavailable")

    @staticmethod
    async def _registered_workspaces(conn: aiosqlite.Connection) -> tuple[RegisteredWorkspace, ...]:
        result = await conn.execute("SELECT * FROM registered_workspaces ORDER BY id")
        return tuple(
            RegisteredWorkspace(
                id=row["id"],
                name=row["name"],
                directory=row["directory"],
                parent_path=row["parent_path"],
                parent_identity=DirectoryIdentity(
                    int(row["parent_device"]), int(row["parent_inode"])
                ),
                directory_identity=DirectoryIdentity(
                    int(row["directory_device"]), int(row["directory_inode"])
                ),
            )
            for row in await result.fetchall()
        )

    async def configuration_plan_snapshot(self, session_id: str) -> ConfigurationSnapshot:
        async with self._connect() as conn:
            if not conn.in_transaction:
                await conn.execute("BEGIN")
            agent_rows = await (await conn.execute(_agent_select() + "ORDER BY id")).fetchall()
            role_rows = await (
                await conn.execute("SELECT * FROM agent_roles ORDER BY id")
            ).fetchall()
            project_query = await self._project_select(conn, include_board=True)
            project_rows = await (await conn.execute(project_query + "ORDER BY id")).fetchall()
            integrations = await (
                await conn.execute(
                    "SELECT id, endpoint, skill_id, credential "
                    "FROM integration_settings ORDER BY id"
                )
            ).fetchall()
            mcp_ids = (
                tuple(
                    row["id"]
                    for row in await (
                        await conn.execute("SELECT id FROM mcp_integrations ORDER BY id")
                    ).fetchall()
                )
                if SCHEMA_VERSION >= MCP_SCHEMA_VERSION
                else ()
            )
            row = await (
                await conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,))
            ).fetchone()
            session = (
                Session(
                    id=session_id,
                    agent_id=row["agent_id"],
                    title=row["title"],
                    project_id=row["project_id"],
                    panel=SessionPanel(bool(row["panel_open"]), row["panel_tab"]),
                )
                if row is not None
                else None
            )
            return ConfigurationSnapshot(
                session=session,
                agents=tuple(self._agent_from_row(row) for row in agent_rows),
                roles=tuple(self._row_to_role(row) for row in role_rows),
                skills=await self._all_skills(conn),
                projects=tuple(self._row_to_project(row) for row in project_rows),
                workspaces=await self._registered_workspaces(conn),
                mcp_integration_ids=mcp_ids,
                integrations={
                    row["id"]: IntegrationSettings(
                        row["endpoint"], row["skill_id"], row["credential"]
                    )
                    for row in integrations
                },
            )

    async def create_change_plan(self, plan: PendingChangePlan) -> bool:
        """Insert the immutable submission; existing IDs keep their original payload."""
        columns = ""
        values = (
            plan.id,
            plan.session_id,
            plan.turn_id,
            plan.proposer_id,
            plan.reviewer_id,
            plan.payload_json,
            plan.created_at,
            _sortable_timestamp(plan.created_at),
        )
        if SCHEMA_VERSION >= PROPOSAL_PERMISSION_SCHEMA_VERSION:
            columns = ", review_json, revisions_json"
            values += (plan.review_json, plan.revisions_json)
        elif plan.review_json is not None or plan.revisions_json is not None:
            raise StorageError("configuration plans require the current session schema")
        placeholders = ", ".join("?" for _ in values)
        async with self._agent_transaction() as conn:
            result = await conn.execute(
                f"""
                INSERT INTO change_plans (
                    id, session_id, turn_id, proposer_id, reviewer_id, payload_json, created_at,
                    sort_created_at{columns}
                ) VALUES ({placeholders}) ON CONFLICT(id) DO NOTHING
                """,
                values,
            )
            if result.rowcount != 1:
                return False
            await self._append_change_plan_event(conn, plan.id, ChangePlanStatus.PENDING_REVIEW)
            return True

    async def _append_change_plan_event(
        self, conn: aiosqlite.Connection, plan_id: str, status: ChangePlanStatus
    ) -> None:
        sequence = (
            await self._next_session_event(conn)
            if await self._has_table(conn, "session_event_sequence")
            else None
        )
        actor_kind = "agent" if status is ChangePlanStatus.PENDING_REVIEW else "user"
        attributed = SCHEMA_VERSION >= SESSION_PARTICIPANTS_SCHEMA_VERSION
        participant_id = None
        if attributed:
            actor = await (
                await conn.execute(
                    """
                    SELECT participant.id FROM session_participants AS participant
                    JOIN change_plans AS plan ON plan.session_id = participant.session_id
                    WHERE plan.id = ? AND participant.kind = ?
                    """,
                    (plan_id, actor_kind),
                )
            ).fetchone()
            participant_id = actor["id"] if actor is not None else None
        if attributed:
            await conn.execute(
                """
                INSERT INTO change_plan_events
                    (sequence, plan_id, session_id, reviewer_id, status, recorded_at,
                     participant_id)
                SELECT ?, id, session_id, reviewer_id, ?, ?, ? FROM change_plans WHERE id = ?
                """,
                (
                    sequence,
                    status,
                    _sortable_timestamp(self._clock.now().isoformat()),
                    participant_id,
                    plan_id,
                ),
            )
        else:
            await conn.execute(
                """
                INSERT INTO change_plan_events
                    (sequence, plan_id, session_id, reviewer_id, status, recorded_at)
                SELECT ?, id, session_id, reviewer_id, ?, ? FROM change_plans WHERE id = ?
                """,
                (sequence, status, _sortable_timestamp(self._clock.now().isoformat()), plan_id),
            )

    @staticmethod
    async def _next_session_event(conn: aiosqlite.Connection) -> int:
        cursor = await conn.execute(
            "UPDATE session_event_sequence SET value = value + 1 RETURNING value"
        )
        return int((await cursor.fetchone())[0])

    async def _record_board_event(self, conn: aiosqlite.Connection, project_id: str) -> None:
        # Older schema versions under test create boards without the event table.
        if not await self._has_table(conn, "project_board_events"):
            return
        sequence = await self._next_session_event(conn)
        await conn.execute(
            """
            INSERT INTO project_board_events (sequence, project_id, recorded_at)
            VALUES (?, ?, ?)
            """,
            (sequence, project_id, _sortable_timestamp(self._clock.now().isoformat())),
        )

    async def list_change_plans(
        self, session_id: str, reviewer_id: str
    ) -> tuple[PendingChangePlan, ...]:
        async with self._connect() as conn:
            result = await conn.execute(
                """
                SELECT * FROM change_plans
                WHERE session_id = ? AND reviewer_id = ? AND review_json IS NULL
                ORDER BY created_at, id
                """,
                (session_id, reviewer_id),
            )
            return tuple(_stored_change_plan(row) for row in await result.fetchall())

    async def list_change_plans_page(
        self,
        reviewer_id: str,
        status: ChangePlanStatus | None,
        *,
        session_id: str | None = None,
        limit: int = 50,
        cursor: str | None = None,
        configuration: bool = False,
    ) -> Page[ChangePlanMetadata]:
        """Page the reviewer's plans by submission time and ID.

        The internal cursor identifies the last row. Its order key remains usable
        if that row's lifecycle status changes before the next page.
        """
        if not 1 <= limit <= 200:
            raise ValueError("change plan page limit must be between 1 and 200")
        if status is None and session_id is None and not configuration:
            raise ValueError("all change plan statuses require a session")
        scope = "reviewer_id = ? AND (review_json IS NOT NULL) = ?"
        identifiers = (reviewer_id, configuration)
        if session_id is not None:
            scope += " AND session_id = ?"
            identifiers += (session_id,)
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            status_filter = "AND status = ?" if status is not None else ""
            params: tuple[str | int, ...] = (
                identifiers if status is None else (*identifiers, status)
            )
            after = ""
            if cursor is not None:
                anchor_query = await conn.execute(
                    f"SELECT id, sort_created_at FROM change_plans WHERE {scope} AND rowid = ?",
                    (*identifiers, cursor),
                )
                anchor = await anchor_query.fetchone()
                if anchor is None:
                    raise ValueError("invalid change plan cursor")
                after = "AND (sort_created_at, id) < (?, ?)"
                params += (anchor["sort_created_at"], anchor["id"])
            result = await conn.execute(
                f"""
                SELECT rowid AS cursor_key, id, session_id, turn_id, proposer_id, created_at, status
                FROM change_plans
                WHERE {scope} {status_filter} {after}
                ORDER BY sort_created_at DESC, id DESC LIMIT ?
                """,
                (*params, limit + 1),
            )
            rows = await result.fetchall()
        return Page(
            items=tuple(
                ChangePlanMetadata(
                    row["id"],
                    row["session_id"],
                    row["turn_id"],
                    row["proposer_id"],
                    row["created_at"],
                    ChangePlanStatus(row["status"]),
                )
                for row in rows[:limit]
            ),
            cursor=str(rows[limit - 1]["cursor_key"]) if len(rows) > limit else None,
        )

    async def get_change_plan(
        self, plan_id: str, reviewer_id: str, *, configuration: bool = False
    ) -> ChangePlanDetail | None:
        """Read the review record and its terminal outcomes from one snapshot."""
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            result = await conn.execute(
                """
                SELECT plan.*, approval.approved_at
                FROM change_plans AS plan
                LEFT JOIN change_plan_approvals AS approval ON approval.plan_id = plan.id
                WHERE plan.id = ? AND plan.reviewer_id = ? AND (plan.review_json IS NOT NULL) = ?
                """,
                (plan_id, reviewer_id, configuration),
            )
            row = await result.fetchone()
            if row is None:
                return None
            status = ChangePlanStatus(row["status"])
            approval = None
            if row["approved_at"] is not None:
                approval = ChangePlanApproval(plan_id, reviewer_id, row["approved_at"])
            items = ()
            if status is ChangePlanStatus.APPLIED:
                result = await conn.execute(
                    """
                    SELECT outcome.* FROM change_plans AS plan
                    JOIN json_each(plan.payload_json, '$.items') AS item
                    JOIN change_plan_items AS outcome
                      ON outcome.plan_id = plan.id
                     AND outcome.item_key = json_extract(plan.payload_json, item.fullkey || '.key')
                    WHERE plan.id = ? AND outcome.state <> 'in_progress'
                    ORDER BY item.key
                    """,
                    (plan_id,),
                )
                items = tuple(_plan_journal_entry(entry) for entry in await result.fetchall())
            return ChangePlanDetail(_stored_change_plan(row), status, approval, items)

    async def record_change_plan_approval(
        self,
        approval: ChangePlanApproval,
        *,
        allow_applied: bool = True,
        configuration: bool = False,
    ) -> ChangePlanApproval | None:
        """Atomically claim approval or return the original approval on an eligible retry."""
        async with self._agent_transaction() as conn:
            inserted = await conn.execute(
                """
                INSERT INTO change_plan_approvals (plan_id, reviewer_id, approved_at)
                SELECT id, reviewer_id, ? FROM change_plans
                WHERE id = ? AND reviewer_id = ? AND status = 'pending_review'
                  AND (review_json IS NOT NULL) = ?
                ON CONFLICT(plan_id) DO NOTHING
                """,
                (approval.approved_at, approval.plan_id, approval.reviewer_id, configuration),
            )
            if inserted.rowcount == 1:
                await conn.execute(
                    "UPDATE change_plans SET status = 'applying' WHERE id = ?", (approval.plan_id,)
                )
            result = await conn.execute(
                """
                SELECT approval.* FROM change_plan_approvals AS approval
                JOIN change_plans AS plan ON plan.id = approval.plan_id
                WHERE approval.plan_id = ? AND approval.reviewer_id = ?
                  AND (plan.review_json IS NOT NULL) = ?
                  AND (plan.status = 'applying' OR (plan.status = 'applied' AND ?))
                """,
                (approval.plan_id, approval.reviewer_id, configuration, allow_applied),
            )
            row = await result.fetchone()
            return ChangePlanApproval(**dict(row)) if row is not None else None

    async def decline_change_plan(
        self, plan_id: str, reviewer_id: str, *, configuration: bool = False
    ) -> bool:
        async with self._agent_transaction() as conn:
            result = await conn.execute(
                """
                UPDATE change_plans SET status = 'declined'
                WHERE id = ? AND reviewer_id = ? AND status = 'pending_review'
                  AND (review_json IS NOT NULL) = ?
                """,
                (plan_id, reviewer_id, configuration),
            )
            if result.rowcount != 1:
                return False
            await self._append_change_plan_event(conn, plan_id, ChangePlanStatus.DECLINED)
            return True

    async def finalize_change_plan(self, plan_id: str, reviewer_id: str) -> bool:
        async with self._agent_transaction() as conn:
            result = await conn.execute(
                f"""
                UPDATE change_plans SET status = 'applied'
                WHERE id = ? AND reviewer_id = ? AND status = 'applying'
                  AND {_CHANGE_PLAN_COMPLETE}
                """,
                (plan_id, reviewer_id),
            )
            if result.rowcount == 1:
                await self._append_change_plan_event(conn, plan_id, ChangePlanStatus.APPLIED)
                return True
            existing = await conn.execute(
                "SELECT 1 FROM change_plans "
                "WHERE id = ? AND reviewer_id = ? AND status = 'applied'",
                (plan_id, reviewer_id),
            )
            return await existing.fetchone() is not None

    async def append_change_plan_item(self, entry: PlanJournalEntry) -> bool:
        """Append an approved item's next event, preserving any terminal outcome."""
        async with self._agent_transaction() as conn:
            result = await conn.execute(
                """
                INSERT INTO change_plan_items (plan_id, item_key, sequence, state, details_json)
                SELECT ?, ?, ?, ?, ?
                WHERE EXISTS (SELECT 1 FROM change_plans WHERE id = ? AND status = 'applying')
                  AND NOT EXISTS (
                    SELECT 1 FROM change_plan_items
                    WHERE plan_id = ? AND item_key = ? AND state <> 'in_progress'
                  )
                  AND ? = (
                    SELECT COALESCE(MAX(sequence) + 1, 0) FROM change_plan_items
                    WHERE plan_id = ? AND item_key = ?
                  )
                """,
                (
                    entry.plan_id,
                    entry.item_key,
                    entry.sequence,
                    entry.state,
                    entry.details_json,
                    entry.plan_id,
                    entry.plan_id,
                    entry.item_key,
                    entry.sequence,
                    entry.plan_id,
                    entry.item_key,
                ),
            )
            return result.rowcount == 1

    async def list_change_plan_items(self, plan_id: str) -> tuple[PlanJournalEntry, ...]:
        async with self._connect() as conn:
            result = await conn.execute(
                "SELECT * FROM change_plan_items WHERE plan_id = ? ORDER BY item_key, sequence",
                (plan_id,),
            )
            return tuple(_plan_journal_entry(row) for row in await result.fetchall())

    async def latest_change_plan_event(self, session_id: str, reviewer_id: str) -> int:
        async with self._connect() as conn:
            result = await conn.execute(
                """
                SELECT COALESCE(MAX(sequence), 0) FROM change_plan_events
                WHERE session_id = ? AND reviewer_id = ?
                """,
                (session_id, reviewer_id),
            )
            return (await result.fetchone())[0]

    async def list_change_plan_events(
        self,
        session_id: str,
        reviewer_id: str,
        *,
        after: int,
        retained_since: datetime | None = None,
        limit: int = 200,
    ) -> tuple[ChangePlanEvent, ...] | None:
        """Validate a replay anchor and read a page from the same snapshot.

        An established subscription advances its server-owned position without
        applying the reconnect retention check to each successive page.
        """
        if after < 0 or not 1 <= limit <= 200:
            raise ValueError("invalid change plan event position or limit")
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            if retained_since is not None:
                anchor = await conn.execute(
                    """
                    SELECT 1 FROM change_plan_events
                    WHERE session_id = ? AND reviewer_id = ? AND sequence = ? AND recorded_at >= ?
                    """,
                    (
                        session_id,
                        reviewer_id,
                        after,
                        _sortable_timestamp(retained_since.isoformat()),
                    ),
                )
                if await anchor.fetchone() is None:
                    return None
            result = await conn.execute(
                """
                SELECT event.sequence, event.plan_id, event.session_id, plan.turn_id, event.status,
                       (plan.review_json IS NOT NULL) AS configuration_plan, event.participant_id
                FROM change_plan_events AS event
                JOIN change_plans AS plan ON plan.id = event.plan_id
                WHERE event.session_id = ? AND event.reviewer_id = ? AND event.sequence > ?
                ORDER BY event.sequence LIMIT ?
                """,
                (session_id, reviewer_id, after, limit),
            )
            return tuple(
                ChangePlanEvent(
                    row["sequence"],
                    row["plan_id"],
                    row["session_id"],
                    row["turn_id"],
                    ChangePlanStatus(row["status"]),
                    bool(row["configuration_plan"]),
                    row["participant_id"],
                )
                for row in await result.fetchall()
            )

    async def create_project(self, project: Project) -> Project:
        if project.board_enabled:
            raise ValueError("new projects start with the board disabled")
        if project.openspec_enabled:
            raise ValueError("new projects start with OpenSpec disabled")
        project = replace(project, name=project.name.strip())
        async with self._agent_transaction() as conn:
            if SCHEMA_VERSION >= TASK_SESSION_LINK_SCHEMA_VERSION:
                reserved = await conn.execute(
                    "INSERT INTO session_resource_ids VALUES ('project', ?) ON CONFLICT DO NOTHING",
                    (project.id,),
                )
                if not reserved.rowcount:
                    raise ProjectConflict(project.id)
            await self._require_available_project_name(conn, project)
            cursor = await conn.execute(
                """
                INSERT INTO projects (id, workspace_id, name, directory, legacy_scope_id)
                VALUES (?, ?, ?, ?, ?) ON CONFLICT(id) DO NOTHING
                """,
                (
                    project.id,
                    project.workspace_id,
                    project.name,
                    project.directory,
                    project.legacy_scope_id,
                ),
            )
            if cursor.rowcount == 0:
                raise ProjectConflict(project.id)
        return project

    @staticmethod
    async def _require_available_project_name(conn: aiosqlite.Connection, project: Project) -> None:
        async with conn.execute(
            "SELECT name FROM projects WHERE workspace_id = ? AND id <> ?",
            (project.workspace_id, project.id),
        ) as rows:
            async for (name,) in rows:
                if name.strip() == project.name:
                    raise ProjectNameConflict(project.id)

    async def _project_select(self, conn: aiosqlite.Connection, *, include_board: bool) -> str:
        fields = _PROJECT_FIELDS
        if include_board:
            fields += (
                ", COALESCE((SELECT enabled FROM project_boards "
                "WHERE project_id = projects.id), 0) AS board_enabled"
            )
        if await self._has_column(conn, "projects", "openspec_enabled"):
            fields += ", openspec_enabled"
        return f"SELECT {fields} FROM projects "

    async def _require_project(
        self,
        conn: aiosqlite.Connection,
        project_id: str,
        workspace_id: str | None = None,
        *,
        include_board: bool = False,
    ) -> Project:
        select = await self._project_select(conn, include_board=include_board)
        cursor = await conn.execute(select + "WHERE id = ?", (project_id,))
        row = await cursor.fetchone()
        if row is None or (workspace_id is not None and row["workspace_id"] != workspace_id):
            raise ProjectNotFound(project_id)
        return self._row_to_project(row)

    @staticmethod
    def _row_to_project(row: aiosqlite.Row) -> Project:
        fields = dict(row)
        fields["board_enabled"] = bool(fields.get("board_enabled", False))
        fields["openspec_enabled"] = bool(fields.get("openspec_enabled", False))
        return Project(**fields)

    async def get_project(self, project_id: str, *, workspace_id: str | None = None) -> Project:
        async with self._connect() as conn:
            return await self._require_project(conn, project_id, workspace_id, include_board=True)

    async def is_board_enabled(self, workspace_id: str, project_id: str) -> bool:
        return (await self.get_project(project_id, workspace_id=workspace_id)).board_enabled

    async def set_board_enabled(self, workspace_id: str, project_id: str, enabled: bool) -> None:
        async with self._agent_transaction() as conn:
            await self._require_project(conn, project_id, workspace_id)
            await self._set_board_enabled(conn, project_id, enabled)

    async def _set_board_enabled(
        self, conn: aiosqlite.Connection, project_id: str, enabled: bool
    ) -> None:
        if not enabled:
            cursor = await conn.execute(
                "UPDATE project_boards SET enabled = 0 WHERE project_id = ? AND enabled = 1",
                (project_id,),
            )
            if cursor.rowcount:
                if SCHEMA_VERSION >= BOARD_EDIT_SCHEMA_VERSION:
                    await self._close_board_edit_requests(conn, project_id)
                await self._record_board_event(conn, project_id)
            return
        cursor = await conn.execute(
            "INSERT INTO project_boards (project_id, enabled) VALUES (?, 1) "
            "ON CONFLICT(project_id) DO NOTHING",
            (project_id,),
        )
        if cursor.rowcount:
            await conn.executemany(
                "INSERT INTO project_board_columns (project_id, id, role, label) "
                "VALUES (?, ?, ?, ?)",
                [(project_id, self._ids.new_id(), role, label) for role, label in DEFAULT_COLUMNS],
            )
            await self._record_board_event(conn, project_id)
        else:
            cursor = await conn.execute(
                "UPDATE project_boards SET enabled = 1 WHERE project_id = ? AND enabled = 0",
                (project_id,),
            )
            if cursor.rowcount:
                await self._record_board_event(conn, project_id)

    async def _require_enabled_board(
        self, conn: aiosqlite.Connection, workspace_id: str, project_id: str
    ) -> None:
        project = await self._require_project(conn, project_id, workspace_id, include_board=True)
        if not project.board_enabled:
            raise BoardUnavailable("project board is disabled")

    @staticmethod
    def _row_to_board_card(row: aiosqlite.Row) -> BoardCard:
        taker = None
        if row["taker_kind"] is not None:
            taker = Author(row["taker_kind"], row["taker_id"])
        return BoardCard(
            row["id"],
            row["column_id"],
            row["title"],
            row["description"],
            taker,
            BoardTaskType(row["task_type"] if "task_type" in row.keys() else BoardTaskType.TASK),
        )

    @staticmethod
    async def _board_columns(
        conn: aiosqlite.Connection, project_id: str
    ) -> dict[ColumnRole, BoardColumn]:
        async with conn.execute(
            "SELECT id, role, label FROM project_board_columns WHERE project_id = ?",
            (project_id,),
        ) as rows:
            columns = {}
            for row in await rows.fetchall():
                role = ColumnRole(row["role"])
                columns[role] = BoardColumn(row["id"], role, row["label"])
            return columns

    async def get_board(self, workspace_id: str, project_id: str) -> ProjectBoard:
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            await self._require_enabled_board(conn, workspace_id, project_id)
            return await self._read_board(conn, project_id)

    async def _read_board(self, conn: aiosqlite.Connection, project_id: str) -> ProjectBoard:
        columns = await self._board_columns(conn, project_id)
        async with conn.execute(_BOARD_CARD_SELECT + " ORDER BY id", (project_id,)) as rows:
            cards = tuple(self._row_to_board_card(row) for row in await rows.fetchall())
        cards = await self._project_board_work(conn, project_id, cards)
        return ProjectBoard(project_id, tuple(columns[role] for role, _ in DEFAULT_COLUMNS), cards)

    async def rename_board_column(
        self, workspace_id: str, project_id: str, column_id: str, label: str
    ) -> BoardColumn:
        async with self._agent_transaction() as conn:
            await self._require_enabled_board(conn, workspace_id, project_id)
            columns = await self._board_columns(conn, project_id)
            column = next((column for column in columns.values() if column.id == column_id), None)
            if column is None:
                raise BoardColumnNotFound("column does not belong to the project board")
            renamed = replace(column, label=label)
            await conn.execute(
                "UPDATE project_board_columns SET label = ? WHERE project_id = ? AND id = ?",
                (renamed.label, project_id, column_id),
            )
            await self._record_board_event(conn, project_id)
            return renamed

    async def resolve_board_card_owner(self, workspace_id: str, card_id: str) -> CardAddress:
        async with self._connect() as conn:
            row = await (
                await conn.execute(
                    """SELECT card.project_id FROM project_board_cards AS card
                       JOIN projects AS project ON project.id = card.project_id
                       JOIN project_boards AS board ON board.project_id = card.project_id
                       WHERE card.id = ? AND project.workspace_id = ? AND board.enabled = 1""",
                    (card_id, workspace_id),
                )
            ).fetchone()
            if row is None:
                raise BoardCardNotFound("card is unavailable")
            return CardAddress(row["project_id"], card_id)

    @staticmethod
    async def _canonical_board_card_id(
        conn: aiosqlite.Connection, project_id: str, card_id: str
    ) -> str:
        if SCHEMA_VERSION < TASK_SESSION_LINK_SCHEMA_VERSION:
            return card_id
        row = await (
            await conn.execute(
                "SELECT card_id FROM project_board_card_aliases "
                "WHERE project_id = ? AND alias_id = ?",
                (project_id, card_id),
            )
        ).fetchone()
        return row[0] if row is not None else card_id

    async def read_task_session_links(
        self, *, session_ids: Sequence[str] = (), card_ids: Sequence[str] = ()
    ) -> tuple[TaskSessionLink, ...]:
        if not (session_ids or card_ids):
            return ()
        column = "session_id" if session_ids else "card_id"
        async with self._connect() as conn:
            rows = await (
                await conn.execute(
                    f"""SELECT link.*, event.id AS event_id, event.origin,
                               event.created_at, event.message_id
                        FROM task_session_links AS link
                        JOIN task_session_events AS event
                          ON event.card_id = link.card_id AND event.session_id = link.session_id
                        WHERE link.{column} IN (SELECT value FROM json_each(?))
                        ORDER BY link.card_id, link.session_id, event.created_at DESC, event.id""",
                    (json.dumps(list(session_ids or card_ids)),),
                )
            ).fetchall()
        links = []
        for _, group in groupby(rows, lambda row: (row["card_id"], row["session_id"])):
            events = tuple(group)
            row = events[0]
            links.append(
                TaskSessionLink(
                    CardAddress(row["project_id"], row["card_id"]),
                    row["session_id"],
                    row["first_at"],
                    row["latest_at"],
                    tuple(
                        TaskLinkEvent(
                            event["event_id"],
                            TaskLinkOrigin(event["origin"]),
                            event["created_at"],
                            event["message_id"],
                        )
                        for event in events
                    ),
                )
            )
        return tuple(links)

    async def get_linked_task_states(
        self, workspace_id: str, card_ids: Sequence[str]
    ) -> dict[str, LinkedTaskState]:
        if not card_ids:
            return {}
        async with self._connect() as conn:
            rows = await (
                await conn.execute(
                    """SELECT card.*, column.label AS column_label
                       FROM project_board_cards AS card
                       JOIN projects AS project ON project.id = card.project_id
                       JOIN project_boards AS board ON board.project_id = card.project_id
                       JOIN project_board_columns AS column
                         ON column.project_id = card.project_id AND column.id = card.column_id
                       WHERE project.workspace_id = ? AND board.enabled = 1
                         AND card.id IN (SELECT value FROM json_each(?))""",
                    (workspace_id, json.dumps(list(card_ids))),
                )
            ).fetchall()
            return {
                row["id"]: LinkedTaskState(self._row_to_board_card(row), row["column_label"])
                for row in rows
            }

    @staticmethod
    async def _require_task_link_membership(
        conn: aiosqlite.Connection, session_id: str, project_id: str
    ) -> None:
        session = await (
            await conn.execute("SELECT project_id FROM sessions WHERE id = ?", (session_id,))
        ).fetchone()
        if session is None:
            raise SessionNotFound(session_id)
        if session["project_id"] != project_id:
            raise TaskChatProjectMismatch("session is outside the card's project")

    async def _record_task_link(
        self,
        conn: aiosqlite.Connection,
        project_id: str,
        card: BoardCard,
        origin: TaskLinkOrigin,
        source: TaskLinkSource,
        created_at: str,
    ) -> None:
        await self._require_task_link_membership(conn, source.session_id, project_id)
        await conn.execute(
            """INSERT INTO task_session_links VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(card_id, session_id)
               DO UPDATE SET latest_at = MAX(latest_at, excluded.latest_at)""",
            (project_id, card.id, source.session_id, created_at, created_at),
        )
        await conn.execute(
            "INSERT INTO task_session_events VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                await self._allocate_resource_id(conn, "event"),
                card.id,
                source.session_id,
                origin,
                source.operation_id,
                created_at,
                source.message_id,
            ),
        )
        await conn.execute(
            """UPDATE sessions SET title = ?, task_title_eligible = 0,
                                  updated_at = MAX(updated_at, ?)
               WHERE id = ? AND task_title_eligible = 1""",
            (card.title, created_at, source.session_id),
        )

    @staticmethod
    def _task_chat_key(request: TaskChatRequest) -> tuple[str, str, str, str]:
        return request.session_id, request.actor.kind, request.actor.id, request.request_id

    async def _task_chat_receipt(
        self, conn: aiosqlite.Connection, request: TaskChatRequest
    ) -> TaskChatReceipt | None:
        row = await (
            await conn.execute(
                """SELECT * FROM task_chat_receipts
                   WHERE session_id = ? AND actor_kind = ? AND actor_id = ? AND request_id = ?""",
                self._task_chat_key(request),
            )
        ).fetchone()
        if row is None:
            return None
        if (row["project_id"], row["card_id"], json.loads(row["recipient_ids"])) != (
            request.card.project_id,
            request.card.card_id,
            list(request.recipient_ids) if request.recipient_ids is not None else None,
        ):
            raise TaskChatRequestConflict("request identifier already used with different input")
        return TaskChatReceipt(
            request,
            Turn(**json.loads(row["turn_json"])),
            row["worker_id"] if "worker_id" in row.keys() else None,
        )

    async def get_task_chat_receipt(self, request: TaskChatRequest) -> TaskChatReceipt | None:
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            await self._require_enabled_board(conn, request.workspace_id, request.card.project_id)
            card = await self._require_board_card(
                conn, request.card.project_id, request.card.card_id
            )
            return await self._task_chat_receipt(
                conn, replace(request, card=CardAddress(request.card.project_id, card.id))
            )

    async def admit_task_chat(
        self,
        request: TaskChatRequest,
        turn: Turn,
        message: UserMessage,
        *,
        expected_count: int,
        selected_recipients: Sequence[str] = (),
        queued_turns: Sequence[Turn] = (),
    ) -> TaskChatAdmission:
        project_id = request.card.project_id
        async with self._agent_transaction() as conn:
            await self._require_enabled_board(conn, request.workspace_id, project_id)
            card = await self._require_board_card(conn, project_id, request.card.card_id)
            request = replace(request, card=CardAddress(project_id, card.id))
            if (receipt := await self._task_chat_receipt(conn, request)) is not None:
                return TaskChatAdmission(receipt, None)
            validate_task_chat_admission(request, turn, message)
            await self._require_task_link_membership(conn, request.session_id, project_id)
            if await self._compaction_reserved(conn, request.session_id):
                raise SessionConflict(request.session_id, 1, 1)
            scenario = await self._scenario_progress_for_session(conn, request.session_id)
            if scenario is not None and scenario.status is ScenarioStatus.RUNNING:
                raise SessionConflict(request.session_id, 1, 1)
            if request.track_work:
                await self._require_satisfied_dependencies(conn, project_id, card.id)
            now = self._clock.now().isoformat()
            message = replace(message, content=(TextPart(task_chat_text(card)),))
            if selected_recipients:
                await self._admit_group_turn_in_transaction(
                    conn,
                    turn,
                    message,
                    expected_count=expected_count,
                    recipient_ids=selected_recipients,
                    queued_turns=queued_turns,
                )
            else:
                await self._admit_turn_in_transaction(
                    conn, turn, message, expected_count=expected_count
                )
            worker = None
            if request.track_work:
                memberships = await self._session_participants(conn, (request.session_id,))
                roster = worker_roster(memberships[request.session_id], tuple(selected_recipients))
                worker = BoardWorker(
                    self._ids.new_id(),
                    BoardWorkerOrigin.TAKE_INTO_CHAT,
                    now,
                    request.actor,
                    roster,
                    request.session_id,
                    turn.participant_id if len(roster) == 1 else None,
                )
                await self._start_board_work(
                    conn, project_id, card, worker, turn_id=turn.id, input_message_id=message.id
                )
            else:
                columns = await self._board_columns(conn, project_id)
                if card.column_id == columns[ColumnRole.BACKLOG].id:
                    await self._write_board_move(
                        conn, project_id, card, columns[ColumnRole.IN_PROGRESS], request.actor
                    )
            await self._record_task_link(
                conn,
                project_id,
                card,
                TaskLinkOrigin.TAKE_INTO_CHAT,
                TaskLinkSource(
                    request.session_id, json.dumps([*self._task_chat_key(request)[1:]]), message.id
                ),
                now,
            )
            receipt = TaskChatReceipt(request, turn, worker.id if worker else None)
            await conn.execute(
                """INSERT INTO task_chat_receipts
                   (session_id, actor_kind, actor_id, request_id, project_id, card_id,
                    recipient_ids, turn_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    *self._task_chat_key(request),
                    project_id,
                    card.id,
                    json.dumps(request.recipient_ids),
                    json.dumps(asdict(replace(turn, execution=None))),
                ),
            )
            if worker is not None:
                await conn.execute(
                    """UPDATE task_chat_receipts SET worker_id = ?
                       WHERE (session_id, actor_kind, actor_id, request_id) = (?, ?, ?, ?)""",
                    (worker.id, *self._task_chat_key(request)),
                )
            await self._record_board_event(conn, project_id)
            return TaskChatAdmission(receipt, message)

    @staticmethod
    async def _insert_board_worker(
        conn: aiosqlite.Connection,
        project_id: str,
        card_id: str,
        work: BoardWork,
        *,
        include_relations: bool | None = None,
    ) -> None:
        worker = work.worker
        snapshot = work.snapshot
        if include_relations is None:
            include_relations = SCHEMA_VERSION >= BOARD_RELATIONS_SCHEMA_VERSION
        relations = (
            (json.dumps([asdict(item) for item in snapshot.relations]),)
            if include_relations
            else ()
        )
        artifacts = (
            (json.dumps([asdict(item) for item in snapshot.artifacts]),)
            if SCHEMA_VERSION >= BOARD_ARTIFACT_REVIEW_SCHEMA_VERSION and snapshot.artifacts
            else ()
        )
        extra_columns = (", relations_json" if relations else "") + (
            ", artifacts_json" if artifacts else ""
        )
        extra_values = ", ?" * (len(relations) + len(artifacts))
        await conn.execute(
            f"""INSERT INTO project_board_workers
               (id, project_id, card_id, session_id, launch_id, turn_id, input_message_id,
                worker_json, title, description, result_ceiling{extra_columns})
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?{extra_values})""",
            (
                worker.id,
                project_id,
                card_id,
                worker.session_id,
                worker.launch_id,
                work.turn_id,
                work.input_message_id,
                json.dumps(asdict(worker)),
                snapshot.title,
                snapshot.description,
                snapshot.result_ceiling,
                *relations,
                *artifacts,
            ),
        )

    @staticmethod
    async def _board_result_ceiling(
        conn: aiosqlite.Connection, project_id: str, card_id: str
    ) -> int:
        row = await (
            await conn.execute(
                """SELECT COALESCE(MAX(sequence), 0) FROM project_board_results
               WHERE (project_id, card_id) = (?, ?)""",
                (project_id, card_id),
            )
        ).fetchone()
        return row[0]

    @staticmethod
    def _row_to_board_work(row: aiosqlite.Row) -> BoardWork:
        relations = ()
        if "relations_json" in row.keys():
            relations = tuple(
                BoardWorkRelation(
                    entry["id"],
                    RelationKind(entry["kind"]),
                    RelationDirection(entry["direction"]),
                    entry["peer_id"],
                    entry["reason"],
                    entry.get("source_worker_id"),
                    entry.get("source_result_id"),
                )
                for entry in json.loads(row["relations_json"])
            )
        return BoardWork(
            read_worker(json.loads(row["worker_json"])),
            BoardWorkSnapshot(
                row["title"],
                row["description"],
                row["result_ceiling"],
                relations,
                read_work_artifacts(json.loads(row["artifacts_json"]))
                if "artifacts_json" in row.keys()
                else (),
            ),
            row["turn_id"],
            row["input_message_id"],
        )

    @staticmethod
    def _row_to_board_result(row: aiosqlite.Row) -> BoardResult:
        return BoardResult(
            row["id"],
            row["project_id"],
            row["card_id"],
            row["created_at"],
            row["kind"],
            Author(**json.loads(row["author_json"])) if row["author_json"] else None,
            row["summary"],
            row["document_json"],
            BoardResultSource(row["launch_id"], row["session_id"]) if row["launch_id"] else None,
            BoardWorkOutcome(row["outcome"]),
            read_worker(json.loads(row["worker_json"])) if row["worker_json"] else None,
            row["sequence"],
            _requested_board_skill(row),
        )

    async def _project_board_work(
        self, conn: aiosqlite.Connection, project_id: str, cards: tuple[BoardCard, ...]
    ) -> tuple[BoardCard, ...]:
        if SCHEMA_VERSION < BOARD_WORK_SCHEMA_VERSION or not cards:
            return cards
        filtered = len(cards) == 1
        where = "project_id = ? AND card_id = ?" if filtered else "project_id = ?"
        params = (project_id, cards[0].id) if filtered else (project_id,)
        rows = await (
            await conn.execute(
                f"SELECT card_id, worker_json FROM project_board_workers "
                f"WHERE {where} ORDER BY rowid",
                params,
            )
        ).fetchall()
        workers: dict[str, list[BoardWorker]] = {}
        for row in rows:
            workers.setdefault(row["card_id"], []).append(
                read_worker(json.loads(row["worker_json"]))
            )
        counts = await (
            await conn.execute(
                f"""SELECT card_id, COUNT(*) AS result_count FROM project_board_results
                WHERE {where} GROUP BY card_id""",
                params,
            )
        ).fetchall()
        count_by_card = {row["card_id"]: row["result_count"] for row in counts}
        return tuple(
            replace(
                card,
                active_workers=tuple(workers.get(card.id, ())),
                result_count=count_by_card.get(card.id, 0),
            )
            for card in cards
        )

    @staticmethod
    async def _read_board_work_receipt(
        conn: aiosqlite.Connection,
        key: tuple[str, str, str, str, str],
        requested: list,
        *,
        legacy_input: list | None = None,
    ) -> dict | None:
        row = await (
            await conn.execute(
                """SELECT input_json, receipt_json FROM project_board_work_receipts
               WHERE (project_id, actor_kind, actor_id, operation, request_id) = (?, ?, ?, ?, ?)""",
                key,
            )
        ).fetchone()
        if row is None:
            return None
        original = json.loads(row["input_json"])
        if original != requested and original != legacy_input:
            raise BoardWorkRequestConflict("request identifier already used with different input")
        return json.loads(row["receipt_json"])

    @staticmethod
    async def _require_satisfied_dependencies(
        conn: aiosqlite.Connection, project_id: str, card_id: str
    ) -> None:
        if SCHEMA_VERSION < BOARD_RELATIONS_SCHEMA_VERSION:
            return
        rows = await (
            await conn.execute(
                """SELECT peer.id, peer.title, peer.column_id FROM project_board_relations AS link
               JOIN project_board_cards AS peer
                 ON (peer.project_id, peer.id) = (link.project_id, link.object_id)
               JOIN project_board_columns AS col
                 ON (col.project_id, col.id) = (peer.project_id, peer.column_id)
               WHERE (link.project_id, link.subject_id, link.kind) = (?, ?, 'depends_on')
                 AND col.role <> 'done'
               ORDER BY peer.id""",
                (project_id, card_id),
            )
        ).fetchall()
        if rows:
            raise BoardDependencyBlocked(tuple(CardReference(**dict(row)) for row in rows))

    async def _start_board_work(
        self,
        conn: aiosqlite.Connection,
        project_id: str,
        card: BoardCard,
        worker: BoardWorker,
        *,
        turn_id: str | None = None,
        input_message_id: str | None = None,
    ) -> BoardWorkStartReceipt:
        columns = await self._board_columns(conn, project_id)
        doing = columns[ColumnRole.IN_PROGRESS]
        updated = card.start_work(worker, doing.id)
        work = BoardWork(
            worker,
            BoardWorkSnapshot(
                card.title,
                card.description,
                await self._board_result_ceiling(conn, project_id, card.id),
                snapshot_relations(card.id, await self._read_board_relations(conn, project_id))
                if SCHEMA_VERSION >= BOARD_RELATIONS_SCHEMA_VERSION
                else (),
                tuple(
                    BoardWorkArtifact.capture(link)
                    for link in await self._artifact_links(conn, project_id, card.id)
                )
                if SCHEMA_VERSION >= BOARD_ARTIFACT_SCHEMA_VERSION
                else (),
            ),
            turn_id,
            input_message_id,
        )
        await self._insert_board_worker(conn, project_id, card.id, work)
        await self._write_board_move(conn, project_id, updated, doing, updated.taker)
        return BoardWorkStartReceipt(updated, work)

    async def start_board_work(
        self,
        workspace_id: str,
        project_id: str,
        card_id: str,
        actor: Author,
        request_id: str,
        *,
        source: TaskLinkSource | None = None,
        participant_id: str | None = None,
        turn_id: str | None = None,
        agent_name: str | None = None,
        reconciliation: ArtifactReconciliation | None = None,
    ) -> BoardWorkStartReceipt:
        if not request_id.strip():
            raise ValueError("request ID must be nonblank")
        origin = BoardWorkerOrigin.AGENT_TAKE if source is not None else BoardWorkerOrigin.TAKE
        key = (project_id, actor.kind, actor.id, origin.value, request_id)
        async with self._agent_transaction() as conn:
            await self._require_enabled_board(conn, workspace_id, project_id)
            card = await self._require_board_card(conn, project_id, card_id)
            agent_member = None
            if source is not None:
                await self._require_task_link_membership(conn, source.session_id, project_id)
                if actor.kind == "agent":
                    members = await self._session_participants(conn, (source.session_id,))
                    agent_member = board_agent_membership(
                        members.get(source.session_id, ()), participant_id, actor.id
                    )
                    if agent_member is None:
                        raise BoardWorkerConflict("acting agent membership is unavailable")
                    participant_id = agent_member.id
            requested = [card.id, source.session_id, participant_id] if source else [card.id]
            if previous := await self._read_board_work_receipt(
                conn, key, requested, legacy_input=[card.id]
            ):
                work = read_work(previous["work"])
                if source is not None and (
                    work.worker.session_id != source.session_id
                    or (
                        "reused" not in previous
                        and work.worker.participant_id is not None
                        and work.worker.participant_id != participant_id
                    )
                ):
                    raise BoardWorkRequestConflict(
                        "request identifier already used with different input"
                    )
                return BoardWorkStartReceipt(
                    read_card(previous["card"]), work, reused=previous.get("reused", False)
                )
            if source is not None and agent_member is not None:
                existing = board_take_assignment(card, source.session_id, agent_member.id)
                if existing is not None:
                    row = await (
                        await conn.execute(
                            "SELECT * FROM project_board_workers WHERE id = ?", (existing.id,)
                        )
                    ).fetchone()
                    receipt = BoardWorkStartReceipt(card, self._row_to_board_work(row), reused=True)
                    await conn.execute(
                        "INSERT INTO project_board_work_receipts VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (*key, json.dumps(requested), json.dumps(asdict(receipt))),
                    )
                    return receipt
            await self._require_satisfied_dependencies(conn, project_id, card.id)
            if reconciliation is not None:
                await self._reconcile_board_artifacts(
                    conn, workspace_id, project_id, reconciliation.moves, reconciliation.directory
                )
            now = self._clock.now().isoformat()
            worker = BoardWorker(
                self._ids.new_id(),
                origin,
                now,
                actor,
                roster=worker_roster(
                    (replace(agent_member, display_name=agent_member.display_name or agent_name),)
                )
                if agent_member is not None
                else (),
                session_id=source.session_id if source else None,
                participant_id=participant_id,
            )
            receipt = await self._start_board_work(conn, project_id, card, worker, turn_id=turn_id)
            if source is not None:
                await self._record_task_link(
                    conn, project_id, card, TaskLinkOrigin.TAKE, source, now
                )
            await conn.execute(
                "INSERT INTO project_board_work_receipts VALUES (?, ?, ?, ?, ?, ?, ?)",
                (*key, json.dumps(requested), json.dumps(asdict(receipt))),
            )
            await self._record_board_event(conn, project_id)
            return receipt

    @staticmethod
    async def _insert_board_history_result(conn: aiosqlite.Connection, result: BoardResult) -> None:
        source = result.source
        await conn.execute(
            """INSERT INTO project_board_results
               (id, project_id, card_id, launch_id, session_id, created_at, kind, author_json,
                summary, document_json, sequence, outcome, worker_id, worker_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                result.id,
                result.project_id,
                result.card_id,
                source.launch_id if source else None,
                source.session_id if source else None,
                result.created_at,
                result.kind,
                json.dumps(asdict(result.author)) if result.author else None,
                result.summary,
                result.document_json,
                result.sequence,
                result.outcome,
                result.worker.id if result.worker else None,
                json.dumps(asdict(result.worker)) if result.worker else None,
            ),
        )

    async def _settle_board_work(
        self,
        conn: aiosqlite.Connection,
        project_id: str,
        card: BoardCard,
        worker_id: str,
        outcome: BoardWorkOutcome,
        summary: str,
        *,
        author: Author | None = None,
        automatic: bool = False,
        result_id: str | None = None,
        created_at: str | None = None,
        document_json: str | None = None,
        kind: BoardTaskType | None = None,
    ) -> BoardWorkFinishReceipt:
        columns = await self._board_columns(conn, project_id)
        doing, done = columns[ColumnRole.IN_PROGRESS], columns[ColumnRole.DONE]
        updated = card.settle_work(worker_id, outcome, doing.id, done.id, automatic=automatic)
        worker = next(item for item in card.active_workers if item.id == worker_id)
        source = (
            BoardResultSource(worker.launch_id, worker.session_id)
            if worker.launch_id and worker.session_id
            else None
        )
        sequence = await self._board_result_ceiling(conn, project_id, card.id) + 1
        if kind is not None and source is not None and document_json is not None:
            result = BoardResult.from_scenario(
                id=result_id or self._ids.new_id(),
                project_id=project_id,
                card_id=card.id,
                created_at=created_at or self._clock.now().isoformat(),
                kind=kind,
                source=source,
                document_json=document_json,
                worker=worker,
                summary=summary,
                sequence=sequence,
            )
        else:
            result = BoardResult(
                result_id or self._ids.new_id(),
                project_id,
                card.id,
                created_at or self._clock.now().isoformat(),
                "text",
                author=author,
                summary=summary,
                source=source,
                outcome=outcome,
                worker=worker,
                sequence=sequence,
            )
        await self._insert_board_history_result(conn, result)
        if source is not None and SCHEMA_VERSION >= BOARD_RUN_SKILL_SCHEMA_VERSION:
            row = await (
                await conn.execute(_board_result_select() + " WHERE result.id = ?", (result.id,))
            ).fetchone()
            assert row is not None
            result = replace(result, requested_skill=_requested_board_skill(row))
        if SCHEMA_VERSION >= BOARD_RELATIONS_SCHEMA_VERSION:
            await conn.execute(
                """UPDATE project_board_relations SET source_result_id = ?
                   WHERE (source_worker_id, project_id, object_id) = (?, ?, ?)
                     AND source_result_id IS NULL""",
                (result.id, worker_id, project_id, card.id),
            )
        await conn.execute("DELETE FROM project_board_workers WHERE id = ?", (worker_id,))
        destination = done if updated.column_id == done.id else doing
        await self._write_board_move(conn, project_id, updated, destination, updated.taker)
        return BoardWorkFinishReceipt(updated, result)

    async def finish_board_work(
        self,
        workspace_id: str,
        project_id: str,
        card_id: str,
        worker_id: str,
        actor: Author,
        request_id: str,
        summary: str,
        *,
        artifacts: ArtifactBatch = (),
        source: TaskLinkSource | None = None,
    ) -> BoardWorkFinishReceipt:
        if not request_id.strip() or not summary.strip():
            raise ValueError("request ID and summary must be nonblank")
        operation = "agent_finish" if actor.kind == "agent" else "finish"
        key = (project_id, actor.kind, actor.id, operation, request_id)
        async with self._agent_transaction() as conn:
            await self._require_enabled_board(conn, workspace_id, project_id)
            card = await self._require_board_card(conn, project_id, card_id)
            if source is not None:
                await self._require_task_link_membership(conn, source.session_id, project_id)
            requested = [card.id, worker_id, summary]
            if artifacts:
                requested.append(requested_artifacts(artifacts))
            if previous := await self._read_board_work_receipt(conn, key, requested):
                return BoardWorkFinishReceipt(
                    read_card(previous["card"]), read_result(previous["result"])
                )
            if artifacts and actor.kind != "agent":
                raise ValueError("only an agent can publish artifact outputs")
            receipt = await self._settle_board_work(
                conn,
                project_id,
                card,
                worker_id,
                BoardWorkOutcome.COMPLETED,
                summary,
                author=actor,
            )
            if artifacts:
                targets = await self._require_board_artifact_targets(conn, project_id, artifacts)
                await self._write_artifact_batch(
                    conn, project_id, card.id, receipt.result.id, targets, source
                )
            await conn.execute(
                "INSERT INTO project_board_work_receipts VALUES (?, ?, ?, ?, ?, ?, ?)",
                (*key, json.dumps(requested), json.dumps(asdict(receipt))),
            )
            await self._record_board_event(conn, project_id)
            return receipt

    async def get_turn_board_work(self, turn: Turn) -> tuple[BoardWork, ...]:
        async with self._connect() as conn:
            rows = await self._turn_board_work_rows(conn, turn.id)
            return tuple(self._row_to_board_work(row) for row in rows)

    async def list_board_assignments(
        self,
        workspace_id: str,
        project_id: str,
        session_id: str,
        agent_id: str,
        participant_id: str | None,
    ) -> tuple[BoardAssignment, ...]:
        if SCHEMA_VERSION < BOARD_WORK_SCHEMA_VERSION:
            return ()
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            await self._require_enabled_board(conn, workspace_id, project_id)
            await self._require_task_link_membership(conn, session_id, project_id)
            members = await self._session_participants(conn, (session_id,))
            member = board_agent_membership(members.get(session_id, ()), participant_id, agent_id)
            if member is None:
                return ()
            rows = await (
                await conn.execute(
                    """SELECT card.id, card.title, card.task_type, card.column_id,
                              col.role, col.label, work.worker_json
                       FROM project_board_workers AS work
                       JOIN project_board_cards AS card
                         ON (card.project_id, card.id) = (work.project_id, work.card_id)
                       JOIN project_board_columns AS col
                         ON (col.project_id, col.id) = (card.project_id, card.column_id)
                       WHERE work.project_id = ? AND work.session_id = ?
                       ORDER BY work.rowid""",
                    (project_id, session_id),
                )
            ).fetchall()
            return tuple(
                BoardAssignment(
                    row["id"],
                    row["title"],
                    BoardTaskType(row["task_type"]),
                    BoardColumn(row["column_id"], ColumnRole(row["role"]), row["label"]),
                    worker,
                )
                for row in rows
                for worker in (read_worker(json.loads(row["worker_json"])),)
                if worker.is_assigned_to(session_id, member.id)
            )

    @staticmethod
    async def _turn_board_work_rows(
        conn: aiosqlite.Connection,
        turn_id: str,
    ) -> list[aiosqlite.Row]:
        if SCHEMA_VERSION < BOARD_WORK_SCHEMA_VERSION:
            return []
        return list(
            await (
                await conn.execute(
                    """SELECT worker.*
               FROM turns AS turn JOIN project_board_workers AS worker
                 ON worker.session_id = turn.session_id AND
                    (worker.turn_id = turn.id OR worker.input_message_id = turn.input_message_id)
               WHERE turn.id = ? ORDER BY worker.rowid""",
                    (turn_id,),
                )
            ).fetchall()
        )

    async def list_board_work_results(
        self,
        session_id: str,
        worker_id: str,
        *,
        after: int | None = None,
        limit: int = 50,
        newest: bool = False,
        board_scope: tuple[str, str] | None = None,
    ) -> BoardWorkResultPage:
        if not 1 <= limit <= 200 or (after is not None and after < 0):
            raise ValueError("invalid task snapshot page")
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            worker = await (
                await conn.execute(
                    """SELECT * FROM project_board_workers
                   WHERE id = ? AND session_id = ?""",
                    (worker_id, session_id),
                )
            ).fetchone()
            if worker is None:
                raise BoardWorkerConflict("worker does not belong to this session")
            if board_scope is not None:
                workspace_id, project_id = board_scope
                if worker["project_id"] != project_id:
                    raise BoardWorkerConflict("worker does not belong to this project")
                await self._require_enabled_board(conn, workspace_id, project_id)
                await self._require_task_link_membership(conn, session_id, project_id)
            order = "DESC" if newest else "ASC"
            rows = await (
                await conn.execute(
                    f"""{_board_result_select()}
                    WHERE (result.project_id, result.card_id) = (?, ?)
                    AND sequence > ? AND sequence <= ?
                    ORDER BY sequence {order} LIMIT ?""",
                    (
                        worker["project_id"],
                        worker["card_id"],
                        after or 0,
                        worker["result_ceiling"],
                        limit + 1,
                    ),
                )
            ).fetchall()
            items = tuple(self._row_to_board_result(row) for row in rows[:limit])
            snapshot = self._row_to_board_work(worker).snapshot
            result_ids = {item.id for item in items}
            return BoardWorkResultPage(
                items,
                str(items[-1].sequence) if len(rows) > limit else None,
                tuple(
                    link
                    for link in snapshot.artifacts
                    if link.result_id is None or link.result_id in result_ids
                ),
            )

    async def _settle_turn_board_work(
        self,
        conn: aiosqlite.Connection,
        turn_id: str,
        status: str,
        finished_at: str,
        *,
        group_complete: bool = False,
        group_stopped: bool = False,
    ) -> None:
        if status == "finished" and not group_complete:
            return
        rows = await self._turn_board_work_rows(conn, turn_id)
        for row in rows:
            work = self._row_to_board_work(row)
            if work.worker.scenario_controlled:
                continue
            outcome = status
            if group_complete and not group_stopped and work.input_message_id is not None:
                group_status = await (
                    await conn.execute(
                        """SELECT CASE WHEN MAX(turn.status = 'finished') THEN 'finished'
                                   WHEN MAX(turn.status = 'cancelled') THEN 'cancelled'
                                   ELSE 'failed' END
                       FROM session_group_turn_queue AS queue
                       JOIN turns AS turn ON turn.id = queue.turn_id
                       WHERE queue.session_id = ? AND queue.message_id = ?""",
                        (row["session_id"], row["input_message_id"]),
                    )
                ).fetchone()
                outcome = group_status[0]
            if outcome not in {"failed", "cancelled"}:
                continue
            # Input-bound work belongs to a group as a whole. A participant
            # error alone cannot settle it while other answers are pending.
            if not group_complete and work.input_message_id is not None:
                pending = await (
                    await conn.execute(
                        """SELECT 1 FROM session_group_turn_queue AS queue
                       JOIN turns AS turn ON turn.id = queue.turn_id
                       WHERE (queue.session_id, queue.message_id) = (?, ?)
                         AND turn.status IN ('pending', 'running') LIMIT 1""",
                        (row["session_id"], row["input_message_id"]),
                    )
                ).fetchone()
                if pending is not None:
                    continue
            project_id, card_id = row["project_id"], row["card_id"]
            card = await self._require_board_card(conn, project_id, card_id)
            summary = (
                "The associated execution was cancelled."
                if outcome == "cancelled"
                else "The associated execution failed."
            )
            await self._settle_board_work(
                conn,
                project_id,
                card,
                work.worker.id,
                BoardWorkOutcome(outcome),
                summary,
                automatic=True,
                created_at=finished_at,
            )
            await self._record_board_event(conn, project_id)

    async def list_card_results(
        self,
        workspace_id: str,
        project_id: str,
        card_id: str,
        *,
        limit: int = 50,
        before: int | None = None,
    ) -> Page[BoardResult]:
        if not 1 <= limit <= 200 or (before is not None and before < 1):
            raise ValueError("invalid result page")
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            await self._require_enabled_board(conn, workspace_id, project_id)
            card = await self._require_board_card(conn, project_id, card_id)
            condition = "" if before is None else "AND sequence < ?"
            bound = () if before is None else (before,)
            rows = await (
                await conn.execute(
                    f"""{_board_result_select()}
                    WHERE (result.project_id, result.card_id) = (?, ?) {condition}
                    ORDER BY sequence DESC LIMIT ?""",
                    (project_id, card.id, *bound, limit + 1),
                )
            ).fetchall()
            items = tuple(self._row_to_board_result(row) for row in rows[:limit])
            return Page(items, str(items[-1].sequence) if len(rows) > limit else None)

    async def _require_board_card(
        self, conn: aiosqlite.Connection, project_id: str, card_id: str
    ) -> BoardCard:
        card_id = await self._canonical_board_card_id(conn, project_id, card_id)
        async with conn.execute(_BOARD_CARD_SELECT + " AND id = ?", (project_id, card_id)) as rows:
            row = await rows.fetchone()
        if row is None:
            raise BoardCardNotFound("card does not belong to the project board")
        card = self._row_to_board_card(row)
        return (await self._project_board_work(conn, project_id, (card,)))[0]

    async def list_board_previews(
        self,
        workspace_id: str,
        project_id: str,
        *,
        card_ids: tuple[str, ...] | None = None,
    ) -> dict[str, BoardCollectionPreview]:
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            await self._require_enabled_board(conn, workspace_id, project_id)
            if card_ids is None:
                rows = await (
                    await conn.execute(
                        "SELECT id FROM project_board_cards WHERE project_id = ? ORDER BY id",
                        (project_id,),
                    )
                ).fetchall()
                card_ids = tuple(row["id"] for row in rows)
            if not card_ids:
                return {}
            marks = ", ".join("?" for _ in card_ids)
            scoped = (project_id, *card_ids)
            results = await (
                await conn.execute(
                    f"""
                    SELECT * FROM (
                        SELECT ranked.*, row_number() OVER (
                            PARTITION BY ranked.card_id ORDER BY ranked.sequence DESC
                        ) AS preview_rank
                        FROM ({_board_result_select()}
                              WHERE result.project_id = ? AND result.card_id IN ({marks})) AS ranked
                    ) WHERE preview_rank <= 3
                    ORDER BY card_id, preview_rank
                    """,
                    scoped,
                )
            ).fetchall()
            recent: dict[str, list[BoardResultPreview]] = {}
            for row in results:
                recent.setdefault(row["card_id"], []).append(
                    BoardResultPreview.from_result(self._row_to_board_result(row))
                )
            outputs = await (
                await conn.execute(
                    f"""
                    SELECT link.card_id, link.link_json
                    FROM project_board_artifacts AS link
                    JOIN project_board_results AS result
                      ON (result.project_id, result.card_id, result.id) =
                         (link.project_id, link.card_id, link.result_id)
                    WHERE link.project_id = ? AND link.result_id IS NOT NULL
                      AND link.card_id IN ({marks})
                    ORDER BY link.card_id, result.sequence DESC,
                             json_extract(link.link_json, '$.created_at'), link.id
                    """,
                    scoped,
                )
            ).fetchall()
            counts: dict[str, int] = {}
            selected: dict[str, list[BoardArtifact]] = {}
            for row in outputs:
                counts[row["card_id"]] = counts.get(row["card_id"], 0) + 1
                bucket = selected.setdefault(row["card_id"], [])
                if len(bucket) < 3:
                    bucket.append(read_artifact(row["link_json"]))
            return {
                card_id: BoardCollectionPreview(
                    tuple(recent.get(card_id, ())),
                    counts.get(card_id, 0),
                    tuple(selected.get(card_id, ())),
                )
                for card_id in card_ids
            }

    async def get_board_card(self, workspace_id: str, project_id: str, card_id: str) -> BoardCard:
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            await self._require_enabled_board(conn, workspace_id, project_id)
            return await self._require_board_card(conn, project_id, card_id)

    async def list_board_session_launches(
        self, workspace_id: str, project_id: str, card_id: str | None = None
    ) -> dict[str, tuple[BoardSessionLaunch, ...]]:
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            await self._require_enabled_board(conn, workspace_id, project_id)
            where = "project_id = ?"
            params = (project_id,)
            if card_id is not None:
                card_id = (await self._require_board_card(conn, project_id, card_id)).id
                where += " AND card_id = ?"
                params += (card_id,)
            async with conn.execute(
                f"""
                SELECT card_id, session_id, MAX(created_at) AS created_at
                FROM project_board_runs
                WHERE {where}
                GROUP BY card_id, session_id
                """,
                params,
            ) as rows:
                launches: dict[str, list[BoardSessionLaunch]] = {}
                for row in await rows.fetchall():
                    launches.setdefault(row["card_id"], []).append(
                        BoardSessionLaunch(row["session_id"], row["created_at"])
                    )
            return {card_id: tuple(items) for card_id, items in launches.items()}

    async def get_board_session_states(self, session_ids: set[str]) -> dict[str, BoardSessionState]:
        if not session_ids:
            return {}
        async with self._connect() as conn:
            async with conn.execute(
                """
                SELECT s.id, s.project_id, s.title, t.id AS active_turn_id,
                       c.actor_kind, c.actor_id
                FROM sessions AS s
                LEFT JOIN turns AS t ON t.session_id = s.id AND t.status = 'running'
                LEFT JOIN user_input_checkpoints AS c ON c.turn_id = t.id AND c.phase = 'pending'
                WHERE s.id IN (SELECT value FROM json_each(?))
                """,
                (json.dumps(list(session_ids)),),
            ) as rows:
                return {
                    row["id"]: BoardSessionState(
                        row["id"],
                        row["project_id"],
                        row["title"],
                        row["active_turn_id"],
                        Author(row["actor_kind"], row["actor_id"])
                        if row["actor_id"] is not None
                        else None,
                    )
                    for row in await rows.fetchall()
                }

    async def update_board_card_task_type(
        self,
        workspace_id: str,
        project_id: str,
        card_id: str,
        task_type: BoardTaskType,
    ) -> BoardCard:
        async with self._agent_transaction() as conn:
            await self._require_enabled_board(conn, workspace_id, project_id)
            card = await self._require_board_card(conn, project_id, card_id)
            card_id = card.id
            updated = replace(card, task_type=BoardTaskType(task_type))
            if updated == card:
                return card
            await conn.execute(
                "UPDATE project_board_cards SET task_type = ? WHERE project_id = ? AND id = ?",
                (updated.task_type.value, project_id, card_id),
            )
            await self._advance_board_card_revision(conn, project_id, card_id)
            await self._record_board_event(conn, project_id)
            return updated

    async def list_board_card_runs(
        self, workspace_id: str, project_id: str, card_id: str
    ) -> tuple[BoardRunHistoryRef, ...]:
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            await self._require_enabled_board(conn, workspace_id, project_id)
            card_id = (await self._require_board_card(conn, project_id, card_id)).id
            scenario_columns = (
                "scenario_status, (SELECT id FROM project_board_results AS result "
                "WHERE result.project_id = project_board_runs.project_id "
                "AND result.card_id = project_board_runs.card_id "
                "AND result.launch_id = project_board_runs.launch_id "
                f"{_board_result_document_join()}) AS result_id"
                if SCHEMA_VERSION >= SCENARIO_RUNS_SCHEMA_VERSION
                else "NULL AS scenario_status, NULL AS result_id"
            )
            skill_columns = (
                ", skill_ref, skill_name"
                if SCHEMA_VERSION >= BOARD_RUN_SKILL_SCHEMA_VERSION
                else ""
            )
            async with conn.execute(
                f"""
                SELECT launch_id, session_id, turn_id, task_type, created_at,
                    EXISTS(SELECT 1 FROM sessions WHERE sessions.id = project_board_runs.session_id)
                        AS available,
                    {scenario_columns}{skill_columns}
                FROM project_board_runs
                WHERE project_id = ? AND card_id = ?
                ORDER BY created_at DESC, launch_id DESC
                """,
                (project_id, card_id),
            ) as rows:
                return tuple(
                    BoardRunHistoryRef(
                        row["launch_id"],
                        row["session_id"],
                        row["turn_id"],
                        BoardTaskType(row["task_type"]),
                        row["created_at"],
                        bool(row["available"]),
                        row["scenario_status"],
                        row["result_id"],
                        _requested_board_skill(row),
                    )
                    for row in await rows.fetchall()
                )

    @staticmethod
    async def _scenario_progress_for_session(
        conn: aiosqlite.Connection, session_id: str
    ) -> ScenarioProgress | None:
        if SCHEMA_VERSION < SCENARIO_RUNS_SCHEMA_VERSION:
            return None
        row = await (
            await conn.execute(
                f"""SELECT run.scenario_phase, run.scenario_completed_steps,
                          run.scenario_total_steps, run.scenario_failure_count,
                          run.scenario_status, turn.input_message_id, result.id AS result_id
                   FROM project_board_runs AS run
                   LEFT JOIN turns AS turn ON turn.id = run.turn_id
                   LEFT JOIN project_board_results AS result
                     ON result.project_id = run.project_id
                    AND result.card_id = run.card_id
                    AND result.launch_id = run.launch_id
                    {_board_result_document_join()}
                   WHERE run.session_id = ? AND run.task_type = 'ideas'""",
                (session_id,),
            )
        ).fetchone()
        if row is None and SCHEMA_VERSION >= REVIEW_SCHEMA_VERSION:
            review = await SqliteSessionStore._board_review_row(conn, session_id)
            if review is not None:
                return await SqliteSessionStore._board_review_progress(conn, review)
        if row is None and SCHEMA_VERSION >= DEBATE_SCHEMA_VERSION:
            debate = await SqliteSessionStore._board_debate_row(conn, session_id)
            if debate is not None:
                return SqliteSessionStore._board_debate_progress(debate)
        if row is None or row["scenario_status"] is None:
            return None
        if row["input_message_id"] is None or row["scenario_phase"] is None:
            raise StorageError("scenario run has incomplete progress identity")
        return ScenarioProgress(
            row["input_message_id"],
            ScenarioPhase(row["scenario_phase"]),
            row["scenario_completed_steps"],
            row["scenario_total_steps"],
            row["scenario_failure_count"],
            ScenarioStatus(row["scenario_status"]),
            row["result_id"],
        )

    @staticmethod
    async def _board_debate_row(
        conn: aiosqlite.Connection, session_id: str
    ) -> aiosqlite.Row | None:
        return await (
            await conn.execute(
                f"""SELECT debate.*, run.session_id, run.scenario_status, run.scenario_phase,
                          run.scenario_completed_steps, run.scenario_total_steps,
                          run.scenario_failure_count, run.input_snapshot_json,
                          result.id AS result_id
                   FROM project_board_runs AS run
                   JOIN project_board_debate AS debate USING (project_id, card_id, launch_id)
                   LEFT JOIN project_board_results AS result
                     ON (result.project_id, result.card_id, result.launch_id) =
                        (run.project_id, run.card_id, run.launch_id)
                    {_board_result_document_join()}
                   WHERE run.task_type = 'debate' AND run.session_id = ?""",
                (session_id,),
            )
        ).fetchone()

    @staticmethod
    def _board_debate_progress(row: aiosqlite.Row) -> ScenarioProgress:
        return ScenarioProgress(
            row["message_id"],
            ScenarioPhase(row["scenario_phase"]),
            row["scenario_completed_steps"],
            row["scenario_total_steps"],
            row["scenario_failure_count"],
            ScenarioStatus(row["scenario_status"]),
            row["result_id"],
            debate=decode_debate_progress(json.loads(row["progress_json"])),
        )

    @staticmethod
    def _board_debate_members(row: aiosqlite.Row) -> tuple[ReviewMember, ...]:
        return tuple(ReviewMember(**member) for member in json.loads(row["members_json"]))

    @staticmethod
    def _board_debate_scope(row: aiosqlite.Row) -> tuple[str, str, str]:
        return row["project_id"], row["card_id"], row["launch_id"]

    async def get_board_debate_turn(self, session_id: str) -> BoardDebateTurn | None:
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            row = await self._board_debate_row(conn, session_id)
            if (
                row is None
                or row["scenario_status"] != ScenarioStatus.RUNNING
                or not row["turn_id"]
            ):
                return None
            turn = await (
                await conn.execute(
                    "SELECT * FROM turns WHERE id = ? AND session_id = ? AND status = 'running'",
                    (row["turn_id"], session_id),
                )
            ).fetchone()
            if turn is None:
                return None
            progress = self._board_debate_progress(row)
            assert progress.debate is not None
            assigned = debate_assignments(
                progress.debate, progress.phase, self._board_debate_members(row)
            )
            return BoardDebateTurn(
                self._row_to_turn(turn),
                progress,
                assigned[progress.completed_steps],
                row["input_snapshot_json"],
            )

    async def _start_board_debate_turn(
        self, conn: aiosqlite.Connection, row: aiosqlite.Row, assignment: DebateAssignment
    ) -> str:
        agent = await self._require_agent(conn, assignment.member.agent_id)
        turn_id = self._ids.new_id()
        await self._insert_turn(
            conn,
            Turn(
                turn_id,
                row["session_id"],
                "running",
                backend_id=agent.backend_id,
                input_message_id=row["message_id"],
                started_at=self._clock.now().isoformat(),
                participant_id=assignment.member.membership_id,
            ),
        )
        return turn_id

    async def _write_board_debate_progress(
        self,
        conn: aiosqlite.Connection,
        row: aiosqlite.Row,
        progress: ScenarioProgress,
        turn_id: str | None,
        responses: str = "{}",
    ) -> None:
        assert progress.debate is not None
        scope = self._board_debate_scope(row)
        await conn.execute(
            """UPDATE project_board_debate SET round_number = ?, progress_json = ?,
                   responses_json = ?, turn_id = ?
               WHERE project_id = ? AND card_id = ? AND launch_id = ?""",
            (
                progress.debate.round,
                json.dumps(asdict(progress.debate)),
                responses,
                turn_id,
                *scope,
            ),
        )
        await conn.execute(
            """UPDATE project_board_runs SET scenario_status = ?, scenario_phase = ?,
                   scenario_completed_steps = ?, scenario_total_steps = ?,
                   scenario_failure_count = ?
               WHERE project_id = ? AND card_id = ? AND launch_id = ?""",
            (
                progress.status,
                progress.phase,
                progress.completed_steps,
                progress.total_steps,
                progress.failure_count,
                *scope,
            ),
        )

    @staticmethod
    def _next_board_debate_phase(
        progress: DebateProgress, current: ScenarioPhase, members: tuple[ReviewMember, ...]
    ) -> tuple[ScenarioPhase, tuple[DebateAssignment, ...]]:
        model_phases = (
            ScenarioPhase.SEED,
            ScenarioPhase.CRITIQUE,
            ScenarioPhase.REPLY,
            ScenarioPhase.VERDICT,
            ScenarioPhase.NEW_IDEAS,
        )
        remaining = model_phases[model_phases.index(current) + 1 :]
        for phase in remaining:
            if assigned := debate_assignments(progress, phase, members):
                return phase, assigned
        if debate_stop_reason(progress) is None:
            return ScenarioPhase.WAITING, ()
        return ScenarioPhase.PUBLICATION, ()

    async def settle_board_debate_turn(
        self,
        session_id: str,
        turn_id: str,
        round_number: int,
        phase: ScenarioPhase,
        response: object,
    ) -> ScenarioProgress | None:
        """Settle the current turn and commit a complete phase, pause or result atomically."""
        async with self._agent_transaction() as conn:
            row = await self._board_debate_row(conn, session_id)
            if (
                row is None
                or row["scenario_status"] != ScenarioStatus.RUNNING
                or row["scenario_phase"] != phase
                or row["round_number"] != round_number
                or row["turn_id"] != turn_id
            ):
                return None
            progress = self._board_debate_progress(row)
            assert progress.debate is not None
            members = self._board_debate_members(row)
            assignments = debate_assignments(progress.debate, phase, members)
            actor_id = assignments[progress.completed_steps].member.membership_id
            now = self._clock.now().isoformat()
            closed = await conn.execute(
                """UPDATE turns SET status = 'finished', finished_at = ?
                   WHERE id = ? AND session_id = ? AND input_message_id = ?
                     AND participant_id = ? AND status = 'running'""",
                (now, turn_id, session_id, progress.message_id, actor_id),
            )
            if closed.rowcount != 1:
                return None
            responses = json.loads(row["responses_json"])
            try:
                responses[actor_id] = json.loads(json.dumps(response, allow_nan=False))
            except (TypeError, ValueError):
                responses[actor_id] = None
            settled = progress.completed_steps + 1
            progress = replace(progress, completed_steps=settled)
            if settled < len(assignments):
                successor = await self._start_board_debate_turn(conn, row, assignments[settled])
                await self._write_board_debate_progress(
                    conn, row, progress, successor, json.dumps(responses)
                )
                return progress

            batch = settle_debate_batch(progress.debate, phase, members, responses)
            progress = replace(
                progress, debate=batch.progress, failure_count=len(batch.progress.failures)
            )
            successor = None
            if batch.failed:
                progress = replace(progress, status=ScenarioStatus.FAILED)
            else:
                next_phase, scheduled = self._next_board_debate_phase(
                    batch.progress, phase, members
                )
                progress = replace(progress, phase=next_phase)
                if scheduled:
                    successor = await self._start_board_debate_turn(conn, row, scheduled[0])
                    progress = replace(progress, completed_steps=0, total_steps=len(scheduled))
                elif next_phase == ScenarioPhase.PUBLICATION:
                    result_id = await self._publish_board_debate_result(
                        conn, row, batch.progress, now
                    )
                    progress = replace(
                        progress, status=ScenarioStatus.COMPLETED, result_id=result_id
                    )
            await self._write_board_debate_progress(conn, row, progress, successor)
            if progress.status == ScenarioStatus.FAILED:
                await self._write_scenario_terminal_outcome(
                    conn,
                    self._board_debate_scope(row),
                    BoardTaskType.DEBATE,
                    phase,
                    progress.status,
                    now,
                )
            if progress.status != ScenarioStatus.RUNNING:
                await self._record_board_event(conn, row["project_id"])
            return progress

    async def _publish_board_debate_result(
        self,
        conn: aiosqlite.Connection,
        row: aiosqlite.Row,
        progress: DebateProgress,
        created_at: str,
    ) -> str:
        result_id = self._ids.new_id()
        scope = self._board_debate_scope(row)
        document = encode_debate_result(progress, result_id, scope[1], scope[2], created_at)
        await self._write_board_scenario_result(
            conn,
            scope,
            row["session_id"],
            BoardTaskType.DEBATE,
            result_id,
            created_at,
            json.dumps(document),
        )
        return result_id

    async def continue_board_debate(
        self,
        workspace_id: str,
        project_id: str,
        card_id: str,
        launch_id: str,
        request: DebateContinuation,
        actor: Author,
        actor_name: str,
    ) -> BoardDebateContinuation:
        """Persist a human decision and admit the next round once for this pause."""
        if actor.kind != HUMAN_KIND:
            raise PermissionError("Debate continuation requires a human")
        payload = json.dumps(asdict(request), separators=(",", ":"))
        async with self._agent_transaction() as conn:
            try:
                await self._require_enabled_board(conn, workspace_id, project_id)
            except (BoardUnavailable, ProjectNotFound) as exc:
                raise BoardDebateNotFound(launch_id) from exc
            card_id = await self._canonical_board_card_id(conn, project_id, card_id)
            scope = (project_id, card_id, launch_id)
            target = await (
                await conn.execute(
                    """SELECT run.session_id FROM project_board_runs AS run
                       JOIN sessions AS session ON session.id = run.session_id
                       WHERE run.project_id = ? AND run.card_id = ? AND run.launch_id = ?
                         AND run.task_type = 'debate'""",
                    scope,
                )
            ).fetchone()
            if (
                target is None
                or (row := await self._board_debate_row(conn, target["session_id"])) is None
            ):
                raise BoardDebateNotFound(launch_id)
            progress = self._board_debate_progress(row)
            if progress.status in (ScenarioStatus.FAILED, ScenarioStatus.CANCELLED):
                raise BoardDebateConflict(launch_id)
            receipt = await (
                await conn.execute(
                    """SELECT actor_id, request_json FROM project_board_debate_continuations
                       WHERE project_id = ? AND card_id = ? AND launch_id = ?
                         AND round_number = ?""",
                    (*scope, request.round),
                )
            ).fetchone()
            if receipt is not None:
                if receipt["actor_id"] == actor.id and receipt["request_json"] == payload:
                    return BoardDebateContinuation(row["session_id"], progress, replayed=True)
                raise BoardDebateConflict(launch_id)
            if (
                progress.status != ScenarioStatus.RUNNING
                or progress.phase != ScenarioPhase.WAITING
                or request.round != row["round_number"]
            ):
                raise BoardDebateConflict(launch_id)
            assert progress.debate is not None
            debate = advance_debate(progress.debate, request, actor.id, actor_name)
            phase, scheduled = self._next_board_debate_phase(
                debate, ScenarioPhase.SEED, self._board_debate_members(row)
            )
            successor = await self._start_board_debate_turn(conn, row, scheduled[0])
            progress = replace(
                progress, phase=phase, completed_steps=0, total_steps=len(scheduled), debate=debate
            )
            await conn.execute(
                """INSERT INTO project_board_debate_continuations
                   (project_id, card_id, launch_id, round_number, actor_id, request_json)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (*scope, request.round, actor.id, payload),
            )
            await self._write_board_debate_progress(conn, row, progress, successor)
            await self._record_board_event(conn, project_id)
            return BoardDebateContinuation(row["session_id"], progress, replayed=False)

    @staticmethod
    async def _board_review_row(
        conn: aiosqlite.Connection, session_id: str
    ) -> aiosqlite.Row | None:
        return await (
            await conn.execute(
                f"""SELECT review.*, run.scenario_status, run.scenario_phase,
                          run.scenario_completed_steps, run.scenario_total_steps,
                          run.scenario_failure_count, run.input_snapshot_json,
                          first_turn.input_message_id, result.id AS result_id
                   FROM project_board_runs AS run
                   JOIN project_board_review AS review USING (project_id, card_id, launch_id)
                   LEFT JOIN turns AS first_turn ON first_turn.id = run.turn_id
                   LEFT JOIN project_board_results AS result
                     ON (result.project_id, result.card_id, result.launch_id) =
                        (run.project_id, run.card_id, run.launch_id)
                    {_board_result_document_join()}
                   WHERE run.task_type = 'review' AND run.session_id = ?""",
                (session_id,),
            )
        ).fetchone()

    @staticmethod
    def _board_review_scope(row: aiosqlite.Row) -> tuple[str, str, str]:
        return row["project_id"], row["card_id"], row["launch_id"]

    @staticmethod
    def _board_review_members(row: aiosqlite.Row) -> tuple[ReviewMember, ...]:
        return tuple(ReviewMember(**member) for member in json.loads(row["members_json"]))

    @classmethod
    async def _board_review_progress(
        cls, conn: aiosqlite.Connection, row: aiosqlite.Row
    ) -> ScenarioProgress:
        decisions = await (
            await conn.execute(
                """SELECT comment_id, outcome, actor_id, actor_name, round_number
                   FROM project_board_review_decisions
                   WHERE project_id = ? AND card_id = ? AND launch_id = ?""",
                cls._board_review_scope(row),
            )
        ).fetchall()
        by_comment = {
            decision["comment_id"]: ReviewDecision(
                ReviewOutcome(decision["outcome"]),
                decision["actor_id"],
                decision["actor_name"],
                decision["round_number"],
            )
            for decision in decisions
        }
        threads = tuple(
            replace(ReviewThread.from_dict(thread), decision=by_comment.get(thread["id"]))
            for thread in json.loads(row["threads_json"])
        )
        if row["input_message_id"] is None:
            raise StorageError("Review run has no initiating message")
        return ScenarioProgress(
            row["input_message_id"],
            ScenarioPhase(row["scenario_phase"]),
            row["scenario_completed_steps"],
            row["scenario_total_steps"],
            row["scenario_failure_count"],
            ScenarioStatus(row["scenario_status"]),
            row["result_id"],
            ReviewProgress(
                cls._board_review_members(row)[row["holder_index"]],
                row["round_number"],
                row["max_rounds"],
                row["draft"],
                threads,
                tuple(json.loads(row["failures_json"])),
            ),
        )

    @staticmethod
    def _board_review_assignment(
        row: aiosqlite.Row, review: ReviewProgress
    ) -> tuple[ReviewThread, ...]:
        ids = set(json.loads(row["assigned_json"]))
        return tuple(
            replace(thread, decision=None)
            if row["scenario_phase"] == ScenarioPhase.DECISION
            else thread
            for thread in review.threads
            if thread.id in ids
        )

    async def get_board_review_turn(self, session_id: str) -> BoardReviewTurn | None:
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            row = await self._board_review_row(conn, session_id)
            if row is None or row["scenario_status"] != ScenarioStatus.RUNNING:
                return None
            active = await (
                await conn.execute(
                    "SELECT * FROM turns WHERE id = ? AND session_id = ? AND status = 'running'",
                    (row["turn_id"], session_id),
                )
            ).fetchone()
            if active is None:
                return None
            progress = await self._board_review_progress(conn, row)
            assert progress.review is not None
            return BoardReviewTurn(
                self._row_to_turn(active),
                progress,
                self._board_review_assignment(row, progress.review),
                row["input_snapshot_json"],
            )

    @staticmethod
    def _next_board_review_step(
        progress: ScenarioProgress,
        reviewers: tuple[ReviewMember, ...],
        reviewer: ReviewMember,
    ) -> tuple[ScenarioPhase, int, ReviewMember | None, tuple[ReviewThread, ...], int, int]:
        """Return the next phase, round, member, assignment and phase counts."""
        review = progress.review
        assert review is not None
        round_number = review.round
        settled = progress.completed_steps + 1
        if progress.phase == ScenarioPhase.REVIEW:
            if settled < len(reviewers):
                return progress.phase, round_number, reviewers[settled], (), settled, len(reviewers)
            replies = tuple(
                thread
                for thread in review.threads
                if thread.round == round_number or thread.is_open_blocker
            )
            if replies:
                return ScenarioPhase.REVISION, round_number, review.holder, replies, 0, 1

        blockers = tuple(thread for thread in review.threads if thread.is_open_blocker)
        if progress.phase in (ScenarioPhase.REVISION, ScenarioPhase.DECISION):
            remaining = reviewers
            if progress.phase == ScenarioPhase.DECISION:
                remaining = reviewers[reviewers.index(reviewer) + 1 :]
            authors = {thread.author.membership_id for thread in blockers}
            eligible = tuple(member for member in remaining if member.membership_id in authors)
            if eligible:
                member = eligible[0]
                assigned = tuple(
                    thread
                    for thread in blockers
                    if thread.author.membership_id == member.membership_id
                )
                completed = settled if progress.phase == ScenarioPhase.DECISION else 0
                total = (
                    progress.total_steps
                    if progress.phase == ScenarioPhase.DECISION
                    else len(eligible)
                )
                return ScenarioPhase.DECISION, round_number, member, assigned, completed, total
        if blockers and round_number < review.max_rounds:
            return ScenarioPhase.REVIEW, round_number + 1, reviewers[0], (), 0, len(reviewers)
        return ScenarioPhase.PUBLICATION, round_number, None, (), 0, 1

    async def settle_board_review_turn(
        self,
        session_id: str,
        turn_id: str,
        round_number: int,
        phase: ScenarioPhase,
        response: object,
    ) -> ScenarioProgress | None:
        """Commit one validated step and schedule its successor in the same transaction."""
        async with self._agent_transaction() as conn:
            row = await self._board_review_row(conn, session_id)
            if (
                row is None
                or row["scenario_status"] != ScenarioStatus.RUNNING
                or row["scenario_phase"] != phase
                or row["round_number"] != round_number
                or row["turn_id"] != turn_id
                or phase == ScenarioPhase.PUBLICATION
            ):
                return None
            turn = await (
                await conn.execute(
                    "SELECT participant_id FROM turns WHERE id = ? AND session_id = ? "
                    "AND status = 'running' AND input_message_id = ?",
                    (turn_id, session_id, row["input_message_id"]),
                )
            ).fetchone()
            if turn is None:
                return None
            progress = await self._board_review_progress(conn, row)
            review = progress.review
            assert review is not None
            members = self._board_review_members(row)
            member = next(
                member for member in members if member.membership_id == turn["participant_id"]
            )
            reviewers = tuple(reviewer for reviewer in members if reviewer != review.holder)
            assigned = self._board_review_assignment(row, review)
            valid_reviews = row["valid_reviews"]
            outcome = ScenarioStatus.RUNNING
            turn_status = "finished"
            scope = self._board_review_scope(row)
            try:
                if phase == ScenarioPhase.REVIEW:
                    comments = validate_review_comments(
                        response,
                        reviewer=member,
                        round_number=round_number,
                        new_id=self._ids.new_id,
                    )
                    review = replace(review, threads=review.threads + comments)
                    valid_reviews += 1
                elif phase == ScenarioPhase.REVISION:
                    revision = validate_review_revision(response, assigned)
                    review = replace(
                        review,
                        draft=revision.draft,
                        threads=tuple(
                            replace(
                                thread,
                                replies=thread.replies
                                + (ReviewReply(round_number, revision.replies[thread.id]),),
                            )
                            if thread.id in revision.replies
                            else thread
                            for thread in review.threads
                        ),
                    )
                else:
                    closed = validate_review_decisions(response, reviewer=member, assigned=assigned)
                    for comment_id in closed:
                        await self._insert_review_decision(
                            conn,
                            scope,
                            comment_id,
                            ReviewDecision(
                                ReviewOutcome.RESOLVED,
                                member.membership_id,
                                member.name,
                                round_number,
                            ),
                        )
                    if closed:
                        decision = ReviewDecision(
                            ReviewOutcome.RESOLVED, member.membership_id, member.name, round_number
                        )
                        review = replace(
                            review,
                            threads=tuple(
                                replace(thread, decision=decision)
                                if thread.id in closed and thread.is_open_blocker
                                else thread
                                for thread in review.threads
                            ),
                        )
            except ReviewValidationError:
                turn_status = "failed"
                review = replace(
                    review,
                    failures=review.failures + (f"{member.name} (round {round_number}, {phase})",),
                )
                if phase == ScenarioPhase.REVISION:
                    outcome = ScenarioStatus.FAILED

            if phase == ScenarioPhase.REVIEW and progress.completed_steps + 1 == len(reviewers):
                try:
                    require_review_submission(valid_reviews)
                except ReviewValidationError:
                    outcome = ScenarioStatus.FAILED

            now = self._clock.now().isoformat()
            await conn.execute(
                "UPDATE turns SET status = ?, finished_at = ? WHERE id = ?",
                (turn_status, now, turn_id),
            )
            successor_id = turn_id
            if outcome == ScenarioStatus.FAILED:
                next_phase, next_round = phase, round_number
                completed, total = progress.completed_steps + 1, progress.total_steps
                assignment = ()
            else:
                next_phase, next_round, successor, assignment, completed, total = (
                    self._next_board_review_step(
                        replace(progress, review=review), reviewers, member
                    )
                )
                if successor is not None:
                    successor_id = self._ids.new_id()
                    agent = await self._require_agent(conn, successor.agent_id)
                    await self._insert_turn(
                        conn,
                        Turn(
                            successor_id,
                            session_id,
                            "running",
                            backend_id=agent.backend_id,
                            input_message_id=progress.message_id,
                            started_at=now,
                            participant_id=successor.membership_id,
                        ),
                    )
            await conn.execute(
                """UPDATE project_board_review
                   SET draft = ?, threads_json = ?, failures_json = ?, turn_id = ?,
                       round_number = ?, assigned_json = ?, valid_reviews = ?
                   WHERE project_id = ? AND card_id = ? AND launch_id = ?""",
                (
                    review.draft,
                    json.dumps(
                        [replace(thread, decision=None).to_dict() for thread in review.threads]
                    ),
                    json.dumps(review.failures),
                    successor_id,
                    next_round,
                    json.dumps([thread.id for thread in assignment]),
                    valid_reviews if next_round == round_number else 0,
                    *scope,
                ),
            )
            await conn.execute(
                """UPDATE project_board_runs
                   SET scenario_status = ?, scenario_phase = ?, scenario_completed_steps = ?,
                       scenario_total_steps = ?, scenario_failure_count = ?
                   WHERE project_id = ? AND card_id = ? AND launch_id = ?""",
                (outcome, next_phase, completed, total, len(review.failures), *scope),
            )
            if outcome == ScenarioStatus.FAILED:
                await self._write_scenario_terminal_outcome(
                    conn, scope, BoardTaskType.REVIEW, phase, outcome, now
                )
                await self._record_board_event(conn, scope[0])
            return ScenarioProgress(
                progress.message_id,
                next_phase,
                completed,
                total,
                len(review.failures),
                outcome,
                review=replace(review, round=next_round),
            )

    @staticmethod
    async def _insert_review_decision(
        conn: aiosqlite.Connection,
        scope: tuple[str, str, str],
        comment_id: str,
        decision: ReviewDecision,
    ) -> None:
        await conn.execute(
            """INSERT INTO project_board_review_decisions
               (project_id, card_id, launch_id, comment_id, outcome, actor_id, actor_name,
                round_number)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (project_id, card_id, launch_id, comment_id) DO NOTHING""",
            (
                *scope,
                comment_id,
                decision.outcome,
                decision.actor_id,
                decision.actor_name,
                decision.round,
            ),
        )

    async def close_board_review_comment(
        self,
        workspace_id: str,
        project_id: str,
        card_id: str,
        launch_id: str,
        comment_id: str,
        actor: Author,
        actor_name: str,
    ) -> ReviewThread:
        if actor.kind != "human":
            raise ValueError("Review risk acceptance requires a human actor")
        async with self._agent_transaction() as conn:
            await self._require_enabled_board(conn, workspace_id, project_id)
            card_id = await self._canonical_board_card_id(conn, project_id, card_id)
            scope = (project_id, card_id, launch_id)
            run = await (
                await conn.execute(
                    """SELECT session_id FROM project_board_runs
                       WHERE project_id = ? AND card_id = ? AND launch_id = ?
                         AND task_type = 'review'""",
                    scope,
                )
            ).fetchone()
            if run is None:
                raise BoardReviewCommentNotFound(comment_id)
            row = await self._board_review_row(conn, run["session_id"])
            assert row is not None
            threads = json.loads(row["threads_json"])
            stored = next((thread for thread in threads if thread["id"] == comment_id), None)
            if stored is None:
                raise BoardReviewCommentNotFound(comment_id)
            thread = ReviewThread.from_dict(stored)
            existing = await (
                await conn.execute(
                    """SELECT outcome, actor_id, actor_name, round_number
                       FROM project_board_review_decisions
                       WHERE project_id = ? AND card_id = ? AND launch_id = ? AND comment_id = ?""",
                    (*scope, comment_id),
                )
            ).fetchone()
            if existing is not None:
                if (
                    existing["outcome"] == ReviewOutcome.ACCEPTED_RISK
                    and existing["actor_id"] == actor.id
                ):
                    return replace(
                        thread,
                        decision=ReviewDecision(
                            ReviewOutcome.ACCEPTED_RISK,
                            existing["actor_id"],
                            existing["actor_name"],
                            existing["round_number"],
                        ),
                    )
                raise BoardReviewCommentConflict(comment_id)
            if row["scenario_status"] != ScenarioStatus.RUNNING or not thread.is_open_blocker:
                raise BoardReviewCommentConflict(comment_id)
            decision = ReviewDecision(
                ReviewOutcome.ACCEPTED_RISK, actor.id, actor_name, row["round_number"]
            )
            await self._insert_review_decision(conn, scope, comment_id, decision)
            await self._record_board_event(conn, project_id)
            return replace(thread, decision=decision)

    async def publish_board_review_result(
        self, session_id: str, round_number: int, result_id: str, created_at: str
    ) -> bool:
        if not result_id.strip() or not created_at.strip():
            raise ValueError("Review result requires an ID and creation time")
        async with self._agent_transaction() as conn:
            row = await self._board_review_row(conn, session_id)
            if (
                row is None
                or row["scenario_status"] != ScenarioStatus.RUNNING
                or row["scenario_phase"] != ScenarioPhase.PUBLICATION
                or row["round_number"] != round_number
            ):
                return False
            progress = await self._board_review_progress(conn, row)
            assert progress.review is not None
            scope = self._board_review_scope(row)
            document = build_review_result(
                progress.review,
                result_id=result_id,
                card_id=scope[1],
                launch_id=scope[2],
                created_at=created_at,
            )
            await self._write_board_scenario_result(
                conn,
                scope,
                session_id,
                BoardTaskType.REVIEW,
                result_id,
                created_at,
                json.dumps(document),
            )
            await conn.execute(
                """UPDATE project_board_runs SET scenario_status = 'completed',
                       scenario_completed_steps = scenario_total_steps
                   WHERE project_id = ? AND card_id = ? AND launch_id = ?""",
                scope,
            )
            await self._record_board_event(conn, scope[0])
            return True

    async def update_board_run_progress(
        self,
        session_id: str,
        *,
        expected_phase: ScenarioPhase,
        phase: ScenarioPhase,
        completed_steps: int,
        total_steps: int,
        failure_count: int,
    ) -> ScenarioProgress | None:
        if total_steps < 1 or not 0 <= completed_steps <= total_steps or failure_count < 0:
            raise ValueError("scenario progress counts are invalid")
        phases = (
            ScenarioPhase.PROPOSAL,
            ScenarioPhase.GROUPING,
            ScenarioPhase.SCORING,
            ScenarioPhase.PUBLICATION,
        )
        if phase not in phases or expected_phase not in phases:
            raise ValueError("scenario phase is invalid")
        if phases.index(phase) not in {
            phases.index(expected_phase),
            phases.index(expected_phase) + 1,
        } and (expected_phase, phase) != (ScenarioPhase.GROUPING, ScenarioPhase.PUBLICATION):
            raise ValueError("scenario phase transition is out of order")
        async with self._agent_transaction() as conn:
            row = await (
                await conn.execute(
                    """SELECT project_id, card_id, launch_id FROM project_board_runs
                       WHERE session_id = ? AND task_type = 'ideas'
                         AND scenario_status = 'running' AND scenario_phase = ?""",
                    (session_id, expected_phase.value),
                )
            ).fetchone()
            if row is None:
                return None
            await conn.execute(
                """UPDATE project_board_runs
                   SET scenario_phase = ?, scenario_completed_steps = ?,
                       scenario_total_steps = ?, scenario_failure_count = ?
                   WHERE project_id = ? AND card_id = ? AND launch_id = ?
                     AND scenario_status = 'running' AND scenario_phase = ?""",
                (
                    phase.value,
                    completed_steps,
                    total_steps,
                    failure_count,
                    row["project_id"],
                    row["card_id"],
                    row["launch_id"],
                    expected_phase.value,
                ),
            )
            return await self._scenario_progress_for_session(conn, session_id)

    async def save_board_run_private_response(
        self, session_id: str, phase: ScenarioPhase, membership_id: str, response_json: str
    ) -> bool:
        if not membership_id.strip():
            raise ValueError("scenario response membership ID must be nonblank")
        try:
            json.loads(response_json)
        except (TypeError, json.JSONDecodeError) as exc:
            raise ValueError("scenario response must be valid JSON") from exc
        async with self._agent_transaction() as conn:
            row = await (
                await conn.execute(
                    """SELECT project_id, card_id, launch_id FROM project_board_runs
                       WHERE session_id = ? AND task_type = 'ideas' AND scenario_status = 'running'
                         AND scenario_phase = ?""",
                    (session_id, phase.value),
                )
            ).fetchone()
            if row is None:
                return False
            await conn.execute(
                """INSERT INTO project_board_run_private
                   (project_id, card_id, launch_id, phase, membership_id, response_json)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(project_id, card_id, launch_id, phase, membership_id)
                   DO UPDATE SET response_json = excluded.response_json""",
                (
                    row["project_id"],
                    row["card_id"],
                    row["launch_id"],
                    phase.value,
                    membership_id,
                    response_json,
                ),
            )
            return True

    @staticmethod
    async def _select_board_result_documents(
        conn: aiosqlite.Connection, project_id: str, result_id: str | None = None
    ) -> aiosqlite.Cursor:
        # Only published scenario documents are exposed by the v1 result API.
        scope = """FROM project_board_results WHERE project_id = ?
                   AND kind IN ('ideas', 'review', 'debate')"""
        if SCHEMA_VERSION >= BOARD_WORK_SCHEMA_VERSION:
            scope += " AND outcome = 'completed'"
        if result_id is None:
            return await conn.execute(
                f"""SELECT id, card_id, launch_id, created_at,
                           json_extract(document_json, '$.kind') AS kind
                    {scope} ORDER BY created_at DESC, id DESC""",
                (project_id,),
            )
        return await conn.execute(
            f"SELECT document_json {scope} AND id = ?", (project_id, result_id)
        )

    async def _require_board_result_document(
        self, conn: aiosqlite.Connection, project_id: str, result_id: str
    ) -> str:
        async with await self._select_board_result_documents(conn, project_id, result_id) as cursor:
            row = await cursor.fetchone()
        if row is None:
            raise BoardResultNotFound("project result is unavailable")
        return row["document_json"]

    async def list_board_results(self, workspace_id: str, project_id: str) -> list[dict]:
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            await self._require_enabled_board(conn, workspace_id, project_id)
            async with await self._select_board_result_documents(conn, project_id) as cursor:
                return [
                    {key: value for key, value in dict(row).items() if value is not None}
                    async for row in cursor
                ]

    async def get_board_result(self, workspace_id: str, project_id: str, result_id: str) -> dict:
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            await self._require_enabled_board(conn, workspace_id, project_id)
            return json.loads(
                await self._require_board_result_document(conn, project_id, result_id)
            )

    async def board_input_for_turn(self, turn: Turn) -> str | None:
        if SCHEMA_VERSION < SCENARIO_RUNS_SCHEMA_VERSION or turn.input_message_id is None:
            return None
        async with self._connect() as conn:
            row = await (
                await conn.execute(
                    """SELECT run.input_snapshot_json FROM project_board_runs AS run
                   JOIN turns AS first_turn ON first_turn.id = run.turn_id
                   WHERE run.session_id = ? AND first_turn.input_message_id = ?""",
                    (turn.session_id, turn.input_message_id),
                )
            ).fetchone()
            return row["input_snapshot_json"] if row else None

    async def handoff_ideas_turn(self, current: Turn, successor: Turn, status: str) -> bool:
        """Replace the current Ideas turn without releasing the session."""
        if (
            current.id == successor.id
            or current.session_id != successor.session_id
            or current.input_message_id != successor.input_message_id
            or successor.status != "running"
            or status not in {"finished", "failed", "cancelled"}
        ):
            raise ValueError("invalid Ideas turn handoff")
        async with self._agent_transaction() as conn:
            changed = await conn.execute(
                """UPDATE turns SET status = ?, finished_at = ?
                   WHERE id = ? AND session_id = ? AND input_message_id = ?
                     AND status = 'running' AND EXISTS (
                         SELECT 1 FROM project_board_runs
                         WHERE session_id = turns.session_id AND scenario_status = 'running'
                     )""",
                (
                    status,
                    successor.started_at,
                    current.id,
                    current.session_id,
                    current.input_message_id,
                ),
            )
            if changed.rowcount != 1:
                return False
            pending = await conn.execute(
                """UPDATE turns SET status = 'running', backend_id = ?, started_at = ?
                   WHERE id = ? AND session_id = ? AND input_message_id = ?
                     AND participant_id = ? AND status = 'pending'""",
                (
                    successor.backend_id,
                    successor.started_at,
                    successor.id,
                    successor.session_id,
                    successor.input_message_id,
                    successor.participant_id,
                ),
            )
            if pending.rowcount == 0:
                await self._insert_turn(conn, successor)
            return True

    async def _close_scenario_turns(
        self, conn: aiosqlite.Connection, session_id: str, status: str, finished_at: str
    ) -> None:
        await conn.execute(
            """UPDATE turns SET status = CASE WHEN status = 'pending' THEN 'cancelled' ELSE ? END,
                      finished_at = ?
               WHERE session_id = ? AND status IN ('running', 'pending')
                 AND input_message_id = (
                     SELECT turn.input_message_id FROM project_board_runs AS run
                     JOIN turns AS turn ON turn.id = run.turn_id
                     WHERE run.session_id = ? AND run.task_type IN ('ideas', 'review', 'debate')
                 )""",
            (status, finished_at, session_id, session_id),
        )

    @staticmethod
    async def _scenario_worker_id(
        conn: aiosqlite.Connection, scope: tuple[str, str, str]
    ) -> str | None:
        if SCHEMA_VERSION < BOARD_WORK_SCHEMA_VERSION:
            return None
        row = await (
            await conn.execute(
                """SELECT worker_id FROM project_board_runs
               WHERE (project_id, card_id, launch_id) = (?, ?, ?)""",
                scope,
            )
        ).fetchone()
        return row["worker_id"] if row is not None else None

    async def _write_scenario_terminal_outcome(
        self,
        conn: aiosqlite.Connection,
        scope: tuple[str, str, str],
        kind: BoardTaskType,
        phase: ScenarioPhase,
        status: ScenarioStatus,
        created_at: str,
        *,
        interrupted: bool = False,
    ) -> None:
        worker_id = await self._scenario_worker_id(conn, scope)
        if worker_id is None:
            return
        project_id, card_id, _ = scope
        card = await self._require_board_card(conn, project_id, card_id)
        action = "interrupted by service restart" if interrupted else status.value
        summary = f"{kind.value.title()} {action} during {phase.value.replace('_', ' ')}."
        await self._settle_board_work(
            conn,
            project_id,
            card,
            worker_id,
            BoardWorkOutcome(status.value),
            summary,
            automatic=True,
            created_at=created_at,
        )

    async def _write_board_scenario_result(
        self,
        conn: aiosqlite.Connection,
        scope: tuple[str, str, str],
        session_id: str,
        kind: BoardTaskType,
        result_id: str,
        created_at: str,
        document_json: str,
    ) -> None:
        project_id, card_id, launch_id = scope
        source = BoardResultSource(launch_id, session_id)
        result = BoardResult.from_scenario(
            id=result_id,
            project_id=project_id,
            card_id=card_id,
            created_at=created_at,
            kind=kind,
            source=source,
            document_json=document_json,
        )
        if SCHEMA_VERSION >= BOARD_WORK_SCHEMA_VERSION:
            worker_id = await self._scenario_worker_id(conn, scope)
            if worker_id is not None:
                card = await self._require_board_card(conn, project_id, card_id)
                await self._settle_board_work(
                    conn,
                    project_id,
                    card,
                    worker_id,
                    BoardWorkOutcome.COMPLETED,
                    scenario_result_summary(kind, json.loads(document_json)),
                    automatic=True,
                    result_id=result_id,
                    created_at=created_at,
                    document_json=document_json,
                    kind=kind,
                )
            else:
                sequence = await self._board_result_ceiling(conn, project_id, card_id) + 1
                await self._insert_board_history_result(conn, replace(result, sequence=sequence))
            return
        await conn.execute(
            """INSERT INTO project_board_results
               (id, project_id, card_id, launch_id, session_id, created_at, kind, document_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                result.id,
                result.project_id,
                result.card_id,
                source.launch_id,
                source.session_id,
                result.created_at,
                result.kind,
                result.document_json,
            ),
        )

    async def publish_board_run_result(
        self,
        session_id: str,
        result_id: str,
        created_at: str,
        document_json: str,
        *,
        last_turn_status: str = "finished",
    ) -> bool:
        if not result_id.strip() or not created_at.strip():
            raise ValueError("scenario result requires an ID and creation time")
        try:
            document = json.loads(document_json)
        except (TypeError, json.JSONDecodeError) as exc:
            raise ValueError("scenario result document must be valid JSON") from exc
        async with self._agent_transaction() as conn:
            run = await (
                await conn.execute(
                    """SELECT project_id, card_id, launch_id
                       FROM project_board_runs
                       WHERE session_id = ? AND task_type = 'ideas'
                         AND scenario_status = 'running' AND scenario_phase = 'publication'""",
                    (session_id,),
                )
            ).fetchone()
            if run is None:
                return False
            scope = (run["project_id"], run["card_id"], run["launch_id"])
            if isinstance(document, dict) and "options" in document:
                document.update(
                    id=result_id,
                    created_at=created_at,
                    card_id=run["card_id"],
                    launch_id=run["launch_id"],
                )
                document_json = json.dumps(document)
            await self._write_board_scenario_result(
                conn, scope, session_id, BoardTaskType.IDEAS, result_id, created_at, document_json
            )
            await conn.execute(
                """UPDATE project_board_runs SET scenario_status = 'completed',
                   scenario_completed_steps = scenario_total_steps
                   WHERE project_id = ? AND card_id = ? AND launch_id = ?
                     AND scenario_status = 'running' AND scenario_phase = 'publication'""",
                scope,
            )
            await self._close_scenario_turns(conn, session_id, last_turn_status, created_at)
            await conn.execute(
                """DELETE FROM project_board_run_private
                   WHERE project_id = ? AND card_id = ? AND launch_id = ?""",
                scope,
            )
            await self._record_board_event(conn, run["project_id"])
            return True

    async def interrupt_ideas_runs(self) -> None:
        if SCHEMA_VERSION < SCENARIO_RUNS_SCHEMA_VERSION:
            return
        async with self._connect() as conn:
            rows = await (
                await conn.execute(
                    "SELECT session_id FROM project_board_runs WHERE scenario_status = 'running'"
                )
            ).fetchall()
        for row in rows:
            await self.terminate_board_run(
                row["session_id"], ScenarioStatus.FAILED, interrupted=True
            )

    async def terminate_board_run(
        self, session_id: str, status: ScenarioStatus, *, interrupted: bool = False
    ) -> bool:
        if status not in {ScenarioStatus.FAILED, ScenarioStatus.CANCELLED}:
            raise ValueError("scenario termination must be failed or cancelled")
        async with self._agent_transaction() as conn:
            run = await (
                await conn.execute(
                    """SELECT project_id, card_id, launch_id, task_type, scenario_phase
                       FROM project_board_runs WHERE session_id = ?
                         AND task_type IN ('ideas', 'review', 'debate')
                         AND scenario_status = 'running'""",
                    (session_id,),
                )
            ).fetchone()
            if run is None:
                return False
            await conn.execute(
                """UPDATE project_board_runs SET scenario_status = ?
                   WHERE project_id = ? AND card_id = ? AND launch_id = ?
                     AND scenario_status = 'running'""",
                (status.value, run["project_id"], run["card_id"], run["launch_id"]),
            )
            now = self._clock.now().isoformat()
            await self._close_scenario_turns(conn, session_id, status.value, now)
            await self._write_scenario_terminal_outcome(
                conn,
                (run["project_id"], run["card_id"], run["launch_id"]),
                BoardTaskType(run["task_type"]),
                ScenarioPhase(run["scenario_phase"]),
                status,
                now,
                interrupted=interrupted,
            )
            await conn.execute(
                """DELETE FROM project_board_run_private
                   WHERE project_id = ? AND card_id = ? AND launch_id = ?""",
                (run["project_id"], run["card_id"], run["launch_id"]),
            )
            if run["task_type"] == BoardTaskType.DEBATE:
                await conn.execute(
                    """UPDATE project_board_debate SET responses_json = '{}', turn_id = NULL
                       WHERE project_id = ? AND card_id = ? AND launch_id = ?""",
                    (run["project_id"], run["card_id"], run["launch_id"]),
                )
            await self._record_board_event(conn, run["project_id"])
            return True

    async def _require_board_run_member(
        self,
        conn: aiosqlite.Connection,
        workspace_id: str,
        agent_id: str,
        role_ids: tuple[str, ...],
    ) -> tuple[Agent, tuple[str, ...]]:
        agent = await self._require_agent(conn, agent_id)
        if not agent.is_eligible_in_workspace(workspace_id):
            raise AgentNotFound(agent_id)
        if agent.archived:
            raise AgentArchived(agent_id)
        return agent, await self._validate_session_roles(conn, role_ids)

    async def get_board_run_member(
        self, workspace_id: str, project_id: str, agent_id: str, role_ids: tuple[str, ...]
    ) -> tuple[AgentConfig, tuple[str, ...]]:
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            await self._require_enabled_board(conn, workspace_id, project_id)
            _, role_ids = await self._require_board_run_member(
                conn, workspace_id, agent_id, role_ids
            )
            agent = await self._resolve_agent(conn, agent_id)
            if agent is None:
                raise AgentNotFound(agent_id)
            return agent, role_ids

    async def create_board_run(
        self,
        workspace_id: str,
        project_id: str,
        card_id: str,
        launch: BoardRunLaunch,
        *,
        resolve_skill: BoardRunSkillResolver | None = None,
    ) -> BoardRunAdmission:
        # The Skill resolver reads live configuration through the same connection.
        async with (
            self.configuration_transaction() if resolve_skill is not None else nullcontext(),
            self._agent_transaction() as conn,
        ):
            await self._require_enabled_board(conn, workspace_id, project_id)
            card = await self._require_board_card(conn, project_id, card_id)
            card_id = card.id
            digest_input = {
                "task_type": launch.task_type.value,
                "description": card.description,
                "participants": [
                    {
                        "agent_id": member.agent_id,
                        "display_name": member.display_name,
                        "role_ids": member.role_ids,
                    }
                    for member in launch.participants
                ],
            }
            if launch.task_type is BoardTaskType.IDEAS:
                digest_input["max_proposals"] = launch.max_proposals
            if launch.task_type is BoardTaskType.REVIEW:
                digest_input["holder_index"] = launch.holder_index
            if launch.task_type in (BoardTaskType.REVIEW, BoardTaskType.DEBATE):
                digest_input["max_rounds"] = launch.max_rounds
            if launch.input_result_id is not None:
                digest_input["input_result_id"] = launch.input_result_id
            if launch.work_actor is not None:
                del digest_input["description"]
                digest_input["actor"] = asdict(launch.work_actor)
                if len(launch.participants) == 1:
                    del digest_input["participants"][0]["display_name"]
            if launch.skill_ref is not None:
                digest_input["skill_ref"] = launch.skill_ref
            request_digest = hashlib.sha256(
                json.dumps(
                    digest_input,
                    sort_keys=True,
                    separators=(",", ":"),
                    ensure_ascii=False,
                ).encode()
            ).hexdigest()
            existing = await (
                await conn.execute(
                    """SELECT * FROM project_board_runs
                       WHERE project_id = ? AND card_id = ? AND launch_id = ?""",
                    (project_id, card_id, launch.launch_id),
                )
            ).fetchone()
            if existing is not None:
                if existing["request_digest"] != request_digest:
                    raise BoardRunConflict("launch identifier already used with different input")
                return BoardRunAdmission(
                    launch.launch_id,
                    existing["session_id"],
                    existing["turn_id"],
                    BoardTaskType(existing["task_type"]),
                    None,
                    None,
                    True,
                    existing["input_result_id"],
                    existing["input_snapshot_json"],
                    existing["worker_id"] if "worker_id" in existing.keys() else None,
                    _requested_board_skill(existing),
                )
            if card.task_type != launch.task_type:
                raise BoardTaskTypeConflict("card task type changed after launch review")
            if launch.description is not None and launch.description != card.description:
                raise ValueError("launch description must match the current card description")
            if card.description is None or not card.description.strip():
                raise ValueError("card description must be nonblank to start a run")

            input_result_document = None
            if launch.input_result_id is not None:
                input_result_document = await self._require_board_result_document(
                    conn, project_id, launch.input_result_id
                )

            title = card.title if SCHEMA_VERSION >= TASK_SESSION_LINK_SCHEMA_VERSION else None
            members = launch.participants
            if len(members) > 1:
                member_list: list[SessionAgentMemberConfig] = []
                for member in members:
                    _, role_ids = await self._require_board_run_member(
                        conn, workspace_id, member.agent_id, member.role_ids
                    )
                    member_list.append(replace(member, role_ids=role_ids))
                members = tuple(member_list)
                agent = await self._require_agent(conn, members[0].agent_id)
                candidates = tuple(
                    SessionParticipant(
                        id=f"validation-{index}",
                        kind="agent",
                        agent_id=member.agent_id,
                        role_ids=member.role_ids,
                        display_name=member.display_name,
                    )
                    for index, member in enumerate(members)
                )
                if not mention_eligible(candidates):
                    raise ValueError("group launch requires eligible participant names")
            else:
                member = members[0]
                agent, role_ids = await self._require_board_run_member(
                    conn, workspace_id, member.agent_id, member.role_ids
                )
                members = (replace(member, role_ids=role_ids),)

            if launch.work_actor is not None:
                await self._require_satisfied_dependencies(conn, project_id, card.id)
            requested_skill = None
            ambiguous_skill_id = None
            if launch.skill_ref is not None:
                snapshot = await self._resolve_agent(conn, agent.id)
                resolved = (
                    await resolve_skill(snapshot, members[0].role_ids)
                    if resolve_skill is not None and snapshot is not None
                    else None
                )
                if resolved is None or resolved[0].skill_ref != launch.skill_ref:
                    raise BoardRunSkillUnavailable(
                        "requested Skill is unavailable to this membership"
                    )
                requested_skill, ambiguous_skill_id = resolved
            opening = board_run_opening_message(
                card.description, requested_skill, ambiguous_skill_id=ambiguous_skill_id
            )
            session = await self._insert_session(
                conn,
                agent.id,
                title,
                project_id,
                role_ids=members[0].role_ids if len(members) == 1 else (),
                members=members if len(members) > 1 else None,
            )

            selected = tuple(participant.id for participant in session.agent_participants)
            review: ReviewProgress | None = None
            debate: DebateProgress | None = None
            scenario_members: tuple[ReviewMember, ...] = ()
            phase = ScenarioPhase.PROPOSAL if launch.task_type is BoardTaskType.IDEAS else None
            total_steps = len(members) if phase is not None else None
            first_participant = session.agent_participants[0]
            if launch.task_type in (BoardTaskType.REVIEW, BoardTaskType.DEBATE):
                assert launch.max_rounds is not None
                scenario_members = tuple(
                    ReviewMember(participant.id, member.agent_id, member.display_name)
                    for participant, member in zip(session.agent_participants, members, strict=True)
                )
            if launch.task_type is BoardTaskType.REVIEW:
                assert launch.holder_index is not None and launch.max_rounds is not None
                holder = scenario_members[launch.holder_index]
                first_participant = next(
                    participant
                    for participant in session.agent_participants
                    if participant.id != holder.membership_id
                )
                assert first_participant.agent_id is not None
                agent = await self._require_agent(conn, first_participant.agent_id)
                review = ReviewProgress(holder, 1, launch.max_rounds, card.description)
                phase = ScenarioPhase.REVIEW
                total_steps = len(members) - 1
            elif launch.task_type is BoardTaskType.DEBATE:
                assert launch.max_rounds is not None
                debate = DebateProgress(1, launch.max_rounds)
                phase = ScenarioPhase.SEED
                total_steps = len(members)
            turn_id = self._ids.new_id()
            message = UserMessage(
                id=self._ids.new_id(),
                content=(TextPart(opening),),
                author=local_human_author(),
                participant_id=session.user_participant.id if session.user_participant else None,
                turn_id=turn_id,
                addressed_participant_ids=selected
                if len(selected) > 1 and session.mentions_enabled
                else None,
                mentions_applied=False if len(selected) > 1 and session.mentions_enabled else None,
            )
            started_at = self._clock.now().isoformat()
            turn = Turn(
                id=turn_id,
                session_id=session.id,
                status="running",
                backend_id=agent.backend_id,
                input_message_id=message.id,
                started_at=started_at,
                participant_id=first_participant.id,
            )
            if len(selected) > 1 and review is None and debate is None:
                queued = tuple(
                    Turn(
                        id=self._ids.new_id(),
                        session_id=session.id,
                        status="pending",
                        backend_id=None,
                        input_message_id=message.id,
                        participant_id=participant_id,
                    )
                    for participant_id in selected[1:]
                )
                await self._admit_group_turn_in_transaction(
                    conn,
                    turn,
                    message,
                    expected_count=0,
                    recipient_ids=selected,
                    queued_turns=queued,
                )
            else:
                await self._admit_turn_in_transaction(conn, turn, message, expected_count=0)

            await conn.execute(
                """INSERT INTO project_board_runs
                   (project_id, card_id, launch_id, request_digest, task_type,
                    session_id, turn_id, created_at, max_proposals, input_result_id,
                    input_snapshot_json, scenario_status, scenario_phase,
                    scenario_completed_steps, scenario_total_steps, scenario_failure_count)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    project_id,
                    card_id,
                    launch.launch_id,
                    request_digest,
                    card.task_type.value,
                    session.id,
                    turn.id,
                    started_at,
                    launch.max_proposals,
                    launch.input_result_id,
                    input_result_document,
                    "running" if phase is not None else None,
                    phase,
                    0 if phase is not None else None,
                    total_steps,
                    0,
                ),
            )
            if requested_skill is not None:
                await conn.execute(
                    """UPDATE project_board_runs SET skill_ref = ?, skill_name = ?
                       WHERE (project_id, card_id, launch_id) = (?, ?, ?)""",
                    (
                        requested_skill.skill_ref,
                        requested_skill.skill_name,
                        project_id,
                        card_id,
                        launch.launch_id,
                    ),
                )
            if review is not None:
                await conn.execute(
                    """INSERT INTO project_board_review
                       (project_id, card_id, launch_id, holder_index, members_json,
                        max_rounds, draft, turn_id)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        project_id,
                        card_id,
                        launch.launch_id,
                        launch.holder_index,
                        json.dumps([asdict(member) for member in scenario_members]),
                        review.max_rounds,
                        review.draft,
                        turn.id,
                    ),
                )
            if debate is not None:
                await conn.execute(
                    """INSERT INTO project_board_debate
                       (project_id, card_id, launch_id, message_id, members_json,
                        max_rounds, progress_json, turn_id)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        project_id,
                        card_id,
                        launch.launch_id,
                        message.id,
                        json.dumps([asdict(member) for member in scenario_members]),
                        debate.max_rounds,
                        json.dumps(asdict(debate)),
                        turn.id,
                    ),
                )
            if SCHEMA_VERSION >= TASK_SESSION_LINK_SCHEMA_VERSION:
                await self._record_task_link(
                    conn,
                    project_id,
                    card,
                    TaskLinkOrigin.RUN,
                    TaskLinkSource(session.id, launch.launch_id, message.id),
                    started_at,
                )
            worker = None
            if launch.work_actor is not None:
                roster = tuple(
                    BoardWorkerMember(participant.id, member.agent_id, member.display_name)
                    for participant, member in zip(session.agent_participants, members, strict=True)
                )
                worker = BoardWorker(
                    self._ids.new_id(),
                    BoardWorkerOrigin.RUN,
                    started_at,
                    launch.work_actor,
                    roster,
                    session.id,
                    roster[0].membership_id if len(roster) == 1 else None,
                    launch.launch_id,
                    phase is not None,
                )
                await self._start_board_work(
                    conn, project_id, card, worker, turn_id=turn.id, input_message_id=message.id
                )
                await conn.execute(
                    """UPDATE project_board_runs SET worker_id = ?
                       WHERE (project_id, card_id, launch_id) = (?, ?, ?)""",
                    (worker.id, project_id, card.id, launch.launch_id),
                )
            await self._record_board_event(conn, project_id)
            return BoardRunAdmission(
                launch.launch_id,
                session.id,
                turn.id,
                card.task_type,
                replace(
                    session,
                    messages=(message,),
                    scenario=(
                        ScenarioProgress(
                            message.id,
                            phase,
                            0,
                            total_steps,
                            0,
                            ScenarioStatus.RUNNING,
                            review=review,
                            debate=debate,
                        )
                        if phase is not None and total_steps is not None
                        else None
                    ),
                ),
                turn,
                False,
                launch.input_result_id,
                input_result_document,
                worker.id if worker else None,
                requested_skill,
            )

    @staticmethod
    def _row_to_board_relation(row: aiosqlite.Row) -> BoardRelation:
        return BoardRelation(
            row["id"],
            row["project_id"],
            row["subject_id"],
            RelationKind(row["kind"]),
            row["object_id"],
            row["reason"],
            row["created_at"],
            TaskLinkSource(**json.loads(row["origin_json"])) if row["origin_json"] else None,
            row["source_worker_id"],
            row["source_result_id"],
        )

    async def _read_board_relations(
        self, conn: aiosqlite.Connection, project_id: str
    ) -> tuple[BoardRelation, ...]:
        async with conn.execute(
            "SELECT * FROM project_board_relations WHERE project_id = ? ORDER BY rowid",
            (project_id,),
        ) as rows:
            return tuple(self._row_to_board_relation(row) for row in await rows.fetchall())

    async def get_board_relation_graph(
        self, workspace_id: str, project_id: str
    ) -> BoardRelationGraph:
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            await self._require_enabled_board(conn, workspace_id, project_id)
            board = await self._read_board(conn, project_id)
            links = await self._read_board_relations(conn, project_id)
            return BoardRelationGraph(board, links)

    async def _relation_cards(
        self, conn: aiosqlite.Connection, project_id: str
    ) -> dict[str, BoardCard]:
        async with conn.execute(_BOARD_CARD_SELECT, (project_id,)) as rows:
            return {row["id"]: self._row_to_board_card(row) for row in await rows.fetchall()}

    async def _allocate_relation_id(self, conn: aiosqlite.Connection) -> str:
        for _ in range(8):
            id = self._ids.new_id()
            cursor = await conn.execute(
                "INSERT INTO project_board_relation_ids VALUES (?) ON CONFLICT DO NOTHING", (id,)
            )
            if cursor.rowcount:
                return id
        raise StorageError("could not allocate an unused relation identifier")

    async def _prepare_relation(
        self,
        conn: aiosqlite.Connection,
        project_id: str,
        card: BoardCard,
        requested: RelationInput,
        source: TaskLinkSource | None,
        cards: dict[str, BoardCard],
        links: tuple[BoardRelation, ...],
    ) -> BoardRelation:
        target_id = await self._canonical_board_card_id(conn, project_id, requested.target_card_id)
        target = cards.get(target_id)
        if target is None:
            raise BoardCardNotFound("card does not belong to the project board")
        worker_id = None
        if requested.source_worker_id:
            row = await (
                await conn.execute(
                    "SELECT 1 FROM project_board_workers "
                    "WHERE (id, project_id, card_id) = (?, ?, ?)",
                    (requested.source_worker_id, project_id, target.id),
                )
            ).fetchone()
            if row is None:
                raise BoardWorkerConflict("source worker is unavailable")
        if requested.source_result_id:
            row = await (
                await conn.execute(
                    "SELECT worker_id FROM project_board_results "
                    "WHERE (id, project_id, card_id) = (?, ?, ?)",
                    (requested.source_result_id, project_id, target.id),
                )
            ).fetchone()
            if row is None:
                raise BoardResultNotFound("source result is unavailable")
            worker_id = row["worker_id"]
        return new_relation(
            await self._allocate_relation_id(conn),
            self._clock.now().isoformat(),
            project_id,
            card,
            target,
            requested,
            source,
            cards,
            links,
            result_worker_id=worker_id,
        )

    async def _insert_relation(
        self,
        conn: aiosqlite.Connection,
        link: BoardRelation,
    ) -> tuple[BoardRelation, bool]:
        params = (link.project_id, link.subject_id, link.kind, link.object_id)
        cursor = await conn.execute(
            """INSERT INTO project_board_relations
               (id, project_id, subject_id, kind, object_id, reason, created_at,
                origin_json, source_worker_id, source_result_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(project_id, subject_id, kind, object_id, occurrence) DO NOTHING""",
            (
                link.id,
                *params,
                link.reason,
                link.created_at,
                json.dumps(asdict(link.origin)) if link.origin is not None else None,
                link.source_worker_id,
                link.source_result_id,
            ),
        )
        if cursor.rowcount:
            return link, True
        row = await (
            await conn.execute(
                """SELECT * FROM project_board_relations
               WHERE (project_id, subject_id, kind, object_id, occurrence) = (?, ?, ?, ?, ?)""",
                (*params, link.occurrence),
            )
        ).fetchone()
        await conn.execute("DELETE FROM project_board_relation_ids WHERE id = ?", (link.id,))
        return self._row_to_board_relation(row), False

    async def add_board_relation(
        self, workspace_id: str, project_id: str, addition: RelationAddition, source: TaskLinkSource
    ) -> BoardRelation:
        async with self._agent_transaction() as conn:
            await self._require_enabled_board(conn, workspace_id, project_id)
            await self._require_task_link_membership(conn, source.session_id, project_id)
            card = await self._require_board_card(conn, project_id, addition.card_id)
            if addition.relation.kind == RelationKind.DEPENDS_ON:
                raise ToolApprovalDecisionConflict("adding a dependency requires a relation review")
            cards = await self._relation_cards(conn, project_id)
            candidate = await self._prepare_relation(
                conn, project_id, card, addition.relation, source, cards, ()
            )
            link, changed = await self._insert_relation(conn, candidate)
            if changed:
                await self._record_board_event(conn, project_id)
            return link

    async def prepare_relation_review(
        self,
        workspace_id: str,
        project_id: str,
        preview_id: str,
        change: RelationChange,
        source: TaskLinkSource,
        actor: Author,
        user: Author,
        *,
        project_name: str = "",
        agent_name: str = "",
    ) -> RelationReview:
        async with self._agent_transaction() as conn:
            await self._require_enabled_board(conn, workspace_id, project_id)
            await self._require_task_link_membership(conn, source.session_id, project_id)
            if isinstance(change, RelationAddition):
                if change.relation.kind != RelationKind.DEPENDS_ON:
                    raise ValueError("only new dependencies require review")
                card = await self._require_board_card(conn, project_id, change.card_id)
                cards = await self._relation_cards(conn, project_id)
                links = await self._read_board_relations(conn, project_id)
                link = await self._prepare_relation(
                    conn, project_id, card, change.relation, source, cards, links
                )
            else:
                row = await (
                    await conn.execute(
                        "SELECT * FROM project_board_relations WHERE project_id = ? AND id = ?",
                        (project_id, change.relation_id),
                    )
                ).fetchone()
                if row is None:
                    raise LookupError("relation is unavailable")
                link = self._row_to_board_relation(row)
            subject = await self._board_card_with_revision(conn, project_id, link.subject_id)
            peer = await self._board_card_with_revision(conn, project_id, link.object_id)
            review = make_review(
                preview_id,
                workspace_id,
                actor,
                user,
                change,
                link,
                source,
                subject,
                peer,
                project_name=project_name,
                agent_name=agent_name,
            )
            cursor = await conn.execute(
                """INSERT INTO project_board_relation_reviews
                   (id, project_id, session_id, review_json) VALUES (?, ?, ?, ?)
                   ON CONFLICT(id) DO NOTHING""",
                (preview_id, project_id, source.session_id, json.dumps(asdict(review))),
            )
            if not cursor.rowcount:
                raise ToolApprovalDecisionConflict("relation preview already exists")
            return review

    async def _read_relation_review(
        self, conn: aiosqlite.Connection, session_id: str, preview_id: str, user: Author
    ) -> StoredRelationReview | None:
        row = await (
            await conn.execute(
                """SELECT review_json, decision, resolution_json FROM project_board_relation_reviews
               WHERE (id, session_id) = (?, ?)""",
                (preview_id, session_id),
            )
        ).fetchone()
        if row is None:
            return None
        preview = read_relation_review(json.loads(row["review_json"]))
        if preview.user != user:
            return None
        resolution = None
        if row["resolution_json"] is not None:
            data = json.loads(row["resolution_json"])
            resolution = RelationResolution(
                RelationOutcome(data["outcome"]),
                tuple(CardReference(**step) for step in data["cycle"]),
            )
        return StoredRelationReview(preview, row["decision"], resolution)

    async def get_relation_review(
        self, session_id: str, preview_id: str, user: Author
    ) -> RelationReview | None:
        async with self._connect() as conn:
            stored = await self._read_relation_review(conn, session_id, preview_id, user)
            return stored.preview if stored is not None else None

    async def resolve_relation_review(
        self, session_id: str, preview_id: str, user: Author, decision: str
    ) -> RelationResolution | None:
        async with self._agent_transaction() as conn:
            stored = await self._read_relation_review(conn, session_id, preview_id, user)
            if stored is None:
                return None
            validate_relation_decision(decision)
            if (receipt := stored.replay(decision)) is not None:
                return receipt
            receipt = (
                RelationResolution(RelationOutcome.DENIED)
                if decision == "deny"
                else await self._apply_relation_review(conn, stored.preview)
            )
            await conn.execute(
                "UPDATE project_board_relation_reviews SET decision = ?, resolution_json = ? "
                "WHERE id = ?",
                (decision, json.dumps(asdict(receipt)), preview_id),
            )
            return receipt

    async def resolve_relation_approval(
        self,
        session_id: str,
        request_id: str,
        user: Author,
        decision: str,
        preview_id: str | None,
        updated_at: str,
    ) -> RelationApprovalResolution | None:
        async with self._agent_transaction() as conn:
            row = await (
                await conn.execute(
                    self._approval_select() + " WHERE request.session_id = ? AND request.id = ?",
                    (session_id, request_id),
                )
            ).fetchone()
            if row is None or row["relation_review_json"] is None:
                return None
            request = self._tool_approval_request_from_row(row)
            if request.relation_preview is None:
                return None
            stored = await self._read_relation_review(conn, session_id, request_id, user)
            if stored is None:
                return None
            validate_relation_decision(decision)
            if preview_id != request.id:
                raise ValueError("the answer must match the relation preview")
            if request.status is not ToolApprovalRequestStatus.pending and not (
                request.status is ToolApprovalRequestStatus.answered
                and request.decision == decision
            ):
                raise ToolApprovalDecisionConflict(request.status.value)
            if (receipt := stored.replay(decision)) is not None:
                resolution = receipt
            else:
                resolution = (
                    RelationResolution(RelationOutcome.DENIED)
                    if decision == "deny"
                    else await self._apply_relation_review(conn, stored.preview)
                )
                await conn.execute(
                    """UPDATE project_board_relation_reviews
                       SET decision = ?, resolution_json = ? WHERE id = ?""",
                    (decision, json.dumps(asdict(resolution)), request_id),
                )
            settled = resolution.outcome in (RelationOutcome.APPLIED, RelationOutcome.DENIED)
            await conn.execute(
                """UPDATE tool_approval_requests
                   SET status = ?, decision = ?, updated_at = ? WHERE id = ?""",
                (
                    "answered" if settled else "failed",
                    decision if settled else None,
                    updated_at,
                    request_id,
                ),
            )
            return RelationApprovalResolution(
                request.relation_preview, resolution.outcome, resolution.cycle
            )

    async def _apply_relation_review(
        self, conn: aiosqlite.Connection, review: RelationReview
    ) -> RelationResolution:
        link = review.relation
        project_id = link.project_id
        try:
            await self._require_enabled_board(conn, review.workspace_id, project_id)
            await self._require_task_link_membership(conn, review.source.session_id, project_id)
            _, left_revision = await self._board_card_with_revision(
                conn, project_id, link.subject_id
            )
            _, right_revision = await self._board_card_with_revision(
                conn, project_id, link.object_id
            )
            if isinstance(review.change, RelationAddition):
                cards = await self._relation_cards(conn, project_id)
                links = await self._read_board_relations(conn, project_id)
                validate_relation(
                    project_id, link.subject_id, link.object_id, link.kind, cards, links
                )
        except BoardDependencyCycle as error:
            return RelationResolution(RelationOutcome.STALE, error.cycle)
        except (BoardUnavailable, LookupError, TaskChatProjectMismatch):
            return RelationResolution(RelationOutcome.STALE)
        if (left_revision, right_revision) != (review.subject_revision, review.object_revision):
            return RelationResolution(RelationOutcome.STALE)
        if isinstance(review.change, RelationAddition):
            _, changed = await self._insert_relation(conn, link)
        else:
            cursor = await conn.execute(
                """DELETE FROM project_board_relations WHERE project_id = ? AND id = ?
                   AND source_result_id IS ?""",
                (project_id, link.id, link.source_result_id),
            )
            if not cursor.rowcount:
                return RelationResolution(RelationOutcome.STALE)
            changed = True
        if changed:
            await self._record_board_event(conn, project_id)
        return RelationResolution(RelationOutcome.APPLIED)

    async def _require_board_artifact_targets(
        self, conn: aiosqlite.Connection, project_id: str, artifacts: ArtifactBatch
    ) -> tuple[PreparedArtifact, ...]:
        if artifacts and not (await self._require_project(conn, project_id)).openspec_enabled:
            raise BoardUnavailable("project OpenSpec is disabled")
        return require_prepared_artifacts(project_id, artifacts)

    async def _artifact_links(
        self,
        conn: aiosqlite.Connection,
        project_id: str,
        card_id: str | None = None,
        *,
        inputs_only: bool = False,
        change: tuple[bool, str] | None = None,
    ) -> tuple[BoardArtifact, ...]:
        sql = "SELECT link_json FROM project_board_artifacts WHERE project_id = ?"
        params = (project_id,)
        if card_id is not None:
            sql += " AND card_id = ?"
            params += (card_id,)
        if change is not None:
            sql += " AND archived = ? AND change_name = ?"
            params += change
        if inputs_only:
            sql += " AND result_id IS NULL"
        async with conn.execute(sql, params) as rows:
            links = (read_artifact(row["link_json"]) for row in await rows.fetchall())
            return tuple(sorted(links, key=lambda link: (link.created_at, link.id)))

    async def list_board_artifacts(
        self, workspace_id: str, project_id: str, *, card_id: str | None = None
    ) -> tuple[BoardArtifact, ...]:
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            await self._require_enabled_board(conn, workspace_id, project_id)
            if card_id is not None:
                await self._require_board_card(conn, project_id, card_id)
            return await self._artifact_links(conn, project_id, card_id)

    async def get_board_artifact_snapshot(
        self, workspace_id: str, project_id: str, change: str, *, archived: bool
    ) -> tuple[ProjectBoard, tuple[BoardArtifact, ...]]:
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            await self._require_enabled_board(conn, workspace_id, project_id)
            board = await self._read_board(conn, project_id)
            links = await self._artifact_links(conn, project_id, change=(archived, change))
            return board, links

    async def _new_artifact_link(
        self,
        conn: aiosqlite.Connection,
        project_id: str,
        card_id: str,
        result_id: str | None,
        artifact: PreparedArtifact,
        origin: TaskLinkSource | None,
    ) -> BoardArtifact:
        for _ in range(8):
            identifier = self._ids.new_id()
            cursor = await conn.execute(
                "INSERT INTO project_board_artifact_ids VALUES (?) ON CONFLICT DO NOTHING",
                (identifier,),
            )
            if cursor.rowcount:
                return BoardArtifact(
                    identifier,
                    project_id,
                    card_id,
                    result_id,
                    artifact,
                    artifact.requested.reference,
                    self._clock.now(),
                    origin,
                )
        raise StorageError("could not allocate a board artifact ID")

    @staticmethod
    async def _insert_artifact_link(conn: aiosqlite.Connection, link: BoardArtifact) -> None:
        await conn.execute(
            """INSERT INTO project_board_artifacts
               (id, project_id, card_id, result_id, archived, change_name, link_json)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                link.id,
                link.project_id,
                link.card_id,
                link.result_id,
                link.reference.archived,
                link.reference.change,
                encode_artifact(link),
            ),
        )

    async def _write_artifact_batch(
        self,
        conn: aiosqlite.Connection,
        project_id: str,
        card_id: str,
        result_id: str | None,
        artifacts: tuple[PreparedArtifact, ...],
        source: TaskLinkSource | None,
    ) -> None:
        links: list[BoardArtifact] = []
        for artifact in artifacts:
            link = await self._new_artifact_link(
                conn, project_id, card_id, result_id, artifact, source
            )
            if duplicate_artifact(links, link) is None:
                await self._insert_artifact_link(conn, link)
                links.append(link)

    async def attach_board_artifact(
        self,
        workspace_id: str,
        project_id: str,
        card_id: str,
        artifact: ArtifactInput | PreparedArtifact,
        origin: TaskLinkSource,
    ) -> BoardArtifact:
        async with self._agent_transaction() as conn:
            await self._require_enabled_board(conn, workspace_id, project_id)
            await self._require_board_card(conn, project_id, card_id)
            await self._require_task_link_membership(conn, origin.session_id, project_id)
            key = (project_id, origin.session_id, origin.operation_id)
            requested = [card_id, *requested_artifacts((artifact,))]
            async with conn.execute(
                """SELECT input_json, receipt_json FROM project_board_artifact_attach_receipts
                   WHERE (project_id, session_id, operation_id) = (?, ?, ?)""",
                key,
            ) as rows:
                previous = await rows.fetchone()
            if previous is not None:
                if json.loads(previous["input_json"]) != requested:
                    raise ValueError("attachment call already used with different input")
                return read_artifact(previous["receipt_json"])

            (target,) = await self._require_board_artifact_targets(conn, project_id, (artifact,))
            candidate = await self._new_artifact_link(
                conn, project_id, card_id, None, target, origin
            )
            existing = await self._artifact_links(conn, project_id, card_id, inputs_only=True)
            link = duplicate_artifact(existing, candidate)
            if link is None:
                link = candidate
                await self._insert_artifact_link(conn, link)
                await self._record_board_event(conn, project_id)
            await conn.execute(
                "INSERT INTO project_board_artifact_attach_receipts VALUES (?, ?, ?, ?, ?)",
                (*key, json.dumps(requested), encode_artifact(link)),
            )
            return link

    async def remove_board_input_artifact(
        self, workspace_id: str, expected: BoardArtifact, *, card_revision: int
    ) -> bool:
        if expected.result_id is not None:
            raise ValueError("result artifact membership is immutable")
        async with self._agent_transaction() as conn:
            await self._require_enabled_board(conn, workspace_id, expected.project_id)
            return await self._delete_board_input_artifact(conn, expected, card_revision)

    async def _delete_board_input_artifact(
        self, conn: aiosqlite.Connection, expected: BoardArtifact, card_revision: int
    ) -> bool:
        cursor = await conn.execute(
            """DELETE FROM project_board_artifacts
               WHERE project_id = ? AND card_id = ? AND id = ? AND result_id IS NULL
                 AND link_json = ?
                 AND EXISTS (SELECT 1 FROM project_board_cards
                             WHERE (project_id, id, revision) = (?, ?, ?))""",
            (
                expected.project_id,
                expected.card_id,
                expected.id,
                encode_artifact(expected),
                expected.project_id,
                expected.card_id,
                card_revision,
            ),
        )
        if cursor.rowcount:
            await self._record_board_event(conn, expected.project_id)
        return bool(cursor.rowcount)

    async def reconcile_board_artifacts(
        self, workspace_id: str, project_id: str, moves: tuple[ArtifactMove, ...], *, directory: str
    ) -> bool:
        async with self._agent_transaction() as conn:
            return await self._reconcile_board_artifacts(
                conn, workspace_id, project_id, moves, directory
            )

    async def _reconcile_board_artifacts(
        self,
        conn: aiosqlite.Connection,
        workspace_id: str,
        project_id: str,
        moves: tuple[ArtifactMove, ...],
        directory: str,
    ) -> bool:
        await self._require_enabled_board(conn, workspace_id, project_id)
        project = await self._require_project(conn, project_id, workspace_id)
        if not project.openspec_enabled or project.directory != directory:
            return False
        count = 0
        for move in moves:
            before = move.before
            if before.project_id != project_id:
                continue
            after = before.archive(move.archive_name)
            cursor = await conn.execute(
                """UPDATE project_board_artifacts
                   SET archived = 1, change_name = ?, link_json = ?
                   WHERE project_id = ? AND id = ? AND link_json = ?""",
                (
                    after.reference.change,
                    encode_artifact(after),
                    project_id,
                    before.id,
                    encode_artifact(before),
                ),
            )
            count += cursor.rowcount
        if count:
            await self._record_board_event(conn, project_id)
        return bool(count)

    async def create_board_card(
        self,
        workspace_id: str,
        project_id: str,
        *,
        creation_id: str,
        title: str,
        description: str | None = None,
        task_type: BoardTaskType = BoardTaskType.TASK,
        source: TaskLinkSource | None = None,
        relations: tuple[RelationInput, ...] = (),
        artifacts: ArtifactBatch = (),
    ) -> BoardCard:
        async with self._agent_transaction() as conn:
            await self._require_enabled_board(conn, workspace_id, project_id)
            if not creation_id.strip():
                raise ValueError("creation identifier must be nonblank")
            if source is not None:
                await self._require_task_link_membership(conn, source.session_id, project_id)
            artifact_arguments = requested_artifacts(artifacts)
            async with conn.execute(
                _BOARD_CARD_SELECT + " AND creation_id = ?", (project_id, creation_id)
            ) as rows:
                existing = await rows.fetchone()
            if existing is not None:
                card = self._row_to_board_card(existing)
                creation_task_type = (
                    existing["creation_task_type"]
                    if "creation_task_type" in existing.keys()
                    else BoardTaskType.TASK.value
                )
                if (
                    existing["creation_title"]
                    if "creation_title" in existing.keys()
                    else card.title,
                    existing["creation_description"]
                    if "creation_description" in existing.keys()
                    else card.description,
                    creation_task_type,
                ) != (title, description, BoardTaskType(task_type).value):
                    raise BoardCreationConflict(
                        "creation identifier already used with different input"
                    )
                if "creation_relations_json" in existing.keys():
                    original = json.loads(existing["creation_relations_json"])
                    if original != [asdict(link) for link in relations]:
                        raise BoardCreationConflict(
                            "creation identifier already used with different input"
                        )
                if "creation_artifacts_json" in existing.keys() and (
                    json.loads(existing["creation_artifacts_json"]) != artifact_arguments
                ):
                    raise BoardCreationConflict(
                        "creation identifier already used with different input"
                    )
                return card
            columns = await self._board_columns(conn, project_id)
            card = BoardCard(
                await self._allocate_resource_id(conn, "card"),
                columns[ColumnRole.BACKLOG].id,
                title,
                description,
                task_type=BoardTaskType(task_type),
            )
            if SCHEMA_VERSION >= BOARD_EDIT_SCHEMA_VERSION:
                await conn.execute(
                    """
                    INSERT INTO project_board_cards
                        (project_id, id, column_id, creation_id, title, description,
                         task_type, creation_task_type, creation_title, creation_description)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        project_id,
                        card.id,
                        card.column_id,
                        creation_id,
                        card.title,
                        card.description,
                        card.task_type,
                        card.task_type,
                        card.title,
                        card.description,
                    ),
                )
            elif SCHEMA_VERSION >= PROJECT_BOARD_RUNS_SCHEMA_VERSION:
                await conn.execute(
                    """
                    INSERT INTO project_board_cards
                        (project_id, id, column_id, creation_id, title, description,
                         task_type, creation_task_type)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        project_id,
                        card.id,
                        card.column_id,
                        creation_id,
                        card.title,
                        card.description,
                        card.task_type.value,
                        card.task_type.value,
                    ),
                )
            else:
                await conn.execute(
                    """
                    INSERT INTO project_board_cards
                        (project_id, id, column_id, creation_id, title, description)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        project_id,
                        card.id,
                        card.column_id,
                        creation_id,
                        card.title,
                        card.description,
                    ),
                )
            if relations:
                cards = await self._relation_cards(conn, project_id)
                for requested in relations:
                    link = await self._prepare_relation(
                        conn, project_id, card, requested, source, cards, ()
                    )
                    await self._insert_relation(conn, link)
                await conn.execute(
                    """UPDATE project_board_cards SET creation_relations_json = ?
                       WHERE (project_id, id) = (?, ?)""",
                    (json.dumps([asdict(link) for link in relations]), project_id, card.id),
                )
            if source is not None:
                await self._record_task_link(
                    conn,
                    project_id,
                    card,
                    TaskLinkOrigin.CREATION,
                    source,
                    self._clock.now().isoformat(),
                )
            if artifacts:
                targets = await self._require_board_artifact_targets(conn, project_id, artifacts)
                await self._write_artifact_batch(conn, project_id, card.id, None, targets, source)
                await conn.execute(
                    """UPDATE project_board_cards SET creation_artifacts_json = ?
                       WHERE (project_id, id) = (?, ?)""",
                    (json.dumps(artifact_arguments), project_id, card.id),
                )
            await self._record_board_event(conn, project_id)
            return card

    async def take_board_card(
        self,
        workspace_id: str,
        project_id: str,
        card_id: str,
        taker: BoardTaker,
        *,
        source: TaskLinkSource | None = None,
    ) -> BoardCard:
        return await self._move_board_card(
            workspace_id, project_id, card_id, BoardAction.TAKE, taker, source=source
        )

    async def finish_board_card(
        self, workspace_id: str, project_id: str, card_id: str
    ) -> BoardCard:
        return await self._move_board_card(workspace_id, project_id, card_id, BoardAction.FINISH)

    async def _move_board_card(
        self,
        workspace_id: str,
        project_id: str,
        card_id: str,
        action: BoardAction,
        taker: BoardTaker | None = None,
        *,
        source: TaskLinkSource | None = None,
    ) -> BoardCard:
        async with self._agent_transaction() as conn:
            await self._require_enabled_board(conn, workspace_id, project_id)
            card = await self._require_board_card(conn, project_id, card_id)
            if source is not None:
                await self._require_task_link_membership(conn, source.session_id, project_id)
                replay = await (
                    await conn.execute(
                        """SELECT 1 FROM task_session_events
                           WHERE card_id = ? AND session_id = ? AND origin = 'take'
                             AND operation_id = ?""",
                        (card.id, source.session_id, source.operation_id),
                    )
                ).fetchone()
                if replay is not None:
                    return card
            columns = await self._board_columns(conn, project_id)
            source_column = next(
                column for column in columns.values() if column.id == card.column_id
            )
            destination = columns[board_destination(source_column.role, action)]
            updated = await self._write_board_move(conn, project_id, card, destination, taker)
            if source is not None:
                await self._record_task_link(
                    conn,
                    project_id,
                    card,
                    TaskLinkOrigin.TAKE,
                    source,
                    self._clock.now().isoformat(),
                )
            await self._record_board_event(conn, project_id)
            return updated

    async def _write_board_move(
        self,
        conn: aiosqlite.Connection,
        project_id: str,
        card: BoardCard,
        destination: BoardColumn,
        taker: BoardTaker | None,
    ) -> BoardCard:
        updated = replace(card, column_id=destination.id, taker=taker or card.taker)
        await conn.execute(
            """
            UPDATE project_board_cards SET column_id = ?, taker_kind = ?, taker_id = ?
            WHERE project_id = ? AND id = ?
            """,
            (
                updated.column_id,
                updated.taker.kind if updated.taker else None,
                updated.taker.id if updated.taker else None,
                project_id,
                card.id,
            ),
        )
        await self._advance_board_card_revision(conn, project_id, card.id)
        return updated

    async def list_projects(self) -> tuple[Project, ...]:
        async with self._connect() as conn:
            select = await self._project_select(conn, include_board=True)
            cursor = await conn.execute(select + "ORDER BY id")
            return tuple(self._row_to_project(row) for row in await cursor.fetchall())

    async def list_projects_page(
        self,
        workspace_id: str,
        limit: int = 50,
        cursor: str | None = None,
        *,
        sort: str | None = None,
    ) -> Page[Project]:
        if not 1 <= limit <= 200:
            raise ValueError("project page limit must be between 1 and 200")
        after = cursor if cursor is not None else ""
        async with self._connect() as conn:
            if sort == "name":
                if not conn.in_transaction:
                    await conn.execute("BEGIN")
                result = await conn.execute(
                    "SELECT id, name FROM projects WHERE workspace_id = ?", (workspace_id,)
                )
                page = name_id_page(
                    ((row["id"], row["name"]) for row in await result.fetchall()), limit, cursor
                )
                return Page(
                    tuple(
                        [
                            await self._require_project(conn, id_, workspace_id, include_board=True)
                            for id_ in page.items
                        ]
                    ),
                    page.cursor,
                )
            select = await self._project_select(conn, include_board=True)
            result = await conn.execute(
                select + "WHERE workspace_id = ? AND id > ? ORDER BY id LIMIT ?",
                (workspace_id, after, limit + 1),
            )
            rows = await result.fetchall()
        return Page(
            items=tuple(self._row_to_project(row) for row in rows[:limit]),
            cursor=rows[limit - 1]["id"] if len(rows) > limit else None,
        )

    async def patch_project(
        self, workspace_id: str, project_id: str, update: Callable[[Project], Project]
    ) -> Project:
        async with self._agent_transaction() as conn:
            current = await self._require_project(
                conn, project_id, workspace_id, include_board=True
            )
            updated = update(current)
            if updated != replace(
                current,
                name=updated.name,
                directory=updated.directory,
                board_enabled=updated.board_enabled,
                openspec_enabled=updated.openspec_enabled,
            ):
                raise ValueError(
                    "a project edit can change only its name, directory, "
                    "board switch and OpenSpec switch"
                )
            if updated.name != current.name:
                updated = replace(updated, name=updated.name.strip())
                if updated.name != current.name.strip():
                    await self._require_available_project_name(conn, updated)
            await conn.execute(
                "UPDATE projects SET name = ?, directory = ? WHERE id = ?",
                (updated.name, updated.directory, project_id),
            )
            if updated.board_enabled != current.board_enabled:
                await self._set_board_enabled(conn, project_id, updated.board_enabled)
            if updated.openspec_enabled != current.openspec_enabled:
                await self._set_openspec_enabled(conn, project_id, updated.openspec_enabled)
            return updated

    async def set_openspec_enabled(
        self, workspace_id: str, project_id: str, enabled: bool
    ) -> Project:
        async with self._agent_transaction() as conn:
            await self._require_project(conn, project_id, workspace_id)
            await self._set_openspec_enabled(conn, project_id, enabled)
            return await self._require_project(conn, project_id, workspace_id, include_board=True)

    async def _set_openspec_enabled(
        self, conn: aiosqlite.Connection, project_id: str, enabled: bool
    ) -> None:
        cursor = await conn.execute(
            "UPDATE projects SET openspec_enabled = ? WHERE id = ? AND openspec_enabled <> ?",
            (1 if enabled else 0, project_id, 1 if enabled else 0),
        )
        if cursor.rowcount:
            await self._record_openspec_event(conn, project_id)

    async def record_openspec_event(self, project_id: str) -> None:
        async with self._agent_transaction() as conn:
            await self._require_project(conn, project_id)
            await self._record_openspec_event(conn, project_id)

    async def _record_openspec_event(self, conn: aiosqlite.Connection, project_id: str) -> None:
        sequence = await self._next_session_event(conn)
        await conn.execute(
            """
            INSERT INTO project_openspec_events (sequence, project_id, recorded_at)
            VALUES (?, ?, ?)
            """,
            (sequence, project_id, _sortable_timestamp(self._clock.now().isoformat())),
        )

    async def delete_project(self, workspace_id: str, project_id: str) -> None:
        async with self._agent_transaction() as conn:
            await self._require_project(conn, project_id, workspace_id)
            references = await conn.execute(
                "SELECT 1 FROM sessions WHERE project_id = ? LIMIT 1", (project_id,)
            )
            if await references.fetchone() is not None:
                raise ProjectInUse(project_id)
            await conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))

    async def bind_project_legacy_scope(self, project_id: str, scope_id: str) -> Project:
        async with self._agent_transaction() as conn:
            project = await self._require_project(conn, project_id, include_board=True)
            if project.legacy_scope_id not in (None, scope_id):
                raise ProjectConflict(project.legacy_scope_id)
            try:
                await conn.execute(
                    "UPDATE projects SET legacy_scope_id = ? WHERE id = ?",
                    (scope_id, project_id),
                )
            except aiosqlite.IntegrityError:
                raise ProjectConflict(scope_id) from None
            return replace(project, legacy_scope_id=scope_id)

    async def create(
        self,
        agent: AgentConfig,
        title: str | None = None,
        *,
        workspace_id: str | None = None,
        project_id: str | None = None,
        role_ids: Sequence[str] = (),
    ) -> Session:
        async with self._agent_transaction() as conn:
            selected_role_ids = await self._validate_session_roles(conn, role_ids)
            agent_scope = agent.workspace_id
            if project_id is not None:
                project = await self._require_project(conn, project_id)
                project.require_workspace(workspace_id)
                if agent.workspace_id not in (None, workspace_id):
                    raise AgentNotFound(agent.id)
                agent_scope = workspace_id
            cursor = await conn.execute(
                _agent_select() + "WHERE inline_predecessor = ? AND archived = 0",
                (agent.id,),
            )
            if (successor_row := await cursor.fetchone()) is not None:
                successor = self._agent_from_row(successor_row)
                if successor.is_eligible_in_workspace(agent_scope):
                    agent = replace(agent, id=successor.id)
                    await self._replace_agent(conn, successor, self._inline_agent(agent, successor))
                    return await self._insert_session(
                        conn, agent.id, title, project_id, selected_role_ids
                    )
                # A successor that left the inline scope keeps its chats and
                # releases the slot for the next compatible implicit agent.
                await conn.execute(
                    "UPDATE agents SET inline_predecessor = NULL WHERE id = ?", (successor.id,)
                )

            cursor = await conn.execute(_agent_select() + "WHERE id = ?", (agent.id,))
            current_row = await cursor.fetchone()
            if current_row is None:
                await self._insert_agent(conn, Agent.from_snapshot(agent))
            else:
                current = self._agent_from_row(current_row)
                eligible = current.is_eligible_in_workspace(agent_scope)
                if project_id is not None and not current.archived and not eligible:
                    raise AgentNotFound(agent.id)
                if current.archived or not eligible:
                    successor_snapshot = replace(agent, id=self._ids.new_id())
                    await self._insert_agent(
                        conn, Agent.from_snapshot(successor_snapshot), inline_predecessor=agent.id
                    )
                    agent = successor_snapshot
                else:
                    await self._replace_agent(conn, current, self._inline_agent(agent, current))
            return await self._insert_session(conn, agent.id, title, project_id, selected_role_ids)

    @staticmethod
    def _inline_agent(config: AgentConfig, current: Agent) -> Agent:
        """Apply inline settings to the persisted agent, retaining managed metadata."""
        return replace(
            current,
            name=config.name,
            system_prompt=config.system_prompt,
            max_steps=config.max_steps,
            backend_id=config.backend_id,
            model=config.model,
        )

    async def create_for_agent(
        self,
        agent_id: str,
        title: str | None = None,
        *,
        backend_models: Mapping[str, str] | None = None,
        workspace_id: str | None = None,
        project_id: str | None = None,
        role_ids: Sequence[str] = (),
    ) -> Session:
        async with self._agent_transaction() as conn:
            selected_role_ids = await self._validate_session_roles(conn, role_ids)
            agent = await self._require_agent(conn, agent_id)
            if not agent.is_eligible_in_workspace(workspace_id):
                raise AgentNotFound(agent_id)
            if agent.archived:
                raise AgentArchived(agent_id)
            if project_id is not None:
                project = await self._require_project(conn, project_id)
                project.require_workspace(workspace_id)
            return await self._insert_session(conn, agent.id, title, project_id, selected_role_ids)

    async def create_group_for_agents(
        self,
        agent_participants: Sequence[SessionAgentMemberConfig],
        title: str | None = None,
        *,
        workspace_id: str | None = None,
        project_id: str | None = None,
    ) -> Session:
        members = tuple(agent_participants)
        if not 1 <= len(members) <= 4:
            raise ValueError("a group requires one to four agent participants")
        names = tuple(member.display_name.casefold() for member in members)
        if len(set(names)) != len(names):
            raise ValueError("agent participant display names must be distinct")
        async with self._agent_transaction() as conn:
            if project_id is not None:
                project = await self._require_project(conn, project_id)
                project.require_workspace(workspace_id)
            resolved: list[SessionAgentMemberConfig] = []
            for member in members:
                agent = await self._require_agent(conn, member.agent_id)
                if not agent.is_eligible_in_workspace(workspace_id):
                    raise AgentNotFound(member.agent_id)
                if agent.archived:
                    raise AgentArchived(member.agent_id)
                role_ids = await self._validate_session_roles(conn, member.role_ids)
                resolved.append(replace(member, role_ids=role_ids))
            candidates = tuple(
                SessionParticipant(
                    id=f"validation-{index}",
                    kind="agent",
                    agent_id=member.agent_id,
                    role_ids=member.role_ids,
                    display_name=member.display_name,
                )
                for index, member in enumerate(resolved)
            )
            if len(resolved) > 1 and not mention_eligible(candidates):
                raise ValueError("group mentions require at least two eligible participant names")
            return await self._insert_session(
                conn,
                resolved[0].agent_id,
                title,
                project_id,
                members=tuple(resolved),
            )

    async def resolve_agent_for_participant(
        self, session_id: str, participant_id: str
    ) -> AgentConfig:
        async with self._connect() as conn:
            row = await (
                await conn.execute(
                    "SELECT agent_id FROM session_participants "
                    "WHERE session_id = ? AND id = ? AND kind = 'agent'",
                    (session_id, participant_id),
                )
            ).fetchone()
            if row is None:
                exists = await (
                    await conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,))
                ).fetchone()
                if exists is None:
                    raise SessionNotFound(session_id)
                raise ParticipantReferenceError(participant_id, session_id)
            agent = await self._resolve_agent(conn, row["agent_id"])
            if agent is None:
                raise AgentNotFound(row["agent_id"])
            return agent

    async def _validate_session_roles(
        self, conn: aiosqlite.Connection, role_ids: Sequence[str]
    ) -> tuple[str, ...]:
        """Deduplicate in first occurrence order and require every role to be active."""
        selected = tuple(dict.fromkeys(role_ids))
        if SCHEMA_VERSION < SESSION_ROLES_SCHEMA_VERSION:
            return ()
        for role_id in selected:
            row = await (
                await conn.execute("SELECT archived FROM agent_roles WHERE id = ?", (role_id,))
            ).fetchone()
            if row is None:
                raise RoleNotFound(role_id)
            if row["archived"]:
                raise RoleArchived(role_id)
        return selected

    async def _insert_session(
        self,
        conn: aiosqlite.Connection,
        agent_id: str,
        title: str | None,
        project_id: str | None,
        role_ids: tuple[str, ...] = (),
        *,
        members: Sequence[SessionAgentMemberConfig] | None = None,
    ) -> Session:
        session_id = await self._allocate_resource_id(conn, "session")
        now = self._clock.now().isoformat()
        title_value = title or ""
        session_columns = "id, agent_id, title, created_at, updated_at, agent_ref, project_id"
        session_values: tuple = (session_id, agent_id, title_value, now, now, agent_id, project_id)
        if SCHEMA_VERSION >= TASK_SESSION_LINK_SCHEMA_VERSION:
            session_columns += ", task_title_eligible"
            session_values += (int(title is None),)
        await conn.execute(
            f"INSERT INTO sessions ({session_columns}) "
            f"VALUES ({', '.join('?' for _ in session_values)})",
            session_values,
        )
        if members is None:
            agent_members = (
                SessionParticipant(
                    id=self._ids.new_id(), kind="agent", agent_id=agent_id, role_ids=role_ids
                ),
            )
        else:
            agent_members = tuple(
                SessionParticipant(
                    id=self._ids.new_id(),
                    kind="agent",
                    agent_id=member.agent_id,
                    role_ids=member.role_ids,
                    display_name=member.display_name,
                )
                for member in members
            )
        participants = (SessionParticipant(id=self._ids.new_id(), kind="user"), *agent_members)
        if SCHEMA_VERSION >= GROUP_MENTIONS_SCHEMA_VERSION and members is not None:
            snapshots: list[SessionParticipant] = []
            for participant in agent_members:
                current = await (
                    await conn.execute(
                        """SELECT role.name FROM agents
                           JOIN agent_roles AS role ON role.id = agents.role_id
                           WHERE agents.id = ? AND role.archived = 0""",
                        (participant.agent_id,),
                    )
                ).fetchone()
                selected = []
                for role_id in participant.role_ids:
                    role = await (
                        await conn.execute(
                            "SELECT name FROM agent_roles WHERE id = ? AND archived = 0",
                            (role_id,),
                        )
                    ).fetchone()
                    if role is not None:
                        selected.append(role["name"])
                snapshots.append(
                    replace(
                        participant,
                        role_labels=(
                            *((current["name"],) if current is not None else ()),
                            *selected,
                        ),
                    )
                )
            agent_members = tuple(snapshots)
            participants = (participants[0], *agent_members)
        if SCHEMA_VERSION >= SESSION_PARTICIPANTS_SCHEMA_VERSION:
            if SCHEMA_VERSION >= GROUP_MEMBERSHIP_SCHEMA_VERSION:
                participant_columns = "session_id, id, kind, agent_id, position, display_name"
                participant_values = "?, ?, ?, ?, ?, ?"
                if SCHEMA_VERSION >= GROUP_MENTIONS_SCHEMA_VERSION:
                    participant_columns += ", role_labels_json"
                    participant_values += ", ?"
                await conn.executemany(
                    f"INSERT INTO session_participants ({participant_columns}) "
                    f"VALUES ({participant_values})",
                    (
                        (
                            session_id,
                            participant.id,
                            participant.kind,
                            participant.agent_id,
                            position,
                            participant.display_name,
                            *(
                                (json.dumps(participant.role_labels, ensure_ascii=False),)
                                if SCHEMA_VERSION >= GROUP_MENTIONS_SCHEMA_VERSION
                                else ()
                            ),
                        )
                        for position, participant in enumerate(participants)
                    ),
                )
            else:
                await conn.executemany(
                    """INSERT INTO session_participants
                       (session_id, id, kind, agent_id, position)
                       VALUES (?, ?, ?, ?, ?)""",
                    (
                        (
                            session_id,
                            participant.id,
                            participant.kind,
                            participant.agent_id,
                            position,
                        )
                        for position, participant in enumerate(participants)
                    ),
                )
            await conn.executemany(
                """
                INSERT INTO session_participant_roles
                    (session_id, participant_id, role_id, position)
                VALUES (?, ?, ?, ?)
                """,
                (
                    (session_id, participant.id, role_id, position)
                    for participant in agent_members
                    for position, role_id in enumerate(participant.role_ids)
                ),
            )
        if SCHEMA_VERSION >= GROUP_TURN_QUEUE_SCHEMA_VERSION:
            await conn.execute(
                "UPDATE sessions SET selected_participant_ids_json = ? WHERE id = ?",
                (json.dumps([member.id for member in agent_members]), session_id),
            )
        return Session(
            id=session_id,
            agent=await self._resolve_agent(conn, agent_id),
            agent_id=agent_id,
            project_id=project_id,
            title=title_value,
            created_at=now,
            updated_at=now,
            participants=participants,
            selected_participant_ids=tuple(member.id for member in agent_members),
        )

    async def get_participant_state(self, session_id: str, participant_id: str) -> ParticipantState:
        async with self._connect() as conn:
            return await self._get_participant_state(conn, session_id, participant_id)

    @staticmethod
    async def _get_participant_state(
        conn: aiosqlite.Connection, session_id: str, participant_id: str
    ) -> ParticipantState:
        row = await (
            await conn.execute(
                """
                SELECT member.id AS member_id, state.*
                FROM sessions AS session
                LEFT JOIN session_participants AS member
                  ON member.session_id = session.id AND member.id = ?
                LEFT JOIN participant_state AS state
                  ON state.session_id = session.id AND state.participant_id = member.id
                WHERE session.id = ?
                """,
                (participant_id, session_id),
            )
        ).fetchone()
        if row is None:
            raise SessionNotFound(session_id)
        if row["member_id"] is None:
            raise ParticipantReferenceError(participant_id, session_id)
        return ParticipantState(
            compaction=SqliteSessionStore._row_checkpoint(row),
            usage=Usage(row["prompt_tokens"], row["completion_tokens"]),
            context_size_bytes=row["context_size_bytes"],
        )

    @staticmethod
    def _row_checkpoint(row) -> SessionCompaction | None:
        if all(
            row[column] is not None
            for column in (
                "compaction_summary",
                "compaction_boundary_id",
                "compaction_created_at",
            )
        ):
            return SessionCompaction(
                row["compaction_summary"],
                row["compaction_boundary_id"],
                row["compaction_created_at"],
            )
        return None

    async def enqueue_system_input(self, item: DeferredSystemInput) -> bool:
        async with self._agent_transaction() as conn:
            exists = await (
                await conn.execute("SELECT 1 FROM sessions WHERE id = ?", (item.session_id,))
            ).fetchone()
            if exists is None:
                raise SessionNotFound(item.session_id)
            result = await conn.execute(
                """INSERT OR IGNORE INTO deferred_system_inputs
                   (session_id, delivery_id, content, author_kind, author_id, received_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    item.session_id,
                    item.delivery_id,
                    item.content,
                    item.author.kind,
                    item.author.id,
                    item.received_at,
                ),
            )
            return result.rowcount == 1

    async def pending_system_inputs(self, session_id: str) -> tuple[DeferredSystemInput, ...]:
        async with self._connect() as conn:
            rows = await (
                await conn.execute(
                    """SELECT delivery_id, session_id, content, author_kind, author_id, received_at
                       FROM deferred_system_inputs WHERE session_id = ? AND delivered_at IS NULL
                       ORDER BY sequence""",
                    (session_id,),
                )
            ).fetchall()
        return tuple(
            DeferredSystemInput(
                row["delivery_id"],
                row["session_id"],
                row["content"],
                Author(row["author_kind"], row["author_id"]),
                row["received_at"],
            )
            for row in rows
        )

    async def mark_system_input_delivered(
        self, session_id: str, delivery_id: str, delivered_at: str
    ) -> bool:
        async with self._agent_transaction() as conn:
            result = await conn.execute(
                """UPDATE deferred_system_inputs SET delivered_at = ?
                   WHERE session_id = ? AND delivery_id = ? AND delivered_at IS NULL""",
                (delivered_at, session_id, delivery_id),
            )
            return result.rowcount == 1

    async def get(self, session_id: str) -> Session:
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            member_state = SCHEMA_VERSION >= TURN_PARTICIPANT_STATE_SCHEMA_VERSION
            compacted = not member_state and await self._has_column(
                conn, "sessions", "compaction_summary"
            )
            panel_columns = await self._has_column(conn, "sessions", "panel_open")
            columns = "id, title, created_at, updated_at, agent_ref, project_id"
            if SCHEMA_VERSION >= GROUP_TURN_QUEUE_SCHEMA_VERSION:
                columns += ", selected_participant_ids_json"
            if compacted:
                columns += ", compaction_summary, compaction_boundary_id, compaction_created_at"
            if panel_columns:
                columns += ", panel_open, panel_tab"
            cursor = await conn.execute(
                f"SELECT {columns} FROM sessions WHERE id = ?",
                (session_id,),
            )
            row = await cursor.fetchone()
            if row is None:
                raise SessionNotFound(session_id)
            agent_id = row["agent_ref"]
            agent = await self._resolve_agent(conn, agent_id)
            metadata = await self._message_metadata_columns(conn)
            cursor = await conn.execute(
                _message_history()
                + f"""
                SELECT id, seq, role, content_json, generation_json, tool_calls,
                       tool_call_id, created_at, author_json, {metadata},
                       messages.session_id AS source_session_id
                FROM visible_messages AS messages
                ORDER BY seq
                """,
                (session_id,),
            )
            message_rows = await cursor.fetchall()
            projection = await self._participant_projection(conn, session_id)
            messages = tuple(
                self._project_participant(row_to_message(row), row["source_session_id"], projection)
                for row in message_rows
            )
            compaction = self._row_checkpoint(row) if compacted else None
            panel = (
                SessionPanel(bool(row["panel_open"]), row["panel_tab"])
                if panel_columns
                else SessionPanel()
            )
            edge = None
            if SCHEMA_VERSION >= BRANCH_SCHEMA_VERSION:
                link = await conn.execute(
                    "SELECT parent_session_id, kind, message_position FROM session_lineage "
                    "WHERE session_id = ?",
                    (session_id,),
                )
                edge = await link.fetchone()
            participants = (await self._session_participants(conn, [session_id])).get(
                session_id, ()
            )
            selected_participant_ids = (
                tuple(json.loads(row["selected_participant_ids_json"]))
                if SCHEMA_VERSION >= GROUP_TURN_QUEUE_SCHEMA_VERSION
                else ()
            )
            if not selected_participant_ids:
                selected_participant_ids = tuple(
                    member.id for member in participants if member.kind == "agent"
                )
            pending_turns: tuple[Turn, ...] = ()
            cancelled_turns: tuple[Turn, ...] = ()
            turn_inputs: tuple[tuple[str, str], ...] = ()
            if SCHEMA_VERSION >= GROUP_TURN_QUEUE_SCHEMA_VERSION:
                turns_rows = await (
                    await conn.execute(
                        "SELECT id, input_message_id FROM turns WHERE session_id = ? "
                        "AND input_message_id IS NOT NULL ORDER BY started_at, id",
                        (session_id,),
                    )
                ).fetchall()
                turn_inputs = tuple((item["id"], item["input_message_id"]) for item in turns_rows)
                queue_rows = await (
                    await conn.execute(
                        """SELECT turns.*, queue.participant_id
                           FROM session_group_turn_queue AS queue
                           JOIN turns ON turns.id = queue.turn_id
                           WHERE queue.session_id = ? AND turns.status IN ('pending', 'cancelled')
                           ORDER BY queue.message_id, queue.position""",
                        (session_id,),
                    )
                ).fetchall()
                loaded_queue = tuple(
                    replace(self._row_to_turn(item), participant_id=item["participant_id"])
                    for item in queue_rows
                )
                pending_turns = tuple(item for item in loaded_queue if item.status == "pending")
                cancelled_turns = tuple(
                    item
                    for item in loaded_queue
                    if item.status == "cancelled" and item.started_at is None
                )
            if member_state:
                actor = next(member for member in participants if member.kind == "agent")
                compaction = (
                    await self._get_participant_state(conn, session_id, actor.id)
                ).compaction
            return Session(
                lineage=SessionLineage(*edge) if edge is not None else None,
                assignment=await self._assignment_for(conn, session_id)
                if SCHEMA_VERSION >= DELEGATION_SCHEMA_VERSION
                and edge
                and edge["kind"] == "delegation"
                else None,
                id=row["id"],
                agent=agent,
                agent_id=agent_id,
                project_id=row["project_id"],
                title=row["title"],
                messages=messages,
                created_at=row["created_at"],
                updated_at=row["updated_at"],
                compaction=compaction,
                panel=panel,
                participants=participants,
                selected_participant_ids=selected_participant_ids,
                pending_turns=pending_turns,
                cancelled_turns=cancelled_turns,
                turn_inputs=turn_inputs,
                scenario=await self._scenario_progress_for_session(conn, session_id),
            )

    async def create_tool_approval(self, approval: ToolApproval) -> None:
        async with self._agent_transaction() as conn:
            exists = await (
                await conn.execute("SELECT 1 FROM sessions WHERE id = ?", (approval.session_id,))
            ).fetchone()
            if exists is None:
                raise SessionNotFound(approval.session_id)
            await conn.execute(
                """INSERT INTO tool_approvals
                   (id, session_id, participant_id, tool_id, tool_name, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(session_id, participant_id, tool_id) DO NOTHING""",
                (
                    approval.id,
                    approval.session_id,
                    approval.participant_id,
                    approval.tool_id,
                    approval.tool_name,
                    approval.created_at,
                ),
            )

    async def find_tool_approval(
        self, session_id: str, participant_id: str, tool_id: str
    ) -> ToolApproval | None:
        async with self._connect() as conn:
            exists = await (
                await conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,))
            ).fetchone()
            if exists is None:
                raise SessionNotFound(session_id)
            row = await (
                await conn.execute(
                    """SELECT id, session_id, participant_id, tool_id, tool_name, created_at
                       FROM tool_approvals
                       WHERE session_id = ? AND participant_id = ? AND tool_id = ?""",
                    (session_id, participant_id, tool_id),
                )
            ).fetchone()
            return ToolApproval(**dict(row)) if row is not None else None

    async def list_tool_approvals(self, session_id: str) -> tuple[ToolApproval, ...]:
        async with self._connect() as conn:
            exists = await (
                await conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,))
            ).fetchone()
            if exists is None:
                raise SessionNotFound(session_id)
            rows = await (
                await conn.execute(
                    """SELECT id, session_id, participant_id, tool_id, tool_name, created_at
                       FROM tool_approvals WHERE session_id = ? ORDER BY created_at, id""",
                    (session_id,),
                )
            ).fetchall()
            return tuple(ToolApproval(**dict(row)) for row in rows)

    async def revoke_tool_approval(self, session_id: str, approval_id: str) -> bool:
        async with self._agent_transaction() as conn:
            exists = await (
                await conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,))
            ).fetchone()
            if exists is None:
                raise SessionNotFound(session_id)
            cursor = await conn.execute(
                "DELETE FROM tool_approvals WHERE session_id = ? AND id = ?",
                (session_id, approval_id),
            )
            return cursor.rowcount > 0

    async def revoke_tool_approvals_for_tool(
        self, session_id: str, participant_id: str, tool_id: str
    ) -> int:
        async with self._agent_transaction() as conn:
            exists = await (
                await conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,))
            ).fetchone()
            if exists is None:
                raise SessionNotFound(session_id)
            cursor = await conn.execute(
                """DELETE FROM tool_approvals
                   WHERE session_id = ? AND participant_id = ? AND tool_id = ?""",
                (session_id, participant_id, tool_id),
            )
            return cursor.rowcount

    @staticmethod
    def _tool_approval_request_from_row(row: aiosqlite.Row) -> ToolApprovalRequest:
        preview = None
        receipt = None
        outcome = None
        relation_preview = None
        relation_outcome = None
        relation_cycle: tuple[CardReference, ...] = ()
        if "preview_json" in row.keys() and row["preview_json"] is not None:
            data = json.loads(row["preview_json"])
            data["changes"] = tuple(
                BoardEditChange(
                    BoardEditField(change["field"]),
                    change["before"],
                    change["after"],
                    change["diff"],
                )
                for change in data["changes"]
            )
            preview = BoardEditPreview(**data)
            if row["edit_outcome"] is not None:
                outcome = BoardEditOutcome(row["edit_outcome"])
            if row["receipt_json"] is not None:
                receipt = BoardEditReceipt(
                    row["id"], row["tool_call_id"], read_card(json.loads(row["receipt_json"]))
                )
        if "relation_review_json" in row.keys() and row["relation_review_json"] is not None:
            relation_preview = read_relation_review(
                json.loads(row["relation_review_json"])
            ).preview()
            if row["relation_resolution_json"] is not None:
                relation_resolution = json.loads(row["relation_resolution_json"])
                relation_outcome = RelationOutcome(relation_resolution["outcome"])
                relation_cycle = tuple(
                    CardReference(**step) for step in relation_resolution.get("cycle", ())
                )
        return ToolApprovalRequest(
            id=row["id"],
            session_id=row["session_id"],
            turn_id=row["turn_id"],
            participant_id=row["participant_id"],
            tool_call_id=row["tool_call_id"],
            tool_id=row["tool_id"],
            tool_name=row["tool_name"],
            eligible_for_reuse=bool(row["eligible_for_reuse"]),
            status=ToolApprovalRequestStatus(row["status"]),
            decision=row["decision"],
            approval_id=row["approval_id"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            preview=preview,
            edit_outcome=outcome,
            edit_receipt=receipt,
            relation_preview=relation_preview,
            relation_outcome=relation_outcome,
            relation_cycle=relation_cycle,
            artifact_preview=read_artifact_preview(row["artifact_preview_json"])
            if "artifact_preview_json" in row.keys() and row["artifact_preview_json"]
            else None,
            artifact_outcome=BoardEditOutcome(row["artifact_outcome"])
            if "artifact_outcome" in row.keys() and row["artifact_outcome"]
            else None,
        )

    async def create_tool_approval_request(self, request: ToolApprovalRequest) -> None:
        if request.preview is not None:
            raise ValueError("board edit requests require reviewed admission")
        async with self._agent_transaction() as conn:
            await self._insert_tool_approval_request(conn, request)
            if request.artifact_preview is not None:
                await conn.execute(
                    "UPDATE tool_approval_requests SET artifact_preview_json = ? WHERE id = ?",
                    (encode_artifact_preview(request.artifact_preview), request.id),
                )

    @staticmethod
    async def _insert_tool_approval_request(
        conn: aiosqlite.Connection, request: ToolApprovalRequest
    ) -> None:
        turn = await (
            await conn.execute(
                "SELECT session_id, status FROM turns WHERE id = ?", (request.turn_id,)
            )
        ).fetchone()
        if turn is None or turn["session_id"] != request.session_id:
            raise SessionNotFound(request.session_id)
        if turn["status"] != "running":
            raise SessionConflict(request.session_id)
        await conn.execute(
            """INSERT INTO tool_approval_requests
               (id, session_id, turn_id, participant_id, tool_call_id, tool_id,
                tool_name, eligible_for_reuse, status, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)""",
            (
                request.id,
                request.session_id,
                request.turn_id,
                request.participant_id,
                request.tool_call_id,
                request.tool_id,
                request.tool_name,
                int(request.eligible_for_reuse),
                request.created_at,
                request.updated_at or request.created_at,
            ),
        )

    async def get_tool_approval_request(
        self, session_id: str, request_id: str
    ) -> ToolApprovalRequest | None:
        async with self._connect() as conn:
            exists = await (
                await conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,))
            ).fetchone()
            if exists is None:
                raise SessionNotFound(session_id)
            row = await (
                await conn.execute(
                    self._approval_select() + " WHERE request.session_id = ? AND request.id = ?",
                    (session_id, request_id),
                )
            ).fetchone()
            return self._tool_approval_request_from_row(row) if row is not None else None

    async def list_pending_tool_approval_requests(
        self, session_id: str
    ) -> tuple[ToolApprovalRequest, ...]:
        async with self._connect() as conn:
            exists = await (
                await conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,))
            ).fetchone()
            if exists is None:
                raise SessionNotFound(session_id)
            rows = await (
                await conn.execute(
                    self._approval_select()
                    + " WHERE request.session_id = ? AND request.status = 'pending'"
                    + " ORDER BY request.created_at, request.id",
                    (session_id,),
                )
            ).fetchall()
            return tuple(self._tool_approval_request_from_row(row) for row in rows)

    async def resolve_artifact_approval(
        self,
        session_id: str,
        request_id: str,
        user: Author,
        decision: str,
        preview_id: str | None,
        updated_at: str,
        *,
        current: bool,
    ) -> ToolApprovalRequest | None:
        async with self._agent_transaction() as conn:
            row = await (
                await conn.execute(
                    self._approval_select() + " WHERE request.session_id = ? AND request.id = ?",
                    (session_id, request_id),
                )
            ).fetchone()
            if row is None:
                return None
            request = self._tool_approval_request_from_row(row)
            preview = request.artifact_preview
            if preview is None or preview.reviewer != user:
                return None
            if not validate_artifact_decision(request, decision, preview_id):
                return request
            applied = False
            if decision == "allow_once" and current:
                try:
                    await self._require_enabled_board(
                        conn, preview.workspace_id, preview.link.project_id
                    )
                    await self._require_task_link_membership(
                        conn, session_id, preview.link.project_id
                    )
                    applied = await self._delete_board_input_artifact(
                        conn, preview.link, preview.card_revision
                    )
                except (LookupError, TaskChatProjectMismatch):
                    pass
            saved = settle_artifact_decision(request, decision, applied, updated_at)
            await conn.execute(
                """UPDATE tool_approval_requests
                   SET status = ?, decision = ?, updated_at = ?, artifact_outcome = ?
                   WHERE id = ?""",
                (saved.status, saved.decision, updated_at, saved.artifact_outcome, request_id),
            )
            return saved

    async def resolve_tool_approval_request(
        self,
        session_id: str,
        request_id: str,
        decision: str,
        updated_at: str,
        approval: ToolApproval | None = None,
    ) -> tuple[ToolApprovalRequest, bool] | None:
        async with self._agent_transaction() as conn:
            row = await (
                await conn.execute(
                    self._approval_select() + " WHERE request.session_id = ? AND request.id = ?",
                    (session_id, request_id),
                )
            ).fetchone()
            if row is None:
                exists = await (
                    await conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,))
                ).fetchone()
                if exists is None:
                    raise SessionNotFound(session_id)
                return None
            request = self._tool_approval_request_from_row(row)
            if any((request.preview, request.relation_preview, request.artifact_preview)):
                raise ValueError("board edit requests require an exact review decision")
            if request.status is not ToolApprovalRequestStatus.pending:
                if (
                    request.status is ToolApprovalRequestStatus.answered
                    and request.decision == decision
                ):
                    return request, False
                raise ToolApprovalDecisionConflict(request.status.value)
            if decision == "allow_in_session":
                if not request.eligible_for_reuse or approval is None:
                    raise ToolApprovalDecisionConflict("tool is not eligible for reusable approval")
                if (
                    approval.session_id != session_id
                    or approval.participant_id != request.participant_id
                    or approval.tool_id != request.tool_id
                ):
                    raise ToolApprovalDecisionConflict(
                        "approval does not match the pending request"
                    )
                await conn.execute(
                    """INSERT INTO tool_approvals
                       (id, session_id, participant_id, tool_id, tool_name, created_at)
                       VALUES (?, ?, ?, ?, ?, ?)
                       ON CONFLICT(session_id, participant_id, tool_id) DO NOTHING""",
                    (
                        approval.id,
                        approval.session_id,
                        approval.participant_id,
                        approval.tool_id,
                        approval.tool_name,
                        approval.created_at,
                    ),
                )
                existing = await (
                    await conn.execute(
                        """SELECT id FROM tool_approvals
                           WHERE session_id = ? AND participant_id = ? AND tool_id = ?""",
                        (session_id, request.participant_id, request.tool_id),
                    )
                ).fetchone()
                approval_id = existing["id"]
            else:
                approval_id = None
            await conn.execute(
                """UPDATE tool_approval_requests
                   SET status = 'answered', decision = ?, approval_id = ?, updated_at = ?
                   WHERE id = ? AND status = 'pending'""",
                (decision, approval_id, updated_at, request_id),
            )
            updated = await (
                await conn.execute(
                    "SELECT * FROM tool_approval_requests WHERE id = ?", (request_id,)
                )
            ).fetchone()
            return self._tool_approval_request_from_row(updated), True

    @staticmethod
    def _approval_select() -> str:
        if SCHEMA_VERSION >= BOARD_RELATIONS_SCHEMA_VERSION:
            return _BOARD_RELATION_APPROVAL_SELECT
        if SCHEMA_VERSION >= BOARD_EDIT_SCHEMA_VERSION:
            return _BOARD_APPROVAL_SELECT
        return "SELECT request.* FROM tool_approval_requests AS request"

    async def _board_card_with_revision(
        self, conn: aiosqlite.Connection, project_id: str, card_id: str
    ) -> tuple[BoardCard, int]:
        card_id = await self._canonical_board_card_id(conn, project_id, card_id)
        async with conn.execute(_BOARD_CARD_SELECT + " AND id = ?", (project_id, card_id)) as rows:
            row = await rows.fetchone()
        if row is None:
            raise BoardCardNotFound("card does not belong to the project board")
        card = self._row_to_board_card(row)
        (card,) = await self._project_board_work(conn, project_id, (card,))
        return card, int(row["revision"])

    async def get_board_card_revision(
        self, workspace_id: str, project_id: str, card_id: str
    ) -> tuple[BoardCard, int]:
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            await self._require_enabled_board(conn, workspace_id, project_id)
            return await self._board_card_with_revision(conn, project_id, card_id)

    async def _advance_board_card_revision(
        self, conn: aiosqlite.Connection, project_id: str, card_id: str
    ) -> None:
        if SCHEMA_VERSION < BOARD_EDIT_SCHEMA_VERSION:
            return
        cursor = await conn.execute(
            """UPDATE project_board_cards SET revision = revision + 1
               WHERE project_id = ? AND id = ? RETURNING revision""",
            (project_id, card_id),
        )
        row = await cursor.fetchone()
        assert row is not None
        await self._close_board_edit_requests(conn, project_id, card_id, row["revision"] - 1)

    async def _close_board_edit_requests(
        self,
        conn: aiosqlite.Connection,
        project_id: str,
        card_id: str | None = None,
        revision: int | None = None,
        *,
        updated_at: str | None = None,
    ) -> tuple[ToolApprovalRequest, ...]:
        scoped = "SELECT request_id FROM project_board_edit_requests WHERE project_id = ?"
        parameters: tuple[object, ...] = (project_id,)
        if card_id is not None:
            scoped += " AND card_id = ? AND revision = ? AND edit_outcome IS NULL"
            parameters += (card_id, revision)
        async with conn.execute(
            f"""UPDATE tool_approval_requests SET status = 'failed', updated_at = ?
                WHERE status = 'pending' AND id IN ({scoped}) RETURNING id""",
            (updated_at or self._clock.now().isoformat(), *parameters),
        ) as cursor:
            ids = tuple(row["id"] for row in await cursor.fetchall())
        if not ids:
            return ()
        # The scoped update above determines the exact set of affected reviews.
        placeholders = ", ".join("?" for _ in ids)
        if card_id is not None:
            await conn.execute(
                f"UPDATE project_board_edit_requests SET edit_outcome = 'stale'"
                f" WHERE request_id IN ({placeholders})",
                ids,
            )
        async with conn.execute(
            _BOARD_APPROVAL_SELECT + f" WHERE request.id IN ({placeholders})", ids
        ) as cursor:
            return tuple(
                self._tool_approval_request_from_row(row) for row in await cursor.fetchall()
            )

    async def create_board_edit_request(
        self,
        request: ToolApprovalRequest,
        workspace_id: str,
        intended_user: Author,
        preview: BoardEditPreview,
    ) -> None:
        if request.eligible_for_reuse:
            raise ValueError("board edit requests cannot be reused")
        async with self._agent_transaction() as conn:
            await self._require_enabled_board(conn, workspace_id, preview.project_id)
            async with conn.execute(
                "SELECT project_id FROM sessions WHERE id = ?", (request.session_id,)
            ) as rows:
                session = await rows.fetchone()
            if session is None or session["project_id"] != preview.project_id:
                raise SessionNotFound(request.session_id)
            card, revision = await self._board_card_with_revision(
                conn, preview.project_id, preview.card_id
            )
            preview.apply(card, revision)
            await self._insert_tool_approval_request(conn, request)
            await conn.execute(
                """INSERT INTO project_board_edit_requests (
                    request_id, workspace_id, project_id, card_id, revision, intended_user_kind,
                    intended_user_id, preview_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    request.id,
                    workspace_id,
                    preview.project_id,
                    preview.card_id,
                    revision,
                    intended_user.kind,
                    intended_user.id,
                    json.dumps(asdict(preview), ensure_ascii=False),
                ),
            )

    async def resolve_board_edit_request(
        self,
        session_id: str,
        request_id: str,
        user: Author,
        decision: str,
        preview_id: str | None,
        updated_at: str,
        allowed_types: Collection[BoardTaskType],
    ) -> BoardEditResolution | None:
        async with self._agent_transaction() as conn:
            async with conn.execute(
                _BOARD_APPROVAL_SELECT + " WHERE request.session_id = ? AND request.id = ?",
                (session_id, request_id),
            ) as rows:
                row = await rows.fetchone()
            if (
                row is None
                or row["preview_json"] is None
                or (row["intended_user_kind"], row["intended_user_id"]) != (user.kind, user.id)
            ):
                return None
            request = self._tool_approval_request_from_row(row)
            if request.status is not ToolApprovalRequestStatus.pending:
                if (
                    request.status is not ToolApprovalRequestStatus.answered
                    or request.decision != decision
                ):
                    raise ToolApprovalDecisionConflict(request.status.value)
                assert request.preview is not None and request.edit_outcome is not None
                validate_board_edit_decision(request.preview, decision, preview_id)
                return BoardEditResolution(
                    request, request.edit_outcome, request.edit_receipt, False
                )

            assert request.preview is not None
            validate_board_edit_decision(request.preview, decision, preview_id)
            resolution = await self._settle_board_edit_request(
                conn, request, row["workspace_id"], decision, updated_at, allowed_types
            )
            if resolution.outcome in (BoardEditOutcome.applied, BoardEditOutcome.denied):
                return resolution
        raise ToolApprovalDecisionConflict("review no longer actionable")

    async def _settle_board_edit_request(
        self,
        conn: aiosqlite.Connection,
        request: ToolApprovalRequest,
        workspace_id: str,
        decision: str,
        updated_at: str,
        allowed_types: Collection[BoardTaskType],
    ) -> BoardEditResolution:
        preview = request.preview
        assert preview is not None
        async with conn.execute(
            """SELECT 1 FROM turns JOIN sessions ON sessions.id = turns.session_id
               WHERE turns.id = ? AND turns.status = 'running' AND sessions.project_id = ?""",
            (request.turn_id, preview.project_id),
        ) as cursor:
            active = await cursor.fetchone()
        receipt = None
        try:
            if active is None:
                raise BoardUnavailable("session no longer has a running turn in the project")
            await self._require_enabled_board(conn, workspace_id, preview.project_id)
            outcome = BoardEditOutcome.denied
            if decision == "allow_once":
                card, revision = await self._board_card_with_revision(
                    conn, preview.project_id, preview.card_id
                )
                # Validate the original proposal without rewriting historical snapshots.
                approved = preview.apply(replace(card, id=preview.card_id), revision)
                updated = replace(approved, id=card.id)
                if updated.task_type != card.task_type and updated.task_type not in allowed_types:
                    raise BoardUnavailable("reviewed type is unavailable")
                result = await conn.execute(
                    """UPDATE project_board_cards
                       SET title = ?, description = ?, task_type = ?, revision = revision + 1
                       WHERE project_id = ? AND id = ? AND revision = ?""",
                    (
                        updated.title,
                        updated.description,
                        updated.task_type,
                        preview.project_id,
                        card.id,
                        revision,
                    ),
                )
                if result.rowcount != 1:
                    raise StaleBoardEdit("the reviewed card has changed")
                receipt = BoardEditReceipt(request.id, request.tool_call_id, updated)
                outcome = BoardEditOutcome.applied
        except StaleBoardEdit:
            outcome = BoardEditOutcome.stale
        except (ProjectNotFound, BoardUnavailable, BoardCardNotFound):
            outcome = BoardEditOutcome.failed
        status = (
            ToolApprovalRequestStatus.answered
            if outcome in (BoardEditOutcome.applied, BoardEditOutcome.denied)
            else ToolApprovalRequestStatus.failed
        )
        saved_decision = decision if status is ToolApprovalRequestStatus.answered else None
        await conn.execute(
            """UPDATE tool_approval_requests SET status = ?, decision = ?, updated_at = ?
               WHERE id = ?""",
            (status, saved_decision, updated_at, request.id),
        )
        await conn.execute(
            """UPDATE project_board_edit_requests SET edit_outcome = ?, receipt_json = ?
               WHERE request_id = ?""",
            (
                outcome if outcome is not BoardEditOutcome.failed else None,
                json.dumps(asdict(receipt.card), ensure_ascii=False)
                if receipt is not None
                else None,
                request.id,
            ),
        )
        invalidated = ()
        if receipt is not None:
            await self._record_board_event(conn, preview.project_id)
            invalidated = await self._close_board_edit_requests(
                conn, preview.project_id, receipt.card.id, preview.revision, updated_at=updated_at
            )
        saved = replace(
            request,
            status=status,
            decision=saved_decision,
            updated_at=updated_at,
            edit_outcome=outcome,
            edit_receipt=receipt,
        )
        return BoardEditResolution(saved, outcome, receipt, True, invalidated)

    async def list_board_edit_reviews(
        self, session_id: str, limit: int, cursor: str | None
    ) -> Page[BoardEditReview]:
        if not 1 <= limit <= 200:
            raise ValueError("review page limit must be between 1 and 200")
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            query = (
                _BOARD_APPROVAL_SELECT + " WHERE request.session_id = ?"
                " AND edit.request_id IS NOT NULL AND request.status <> 'pending'"
            )
            parameters: tuple[object, ...] = (session_id,)
            if cursor is not None:
                async with conn.execute(
                    query + " AND request.id = ?", (session_id, cursor)
                ) as rows:
                    anchor = await rows.fetchone()
                if anchor is None:
                    raise ValueError("invalid board edit review cursor")
                query += " AND (request.updated_at, request.id) < (?, ?)"
                parameters += (anchor["updated_at"], anchor["id"])
            query += " ORDER BY request.updated_at DESC, request.id DESC LIMIT ?"
            async with conn.execute(query, (*parameters, limit + 1)) as rows:
                records = await rows.fetchall()
        reviews = []
        for row in records[:limit]:
            item = self._tool_approval_request_from_row(row)
            outcome = item.board_edit_outcome
            assert item.preview is not None and item.updated_at is not None and outcome is not None
            reviews.append(
                BoardEditReview(
                    item.id,
                    item.turn_id,
                    item.participant_id,
                    item.tool_call_id,
                    item.preview,
                    item.updated_at,
                    outcome,
                )
            )
        return Page(tuple(reviews), reviews[-1].request_id if len(records) > limit else None)

    async def close_tool_approval_requests(
        self, turn_id: str, status: ToolApprovalRequestStatus, updated_at: str
    ) -> int:
        if status not in (ToolApprovalRequestStatus.cancelled, ToolApprovalRequestStatus.failed):
            raise ValueError("turn close status must be cancelled or failed")
        async with self._agent_transaction() as conn:
            cursor = await conn.execute(
                """UPDATE tool_approval_requests SET status = ?, updated_at = ?
                   WHERE turn_id = ? AND status = 'pending'""",
                (status.value, updated_at, turn_id),
            )
            return cursor.rowcount

    async def expire_interrupted_tool_approval_requests(self, updated_at: str) -> int:
        async with self._agent_transaction() as conn:
            cursor = await conn.execute(
                """UPDATE tool_approval_requests
                   SET status = 'expired', updated_at = ?
                   WHERE status = 'pending'
                     AND turn_id IN (SELECT id FROM turns WHERE status = 'running')""",
                (updated_at,),
            )
            return cursor.rowcount

    @staticmethod
    async def _session_participants(
        conn: aiosqlite.Connection, session_ids: Sequence[str]
    ) -> dict[str, tuple[SessionParticipant, ...]]:
        """Read fixed memberships and ordered role selections for a page."""
        if not session_ids or SCHEMA_VERSION < SESSION_PARTICIPANTS_SCHEMA_VERSION:
            return {}
        placeholders = ", ".join("?" for _ in session_ids)
        role_labels = (
            "participant.role_labels_json"
            if SCHEMA_VERSION >= GROUP_MENTIONS_SCHEMA_VERSION
            else "NULL AS role_labels_json"
        )
        rows = await (
            await conn.execute(
                f"""
                SELECT participant.session_id, participant.id, participant.kind,
                       participant.agent_id, participant.display_name, role.role_id,
                       {role_labels}
                FROM session_participants AS participant
                LEFT JOIN session_participant_roles AS role
                  ON role.session_id = participant.session_id
                 AND role.participant_id = participant.id
                WHERE participant.session_id IN ({placeholders})
                ORDER BY participant.session_id, participant.position, role.position
                """,
                tuple(session_ids),
            )
        ).fetchall()
        grouped: dict[str, dict[str, dict]] = {}
        for row in rows:
            members = grouped.setdefault(row["session_id"], {})
            entry = members.setdefault(
                row["id"],
                {
                    "kind": row["kind"],
                    "agent_id": row["agent_id"],
                    "display_name": row["display_name"],
                    "roles": [],
                    "role_labels": (
                        tuple(json.loads(row["role_labels_json"]))
                        if row["role_labels_json"]
                        else ()
                    ),
                },
            )
            if row["role_id"] is not None:
                entry["roles"].append(row["role_id"])
        return {
            session_id: tuple(
                SessionParticipant(
                    id=participant_id,
                    kind=entry["kind"],
                    agent_id=entry["agent_id"],
                    role_ids=tuple(entry["roles"]),
                    display_name=entry["display_name"],
                    role_labels=entry["role_labels"],
                )
                for participant_id, entry in members.items()
            )
            for session_id, members in grouped.items()
        }

    async def _participant_projection(
        self, conn: aiosqlite.Connection, session_id: str
    ) -> tuple[dict[tuple[str, str], str], frozenset[tuple[str, str]]]:
        """Map inherited membership references into the reading branch.

        A source participant resolves to the local participant of the same
        kind and, for agents, the same agent identity. Source rows stay
        untouched; references without a local counterpart project to nothing.
        """
        if SCHEMA_VERSION < SESSION_PARTICIPANTS_SCHEMA_VERSION:
            return {}, frozenset()
        rows = await (await conn.execute(_BRANCH_PARTICIPANTS, (session_id,))).fetchall()

        def key(row) -> tuple[str, str | None]:
            return row["kind"], row["agent_id"] if row["kind"] == "agent" else None

        # Only inherited messages need translation. Multiple local memberships
        # can share an agent, so matching by agent would merge their histories.
        local = {key(row): row["id"] for row in rows if row["session_id"] == session_id}
        projection = {}
        peer_memberships = set()
        for row in rows:
            source = (row["session_id"], row["id"])
            if row["session_id"] == session_id:
                projection[source] = row["id"]
            elif key(row) in local:
                projection[source] = local[key(row)]
                # A branch carries the source's primary member. Public replay
                # also maps same-agent peers, which cannot establish ownership
                # of a private load for that primary member.
                if row["kind"] == "agent" and row["position"] != 1:
                    peer_memberships.add(source)
        return projection, frozenset(peer_memberships)

    @staticmethod
    def _project_participant(
        message: Message,
        source_session_id: str,
        attribution: tuple[dict[tuple[str, str], str], frozenset[tuple[str, str]]],
    ) -> Message:
        """Replace a source membership reference with its local projection."""
        participant_id = getattr(message, "participant_id", None)
        projection, peer_memberships = attribution

        def project(value: str | None) -> str | None:
            return projection.get((source_session_id, value)) if value is not None else None

        projected = project(participant_id)
        calls = None
        if isinstance(message, AssistantMessage) and message.tool_calls:
            calls = tuple(
                replace(call, participant_id=project(call.participant_id))
                if call.participant_id != project(call.participant_id)
                else call
                for call in message.tool_calls
            )
        peer_result = (
            isinstance(message, ToolMessage)
            and (source_session_id, participant_id) in peer_memberships
        )
        if projected == participant_id and calls is None and not peer_result:
            return message
        changes: dict = {"participant_id": projected}
        if peer_result:
            changes["skill_load_owner_verified"] = False
        if calls is not None:
            changes["tool_calls"] = calls
        if hasattr(message, "allow_unknown"):
            changes["allow_unknown"] = True
        return replace(message, **changes)

    @staticmethod
    async def _assignment_for(
        conn: aiosqlite.Connection, child_session_id: str
    ) -> DelegatedAssignment | None:
        if SCHEMA_VERSION < DELEGATION_SCHEMA_VERSION:
            return None
        row = await (
            await conn.execute(
                """
                SELECT id, child_session_id, parent_session_id, executor_id, depth,
                       status, result, reason
                FROM delegated_assignments WHERE child_session_id = ?
                """,
                (child_session_id,),
            )
        ).fetchone()
        return DelegatedAssignment.from_record(dict(row)) if row is not None else None

    async def assignment_for_session(self, session_id: str) -> DelegatedAssignment | None:
        async with self._connect() as conn:
            return await self._assignment_for(conn, session_id)

    @staticmethod
    async def _history_position(conn: aiosqlite.Connection, session_id: str) -> int:
        if SCHEMA_VERSION < BRANCH_SCHEMA_VERSION:
            row = await (
                await conn.execute(
                    "SELECT COALESCE(MAX(seq), 0) FROM messages WHERE session_id = ?", (session_id,)
                )
            ).fetchone()
            return int(row[0])
        row = await (
            await conn.execute(
                """
            SELECT COALESCE((SELECT MAX(seq) FROM messages WHERE session_id = ?),
                (SELECT message_position FROM session_lineage WHERE session_id = ?), 0)
            """,
                (session_id, session_id),
            )
        ).fetchone()
        return int(row[0])

    async def _branch_source(self, conn: aiosqlite.Connection, source_id: str):
        source = await (
            await conn.execute(
                """
            SELECT s.*, t.id AS active_id, t.backend_id AS active_backend,
                   c.request_id AS pending_id
            FROM sessions AS s
            LEFT JOIN turns AS t ON t.session_id = s.id AND t.status = 'running'
            LEFT JOIN user_input_checkpoints AS c ON c.turn_id = t.id AND c.phase = 'pending'
            WHERE s.id = ?
            """,
                (source_id,),
            )
        ).fetchone()
        if source is None:
            raise SessionNotFound(source_id)
        if SCHEMA_VERSION >= TURN_PARTICIPANT_STATE_SCHEMA_VERSION:
            _, checkpoint = await self._agent_checkpoint(conn, source_id)
        else:
            checkpoint = self._row_checkpoint(source)
        position = await self._history_position(conn, source_id)
        event = await (
            await conn.execute(
                """
            SELECT MAX(COALESCE((SELECT MAX(sequence) FROM command_session_events
                                  WHERE session_id = ?), 0),
                       COALESCE((SELECT MAX(sequence) FROM change_plan_events
                                  WHERE session_id = ?), 0),
                       COALESCE((SELECT MAX(sequence) FROM command_invocations
                                  WHERE session_id = ?), 0)),
                   (SELECT MAX(sequence) FROM command_events WHERE session_id = ?)
            """,
                (source_id, source_id, source_id, source_id),
            )
        ).fetchone()
        boundary = self._branch_hash(
            (
                source_id,
                position,
                tuple(event),
                source["active_id"],
                source["pending_id"],
                checkpoint.boundary_message_id if checkpoint else None,
                source["updated_at"],
            )
        )
        return source, position, boundary, checkpoint

    @staticmethod
    def _branch_hash(value: object) -> str:
        return hashlib.sha256(
            json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()

    async def branch_boundary(self, source_id: str) -> str:
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            _, _, boundary, _ = await self._branch_source(conn, source_id)
            return boundary

    async def admit_branch(
        self,
        source_id: str,
        actor: Author,
        payload: Mapping[str, Any],
        *,
        workspace_id: str | None,
        backend_ids: frozenset[str],
    ) -> Turn:
        operation_id = payload["operation_id"]
        payload_hash = self._branch_hash(dict(payload))
        actor_scope = (source_id, actor.kind, actor.id, operation_id)
        async with self._agent_transaction() as conn:
            source, position, boundary, checkpoint_at_boundary = await self._branch_source(
                conn, source_id
            )
            if source["project_id"] is not None:
                if workspace_id is None:
                    raise SessionNotFound(source_id)
                await self._require_project(conn, source["project_id"], workspace_id=workspace_id)
            if await self._assignment_for(conn, source_id) is not None:
                raise SessionBranchError("delegated_session_read_only", 409)
            receipt = await (
                await conn.execute(
                    """
                SELECT turn_id, payload_hash FROM session_branch_receipts
                WHERE source_id = ? AND actor_kind = ? AND actor_id = ? AND operation_id = ?
                """,
                    actor_scope,
                )
            ).fetchone()
            if receipt is not None:
                if receipt["payload_hash"] != payload_hash:
                    raise SessionBranchError("session_branch_operation_conflict", 409)
                row = await (
                    await conn.execute(
                        "SELECT * FROM turns WHERE id = ?",
                        (receipt["turn_id"],),
                    )
                ).fetchone()
                return self._row_to_turn(row)

            checkpoint = None
            if payload["kind"] == "answer":
                row = await (
                    await conn.execute(
                        f"SELECT {_USER_INPUT_COLUMNS} FROM user_input_checkpoints "
                        "WHERE session_id = ? AND turn_id = ? AND request_id = ?",
                        (source_id, payload["turn_id"], payload["request_id"]),
                    )
                ).fetchone()
                if row is not None:
                    checkpoint = _row_to_user_input(row)
                    if actor != checkpoint.actor:
                        raise SessionBranchError("user_input_not_found", 404)
                else:
                    resolution = await (
                        await conn.execute(
                            """
                            SELECT actor_kind, actor_id FROM user_input_resolutions
                            WHERE session_id = ? AND turn_id = ? AND request_id = ?
                            """,
                            (source_id, payload["turn_id"], payload["request_id"]),
                        )
                    ).fetchone()
                    if resolution is None or (resolution[0], resolution[1]) != (
                        actor.kind,
                        actor.id,
                    ):
                        raise SessionBranchError("user_input_not_found", 404)
                    raise SessionBranchError("session_branch_stale", 409)
            elif source["active_id"] is not None:
                raise SessionBranchError("session_busy", 409)
            if payload["expected_boundary"] != boundary:
                raise SessionBranchError("session_branch_stale", 409)
            if await self._compaction_reserved(conn, source_id):
                raise SessionBranchError("session_busy", 409)
            if payload["kind"] == "answer" and (
                checkpoint is None
                or checkpoint.phase is not UserInputPhase.pending
                or checkpoint.turn_id != source["active_id"]
                or checkpoint.history_position != position
            ):
                raise SessionBranchError("session_branch_stale", 409)

            agent_id = source["agent_ref"]
            agent = await self._resolve_agent(conn, agent_id)
            if agent is None:
                raise SessionBranchError("agent_not_found", 404)
            backend_id = source["active_backend"] if checkpoint else agent.backend_id
            if backend_id not in backend_ids:
                raise SessionBranchError("backend_not_found", 404)
            session = await self._insert_session(
                conn, agent_id, source["title"], source["project_id"]
            )
            await conn.execute(
                """
                INSERT INTO session_lineage VALUES (?, ?, 'branch', ?,
                    (SELECT value FROM session_event_sequence),
                    (SELECT COALESCE(MAX(sequence), 0) FROM command_invocations),
                    (SELECT COALESCE(MAX(sequence), 0) FROM command_events))
                """,
                (session.id, source_id, position),
            )
            await conn.execute(
                "UPDATE sessions SET memory_save_seq = ? WHERE id = ?", (position, session.id)
            )
            if checkpoint_at_boundary is not None and session.agent_participant is not None:
                if SCHEMA_VERSION >= TURN_PARTICIPANT_STATE_SCHEMA_VERSION:
                    await self._write_checkpoint(
                        conn, session.id, session.agent_participant.id, checkpoint_at_boundary
                    )
                else:
                    await conn.execute(
                        "UPDATE sessions SET compaction_summary = ?, compaction_boundary_id = ?, "
                        "compaction_created_at = ? WHERE id = ?",
                        (
                            checkpoint_at_boundary.summary,
                            checkpoint_at_boundary.boundary_message_id,
                            checkpoint_at_boundary.created_at,
                            session.id,
                        ),
                    )
            message_id = self._ids.new_id()
            turn = Turn(
                self._ids.new_id(),
                session.id,
                "running",
                backend_id=backend_id,
                input_message_id=message_id if checkpoint is None else None,
                started_at=session.created_at,
                execution=(
                    TurnExecution(
                        session.agent_participant.id,
                        model=agent.model if agent.backend_id == backend_id else None,
                        role_ids=(agent.role.id,) if agent.role is not None else (),
                    )
                    if session.agent_participant is not None
                    else None
                ),
            )
            await self._insert_turn(conn, turn)
            if checkpoint is None:
                message = UserMessage(
                    id=message_id,
                    content=(TextPart(payload["text"]),),
                    author=actor,
                    participant_id=(
                        session.user_participant.id
                        if actor.kind == HUMAN_KIND and session.user_participant is not None
                        else None
                    ),
                    turn_id=turn.id,
                )
                await conn.execute("INSERT INTO session_branch_dispatch VALUES (?)", (turn.id,))
            else:
                message = await self._copy_branch_answer(
                    conn, checkpoint, turn, message_id, payload["answer"]
                )
            await self._append_messages(conn, session.id, [message], position)
            await conn.execute(
                "INSERT INTO session_branch_receipts VALUES (?, ?, ?, ?, ?, ?, ?)",
                (*actor_scope, payload_hash, session.id, turn.id),
            )
            return turn

    async def _copy_branch_answer(
        self,
        conn: aiosqlite.Connection,
        source: UserInputCheckpoint,
        turn: Turn,
        message_id: str,
        payload: dict[str, Any],
    ) -> ToolMessage:
        answer = parse_user_input_submission(
            source.request, {"request_id": source.request_id, "answers": payload["answers"]}
        )
        request = replace(source.request, id=self._ids.new_id())
        answer = replace(answer, request_id=request.id)
        now = self._clock.now().isoformat()
        continuation = source.continuation
        if continuation is not None and SCHEMA_VERSION >= TURN_PARTICIPANT_STATE_SCHEMA_VERSION:
            continuation = {
                key: value
                for key, value in continuation.items()
                if key not in {"role_values", "session_skill_grants"}
            }
        await conn.execute(
            f"INSERT INTO user_input_checkpoints ({_USER_INPUT_COLUMNS}) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                turn.id,
                turn.session_id,
                request.id,
                source.call_id,
                UserInputPhase.ready.value,
                _request_to_json(request),
                _answer_to_json(answer),
                source.actor.kind,
                source.actor.id,
                source.history_position,
                json.dumps(continuation, ensure_ascii=False) if continuation is not None else None,
                now,
                now,
            ),
        )
        await conn.execute(
            "INSERT INTO user_input_resolutions "
            "(session_id, request_id, turn_id, actor_kind, actor_id, outcome, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                turn.session_id,
                request.id,
                turn.id,
                source.actor.kind,
                source.actor.id,
                UserInputOutcome.answered.value,
                now,
            ),
        )
        return ToolMessage(
            id=message_id,
            content=(TextPart(render_user_input_answer(request, answer)),),
            tool_call_id=source.call_id,
            author=builtin_tool_author("ask_user"),
            turn_id=turn.id,
            participant_id=(
                await self._session_participant_id(conn, turn.session_id, "agent")
                if SCHEMA_VERSION >= SESSION_PARTICIPANTS_SCHEMA_VERSION
                else None
            ),
        )

    async def branch_dispatches(self) -> tuple[Turn, ...]:
        async with self._connect() as conn:
            rows = await (
                await conn.execute(
                    "SELECT t.* FROM session_branch_dispatch AS d "
                    "JOIN turns AS t ON t.id = d.turn_id "
                    "WHERE t.status = 'running' ORDER BY t.started_at, t.id"
                )
            ).fetchall()
            return tuple(self._row_to_turn(row) for row in rows)

    async def claim_branch_dispatch(self, turn_id: str) -> bool:
        async with self._agent_transaction() as conn:
            result = await conn.execute(
                "DELETE FROM session_branch_dispatch WHERE turn_id = ?", (turn_id,)
            )
            return result.rowcount == 1

    async def admit_delegation(
        self,
        parent_turn: Turn,
        launcher_id: str,
        call_id: str,
        executor_id: str,
        task: str,
        *,
        workspace_id: str | None,
        backend_ids: frozenset[str],
        captured_settings: DelegationSettings | None = None,
    ) -> tuple[DelegatedAssignment, Turn | None]:
        fingerprint = self._branch_hash([executor_id, task])
        async with self._agent_transaction() as conn:
            receipt = await (
                await conn.execute(
                    """
                    SELECT launch_hash, assignment_json, first_turn_id
                    FROM delegation_launch_receipts WHERE launch_turn_id = ? AND launch_call_id = ?
                    """,
                    (parent_turn.id, call_id),
                )
            ).fetchone()
            if receipt is not None:
                if receipt["launch_hash"] != fingerprint:
                    raise ToolArgumentError(
                        "delegation invocation already used with different arguments"
                    )
                assignment = DelegatedAssignment.from_record(json.loads(receipt["assignment_json"]))
                turn = await (
                    await conn.execute(
                        "SELECT * FROM turns WHERE id = ?", (receipt["first_turn_id"],)
                    )
                ).fetchone()
                return assignment, self._row_to_turn(turn) if turn is not None else None

            parent = await (
                await conn.execute(
                    """
                    SELECT s.project_id, s.agent_ref, a.depth, a.depth_ceiling, a.status
                    FROM sessions AS s JOIN turns AS t ON t.session_id = s.id
                    LEFT JOIN delegated_assignments AS a ON a.child_session_id = s.id
                    WHERE s.id = ? AND t.id = ? AND t.status = 'running'
                    """,
                    (parent_turn.session_id, parent_turn.id),
                )
            ).fetchone()
            if (
                parent is None
                or parent["agent_ref"] != launcher_id
                or parent["status"] not in (None, "active")
            ):
                raise ToolArgumentError("the launching turn or assignment is no longer active")
            try:
                launcher = await self._require_agent(conn, launcher_id)
                executor = await self._require_agent(conn, executor_id)
                if parent["project_id"] is not None:
                    if workspace_id is None:
                        raise ProjectNotFound(parent["project_id"])
                    await self._require_project(
                        conn, parent["project_id"], workspace_id=workspace_id
                    )
            except (AgentNotFound, ProjectNotFound):
                raise ToolArgumentError("the requested executor is unavailable") from None
            settings = captured_settings or launcher.delegation
            if (
                launcher.archived
                or executor.archived
                or not launcher.is_eligible_in_workspace(workspace_id)
                or not executor.is_eligible_in_workspace(workspace_id)
                or executor.backend_id not in backend_ids
                or executor_id not in {item.id for item in settings.executors}
            ):
                raise ToolArgumentError("the requested executor is unavailable")
            depth = (parent["depth"] or 0) + 1
            inherited_ceiling = parent["depth_ceiling"] or _SQLITE_MAX_INTEGER
            ceiling = min(settings.max_depth, inherited_ceiling)
            if depth > ceiling:
                raise ToolArgumentError(f"delegation depth {depth} exceeds the limit of {ceiling}")
            count = (
                await (
                    await conn.execute(
                        "SELECT COUNT(*) FROM delegated_assignments "
                        "WHERE parent_session_id = ? AND status = 'active'",
                        (parent_turn.session_id,),
                    )
                ).fetchone()
            )[0]
            if count >= settings.max_active:
                raise ToolArgumentError(
                    f"{count} active assignments, limit {settings.max_active}. Wait for a result."
                )

            child = await self._insert_session(
                conn, executor_id, f"Assignment for {executor.name}", parent["project_id"]
            )
            await conn.execute(
                "INSERT INTO session_lineage VALUES (?, ?, 'delegation', 0, 0, 0, 0)",
                (child.id, parent_turn.session_id),
            )
            assignment = DelegatedAssignment(
                self._ids.new_id(), parent_turn.session_id, child.id, executor_id, depth
            )
            message = UserMessage(
                id=self._ids.new_id(),
                content=(TextPart(task),),
                author=agent_author(launcher_id),
                delegation=assignment,
            )
            turn = Turn(
                self._ids.new_id(),
                child.id,
                "running",
                backend_id=executor.backend_id,
                input_message_id=message.id,
                started_at=child.created_at,
                execution=(
                    TurnExecution(
                        child.agent_participant.id,
                        model=child.agent.model if child.agent is not None else None,
                        role_ids=(child.agent.role.id,) if child.agent and child.agent.role else (),
                    )
                    if child.agent_participant is not None
                    else None
                ),
            )
            await self._insert_turn(conn, turn)
            await self._append_messages(conn, child.id, [replace(message, turn_id=turn.id)], 0)
            await conn.execute(
                """
                INSERT INTO delegated_assignments
                (id, child_session_id, parent_session_id, executor_id, depth, depth_ceiling, status)
                VALUES (?, ?, ?, ?, ?, ?, 'active')
                """,
                (assignment.id, child.id, parent_turn.session_id, executor_id, depth, ceiling),
            )
            await conn.execute(
                "INSERT INTO delegation_launch_receipts VALUES (?, ?, ?, ?, ?)",
                (
                    parent_turn.id,
                    call_id,
                    fingerprint,
                    turn.id,
                    json.dumps(asdict(assignment), ensure_ascii=False),
                ),
            )
            await conn.execute("INSERT INTO delegation_turn_dispatch VALUES (?)", (turn.id,))
            return assignment, turn

    async def claim_delegation_dispatch(self, turn_id: str) -> bool:
        async with self._agent_transaction() as conn:
            claimed = await conn.execute(
                "DELETE FROM delegation_turn_dispatch WHERE turn_id = ?", (turn_id,)
            )
            return claimed.rowcount == 1

    async def delegation_dispatches(self) -> tuple[Turn, ...]:
        async with self._connect() as conn:
            rows = await (
                await conn.execute(
                    """
                    SELECT t.* FROM delegation_turn_dispatch AS d
                    JOIN turns AS t ON t.id = d.turn_id
                    WHERE t.status = 'running' ORDER BY t.started_at, t.id
                    """
                )
            ).fetchall()
            return tuple(self._row_to_turn(row) for row in rows)

    async def has_outstanding_delegation(self, session_id: str) -> bool:
        async with self._connect() as conn:
            row = await (
                await conn.execute(
                    """
                    SELECT EXISTS(SELECT 1 FROM delegated_assignments
                        WHERE parent_session_id = ? AND status = 'active')
                    OR EXISTS(SELECT 1 FROM delegation_results
                        WHERE parent_session_id = ? AND delivered_at IS NULL)
                    """,
                    (session_id, session_id),
                )
            ).fetchone()
            return bool(row[0])

    @staticmethod
    async def _next_delegation_result(
        conn: aiosqlite.Connection, session_id: str
    ) -> AssignmentOutcome | None:
        row = await (
            await conn.execute(
                """
                SELECT sequence, outcome_json FROM delegation_results
                WHERE parent_session_id = ? AND delivered_at IS NULL
                ORDER BY sequence LIMIT 1
                """,
                (session_id,),
            )
        ).fetchone()
        if row is None:
            return None
        return AssignmentOutcome(
            DelegatedAssignment.from_record(json.loads(row["outcome_json"])), row["sequence"]
        )

    async def pending_delegation_parents(self) -> tuple[str, ...]:
        async with self._connect() as conn:
            rows = await (
                await conn.execute(
                    "SELECT parent_session_id FROM delegation_results WHERE delivered_at IS NULL "
                    "GROUP BY parent_session_id ORDER BY MIN(sequence)"
                )
            ).fetchall()
            return tuple(row["parent_session_id"] for row in rows)

    async def admit_delegation_result(
        self, session_id: str, *, backend_ids: frozenset[str]
    ) -> Turn | None:
        async with self._agent_transaction() as conn:
            envelope = await self._next_delegation_result(conn, session_id)
            if envelope is None:
                return None
            row = await (
                await conn.execute(
                    """
                    SELECT s.agent_ref, worker.status, EXISTS (
                        SELECT 1 FROM turns WHERE session_id = s.id AND status = 'running'
                    ) AS busy
                    FROM sessions AS s
                    LEFT JOIN delegated_assignments AS worker ON worker.child_session_id = s.id
                    WHERE s.id = ?
                    """,
                    (session_id,),
                )
            ).fetchone()
            if row is None or row["busy"] or await self._compaction_reserved(conn, session_id):
                return None
            transcript_only = row["status"] not in (None, "active")
            agent = None if transcript_only else await self._resolve_agent(conn, row["agent_ref"])
            if not transcript_only and (agent is None or agent.backend_id not in backend_ids):
                return None
            outcome = envelope.assignment
            message = UserMessage(
                id=self._ids.new_id(),
                content=(
                    TextPart(
                        f"Assignment {outcome.id} ({outcome.child_session_id}) "
                        f"{outcome.status.value}.\n"
                        f"{outcome.result or outcome.reason}"
                    ),
                ),
                author=agent_author(outcome.executor_id),
                delegation=outcome,
            )
            now = self._clock.now().isoformat()
            await conn.execute(
                "UPDATE delegation_results SET delivered_at = ? WHERE sequence = ?",
                (now, envelope.sequence),
            )
            if agent is None:
                await self._append_messages(conn, session_id, [message], None)
                return None
            turn = Turn(
                self._ids.new_id(),
                session_id,
                "running",
                backend_id=agent.backend_id,
                input_message_id=message.id,
                started_at=now,
                execution=(
                    TurnExecution(
                        member_id,
                        model=agent.model,
                        role_ids=(agent.role.id,) if agent.role is not None else (),
                    )
                    if (member_id := await self._session_participant_id(conn, session_id, "agent"))
                    is not None
                    else None
                ),
            )
            await self._insert_turn(conn, turn)
            await self._append_messages(conn, session_id, [replace(message, turn_id=turn.id)], None)
            await conn.execute("INSERT INTO delegation_turn_dispatch VALUES (?)", (turn.id,))
            return turn

    async def _terminalize_assignment(
        self, conn: aiosqlite.Connection, session_id: str, disposition: AssignmentDisposition
    ) -> DelegatedAssignment | None:
        assignment = await self._assignment_for(conn, session_id)
        if (
            assignment is None
            or assignment.status is not AssignmentStatus.active
            or disposition.status is None
        ):
            return assignment
        outcome = replace(
            assignment,
            status=disposition.status,
            result=disposition.result,
            reason=disposition.reason,
        )
        await conn.execute(
            "UPDATE delegated_assignments SET status = ?, result = ?, reason = ? WHERE id = ?",
            (outcome.status.value, outcome.result, outcome.reason, outcome.id),
        )
        await conn.execute(
            """
            INSERT INTO delegation_results (parent_session_id, assignment_id, outcome_json)
            VALUES (?, ?, ?)
            """,
            (
                outcome.parent_session_id,
                outcome.id,
                json.dumps(asdict(outcome), ensure_ascii=False),
            ),
        )
        return outcome

    async def stop_delegation(
        self, session_id: str
    ) -> tuple[DelegatedAssignment | None, Turn | None]:
        async with self._agent_transaction() as conn:
            outcome = await self._terminalize_assignment(
                conn,
                session_id,
                AssignmentDisposition(AssignmentStatus.cancelled, reason="Stopped by a user."),
            )
            if outcome is None or outcome.status is not AssignmentStatus.cancelled:
                return outcome, None
            row = await (
                await conn.execute(
                    """
                    UPDATE turns SET status = 'cancelled', finished_at = ?
                    WHERE session_id = ? AND status = 'running' RETURNING *
                    """,
                    (self._clock.now().isoformat(), session_id),
                )
            ).fetchone()
            if row is None:
                return outcome, None
            await conn.execute(
                "DELETE FROM delegation_turn_dispatch WHERE turn_id = ?", (row["id"],)
            )
            return outcome, self._row_to_turn(row)

    async def _resolve_agent(self, conn: aiosqlite.Connection, agent_id: str) -> AgentConfig | None:
        try:
            agent = await self._require_agent(conn, agent_id)
        except AgentNotFound:
            return None
        marker = await conn.execute(
            "SELECT inline_predecessor FROM agents WHERE id = ?", (agent_id,)
        )
        metadata = await marker.fetchone()
        unresolved_marker = f"__legacy_unresolved__:{agent_id}"
        if metadata is not None and metadata["inline_predecessor"] == unresolved_marker:
            return None
        cursor = await conn.execute(
            _SKILL_SELECT + " JOIN agent_skill_attachments AS link ON link.skill_id = s.id "
            "WHERE link.agent_id = ? GROUP BY s.id ORDER BY MIN(link.position)",
            (agent.id,),
        )
        skills = tuple(SqliteSessionStore._skill_from_row(row) for row in await cursor.fetchall())
        return agent.snapshot(skills=skills)

    async def record_completion_diagnostic(
        self,
        session_id: str,
        turn_id: str,
        step: int,
        *,
        empty_text: int,
        empty_reasoning: int,
        usage: Usage | None,
    ) -> None:
        # The transcript keeps original usage. Diagnostic counts fit SQLite integers.
        counts = (
            empty_text,
            empty_reasoning,
            usage.prompt_tokens if usage else None,
            usage.completion_tokens if usage else None,
        )
        bounded = tuple(min(n, _SQLITE_MAX_INTEGER) if n is not None else None for n in counts)
        try:
            async with self._agent_transaction() as conn:
                await conn.execute(
                    """
                    INSERT INTO completion_diagnostics VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT (session_id, turn_id, step) DO UPDATE SET
                        empty_text = excluded.empty_text,
                        empty_reasoning = excluded.empty_reasoning,
                        prompt_tokens = excluded.prompt_tokens,
                        completion_tokens = excluded.completion_tokens
                    """,
                    (session_id, turn_id, step, *bounded),
                )
        except (OSError, sqlite3.Error) as exc:
            raise StorageError("could not save completion diagnostics") from exc

    async def append(
        self,
        session_id: str,
        messages: Sequence[Message],
        expected_count: int | None = None,
    ) -> Sequence[Message]:
        async with self._agent_transaction() as conn:
            return await self._append_messages(conn, session_id, messages, expected_count)

    async def record_tool_call_approval(
        self, session_id: str, call_id: str, approval_id: str
    ) -> bool:
        async with self._agent_transaction() as conn:
            rows = await (
                await conn.execute(
                    "SELECT seq, tool_calls FROM messages "
                    "WHERE session_id = ? AND role = 'assistant'",
                    (session_id,),
                )
            ).fetchall()
            matches: list[tuple[int, tuple[ToolCall, ...]]] = []
            for row in rows:
                calls = _tool_calls_from_json(row["tool_calls"])
                if any(call.id == call_id for call in calls):
                    matches.append((row["seq"], calls))
            if len(matches) != 1:
                return False
            seq, calls = matches[0]
            updated = tuple(
                replace(call, approval_id=approval_id) if call.id == call_id else call
                for call in calls
            )
            await conn.execute(
                "UPDATE messages SET tool_calls = ? WHERE session_id = ? AND seq = ?",
                (_tool_calls_to_json(updated), session_id, seq),
            )
            return True

    async def append_model_step(
        self,
        session_id: str,
        turn_id: str,
        step: int,
        message: AssistantMessage,
        *,
        expected_count: int,
        context_size_bytes: int,
    ) -> AssistantMessage:
        participant_id = message.participant_id or ""
        async with self._agent_transaction() as conn:
            state = await self._get_participant_state(conn, session_id, participant_id)
            cursor = await conn.execute(
                """
                INSERT INTO participant_model_steps (session_id, participant_id, turn_id, step)
                VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING
                """,
                (session_id, participant_id, turn_id, step),
            )
            if cursor.rowcount == 0:
                position = await self._history_position(conn, session_id)
                raise SessionConflict(session_id, expected_count, position)
            state = state.with_model_step(
                message.generation.usage if message.generation else None, context_size_bytes
            )
            (stored,) = await self._append_messages(conn, session_id, (message,), expected_count)
            await conn.execute(
                """
                INSERT INTO participant_state (
                    session_id, participant_id, prompt_tokens, completion_tokens, context_size_bytes
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(session_id, participant_id) DO UPDATE SET
                    prompt_tokens = excluded.prompt_tokens,
                    completion_tokens = excluded.completion_tokens,
                    context_size_bytes = excluded.context_size_bytes
                """,
                (
                    session_id,
                    participant_id,
                    state.usage.prompt_tokens,
                    state.usage.completion_tokens,
                    state.context_size_bytes,
                ),
            )
        return cast(AssistantMessage, stored)

    async def _append_messages(
        self,
        conn: aiosqlite.Connection,
        session_id: str,
        messages: Sequence[Message],
        expected_count: int | None,
    ) -> Sequence[Message]:
        current_count = await self._history_position(conn, session_id)
        if expected_count is not None and current_count != expected_count:
            raise SessionConflict(session_id, expected_count, current_count)
        # Verify the session exists.
        cursor = await conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,))
        if await cursor.fetchone() is None:
            raise SessionNotFound(session_id)
        if await self._compaction_reserved(conn, session_id):
            raise SessionConflict(session_id, current_count, current_count)
        attributed = SCHEMA_VERSION >= SESSION_PARTICIPANTS_SCHEMA_VERSION
        if attributed:
            await self._require_known_participants(conn, session_id, messages)
        if SCHEMA_VERSION >= TURN_PARTICIPANT_STATE_SCHEMA_VERSION:
            turn_ids = {
                message.turn_id for message in messages if getattr(message, "turn_id", None)
            }
            for turn_id in turn_ids:
                cursor = await conn.execute(
                    "SELECT 1 FROM turns WHERE id = ? AND (session_id != ? OR status != 'running')",
                    (turn_id, session_id),
                )
                if await cursor.fetchone() is not None:
                    raise SessionConflict(session_id, current_count, current_count)
        now = self._clock.now().isoformat()
        next_seq = current_count
        stored: list[Message] = []
        for index, message in enumerate(messages, start=1):
            if isinstance(message, SystemMessage):
                raise ValueError("system messages cannot be stored in sessions")
            seq = next_seq + index
            columns = (
                "session_id, seq, id, role, content_json, tool_calls, "
                "tool_call_id, created_at, generation_json, author_json"
            )
            values: tuple = (
                session_id,
                seq,
                message.id,
                message.role,
                parts_to_json(message),
                _tool_calls_to_json(
                    message.tool_calls if isinstance(message, AssistantMessage) else ()
                ),
                message.tool_call_id if message.role == "tool" else None,
                message.created_at or now,
                generation_to_json(message),
                author_to_json(message.author),
            )
            if attributed:
                columns += ", participant_id"
                values += (getattr(message, "participant_id", None),)
            if SCHEMA_VERSION >= TURN_PARTICIPANT_STATE_SCHEMA_VERSION:
                columns += ", turn_id"
                values += (message.turn_id,)
            if SCHEMA_VERSION >= GROUP_MENTIONS_SCHEMA_VERSION:
                columns += (
                    ", addressed_participant_ids_json, mentions_applied, needs_user_attention"
                )
                values += (
                    json.dumps(message.addressed_participant_ids, ensure_ascii=False)
                    if isinstance(message, UserMessage)
                    and message.addressed_participant_ids is not None
                    else None,
                    int(message.mentions_applied)
                    if isinstance(message, UserMessage) and message.mentions_applied is not None
                    else None,
                    int(message.needs_user_attention)
                    if isinstance(message, AssistantMessage)
                    and message.needs_user_attention is not None
                    else None,
                )
            if SCHEMA_VERSION >= LOADED_SKILL_SCHEMA_VERSION and isinstance(message, ToolMessage):
                columns += ", loaded_skill_id"
                values += (message.loaded_skill_id,)
            placeholders = ", ".join("?" for _ in values)
            await conn.execute(f"INSERT INTO messages ({columns}) VALUES ({placeholders})", values)
            if isinstance(message, UserMessage) and message.delegation is not None:
                await conn.execute(
                    "UPDATE messages SET delegation_json = ? WHERE session_id = ? AND seq = ?",
                    (json.dumps(asdict(message.delegation), ensure_ascii=False), session_id, seq),
                )
            stored.append(stored_message(message, now))
        await conn.execute("UPDATE sessions SET updated_at = ? WHERE id = ?", (now, session_id))
        return stored

    @staticmethod
    async def _session_participant_id(
        conn: aiosqlite.Connection, session_id: str, kind: str
    ) -> str | None:
        row = await (
            await conn.execute(
                "SELECT id FROM session_participants WHERE session_id = ? AND kind = ?",
                (session_id, kind),
            )
        ).fetchone()
        return row["id"] if row is not None else None

    async def _require_known_participants(
        self, conn: aiosqlite.Connection, session_id: str, messages: Sequence[Message]
    ) -> None:
        """Reject the whole write when a contribution names a foreign member."""
        referenced: set[str] = set()
        for message in messages:
            participant_id = getattr(message, "participant_id", None)
            if participant_id is not None:
                referenced.add(participant_id)
            if isinstance(message, AssistantMessage):
                referenced.update(
                    call.participant_id
                    for call in message.tool_calls
                    if call.participant_id is not None
                )
        if not referenced:
            return
        placeholders = ", ".join("?" for _ in referenced)
        rows = await (
            await conn.execute(
                f"SELECT id FROM session_participants "
                f"WHERE session_id = ? AND id IN ({placeholders})",
                (session_id, *sorted(referenced)),
            )
        ).fetchall()
        missing = referenced - {row["id"] for row in rows}
        if missing:
            raise ParticipantReferenceError(sorted(missing)[0], session_id)

    async def _compaction_reserved(self, conn: aiosqlite.Connection, session_id: str) -> bool:
        if await self._running_compaction(conn, session_id):
            return True
        if not await self._has_table(conn, "compaction_reservations"):
            return False
        result = await conn.execute(
            "SELECT 1 FROM compaction_reservations WHERE session_id = ?", (session_id,)
        )
        return await result.fetchone() is not None

    async def _running_compaction(
        self, conn: aiosqlite.Connection, session_id: str, *, except_id: str = ""
    ) -> bool:
        if not await self._has_table(conn, "command_invocations"):
            return False
        result = await conn.execute(
            """
            SELECT 1 FROM command_invocations
            WHERE session_id = ? AND name = 'compact' AND status = 'running' AND id <> ?
            """,
            (session_id, except_id),
        )
        return await result.fetchone() is not None

    async def claim_memory_save_activity(
        self, session_id: str, through_message_id: str, *, limit: int
    ) -> MemorySaveActivity | None:
        if limit < 1:
            raise ValueError("memory save activity limit must be positive")
        async with self._connect() as conn:
            await conn.execute("BEGIN IMMEDIATE")
            try:
                cursor = await conn.execute(
                    """
                    SELECT m.seq, s.memory_save_seq
                    FROM messages AS m JOIN sessions AS s ON m.session_id = s.id
                    WHERE s.id = ? AND m.id = ?
                    LIMIT 2
                    """,
                    (session_id, through_message_id),
                )
                boundaries = await cursor.fetchall()
                if len(boundaries) != 1:
                    return None
                boundary, previous = boundaries[0]
                if boundary <= previous:
                    return None
                participant = (
                    ", participant_id"
                    if SCHEMA_VERSION >= SESSION_PARTICIPANTS_SCHEMA_VERSION
                    else ""
                )
                cursor = await conn.execute(
                    f"""
                    SELECT id, seq, role, content_json, generation_json, tool_calls,
                           tool_call_id, created_at, author_json{participant}
                    FROM messages
                    WHERE session_id = ? AND seq > ? AND seq <= ? AND role IN ('user', 'assistant')
                    ORDER BY seq DESC LIMIT ?
                    """,
                    (session_id, previous, boundary, limit + 1),
                )
                rows = await cursor.fetchall()
                selected = list(reversed(rows[:limit]))
                messages = tuple(row_to_message(row) for row in selected)
                positions = tuple(int(row["seq"]) - 1 for row in selected)
                await conn.execute(
                    "UPDATE sessions SET memory_save_seq = ? WHERE id = ?", (boundary, session_id)
                )
                await conn.commit()
                return MemorySaveActivity(messages, len(rows) > limit, positions)
            finally:
                if conn.in_transaction:
                    await conn.rollback()

    async def list_messages(
        self,
        session_id: str,
        limit: int,
        cursor: str | None = None,
        *,
        visible_only: bool = False,
    ) -> Page[Message]:
        async with self._connect() as conn:
            # Verify the session exists.
            check = await conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,))
            if await check.fetchone() is None:
                raise SessionNotFound(session_id)
            params: list = [session_id]
            metadata = await self._message_metadata_columns(conn)
            sql = _message_history() + (
                "SELECT id, seq, role, content_json, generation_json, tool_calls, "
                f"tool_call_id, created_at, author_json, {metadata}, "
                "messages.session_id AS source_session_id "
                "FROM visible_messages AS messages WHERE 1 = 1"
            )
            if visible_only:
                sql += " AND " + _MESSAGE_IS_VISIBLE
            if cursor is not None:
                sql += " AND seq > ?"
                params.append(int(cursor))
            sql += " ORDER BY seq LIMIT ?"
            params.append(limit + 1)
            cur = await conn.execute(sql, params)
            rows = await cur.fetchall()
            projection = await self._participant_projection(conn, session_id)
        messages = tuple(
            self._project_participant(row_to_message(row), row["source_session_id"], projection)
            for row in rows[:limit]
        )
        next_cursor: str | None = None
        if len(rows) > limit and rows:
            next_cursor = str(rows[limit - 1]["seq"])
        return Page(items=messages, cursor=next_cursor)

    async def _message_metadata_columns(self, conn: aiosqlite.Connection) -> str:
        command = (
            _COMMAND_PROVENANCE
            if await self._has_table(conn, "command_invocations")
            else "NULL AS command_json"
        )
        columns = (
            f"{command}, participant_id"
            if SCHEMA_VERSION >= SESSION_PARTICIPANTS_SCHEMA_VERSION
            else command
        )
        if SCHEMA_VERSION >= DELEGATION_SCHEMA_VERSION:
            columns += ", delegation_json"
        if SCHEMA_VERSION >= TURN_PARTICIPANT_STATE_SCHEMA_VERSION:
            columns += ", turn_id"
        if SCHEMA_VERSION >= GROUP_MENTIONS_SCHEMA_VERSION:
            columns += ", addressed_participant_ids_json, mentions_applied, needs_user_attention"
        if SCHEMA_VERSION >= LOADED_SKILL_SCHEMA_VERSION:
            columns += ", loaded_skill_id"
        return columns

    async def begin_command_invocation(self, invocation: CommandInvocation, owner: str) -> None:
        async with self._agent_transaction() as conn:
            session_id = invocation.session_id
            if (
                await (
                    await conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,))
                ).fetchone()
                is None
            ):
                raise SessionNotFound(session_id)
            if invocation.name == "compact":
                active = await conn.execute(
                    """
                    SELECT id FROM turns WHERE session_id = ? AND status = 'running'
                    UNION ALL SELECT turn_id FROM user_input_checkpoints WHERE session_id = ?
                    LIMIT 1
                    """,
                    (session_id, session_id),
                )
                row = await active.fetchone()
                if row is not None:
                    raise SessionBusy(session_id, row[0])
                if await self._compaction_reserved(conn, session_id):
                    raise SessionBusy(session_id)
            await self._insert_command_invocation(conn, invocation, owner)

    async def _insert_command_invocation(
        self,
        conn: aiosqlite.Connection,
        invocation: CommandInvocation,
        owner: str | None,
        *,
        display: CommandDisplay | None = None,
    ) -> None:
        attributed = SCHEMA_VERSION >= SESSION_PARTICIPANTS_SCHEMA_VERSION
        participant_id = invocation.participant_id
        if attributed and participant_id is None and invocation.user_message_id is not None:
            row = await (
                await conn.execute(
                    "SELECT participant_id FROM messages WHERE session_id = ? AND id = ?",
                    (invocation.session_id, invocation.user_message_id),
                )
            ).fetchone()
            if row is not None:
                participant_id = row["participant_id"]
        columns = (
            "id, session_id, name, source, created_at, turn_id, user_message_id, "
            "status, owner, display_json"
        )
        values: tuple = (
            invocation.id,
            invocation.session_id,
            invocation.name,
            invocation.source,
            invocation.created_at,
            invocation.turn_id,
            invocation.user_message_id,
            invocation.status,
            owner,
            json.dumps(asdict(display), ensure_ascii=False) if display else None,
        )
        if attributed:
            columns += ", participant_id"
            values += (participant_id,)
        placeholders = ", ".join("?" for _ in values)
        await conn.execute(
            f"INSERT INTO command_invocations ({columns}) VALUES ({placeholders})", values
        )
        await self._record_command_session_event(
            conn, invocation.id, invocation.session_id, "command.invoked", invocation.created_at
        )

    async def _record_command_session_event(
        self,
        conn: aiosqlite.Connection,
        invocation_id: str,
        session_id: str,
        event_type: str,
        recorded_at: str,
    ) -> None:
        await conn.execute(
            """
            INSERT INTO command_session_events
                (sequence, invocation_id, session_id, type, recorded_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                await self._next_session_event(conn),
                invocation_id,
                session_id,
                event_type,
                _sortable_timestamp(recorded_at),
            ),
        )

    async def complete_command_invocation(
        self, event: CommandEvent, owner: str, *, finished_at: str
    ) -> bool:
        async with self._agent_transaction() as conn:
            return await self._complete_command_invocation(conn, event, owner, finished_at)

    async def _complete_command_invocation(
        self, conn: aiosqlite.Connection, event: CommandEvent, owner: str, finished_at: str
    ) -> bool:
        status = command_status(event.result)
        result_json = json.dumps(asdict(event.result), allow_nan=False, ensure_ascii=False)
        updated = await conn.execute(
            """
            UPDATE command_invocations SET status = ?, result_json = ?, owner = NULL
            WHERE id = ? AND session_id = ? AND name = ? AND owner = ? AND status = 'running'
            """,
            (status, result_json, event.id, event.session_id, event.name, owner),
        )
        if updated.rowcount != 1:
            return False
        if event.name == "compact":
            await conn.execute(
                "DELETE FROM compaction_reservations WHERE session_id = ? AND token = ?",
                (event.session_id, event.id),
            )
        await conn.execute(
            """
            INSERT INTO command_events (id, session_id, name, created_at, result_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (event.id, event.session_id, event.name, event.created_at, result_json),
        )
        await self._record_command_session_event(
            conn,
            event.id,
            event.session_id,
            "command.completed" if status == "done" else "command.failed",
            finished_at,
        )
        return True

    async def running_command_invocations(self) -> tuple[tuple[CommandInvocation, str], ...]:
        async with self._connect() as conn:
            cursor = await conn.execute(
                "SELECT * FROM command_invocations WHERE status = 'running' AND owner IS NOT NULL"
            )
            return tuple(
                (self._command_invocation(row), row["owner"]) for row in await cursor.fetchall()
            )

    @staticmethod
    def _command_invocation(row: aiosqlite.Row) -> CommandInvocation:
        return CommandInvocation(
            row["id"],
            row["session_id"],
            row["name"],
            row["source"],
            row["created_at"],
            row["turn_id"],
            row["user_message_id"],
            row["status"],
            CommandResult(**json.loads(row["result_json"]))
            if row["result_json"] is not None
            else None,
            row["participant_id"] if "participant_id" in row.keys() else None,
        )

    async def list_command_invocations(
        self, session_id: str, limit: int, cursor: str | None = None
    ) -> Page[CommandInvocation]:
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            check = await conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,))
            if await check.fetchone() is None:
                raise SessionNotFound(session_id)
            result = await conn.execute(
                _BRANCH_COMMAND_HISTORY
                + """
                SELECT i.*, ancestry.events AS inherited_through,
                       (SELECT MAX(e.sequence) FROM command_session_events e
                        WHERE e.invocation_id = i.id AND e.type != 'command.invoked') AS completed
                FROM command_ancestry AS ancestry
                JOIN command_invocations AS i ON i.session_id = ancestry.id
                WHERE i.sequence > ?
                  AND (ancestry.invocations IS NULL OR i.sequence <= ancestry.invocations)
                ORDER BY i.sequence LIMIT ?
                """,
                (session_id, int(cursor) if cursor is not None else 0, limit + 1),
            )
            rows = await result.fetchall()
            items = []
            for row in rows[:limit]:
                invocation = self._command_invocation(row)
                if (
                    row["inherited_through"] is not None
                    and row["completed"] is not None
                    and row["completed"] > row["inherited_through"]
                ):
                    invocation = replace(invocation, result=None, status="running")
                items.append(invocation)
            return Page(
                tuple(items),
                str(rows[limit - 1]["sequence"]) if len(rows) > limit else None,
            )

    async def latest_session_feed_event(self, session_id: str, reviewer_id: str) -> int:
        async with self._connect() as conn:
            result = await conn.execute(
                _BRANCH_COMMAND_HISTORY
                + f"SELECT COALESCE(MAX(sequence), 0) FROM ({_SESSION_FEED})",
                (session_id, reviewer_id, session_id, session_id),
            )
            return int((await result.fetchone())[0])

    async def list_session_feed_events(
        self,
        session_id: str,
        reviewer_id: str,
        *,
        after: int,
        retained_since: datetime | None = None,
        limit: int = 200,
    ) -> tuple[SessionFeedEvent, ...] | None:
        if after < 0 or not 1 <= limit <= 200:
            raise ValueError("invalid session event position or limit")
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            scope = (session_id, reviewer_id, session_id, session_id)
            if retained_since is not None:
                anchor = await conn.execute(
                    _BRANCH_COMMAND_HISTORY
                    + f"SELECT 1 FROM ({_SESSION_FEED}) WHERE sequence = ? AND recorded_at >= ?",
                    (*scope, after, _sortable_timestamp(retained_since.isoformat())),
                )
                if await anchor.fetchone() is None:
                    return None
            result = await conn.execute(
                _BRANCH_COMMAND_HISTORY
                + f"""
                SELECT feed.*, plan.turn_id AS plan_turn_id,
                    (plan.review_json IS NOT NULL) AS configuration_plan, invocation.*
                FROM ({_SESSION_FEED}) AS feed
                LEFT JOIN change_plans AS plan ON plan.id = feed.plan_id
                LEFT JOIN command_invocations AS invocation ON invocation.id = feed.invocation_id
                WHERE feed.sequence > ? ORDER BY feed.sequence LIMIT ?
                """,
                (*scope, after, limit),
            )
            events: list[SessionFeedEvent] = []
            for row in await result.fetchall():
                if row["plan_id"] is not None:
                    events.append(
                        ChangePlanEvent(
                            row["sequence"],
                            row["plan_id"],
                            row["origin_session_id"],
                            row["plan_turn_id"],
                            ChangePlanStatus(row["plan_status"]),
                            bool(row["configuration_plan"]),
                            row["event_participant_id"],
                        )
                    )
                    continue
                if row["board_project_id"] is not None:
                    events.append(
                        BoardSessionEvent(row["sequence"], session_id, row["board_project_id"])
                    )
                    continue
                if row["openspec_project_id"] is not None:
                    events.append(
                        OpenSpecSessionEvent(
                            row["sequence"], session_id, row["openspec_project_id"]
                        )
                    )
                    continue
                invocation = self._command_invocation(row)
                if row["type"] == "command.invoked" and invocation.status is not None:
                    invocation = replace(invocation, status="running", result=None)
                events.append(CommandSessionEvent(row["sequence"], row["type"], invocation))
            return tuple(events)

    async def append_command_event(self, event: CommandEvent) -> None:
        async with self._connect() as conn:
            inserted = await conn.execute(
                """
                INSERT INTO command_events (id, session_id, name, created_at, result_json)
                SELECT ?, id, ?, ?, ? FROM sessions WHERE id = ?
                """,
                (
                    event.id,
                    event.name,
                    event.created_at,
                    json.dumps(asdict(event.result), allow_nan=False, ensure_ascii=False),
                    event.session_id,
                ),
            )
            if inserted.rowcount == 0:
                raise SessionNotFound(event.session_id)
            await conn.commit()

    async def list_command_events(
        self, session_id: str, limit: int, cursor: str | None = None
    ) -> Page[CommandEvent]:
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            check = await conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,))
            if await check.fetchone() is None:
                raise SessionNotFound(session_id)
            result = await conn.execute(
                _BRANCH_COMMAND_HISTORY
                + """
                SELECT e.id, e.sequence, e.session_id, e.name, e.created_at, e.result_json
                FROM command_ancestry AS ancestry
                JOIN command_events AS e ON e.session_id = ancestry.id
                WHERE e.sequence > ?
                  AND (ancestry.results IS NULL OR e.sequence <= ancestry.results)
                ORDER BY e.sequence LIMIT ?
                """,
                (session_id, int(cursor) if cursor is not None else 0, limit + 1),
            )
            rows = await result.fetchall()
        items = tuple(
            CommandEvent(
                row["id"],
                row["session_id"],
                row["name"],
                row["created_at"],
                CommandResult(**json.loads(row["result_json"])),
            )
            for row in rows[:limit]
        )
        return Page(
            items=items, cursor=str(rows[limit - 1]["sequence"]) if len(rows) > limit else None
        )

    # -- Compaction --------------------------------------------------------

    async def _agent_checkpoint(
        self, conn: aiosqlite.Connection, session_id: str
    ) -> tuple[str, SessionCompaction | None]:
        member_id = await self._session_participant_id(conn, session_id, "agent")
        if member_id is None:
            present = await conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,))
            if await present.fetchone() is None:
                raise SessionNotFound(session_id)
            raise StorageError("compaction requires an agent membership")
        state = await self._get_participant_state(conn, session_id, member_id)
        return member_id, state.compaction

    @staticmethod
    async def _write_checkpoint(
        conn: aiosqlite.Connection,
        session_id: str,
        participant_id: str,
        checkpoint: SessionCompaction,
    ) -> None:
        await conn.execute(
            """
            INSERT INTO participant_state (
                session_id, participant_id, compaction_summary, compaction_boundary_id,
                compaction_created_at
            ) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(session_id, participant_id) DO UPDATE SET
                compaction_summary = excluded.compaction_summary,
                compaction_boundary_id = excluded.compaction_boundary_id,
                compaction_created_at = excluded.compaction_created_at
            """,
            (
                session_id,
                participant_id,
                checkpoint.summary,
                checkpoint.boundary_message_id,
                checkpoint.created_at,
            ),
        )

    async def compaction_reserved(self, session_id: str) -> bool:
        async with self._connect() as conn:
            return await self._compaction_reserved(conn, session_id)

    async def clear_compaction_reservations(self) -> None:
        """Release reservations left by a process that did not shut down."""
        async with self._connect() as conn:
            if await self._has_table(conn, "compaction_reservations"):
                if await self._has_table(conn, "command_invocations"):
                    await conn.execute(
                        """
                        DELETE FROM compaction_reservations WHERE NOT EXISTS (
                            SELECT 1 FROM command_invocations
                            WHERE id = token AND status = 'running'
                        )
                        """
                    )
                else:
                    await conn.execute("DELETE FROM compaction_reservations")
                await conn.commit()

    async def claim_compaction(
        self,
        session_id: str,
        *,
        token: str,
        boundary_message_id: str,
        expected_message_count: int,
        previous_boundary_id: str | None,
        claimed_at: str,
        stale_before: str,
    ) -> bool:
        async with self._connect() as conn:
            await conn.execute("BEGIN IMMEDIATE")
            try:
                _, checkpoint = await self._agent_checkpoint(conn, session_id)
                if await self._running_compaction(conn, session_id, except_id=token):
                    return False
                if (checkpoint.boundary_message_id if checkpoint else None) != previous_boundary_id:
                    return False
                if (await self._history_position(conn, session_id)) != expected_message_count:
                    return False
                cursor = await conn.execute(
                    _message_history() + "SELECT 1 FROM visible_messages WHERE id = ?",
                    (session_id, boundary_message_id),
                )
                if await cursor.fetchone() is None:
                    return False
                cursor = await conn.execute(
                    "SELECT 1 FROM turns WHERE session_id = ? AND status = 'running' LIMIT 1",
                    (session_id,),
                )
                if await cursor.fetchone() is not None:
                    return False
                cursor = await conn.execute(
                    "SELECT 1 FROM user_input_checkpoints WHERE session_id = ? LIMIT 1",
                    (session_id,),
                )
                if await cursor.fetchone() is not None:
                    return False
                cursor = await conn.execute(
                    "SELECT claimed_at FROM compaction_reservations WHERE session_id = ?",
                    (session_id,),
                )
                existing = await cursor.fetchone()
                if existing is not None and float(existing["claimed_at"]) > float(stale_before):
                    return False
                await conn.execute(
                    """
                    INSERT INTO compaction_reservations
                        (session_id, token, boundary_message_id, expected_message_count,
                         previous_boundary_id, claimed_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(session_id) DO UPDATE SET
                        token = excluded.token,
                        boundary_message_id = excluded.boundary_message_id,
                        expected_message_count = excluded.expected_message_count,
                        previous_boundary_id = excluded.previous_boundary_id,
                        claimed_at = excluded.claimed_at
                    """,
                    (
                        session_id,
                        token,
                        boundary_message_id,
                        expected_message_count,
                        previous_boundary_id,
                        claimed_at,
                    ),
                )
                await conn.commit()
                return True
            finally:
                if conn.in_transaction:
                    await conn.rollback()

    async def release_compaction(self, session_id: str, token: str) -> None:
        async with self._connect() as conn:
            await conn.execute(
                "DELETE FROM compaction_reservations WHERE session_id = ? AND token = ?",
                (session_id, token),
            )
            await conn.commit()

    async def publish_compaction(
        self,
        session_id: str,
        *,
        token: str,
        summary: str,
        boundary_message_id: str,
        event: CommandEvent,
        published_at: str,
    ) -> bool:
        async with self._connect() as conn:
            await conn.execute("BEGIN IMMEDIATE")
            try:
                cursor = await conn.execute(
                    """
                    SELECT boundary_message_id, expected_message_count, previous_boundary_id
                    FROM compaction_reservations
                    WHERE session_id = ? AND token = ?
                    """,
                    (session_id, token),
                )
                reservation = await cursor.fetchone()
                if reservation is None:
                    return False
                if reservation["boundary_message_id"] != boundary_message_id:
                    return False
                member_id, checkpoint = await self._agent_checkpoint(conn, session_id)
                if (checkpoint.boundary_message_id if checkpoint else None) != reservation[
                    "previous_boundary_id"
                ]:
                    return False
                if (await self._history_position(conn, session_id)) != int(
                    reservation["expected_message_count"]
                ):
                    return False
                cursor = await conn.execute(
                    _message_history() + "SELECT 1 FROM visible_messages WHERE id = ?",
                    (session_id, boundary_message_id),
                )
                if await cursor.fetchone() is None:
                    return False
                cursor = await conn.execute(
                    "SELECT 1 FROM turns WHERE session_id = ? AND status = 'running' LIMIT 1",
                    (session_id,),
                )
                if await cursor.fetchone() is not None:
                    return False
                await self._write_checkpoint(
                    conn,
                    session_id,
                    member_id,
                    SessionCompaction(summary, boundary_message_id, published_at),
                )
                await conn.execute(
                    "DELETE FROM compaction_reservations WHERE session_id = ? AND token = ?",
                    (session_id, token),
                )
                owner_row = None
                if await self._has_table(conn, "command_invocations"):
                    owner_cursor = await conn.execute(
                        """
                        SELECT owner FROM command_invocations
                        WHERE id = ? AND session_id = ? AND status = 'running'
                        """,
                        (event.id, session_id),
                    )
                    owner_row = await owner_cursor.fetchone()
                if owner_row is not None:
                    if token != event.id or not await self._complete_command_invocation(
                        conn, event, owner_row["owner"], published_at
                    ):
                        return False
                    await conn.commit()
                    return True
                await conn.execute(
                    """
                    INSERT INTO command_events (id, session_id, name, created_at, result_json)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        event.id,
                        session_id,
                        event.name,
                        event.created_at,
                        json.dumps(asdict(event.result), allow_nan=False, ensure_ascii=False),
                    ),
                )
                await conn.commit()
                return True
            finally:
                if conn.in_transaction:
                    await conn.rollback()

    # -- TurnStore ---------------------------------------------------------

    def _cli_turn_owner_path(self, turn_id: str) -> Path:
        identity = hashlib.sha256(turn_id.encode()).hexdigest()
        return self._path.with_name(f".{self._path.name}.turn-{identity}")

    @contextmanager
    def hold_cli_turn(self, turn_id: str) -> Iterator[None]:
        """Hold a local process reservation across admission and finalization."""
        path = self._cli_turn_owner_path(turn_id)
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            try:
                path.unlink(missing_ok=True)
            finally:
                os.close(fd)

    def _cli_turn_is_live(self, turn_id: str) -> bool:
        path = self._cli_turn_owner_path(turn_id)
        try:
            fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW)
        except FileNotFoundError:
            return False
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            path.unlink(missing_ok=True)
            return False
        finally:
            os.close(fd)

    async def create_turn(self, turn: Turn) -> None:
        async with self._agent_transaction() as conn:
            if await self._compaction_reserved(conn, turn.session_id):
                raise SessionConflict(turn.session_id, 1, 1)
            await self._insert_turn(conn, turn)

    async def admit_turn(self, turn: Turn, message: UserMessage, *, expected_count: int) -> None:
        async with self._agent_transaction() as conn:
            await self._admit_turn_in_transaction(
                conn, turn, message, expected_count=expected_count
            )

    async def _admit_turn_in_transaction(
        self,
        conn: aiosqlite.Connection,
        turn: Turn,
        message: UserMessage,
        *,
        expected_count: int,
    ) -> UserMessage:
        if SCHEMA_VERSION >= TURN_PARTICIPANT_STATE_SCHEMA_VERSION:
            message = bind_turn_input(turn, message)
        await self._insert_turn(conn, turn)
        await self._append_messages(conn, turn.session_id, [message], expected_count)
        if message.command is not None:
            await self._insert_command_invocation(
                conn,
                CommandInvocation(
                    message.command.invocation_id,
                    turn.session_id,
                    message.command.name,
                    message.command.source,
                    turn.started_at,
                    turn.id,
                    message.id,
                    participant_id=message.participant_id,
                ),
                None,
                display=message.command.display,
            )
        return message

    async def admit_group_turn(
        self,
        turn: Turn,
        message: UserMessage,
        *,
        expected_count: int,
        recipient_ids: Sequence[str],
        queued_turns: Sequence[Turn],
        update_default: bool = True,
    ) -> None:
        if SCHEMA_VERSION < GROUP_TURN_QUEUE_SCHEMA_VERSION:
            raise StorageError("group turn queue storage is unavailable")
        async with self._agent_transaction() as conn:
            await self._admit_group_turn_in_transaction(
                conn,
                turn,
                message,
                expected_count=expected_count,
                recipient_ids=recipient_ids,
                queued_turns=queued_turns,
                update_default=update_default,
            )

    async def _admit_group_turn_in_transaction(
        self,
        conn: aiosqlite.Connection,
        turn: Turn,
        message: UserMessage,
        *,
        expected_count: int,
        recipient_ids: Sequence[str],
        queued_turns: Sequence[Turn],
        update_default: bool = True,
    ) -> None:
        if SCHEMA_VERSION < GROUP_TURN_QUEUE_SCHEMA_VERSION:
            raise StorageError("group turn queue storage is unavailable")
        selected = tuple(recipient_ids)
        rows = await (
            await conn.execute(
                "SELECT id FROM session_participants WHERE session_id = ? "
                "AND kind = 'agent' ORDER BY position",
                (turn.session_id,),
            )
        ).fetchall()
        ordered_ids = tuple(row["id"] for row in rows)
        if (
            not selected
            or len(set(selected)) != len(selected)
            or any(recipient not in ordered_ids for recipient in selected)
        ):
            raise ValueError("recipients must be a nonempty set of session agent participants")
        if selected != tuple(item for item in ordered_ids if item in selected):
            raise ValueError("recipients must follow session membership order")
        if len(queued_turns) != len(selected) - 1:
            raise ValueError("one waiting turn is required for each remaining recipient")
        if turn.status != "running" or turn.input_message_id != message.id:
            raise ValueError("the first group turn must be running and link to its input")
        if turn.participant_id != selected[0]:
            raise ParticipantReferenceError(turn.participant_id or "", turn.session_id)
        if turn.execution is not None and turn.execution.participant_id != selected[0]:
            raise ParticipantReferenceError(turn.execution.participant_id, turn.session_id)
        count = await (
            await conn.execute(
                "SELECT COUNT(*) FROM messages WHERE session_id = ?", (turn.session_id,)
            )
        ).fetchone()
        actual_count = int(count[0])
        if actual_count != expected_count:
            raise SessionConflict(turn.session_id, expected_count, actual_count)
        unfinished = await (
            await conn.execute(
                "SELECT 1 FROM turns WHERE session_id = ? "
                "AND status IN ('running', 'pending') LIMIT 1",
                (turn.session_id,),
            )
        ).fetchone()
        if unfinished is not None:
            raise SessionConflict(turn.session_id, expected_count, actual_count)
        for participant_id, queued in zip(selected[1:], queued_turns, strict=True):
            if (
                queued.session_id != turn.session_id
                or queued.status != "pending"
                or queued.input_message_id != message.id
                or queued.participant_id != participant_id
                or queued.started_at is not None
                or queued.execution is not None
            ):
                raise ValueError("waiting turns must be pending and have no execution snapshot")
        message = await self._admit_turn_in_transaction(
            conn, turn, message, expected_count=expected_count
        )
        for queued in queued_turns:
            await self._insert_turn(conn, queued)
        await conn.executemany(
            """INSERT INTO session_group_turn_queue
               (session_id, message_id, turn_id, participant_id, position)
               VALUES (?, ?, ?, ?, ?)""",
            (
                (turn.session_id, message.id, item.id, participant_id, position)
                for position, (participant_id, item) in enumerate(
                    zip(selected, (turn, *queued_turns), strict=True)
                )
            ),
        )
        if update_default:
            await conn.execute(
                "UPDATE sessions SET selected_participant_ids_json = ? WHERE id = ?",
                (json.dumps(selected), turn.session_id),
            )

    async def stop_group_message(
        self,
        session_id: str,
        message_id: str,
        active_turn_id: str,
        *,
        partial_message: AssistantMessage | None,
        finished_at: str,
    ) -> bool:
        async with self._connect() as conn:
            await conn.execute("BEGIN IMMEDIATE")
            try:
                active = await (
                    await conn.execute(
                        """SELECT turns.* FROM turns
                           JOIN session_group_turn_queue AS queue ON queue.turn_id = turns.id
                           WHERE turns.id = ? AND turns.session_id = ?
                             AND queue.message_id = ? AND turns.status = 'running'""",
                        (active_turn_id, session_id, message_id),
                    )
                ).fetchone()
                if active is None:
                    return False
                count_row = await (
                    await conn.execute(
                        "SELECT COUNT(*) FROM messages WHERE session_id = ?", (session_id,)
                    )
                ).fetchone()
                expected_count = int(count_row[0])
                if partial_message is not None:
                    if (
                        partial_message.turn_id != active_turn_id
                        or partial_message.participant_id != active["participant_id"]
                        or partial_message.tool_calls
                        or any(not isinstance(part, TextPart) for part in partial_message.content)
                        or not any(
                            part.text.strip()
                            for part in partial_message.content
                            if isinstance(part, TextPart)
                        )
                    ):
                        raise ValueError(
                            "a cancelled partial answer must contain visible text "
                            "for the active turn"
                        )
                    duplicate = await (
                        await conn.execute(
                            "SELECT 1 FROM messages WHERE session_id = ? AND id = ?",
                            (session_id, partial_message.id),
                        )
                    ).fetchone()
                    if duplicate is not None:
                        return False
                    await self._append_messages(conn, session_id, [partial_message], expected_count)
                changed = await conn.execute(
                    """UPDATE turns SET status = 'cancelled', reason = 'stopped', finished_at = ?
                       WHERE id = ? AND status = 'running'""",
                    (finished_at, active_turn_id),
                )
                if changed.rowcount != 1:
                    return False
                await conn.execute(
                    """UPDATE turns SET status = 'cancelled', reason = 'stopped_before_dispatch',
                       finished_at = ? WHERE id IN (
                           SELECT turn_id FROM session_group_turn_queue
                           WHERE session_id = ? AND message_id = ? AND turn_id != ?
                       ) AND status = 'pending'""",
                    (finished_at, session_id, message_id, active_turn_id),
                )
                if SCHEMA_VERSION >= TOOL_APPROVAL_SCHEMA_VERSION:
                    await conn.execute(
                        """UPDATE tool_approval_requests SET status = 'cancelled', updated_at = ?
                           WHERE turn_id = ? AND status = 'pending'""",
                        (finished_at, active_turn_id),
                    )
                checkpoint = await (
                    await conn.execute(
                        "SELECT * FROM user_input_checkpoints WHERE turn_id = ?",
                        (active_turn_id,),
                    )
                ).fetchone()
                if checkpoint is not None:
                    await conn.execute(
                        "INSERT OR IGNORE INTO user_input_resolutions "
                        "(session_id, request_id, turn_id, actor_kind, actor_id, "
                        "outcome, created_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (
                            checkpoint["session_id"],
                            checkpoint["request_id"],
                            checkpoint["turn_id"],
                            checkpoint["actor_kind"],
                            checkpoint["actor_id"],
                            UserInputOutcome.cancelled.value,
                            finished_at,
                        ),
                    )
                    await conn.execute(
                        "DELETE FROM user_input_checkpoints WHERE turn_id = ?", (active_turn_id,)
                    )
                await self._settle_turn_board_work(
                    conn,
                    active_turn_id,
                    "cancelled",
                    finished_at,
                    group_complete=True,
                    group_stopped=True,
                )
                await conn.commit()
                return True
            except BaseException:
                await conn.rollback()
                raise

    async def handoff_group_turn(
        self,
        turn_id: str,
        *,
        status: str,
        finished_at: str,
        next_started_at: str,
        reason: str | None = None,
        error_kind: str | None = None,
        detail: str | None = None,
        source: Author | None = None,
    ) -> Turn | None:
        if status not in {"finished", "failed", "cancelled"}:
            raise ValueError("group handoff requires a terminal status")
        async with self._connect() as conn:
            await conn.execute("BEGIN IMMEDIATE")
            try:
                current = await (
                    await conn.execute(
                        """SELECT turns.session_id, turns.input_message_id, queue.message_id
                           FROM turns JOIN session_group_turn_queue AS queue
                             ON queue.turn_id = turns.id
                           WHERE turns.id = ? AND turns.status = 'running'""",
                        (turn_id,),
                    )
                ).fetchone()
                if current is None or current["input_message_id"] != current["message_id"]:
                    return None
                changed = await conn.execute(
                    """UPDATE turns SET status = ?, reason = ?, error_kind = ?, detail = ?,
                       finished_at = ?, source_kind = ?, source_id = ?
                       WHERE id = ? AND status = 'running'""",
                    (
                        status,
                        reason,
                        error_kind,
                        detail,
                        finished_at,
                        source.kind if status == "failed" and source else None,
                        source.id if status == "failed" and source else None,
                        turn_id,
                    ),
                )
                if changed.rowcount != 1:
                    return None
                if status in {"failed", "cancelled"}:
                    if SCHEMA_VERSION >= TOOL_APPROVAL_SCHEMA_VERSION:
                        await conn.execute(
                            """UPDATE tool_approval_requests SET status = ?, updated_at = ?
                               WHERE turn_id = ? AND status = 'pending'""",
                            (
                                ToolApprovalRequestStatus.cancelled.value
                                if status == "cancelled"
                                else ToolApprovalRequestStatus.failed.value,
                                finished_at,
                                turn_id,
                            ),
                        )
                    checkpoint = await (
                        await conn.execute(
                            "SELECT * FROM user_input_checkpoints WHERE turn_id = ?", (turn_id,)
                        )
                    ).fetchone()
                    if checkpoint is not None:
                        await conn.execute(
                            "INSERT OR IGNORE INTO user_input_resolutions "
                            "(session_id, request_id, turn_id, actor_kind, actor_id, "
                            "outcome, created_at) "
                            "VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (
                                checkpoint["session_id"],
                                checkpoint["request_id"],
                                checkpoint["turn_id"],
                                checkpoint["actor_kind"],
                                checkpoint["actor_id"],
                                UserInputOutcome.cancelled.value,
                                finished_at,
                            ),
                        )
                        await conn.execute(
                            "DELETE FROM user_input_checkpoints WHERE turn_id = ?", (turn_id,)
                        )
                if status == "failed" and reason == "backend_error":
                    await self._place_backend_error(conn, current["session_id"], turn_id)
                next_row = await (
                    await conn.execute(
                        """SELECT turns.id FROM turns
                           JOIN session_group_turn_queue AS queue ON queue.turn_id = turns.id
                           WHERE queue.session_id = ? AND queue.message_id = ?
                             AND turns.status = 'pending'
                           ORDER BY queue.position LIMIT 1""",
                        (current["session_id"], current["message_id"]),
                    )
                ).fetchone()
                await self._settle_turn_board_work(
                    conn, turn_id, status, finished_at, group_complete=next_row is None
                )
                if next_row is None:
                    await conn.commit()
                    return None
                await conn.execute(
                    "UPDATE turns SET status = 'running', started_at = ? "
                    "WHERE id = ? AND status = 'pending'",
                    (next_started_at, next_row["id"]),
                )
                turn_row = await (
                    await conn.execute("SELECT * FROM turns WHERE id = ?", (next_row["id"],))
                ).fetchone()
                next_turn = self._row_to_turn(turn_row)
                await conn.commit()
                return next_turn
            except BaseException:
                await conn.rollback()
                raise

    async def reconcile_group_turns(
        self, *, reason: str, detail: str, finished_at: str, source: Author
    ) -> int:
        if SCHEMA_VERSION < GROUP_TURN_QUEUE_SCHEMA_VERSION:
            return 0
        async with self._connect() as conn:
            await conn.execute("BEGIN IMMEDIATE")
            try:
                running = await (
                    await conn.execute(
                        """SELECT turns.id, turns.session_id, turns.input_message_id
                           FROM turns JOIN session_group_turn_queue AS queue
                             ON queue.turn_id = turns.id
                           WHERE turns.status = 'running'
                             AND (SELECT COUNT(*) FROM session_participants AS participant
                                  WHERE participant.session_id = turns.session_id
                                    AND participant.kind = 'agent') > 1"""
                    )
                ).fetchall()
                for turn in running:
                    await conn.execute(
                        """UPDATE turns SET status = 'failed', reason = ?, detail = ?,
                           finished_at = ?, source_kind = ?, source_id = ?
                           WHERE id = ? AND status = 'running'""",
                        (reason, detail, finished_at, source.kind, source.id, turn["id"]),
                    )
                    if SCHEMA_VERSION >= TOOL_APPROVAL_SCHEMA_VERSION:
                        await conn.execute(
                            """UPDATE tool_approval_requests SET status = 'expired', updated_at = ?
                               WHERE turn_id = ? AND status = 'pending'""",
                            (finished_at, turn["id"]),
                        )
                    checkpoint = await (
                        await conn.execute(
                            "SELECT * FROM user_input_checkpoints WHERE turn_id = ?",
                            (turn["id"],),
                        )
                    ).fetchone()
                    if checkpoint is not None:
                        await conn.execute(
                            "INSERT OR IGNORE INTO user_input_resolutions "
                            "(session_id, request_id, turn_id, actor_kind, actor_id, "
                            "outcome, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (
                                checkpoint["session_id"],
                                checkpoint["request_id"],
                                checkpoint["turn_id"],
                                checkpoint["actor_kind"],
                                checkpoint["actor_id"],
                                UserInputOutcome.cancelled.value,
                                finished_at,
                            ),
                        )
                        await conn.execute(
                            "DELETE FROM user_input_checkpoints WHERE turn_id = ?",
                            (turn["id"],),
                        )
                await conn.execute(
                    """UPDATE turns SET status = 'cancelled', reason = 'server_restarted',
                       finished_at = ? WHERE status = 'pending' AND id IN (
                           SELECT queue.turn_id FROM session_group_turn_queue AS queue
                           WHERE (SELECT COUNT(*) FROM session_participants AS participant
                                  WHERE participant.session_id = queue.session_id
                                    AND participant.kind = 'agent') > 1
                       )""",
                    (finished_at,),
                )
                await conn.commit()
                return len(running)
            except BaseException:
                await conn.rollback()
                raise

    @staticmethod
    async def _insert_turn(conn: aiosqlite.Connection, turn: Turn) -> None:
        if turn.max_steps_override is not None and turn.max_steps_override < 1:
            raise ValueError("turn max steps override must be positive")
        session = await conn.execute("SELECT 1 FROM sessions WHERE id = ?", (turn.session_id,))
        if await session.fetchone() is None:
            raise SessionNotFound(turn.session_id)
        source = turn.source if turn.status == "failed" else None
        columns = (
            "id, session_id, status, reason, error_kind, detail, "
            "backend_id, input_message_id, started_at, finished_at, source_kind, source_id"
        )
        values: tuple = (
            turn.id,
            turn.session_id,
            turn.status,
            turn.reason,
            turn.error_kind,
            turn.detail,
            turn.backend_id,
            turn.input_message_id,
            turn.started_at,
            turn.finished_at,
            source.kind if source else None,
            source.id if source else None,
        )
        if SCHEMA_VERSION >= GROUP_TURN_QUEUE_SCHEMA_VERSION:
            columns += ", participant_id"
            values += (turn.participant_id,)
            columns += ", max_steps_override"
            values += (turn.max_steps_override,)
        if SCHEMA_VERSION >= TURN_PARTICIPANT_STATE_SCHEMA_VERSION:
            execution = turn.execution
            encoded = None
            if execution is not None:
                actor_id = turn.participant_id or await SqliteSessionStore._session_participant_id(
                    conn, turn.session_id, "agent"
                )
                if execution.participant_id != actor_id:
                    raise ParticipantReferenceError(execution.participant_id, turn.session_id)
                encoded = SqliteSessionStore._encode_execution(execution)
            columns += ", execution_json"
            values += (encoded,)
        placeholders = ", ".join("?" for _ in values)
        try:
            await conn.execute(f"INSERT INTO turns ({columns}) VALUES ({placeholders})", values)
        except aiosqlite.IntegrityError as exc:
            # The partial unique index rejects a second running turn.
            raise SessionConflict(turn.session_id, 1, 1) from exc

    @staticmethod
    def _encode_execution(execution: TurnExecution) -> str:
        return json.dumps(
            {
                "participant_id": execution.participant_id,
                "model": execution.model,
                "role_ids": execution.role_ids,
                "role_values": (
                    execution.role_values.to_dict() if execution.role_values is not None else None
                ),
            },
            ensure_ascii=False,
        )

    async def complete_turn_execution(
        self, turn_id: str, captured: TurnExecution
    ) -> TurnExecution | None:
        async with self._agent_transaction() as conn:
            row = await (
                await conn.execute(
                    "SELECT * FROM turns WHERE id = ? AND status = 'running'", (turn_id,)
                )
            ).fetchone()
            if row is None:
                return None
            turn = self._row_to_turn(row)
            actor_id = turn.participant_id or await self._session_participant_id(
                conn, turn.session_id, "agent"
            )
            if actor_id != captured.participant_id:
                raise ParticipantReferenceError(captured.participant_id, turn.session_id)
            execution = turn.execution.complete_from(captured) if turn.execution else captured
            if execution != turn.execution:
                await conn.execute(
                    "UPDATE turns SET execution_json = ? WHERE id = ? AND status = 'running'",
                    (self._encode_execution(execution), turn_id),
                )
            return execution

    async def finish_turn(
        self,
        turn_id: str,
        *,
        status: str,
        reason: str | None = None,
        error_kind: str | None = None,
        detail: str | None = None,
        finished_at: str | None = None,
        source: Author | None = None,
        assignment_disposition: AssignmentDisposition | None = None,
    ) -> bool:
        if status not in {"finished", "failed", "cancelled"}:
            raise ValueError("turn finalization requires a terminal status")
        source = source if status == "failed" else None
        record_backend_error = (
            SCHEMA_VERSION >= BACKEND_ERROR_HISTORY_SCHEMA_VERSION
            and status == "failed"
            and reason == "backend_error"
        )
        if finished_at is None:
            finished_at = self._clock.now().isoformat()
        async with self._agent_transaction() as conn:
            row = await (
                await conn.execute(
                    """
                UPDATE turns
                SET status = ?, reason = ?, error_kind = ?, detail = ?,
                    finished_at = ?, source_kind = ?, source_id = ?
                WHERE id = ? AND status = 'running' RETURNING session_id
                """,
                    (
                        status,
                        reason,
                        error_kind,
                        detail,
                        finished_at,
                        source.kind if source else None,
                        source.id if source else None,
                        turn_id,
                    ),
                )
            ).fetchone()
            if row is None:
                return False
            if SCHEMA_VERSION >= TOOL_APPROVAL_SCHEMA_VERSION:
                request_status = (
                    ToolApprovalRequestStatus.cancelled
                    if status == "cancelled"
                    else ToolApprovalRequestStatus.failed
                )
                await conn.execute(
                    """UPDATE tool_approval_requests SET status = ?, updated_at = ?
                       WHERE turn_id = ? AND status = 'pending'""",
                    (request_status.value, finished_at, turn_id),
                )
            if record_backend_error:
                await self._place_backend_error(conn, row["session_id"], turn_id)
            if SCHEMA_VERSION >= BRANCH_SCHEMA_VERSION:
                await conn.execute(
                    "DELETE FROM session_branch_dispatch WHERE turn_id = ?", (turn_id,)
                )
            if SCHEMA_VERSION >= DELEGATION_SCHEMA_VERSION:
                await conn.execute(
                    "DELETE FROM delegation_turn_dispatch WHERE turn_id = ?", (turn_id,)
                )
                if status in {"failed", "cancelled"}:
                    assignment_disposition = AssignmentDisposition(
                        AssignmentStatus.failed
                        if status == "failed"
                        else AssignmentStatus.cancelled,
                        reason=f"Worker turn ended with {reason or status}.",
                    )
                if assignment_disposition is not None:
                    await self._terminalize_assignment(
                        conn, row["session_id"], assignment_disposition
                    )
            await self._settle_turn_board_work(conn, turn_id, status, finished_at)
            return True

    async def _place_backend_error(
        self, conn: aiosqlite.Connection, session_id: str, turn_id: str
    ) -> None:
        sequence = await self._next_session_event(conn)
        await conn.execute(
            _message_history()
            + f"""
            UPDATE turns
            SET backend_error_sequence = ?, after_message_id = (
                SELECT id FROM visible_messages
                WHERE {_MESSAGE_IS_VISIBLE} ORDER BY seq DESC LIMIT 1
            )
            WHERE id = ?
            """,
            (session_id, sequence, turn_id),
        )

    async def list_backend_errors(
        self, session_id: str, limit: int, cursor: str | None = None
    ) -> Page[BackendErrorHistoryEntry]:
        if limit < 1:
            raise ValueError("backend error history limit must be positive")
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            check = await conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,))
            if await check.fetchone() is None:
                raise SessionNotFound(session_id)
            sequence, finished_at, turn_id = decode_failure_cursor(session_id, cursor)

            rows = []
            if sequence <= 0:
                await conn.create_function(
                    "legacy_failure_timestamp", 1, legacy_failure_timestamp, deterministic=True
                )
                legacy = await conn.execute(
                    _message_history()
                    + f"""
                    SELECT turns.*, (
                        SELECT id FROM visible_messages WHERE id = turns.input_message_id
                          AND {_MESSAGE_IS_VISIBLE}
                        LIMIT 1
                    ) AS placement
                    FROM turns
                    WHERE session_id = ? AND status = 'failed' AND reason = 'backend_error'
                      AND backend_error_sequence IS NULL
                      AND (legacy_failure_timestamp(finished_at), id) > (?, ?)
                    ORDER BY legacy_failure_timestamp(finished_at), id
                    LIMIT ?
                    """,
                    (session_id, session_id, finished_at, turn_id, limit + 1),
                )
                rows.extend(await legacy.fetchall())
            if len(rows) <= limit:
                recorded = await conn.execute(
                    _BRANCH_COMMAND_HISTORY
                    + """
                    SELECT t.*, t.after_message_id AS placement
                    FROM command_ancestry AS ancestry
                    JOIN turns AS t ON t.session_id = ancestry.id
                    WHERE t.status = 'failed' AND t.reason = 'backend_error'
                      AND t.backend_error_sequence > ?
                      AND (ancestry.events IS NULL OR t.backend_error_sequence <= ancestry.events)
                    ORDER BY t.backend_error_sequence
                    LIMIT ?
                    """,
                    (session_id, max(sequence, 0), limit + 1 - len(rows)),
                )
                rows.extend(await recorded.fetchall())

        turns = [(self._row_to_turn(row), row) for row in rows[:limit]]
        next_cursor = None
        if len(rows) > limit:
            turn, row = turns[-1]
            next_cursor = encode_failure_cursor(
                session_id, failure_key(turn, row["backend_error_sequence"])
            )
        return Page(
            tuple(history_entry(turn, row["placement"]) for turn, row in turns), next_cursor
        )

    async def finalize_interruption(
        self,
        turn_id: str,
        *,
        session_id: str,
        message: AssistantMessage,
        expected_count: int,
        detail: str,
        finished_at: str | None = None,
        source: Author | None = None,
    ) -> bool:
        """Append the interrupted message and fail the turn in one transaction.

        Guards the running turn in the same session and the expected history
        position first, so a competing terminal transition or a stale append
        applies neither write.
        """
        async with self._connect() as conn:
            await conn.execute("BEGIN IMMEDIATE")
            try:
                cursor = await conn.execute(
                    "SELECT session_id, status FROM turns WHERE id = ?", (turn_id,)
                )
                turn_row = await cursor.fetchone()
                if (
                    turn_row is None
                    or turn_row["status"] != "running"
                    or turn_row["session_id"] != session_id
                ):
                    await conn.rollback()
                    return False
                current_count = await self._history_position(conn, session_id)
                if current_count != expected_count:
                    await conn.rollback()
                    raise SessionConflict(session_id, expected_count, current_count)
                cursor = await conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,))
                if await cursor.fetchone() is None:
                    await conn.rollback()
                    raise SessionNotFound(session_id)
                if isinstance(message, SystemMessage):
                    raise ValueError("system messages cannot be stored in sessions")
                if SCHEMA_VERSION >= TURN_PARTICIPANT_STATE_SCHEMA_VERSION:
                    message = link_interrupted_message(message, turn_id)
                attributed = SCHEMA_VERSION >= SESSION_PARTICIPANTS_SCHEMA_VERSION
                if attributed:
                    await self._require_known_participants(conn, session_id, (message,))
                now = self._clock.now().isoformat()
                next_seq = current_count
                columns = (
                    "session_id, seq, id, role, content_json, tool_calls, "
                    "tool_call_id, created_at, generation_json, author_json"
                )
                values: tuple = (
                    session_id,
                    next_seq + 1,
                    message.id,
                    message.role,
                    parts_to_json(message),
                    _tool_calls_to_json(message.tool_calls),
                    None,
                    message.created_at or now,
                    generation_to_json(message),
                    author_to_json(message.author),
                )
                if attributed:
                    columns += ", participant_id"
                    values += (message.participant_id,)
                if SCHEMA_VERSION >= TURN_PARTICIPANT_STATE_SCHEMA_VERSION:
                    columns += ", turn_id"
                    values += (message.turn_id,)
                placeholders = ", ".join("?" for _ in values)
                await conn.execute(
                    f"INSERT INTO messages ({columns}) VALUES ({placeholders})", values
                )
                cursor = await conn.execute(
                    """
                    UPDATE turns
                    SET status = 'failed', reason = 'repetition_detected',
                        error_kind = NULL, detail = ?, finished_at = ?,
                        source_kind = ?, source_id = ?
                    WHERE id = ? AND status = 'running'
                    """,
                    (
                        detail,
                        finished_at or now,
                        source.kind if source else None,
                        source.id if source else None,
                        turn_id,
                    ),
                )
                if cursor.rowcount == 0:
                    await conn.rollback()
                    return False
                await conn.execute(
                    "UPDATE sessions SET updated_at = ? WHERE id = ?", (now, session_id)
                )
                if SCHEMA_VERSION >= DELEGATION_SCHEMA_VERSION:
                    await self._terminalize_assignment(
                        conn,
                        session_id,
                        AssignmentDisposition(
                            AssignmentStatus.failed, reason="Worker generation was interrupted."
                        ),
                    )
                await self._settle_turn_board_work(conn, turn_id, "failed", finished_at or now)
                await conn.commit()
                return True
            except BaseException:
                await conn.rollback()
                raise

    async def get_turn(self, turn_id: str) -> Turn | None:
        async with self._connect() as conn:
            cursor = await conn.execute(
                """
                SELECT * FROM turns WHERE id = ?
                """,
                (turn_id,),
            )
            row = await cursor.fetchone()
        if row is None:
            return None
        return self._row_to_turn(row)

    # -- UserInputStore ----------------------------------------------------

    async def publish_user_input(
        self,
        turn_id: str,
        *,
        session_id: str,
        request: UserInputRequest,
        call_id: str,
        actor: Author,
        history_position: int,
        continuation: Mapping[str, Any] | None = None,
    ) -> UserInputCheckpoint:
        async with self._connect() as conn:
            await conn.execute("BEGIN IMMEDIATE")
            try:
                cursor = await conn.execute(
                    "SELECT session_id, status FROM turns WHERE id = ?", (turn_id,)
                )
                turn = await cursor.fetchone()
                if turn is None:
                    raise ValueError("user input requires an existing turn")
                if turn["status"] != "running":
                    raise ValueError("user input requires a running turn")
                if turn["session_id"] != session_id:
                    raise ValueError("user input turn does not belong to the session")
                cursor = await conn.execute(
                    "SELECT 1 FROM user_input_checkpoints WHERE turn_id = ?", (turn_id,)
                )
                if await cursor.fetchone() is not None:
                    raise ValueError("user input request is already published for this turn")
                # The waiting state is exposed only after the corresponding
                # assistant call is committed at the guarded history position.
                if (await self._history_position(conn, session_id)) != history_position:
                    raise ValueError("assistant call is not committed at the guarded position")
                cursor = await conn.execute(
                    _message_history()
                    + "SELECT tool_calls FROM visible_messages WHERE role = 'assistant' "
                    "ORDER BY seq DESC LIMIT 1",
                    (session_id,),
                )
                row = await cursor.fetchone()
                if row is None or not any(
                    call.id == call_id for call in _tool_calls_from_json(row["tool_calls"])
                ):
                    raise ValueError("assistant call is not committed at the guarded position")
                now = self._clock.now().isoformat()
                await conn.execute(
                    f"""
                    INSERT INTO user_input_checkpoints ({_USER_INPUT_COLUMNS})
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        turn_id,
                        session_id,
                        request.id,
                        call_id,
                        UserInputPhase.pending.value,
                        _request_to_json(request),
                        None,
                        actor.kind,
                        actor.id,
                        history_position,
                        json.dumps(continuation, ensure_ascii=False)
                        if continuation is not None
                        else None,
                        now,
                        now,
                    ),
                )
                await conn.commit()
                return UserInputCheckpoint(
                    turn_id=turn_id,
                    session_id=session_id,
                    request_id=request.id,
                    call_id=call_id,
                    request=request,
                    phase=UserInputPhase.pending,
                    actor=actor,
                    history_position=history_position,
                    continuation=continuation,
                    created_at=now,
                    updated_at=now,
                )
            except BaseException:
                await conn.rollback()
                raise

    async def get_user_input(self, turn_id: str) -> UserInputCheckpoint | None:
        async with self._connect() as conn:
            cursor = await conn.execute(
                f"SELECT {_USER_INPUT_COLUMNS} FROM user_input_checkpoints WHERE turn_id = ?",
                (turn_id,),
            )
            row = await cursor.fetchone()
        return _row_to_user_input(row) if row is not None else None

    async def list_user_input(self) -> Sequence[UserInputCheckpoint]:
        async with self._connect() as conn:
            cursor = await conn.execute(
                f"SELECT {_USER_INPUT_COLUMNS} FROM user_input_checkpoints "
                "ORDER BY created_at, turn_id"
            )
            rows = await cursor.fetchall()
        return tuple(_row_to_user_input(row) for row in rows)

    async def commit_user_input_answer(
        self,
        turn_id: str,
        *,
        request_id: str,
        answer: UserInputAnswer,
        actor: Author,
        producer: Author,
    ) -> ToolMessage | None:
        def content_for(checkpoint: UserInputCheckpoint) -> str:
            # Validate the whole answer before any state change.
            return render_user_input_answer(checkpoint.request, answer)

        return await self._commit_user_input_resolution(
            turn_id,
            request_id=request_id,
            actor=actor,
            producer=producer,
            answer=answer,
            outcome=UserInputOutcome.answered,
            content_for=content_for,
        )

    async def dismiss_user_input(
        self,
        turn_id: str,
        *,
        request_id: str,
        actor: Author,
        producer: Author,
    ) -> ToolMessage | None:
        return await self._commit_user_input_resolution(
            turn_id,
            request_id=request_id,
            actor=actor,
            producer=producer,
            answer=None,
            outcome=UserInputOutcome.dismissed,
            content_for=lambda checkpoint: render_user_input_declined(),
        )

    async def _commit_user_input_resolution(
        self,
        turn_id: str,
        *,
        request_id: str,
        actor: Author,
        producer: Author,
        answer: UserInputAnswer | None,
        outcome: UserInputOutcome,
        content_for: Callable[[UserInputCheckpoint], str],
    ) -> ToolMessage | None:
        async with self._connect() as conn:
            await conn.execute("BEGIN IMMEDIATE")
            try:
                cursor = await conn.execute(
                    f"SELECT {_USER_INPUT_COLUMNS} FROM user_input_checkpoints WHERE turn_id = ?",
                    (turn_id,),
                )
                row = await cursor.fetchone()
                if (
                    row is None
                    or row["phase"] != UserInputPhase.pending.value
                    or row["request_id"] != request_id
                    or row["actor_kind"] != actor.kind
                    or row["actor_id"] != actor.id
                ):
                    # Stale, foreign or duplicate submissions cannot add a
                    # second result or change the accepted resolution.
                    return None
                checkpoint = _row_to_user_input(row)
                turn_columns = (
                    "status, participant_id"
                    if SCHEMA_VERSION >= GROUP_TURN_QUEUE_SCHEMA_VERSION
                    else "status"
                )
                cursor = await conn.execute(
                    f"SELECT {turn_columns} FROM turns WHERE id = ?", (turn_id,)
                )
                turn = await cursor.fetchone()
                if turn is None or turn["status"] != "running":
                    return None
                if (
                    await self._history_position(conn, checkpoint.session_id)
                ) != checkpoint.history_position:
                    return None
                content = content_for(checkpoint)
                now = self._clock.now().isoformat()
                attributed = SCHEMA_VERSION >= SESSION_PARTICIPANTS_SCHEMA_VERSION
                message = ToolMessage(
                    id=self._ids.new_id(),
                    content=(TextPart(content),),
                    tool_call_id=checkpoint.call_id,
                    author=producer,
                    turn_id=turn_id
                    if SCHEMA_VERSION >= TURN_PARTICIPANT_STATE_SCHEMA_VERSION
                    else None,
                    # The linked result belongs to the agent that asked; the
                    # human answer stays an actor record.
                    participant_id=(
                        (
                            turn["participant_id"]
                            or await self._session_participant_id(
                                conn, checkpoint.session_id, "agent"
                            )
                        )
                        if attributed
                        else None
                    ),
                )
                columns = (
                    "session_id, seq, id, role, content_json, tool_calls, "
                    "tool_call_id, created_at, generation_json, author_json"
                )
                values: tuple = (
                    checkpoint.session_id,
                    checkpoint.history_position + 1,
                    message.id,
                    message.role,
                    parts_to_json(message),
                    _tool_calls_to_json(()),
                    message.tool_call_id,
                    now,
                    generation_to_json(message),
                    author_to_json(message.author),
                )
                if attributed:
                    columns += ", participant_id"
                    values += (message.participant_id,)
                if SCHEMA_VERSION >= TURN_PARTICIPANT_STATE_SCHEMA_VERSION:
                    columns += ", turn_id"
                    values += (message.turn_id,)
                placeholders = ", ".join("?" for _ in values)
                await conn.execute(
                    f"INSERT INTO messages ({columns}) VALUES ({placeholders})", values
                )
                await conn.execute(
                    "UPDATE user_input_checkpoints "
                    "SET phase = ?, answer_json = ?, updated_at = ? "
                    "WHERE turn_id = ? AND phase = ?",
                    (
                        UserInputPhase.ready.value,
                        _answer_to_json(answer) if answer is not None else None,
                        now,
                        turn_id,
                        UserInputPhase.pending.value,
                    ),
                )
                # Compact resolution identity is written atomically with the
                # transition; the first committed transition owns it.
                await conn.execute(
                    "INSERT OR IGNORE INTO user_input_resolutions "
                    "(session_id, request_id, turn_id, actor_kind, actor_id, "
                    "outcome, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        checkpoint.session_id,
                        checkpoint.request_id,
                        checkpoint.turn_id,
                        checkpoint.actor.kind,
                        checkpoint.actor.id,
                        outcome.value,
                        now,
                    ),
                )
                await conn.execute(
                    "UPDATE sessions SET updated_at = ? WHERE id = ?",
                    (now, checkpoint.session_id),
                )
                await conn.commit()
                return cast(ToolMessage, stored_message(message, now))
            except BaseException:
                await conn.rollback()
                raise

    async def claim_user_input(self, turn_id: str) -> UserInputCheckpoint | None:
        async with self._connect() as conn:
            await conn.execute("BEGIN IMMEDIATE")
            try:
                cursor = await conn.execute(
                    f"SELECT {_USER_INPUT_COLUMNS} FROM user_input_checkpoints WHERE turn_id = ?",
                    (turn_id,),
                )
                row = await cursor.fetchone()
                if row is None or row["phase"] != UserInputPhase.ready.value:
                    return None
                await conn.execute(
                    "DELETE FROM user_input_checkpoints WHERE turn_id = ? AND phase = ?",
                    (turn_id, UserInputPhase.ready.value),
                )
                await conn.commit()
                return _row_to_user_input(row)
            except BaseException:
                await conn.rollback()
                raise

    async def cancel_user_input(
        self,
        turn_id: str,
        *,
        finished_at: str,
        reason: str | None = None,
        detail: str | None = None,
        closing: Sequence[ToolMessage] = (),
    ) -> bool:
        async with self._connect() as conn:
            await conn.execute("BEGIN IMMEDIATE")
            try:
                cursor = await conn.execute(
                    f"SELECT {_USER_INPUT_COLUMNS} FROM user_input_checkpoints WHERE turn_id = ?",
                    (turn_id,),
                )
                row = await cursor.fetchone()
                if row is None:
                    return False
                session_id = row["session_id"]
                now = self._clock.now().isoformat()
                # Finalize the turn and invalidate its continuation together.
                cancelled = await conn.execute(
                    """
                    UPDATE turns
                    SET status = 'cancelled', reason = ?, detail = ?, finished_at = ?
                    WHERE id = ? AND session_id = ? AND status = 'running'
                    """,
                    (reason, detail, finished_at, turn_id, session_id),
                )
                await conn.execute(
                    "DELETE FROM user_input_checkpoints WHERE turn_id = ?", (turn_id,)
                )
                # Compact resolution identity is written atomically with the
                # transition; a resolution committed first keeps its record.
                await conn.execute(
                    "INSERT OR IGNORE INTO user_input_resolutions "
                    "(session_id, request_id, turn_id, actor_kind, actor_id, "
                    "outcome, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        row["session_id"],
                        row["request_id"],
                        row["turn_id"],
                        row["actor_kind"],
                        row["actor_id"],
                        UserInputOutcome.cancelled.value,
                        now,
                    ),
                )
                if closing and cancelled.rowcount:
                    # Close unresolved calls in the suspended batch so a later
                    # turn receives coherent tool history.
                    seq = await self._history_position(conn, session_id)
                    attributed = SCHEMA_VERSION >= SESSION_PARTICIPANTS_SCHEMA_VERSION
                    agent_participant = (
                        await self._session_participant_id(conn, session_id, "agent")
                        if attributed
                        else None
                    )
                    for offset, message in enumerate(closing, start=1):
                        columns = (
                            "session_id, seq, id, role, content_json, tool_calls, "
                            "tool_call_id, created_at, generation_json, author_json"
                        )
                        values: tuple = (
                            session_id,
                            seq + offset,
                            message.id,
                            message.role,
                            parts_to_json(message),
                            _tool_calls_to_json(()),
                            message.tool_call_id,
                            message.created_at or now,
                            generation_to_json(message),
                            author_to_json(message.author),
                        )
                        if attributed:
                            columns += ", participant_id"
                            values += (message.participant_id or agent_participant,)
                        if SCHEMA_VERSION >= TURN_PARTICIPANT_STATE_SCHEMA_VERSION:
                            columns += ", turn_id"
                            values += (turn_id,)
                        placeholders = ", ".join("?" for _ in values)
                        await conn.execute(
                            f"INSERT INTO messages ({columns}) VALUES ({placeholders})", values
                        )
                    await conn.execute(
                        "UPDATE sessions SET updated_at = ? WHERE id = ?", (now, session_id)
                    )
                if cancelled.rowcount:
                    await self._settle_turn_board_work(conn, turn_id, "cancelled", finished_at)
                await conn.commit()
                return True
            except BaseException:
                await conn.rollback()
                raise

    async def get_user_input_resolution(
        self, session_id: str, request_id: str
    ) -> UserInputResolutionRecord | None:
        async with self._connect() as conn:
            cursor = await conn.execute(
                "SELECT session_id, request_id, turn_id, actor_kind, actor_id, outcome, "
                "created_at FROM user_input_resolutions "
                "WHERE session_id = ? AND request_id = ?",
                (session_id, request_id),
            )
            row = await cursor.fetchone()
        if row is None:
            return None
        return UserInputResolutionRecord(
            session_id=row["session_id"],
            request_id=row["request_id"],
            turn_id=row["turn_id"],
            actor=Author(kind=row["actor_kind"], id=row["actor_id"]),
            outcome=UserInputOutcome(row["outcome"]),
            created_at=row["created_at"],
        )

    async def record_user_input_event_mark(
        self, turn_id: str, session_id: str, last_event_id: int
    ) -> None:
        if last_event_id < 0:
            raise ValueError("event mark must be a nonnegative sequence id")
        async with self._connect() as conn:
            await conn.execute(
                "INSERT INTO user_input_event_marks (turn_id, session_id, last_event_id, "
                "updated_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(turn_id) DO UPDATE SET last_event_id = excluded.last_event_id, "
                "updated_at = excluded.updated_at",
                (turn_id, session_id, last_event_id, self._clock.now().isoformat()),
            )
            await conn.commit()

    async def get_user_input_event_mark(self, turn_id: str) -> int | None:
        async with self._connect() as conn:
            cursor = await conn.execute(
                "SELECT last_event_id FROM user_input_event_marks WHERE turn_id = ?",
                (turn_id,),
            )
            row = await cursor.fetchone()
        return int(row["last_event_id"]) if row is not None else None

    async def active_turn_for_session(self, session_id: str) -> Turn | None:
        async with self._connect() as conn:
            cursor = await conn.execute(
                """
                SELECT * FROM turns WHERE session_id = ? AND status = 'running'
                """,
                (session_id,),
            )
            row = await cursor.fetchone()
        if row is None:
            return None
        return self._row_to_turn(row)

    async def mark_orphans(
        self,
        *,
        reason: str,
        detail: str,
        finished_at: str,
        source: Author,
    ) -> int:
        async with self._agent_transaction() as conn:
            running = await (
                await conn.execute("SELECT id FROM turns WHERE status = 'running'")
            ).fetchall()
            live_cli = [row["id"] for row in running if self._cli_turn_is_live(row["id"])]
            delegation = SCHEMA_VERSION >= DELEGATION_SCHEMA_VERSION
            exclusion = (
                "AND id NOT IN (SELECT turn_id FROM delegation_turn_dispatch)" if delegation else ""
            )
            rows = await (
                await conn.execute(
                    f"""
                UPDATE turns
                SET status = 'failed', reason = ?, detail = ?, finished_at = ?,
                    source_kind = ?, source_id = ?
                WHERE status = 'running'
                  AND id NOT IN (SELECT value FROM json_each(?))
                  AND id NOT IN (SELECT turn_id FROM user_input_checkpoints)
                  AND id NOT IN (SELECT turn_id FROM session_branch_dispatch)
                  {exclusion}
                RETURNING id, session_id
                """,
                    (reason, detail, finished_at, source.kind, source.id, json.dumps(live_cli)),
                )
            ).fetchall()
            for row in rows:
                if (
                    SCHEMA_VERSION >= BACKEND_ERROR_HISTORY_SCHEMA_VERSION
                    and reason == "backend_error"
                ):
                    await self._place_backend_error(conn, row["session_id"], row["id"])
                if delegation:
                    await self._terminalize_assignment(
                        conn,
                        row["session_id"],
                        AssignmentDisposition(
                            AssignmentStatus.failed,
                            reason="Worker execution was interrupted by a service restart.",
                        ),
                    )
            return len(rows)

    @staticmethod
    def _row_to_turn(row) -> Turn:
        kind, producer_id = row["source_kind"], row["source_id"]
        encoded = row["execution_json"] if "execution_json" in row.keys() else None
        execution = None
        if encoded is not None:
            data = json.loads(encoded)
            role_values = data["role_values"]
            execution = TurnExecution(
                participant_id=data["participant_id"],
                model=data["model"],
                role_ids=tuple(data["role_ids"]),
                role_values=AgentSettingValues(**role_values) if role_values is not None else None,
            )
        return Turn(
            id=row["id"],
            session_id=row["session_id"],
            status=row["status"],  # type: ignore[arg-type]
            reason=row["reason"],
            error_kind=row["error_kind"],
            detail=row["detail"],
            backend_id=row["backend_id"],
            input_message_id=row["input_message_id"],
            started_at=row["started_at"],
            finished_at=row["finished_at"],
            source=Author(kind=kind, id=producer_id)
            if row["status"] == "failed" and kind is not None and producer_id is not None
            else None,
            execution=execution,
            participant_id=row["participant_id"] if "participant_id" in row.keys() else None,
            max_steps_override=(
                row["max_steps_override"] if "max_steps_override" in row.keys() else None
            ),
        )

    async def list(
        self,
        limit: int,
        cursor: str | None = None,
        agent_id: str | None = None,
        *,
        project_id: str | None = None,
    ) -> Page[SessionSummary]:
        async with self._connect() as conn:
            conditions: list[str] = []
            params: list[str | int] = []
            if agent_id is not None:
                # The v6 migration kept the original filter key alongside the
                # durable reference, which can differ on historical rows.
                conditions.append("(s.agent_ref = ? OR s.agent_id = ?)")
                params.extend([agent_id, agent_id])
            if project_id is not None:
                conditions.append("s.project_id = ?")
                params.append(project_id)
            if cursor is not None:
                cursor_updated, cursor_id = _parse_cursor(cursor)
                conditions.append("(updated_at < ? OR (updated_at = ? AND id < ?))")
                params.extend([cursor_updated, cursor_updated, cursor_id])
            query = """
                SELECT
                    s.id,
                    s.agent_ref AS agent_id,
                    s.title,
                    s.created_at,
                    s.updated_at,
                    COALESCE((SELECT MAX(seq) FROM messages m WHERE m.session_id = s.id),
                             (SELECT edge.message_position FROM session_lineage edge
                              WHERE edge.session_id = s.id), 0) AS message_count
                FROM sessions s
            """
            if SCHEMA_VERSION < BRANCH_SCHEMA_VERSION:
                query = query.replace(
                    "(SELECT edge.message_position FROM session_lineage edge\n"
                    "                              WHERE edge.session_id = s.id)",
                    "NULL",
                )
            if conditions:
                query += " WHERE " + " AND ".join(conditions)
            query += " ORDER BY s.updated_at DESC, s.id DESC LIMIT ?"
            params.append(limit + 1)

            cursor_obj = await conn.execute(query, params)
            rows = await cursor_obj.fetchall()

            has_more = len(rows) > limit
            page_rows = rows[:limit]
            participants = await self._session_participants(conn, [row["id"] for row in page_rows])
            next_cursor: str | None = None
            if page_rows and has_more:
                last = page_rows[-1]
                next_cursor = f"{last['updated_at']}|{last['id']}"

            return Page(
                items=tuple(
                    SessionSummary(
                        id=row["id"],
                        agent_id=row["agent_id"],
                        title=row["title"],
                        created_at=row["created_at"],
                        updated_at=row["updated_at"],
                        message_count=int(row["message_count"]),
                        role_ids=next(
                            (
                                participant.role_ids
                                for participant in participants.get(row["id"], ())
                                if participant.kind == "agent"
                            ),
                            (),
                        ),
                    )
                    for row in page_rows
                ),
                cursor=next_cursor,
            )

    async def set_title(self, session_id: str, title: str) -> None:
        await self.update_session(session_id, title=title)

    async def update_session(
        self,
        session_id: str,
        *,
        title: str | None = None,
        project_id: str | None = None,
        update_project: bool = False,
        workspace_id: str | None = None,
        panel: SessionPanel | None = None,
    ) -> None:
        async with self._agent_transaction() as conn:
            cursor = await conn.execute(
                "SELECT project_id FROM sessions WHERE id = ?", (session_id,)
            )
            session_row = await cursor.fetchone()
            if session_row is None:
                raise SessionNotFound(session_id)
            current_project_id = session_row["project_id"]
            project_changed = update_project and project_id != current_project_id
            if project_changed and current_project_id is not None:
                current_project_cursor = await conn.execute(
                    "SELECT workspace_id FROM projects WHERE id = ?", (current_project_id,)
                )
                current_project_row = await current_project_cursor.fetchone()
                if (
                    current_project_row is None
                    or current_project_row["workspace_id"] != workspace_id
                ):
                    raise ProjectNotFound(current_project_id)
            if project_changed and project_id is not None:
                project_cursor = await conn.execute(
                    "SELECT workspace_id FROM projects WHERE id = ?", (project_id,)
                )
                project_row = await project_cursor.fetchone()
                if project_row is None or project_row["workspace_id"] != workspace_id:
                    raise ProjectNotFound(project_id)
            if project_changed:
                active_cursor = await conn.execute(
                    """SELECT id FROM turns WHERE session_id = ? AND status = 'running'
                       UNION ALL
                       SELECT turn_id FROM user_input_checkpoints WHERE session_id = ?
                       LIMIT 1""",
                    (session_id, session_id),
                )
                active_row = await active_cursor.fetchone()
                if active_row is not None:
                    raise SessionBusy(session_id, active_row[0])
                if await self._compaction_reserved(conn, session_id):
                    raise SessionBusy(session_id)

            assignments: list[str] = []
            values: list[object] = []
            if title is not None:
                assignments.append("title = ?")
                values.append(title)
                if SCHEMA_VERSION >= TASK_SESSION_LINK_SCHEMA_VERSION:
                    assignments.append("task_title_eligible = 0")
            if project_changed:
                assignments.append("project_id = ?")
                values.append(project_id)
            if panel is not None:
                assignments.extend(("panel_open = ?", "panel_tab = ?"))
                values.extend((int(panel.open), panel.tab))
            if title is not None or project_changed:
                assignments.append("updated_at = ?")
                values.append(self._clock.now().isoformat())
            if assignments:
                values.append(session_id)
                await conn.execute(
                    f"UPDATE sessions SET {', '.join(assignments)} WHERE id = ?", values
                )

    async def get_session_panel(self, session_id: str) -> SessionPanel:
        async with self._connect() as conn:
            cursor = await conn.execute(
                "SELECT panel_open, panel_tab FROM sessions WHERE id = ?", (session_id,)
            )
            row = await cursor.fetchone()
            if row is None:
                raise SessionNotFound(session_id)
            return SessionPanel(bool(row["panel_open"]), row["panel_tab"])

    async def set_session_panel(self, session_id: str, panel: SessionPanel) -> None:
        await self.update_session(session_id, panel=panel)

    async def _deletion_members(self, conn: aiosqlite.Connection, session_id: str):
        assignment = (
            "EXISTS(SELECT 1 FROM delegated_assignments WHERE child_session_id = tree.id "
            "AND status = 'active')"
            if SCHEMA_VERSION >= DELEGATION_SCHEMA_VERSION
            else "0"
        )
        rows = await (
            await conn.execute(
                f"""
            WITH RECURSIVE subtree(id, depth) AS (
                SELECT id, 0 FROM sessions WHERE id = ?
                UNION ALL
                SELECT edge.session_id, tree.depth + 1
                FROM subtree AS tree
                JOIN session_lineage AS edge ON edge.parent_session_id = tree.id
            )
            SELECT tree.id, s.project_id,
                   {assignment} AS delegating,
                   EXISTS(SELECT 1 FROM turns WHERE session_id = tree.id
                          AND status = 'running') AS turning,
                   EXISTS(SELECT 1 FROM compaction_reservations
                          WHERE session_id = tree.id) AS compacting,
                   EXISTS(SELECT 1 FROM command_invocations WHERE session_id = tree.id
                          AND status = 'running') AS commanding
            FROM subtree AS tree JOIN sessions AS s ON s.id = tree.id
            ORDER BY tree.depth DESC, tree.id
            """,
                (session_id,),
            )
        ).fetchall()
        if not rows:
            raise SessionNotFound(session_id)
        return rows

    async def _check_deletion(self, conn, session_id, members, workspace_id) -> None:
        for project_id in {row["project_id"] for row in members} - {None}:
            if workspace_id is None:
                raise SessionNotFound(session_id)
            await self._require_project(conn, project_id, workspace_id=workspace_id)
        blockers = tuple(row["id"] for row in members if row["delegating"])
        if blockers:
            raise SessionBranchError(
                "session_active_assignments", 409, blocking_session_ids=blockers
            )
        if any(row["turning"] or row["compacting"] or row["commanding"] for row in members):
            raise SessionBranchError("session_busy", 409)

    async def preview_deletion(self, session_id: str, workspace_id: str | None) -> tuple[int, str]:
        async with self._connect() as conn:
            await conn.execute("BEGIN")
            members = await self._deletion_members(conn, session_id)
            await self._check_deletion(conn, session_id, members, workspace_id)
            return len(members), self._branch_hash([row["id"] for row in members])

    async def delete(
        self,
        session_id: str,
        *,
        confirmation: str | None = None,
        workspace_id: str | None = None,
        protect_busy: bool = False,
    ) -> tuple[str, ...]:
        async with self._agent_transaction() as conn:
            members = await self._deletion_members(conn, session_id)
            if confirmation is None:
                if any(row["delegating"] for row in members):
                    await self._check_deletion(conn, session_id, members, workspace_id)
                if len(members) > 1:
                    raise SessionBranchError("session_has_descendants", 409)
                if protect_busy and members[0]["turning"]:
                    raise SessionBranchError("session_busy", 409)
            else:
                await self._check_deletion(conn, session_id, members, workspace_id)
                if confirmation != self._branch_hash([row["id"] for row in members]):
                    raise SessionBranchError("session_subtree_changed", 409)
            ids = [(row["id"],) for row in members]
            await conn.executemany("DELETE FROM sessions WHERE id = ?", ids)
            await conn.executemany("DELETE FROM turns WHERE session_id = ?", ids)
            return tuple(row["id"] for row in members)

    async def resolve_id(self, prefix: str) -> str:
        async with self._connect() as conn:
            cursor = await conn.execute(
                "SELECT id FROM sessions WHERE id LIKE ? ORDER BY id",
                (prefix + "%",),
            )
            rows = await cursor.fetchall()
            matches = [row["id"] for row in rows if row["id"].startswith(prefix)]
            if not matches:
                raise SessionNotFound(prefix)
            if len(matches) > 1:
                raise AmbiguousSessionId(prefix, len(matches))
            return matches[0]

    async def schema_version(self) -> int:
        async with self._connect() as conn:
            cursor = await conn.execute("PRAGMA user_version")
            row = await cursor.fetchone()
            return int(row[0]) if row is not None else 0

    async def count_sessions(self) -> int:
        async with self._connect() as conn:
            cursor = await conn.execute("SELECT COUNT(*) AS n FROM sessions")
            row = await cursor.fetchone()
            return int(row["n"]) if row is not None else 0

    async def count_messages(self) -> int:
        async with self._connect() as conn:
            cursor = await conn.execute("SELECT COUNT(*) AS n FROM messages")
            row = await cursor.fetchone()
            return int(row["n"]) if row is not None else 0

    async def aclose(self) -> None:
        # No persistent connection is held, so closing is a no-op. Kept idempotent
        # to satisfy the SessionStore protocol.
        return None
