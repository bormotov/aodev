"""Deterministic summaries for published scenario documents."""

from textwrap import shorten

from aodev_core.kanban import BoardTaskType


def _excerpt(text: str) -> str:
    return shorten(text, width=220, placeholder="…")


def scenario_result_summary(kind: BoardTaskType, document: dict) -> str:
    if kind == BoardTaskType.IDEAS:
        options = document.get("options", ())
        lines = ["Ideas comparison completed."]
        lines.extend(
            f"Rank {row['rank']}: {_excerpt(row.get('text') or row.get('title') or row['id'])}"
            for row in options
            if row.get("rank") is not None
        )
        unscored = set(document.get("unscored_option_ids", ()))
        lines.extend(
            f"Unscored: {_excerpt(row.get('text') or row.get('title') or row['id'])}"
            for row in options
            if row["id"] in unscored
        )
        if not options:
            lines.append("No options were published.")
    elif kind == BoardTaskType.REVIEW:
        review = document["review"]
        blockers = set(review["open_disagreement_ids"])
        risks = set(review["accepted_risk_ids"])
        lines = [
            f"Review completed after {review['rounds']} round(s).",
            f"Final draft: {_excerpt(review['draft'])}",
        ]
        for thread in review["threads"]:
            if thread["id"] in blockers:
                lines.append(f"Open blocker: {_excerpt(thread['text'])}")
            if thread["id"] in risks:
                lines.append(f"Accepted risk: {_excerpt(thread['text'])}")
        if not blockers:
            lines.append("No open blockers.")
    elif kind == BoardTaskType.DEBATE:
        debate = document["debate"]
        stop = debate["stop_reason"].replace("_", " ")
        lines = [f"Debate completed after {debate['rounds']} round(s) ({stop})."]
        disputes = set(debate["disputes"])
        disputed_ideas = {
            objection["idea_id"]
            for objection in debate["objections"]
            if objection["id"] in disputes
        }
        for idea in debate["survivors"]:
            notes = []
            if idea["id"] in disputed_ideas:
                notes.append("disputed")
            if idea["unexamined"]:
                notes.append("unexamined")
            caveat = f" ({', '.join(notes)})" if notes else ""
            lines.append(f"Surviving proposal{caveat}: {_excerpt(idea['text'])}")
        if not debate["survivors"]:
            lines.append("No proposals survived.")
        if disputes:
            lines.append(f"Outstanding disputes: {len(disputes)}.")
            lines.extend(
                f"Dispute: {_excerpt(objection['argument'])}"
                for objection in debate["objections"]
                if objection["id"] in disputes
            )
    else:
        raise ValueError("scenario summary requires Ideas, Review or Debate")
    failures = len(document.get("failures", ()))
    if failures:
        lines.append(f"Recorded failures or scoring caveats: {failures}.")
    return "\n".join(lines)
