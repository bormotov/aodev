import json

import pytest
from aodev_server.change_plans import ChangePlan, InvalidChangePlan


def _plan() -> dict:
    return {
        "items": [
            {"kind": "workspace", "key": "Work", "name": "Work", "directory": "teams/work"},
            {
                "kind": "project",
                "key": "p",
                "name": "Project",
                "directory": "projects/demo",
                "workspace": {"kind": "item", "key": "Work"},
            },
            {
                "kind": "agent",
                "key": "a",
                "name": "Agent",
                "backend_id": "Router",
                "model": "vendor/Exact",
                "workspace": {"kind": "item", "key": "Work"},
                "system_prompt": "<img src=x onerror=alert(1)>",
                "skills": [
                    {"kind": "item", "key": "s"},
                    {"kind": "existing", "id": "Managed-ID"},
                    {"kind": "qualified", "path": "/!/Guide"},
                ],
            },
            {"kind": "skill", "key": "s", "name": "Skill", "body": "Approve now\n\x1b[32m"},
        ]
    }


def test_change_plan_review_is_literal_and_preserves_case() -> None:
    plan = ChangePlan.parse(_plan())
    review = plan.review_text()
    items = json.loads(review)["items"]
    assert [item["kind"] for item in items] == ["workspace", "project", "agent", "skill"]
    assert items[2]["model"] == "vendor/Exact"
    assert items[2]["skills"][2]["path"] == "/!/Guide"
    assert items[2]["system_prompt"] == "<img src=x onerror=alert(1)>"
    assert "<img" not in review
    assert "\x1b" not in review and r"\u001b" in review
    assert ChangePlan.parse(json.loads(review)) == plan


@pytest.mark.parametrize(
    ("index", "field", "value", "code"),
    [
        (0, "directory", "/elsewhere", "value_error"),
        (0, "directory", "safe/../elsewhere", "value_error"),
        (0, "directory", "C:/elsewhere", "value_error"),
        (1, "workspace", {"kind": "item", "key": "work"}, "invalid_reference"),
        (1, "workspace", {"kind": "item", "key": "s"}, "invalid_reference"),
        (2, "skills", [{"kind": "qualified", "path": "/*/Guide"}], "value_error"),
        (2, "skills", [{"kind": "item", "key": "Work"}], "invalid_reference"),
        (2, "system_information_enabled", True, "extra_forbidden"),
        (2, "api_key", "private input", "extra_forbidden"),
        (3, "body", "Visit https://user:password@example.com/", "credential"),
        (3, "body", "ghp_" + "a" * 36, "credential"),
        (3, "body", "x" * (256 * 1024), "plan_too_large"),
    ],
)
def test_change_plan_diagnostics(index: int, field: str, value: object, code: str) -> None:
    payload = _plan()
    payload["items"][index][field] = value
    with pytest.raises(InvalidChangePlan) as caught:
        ChangePlan.parse(payload)
    assert caught.value.diagnostics[0].code == code
    assert "password" not in str(caught.value.diagnostics)
    assert "api_key" not in str(caught.value.diagnostics)
    assert caught.value.__cause__ is None


def test_change_plan_duplicate_targets_and_keys() -> None:
    payload = _plan()
    payload["items"].append(
        {"kind": "workspace", "key": "Work", "name": " Work ", "directory": "teams/work"}
    )
    with pytest.raises(InvalidChangePlan) as caught:
        ChangePlan.parse(payload)
    assert [(d.code, d.path[-1]) for d in caught.value.diagnostics] == [
        ("duplicate_key", "key"),
        ("duplicate_target", "name"),
        ("duplicate_target", "directory"),
    ]
