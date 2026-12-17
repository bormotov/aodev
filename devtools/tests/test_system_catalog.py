from aodev_devtools import API_DIR, OPENAPI_PATH, ROOT, _load_yaml
from aodev_devtools.system_catalog import inventory, load_policy, validate_policy


def test_catalog_requires_explicit_current_policies():
    actual = inventory(_load_yaml(OPENAPI_PATH), API_DIR / "schemas", ROOT)
    policy = load_policy()
    assert validate_policy(actual, policy) == []

    actual["operation"].add("unknownOperation")
    actual["field"].add("agent.unclassified")
    actual["option"].remove("server.web_palette")
    assert validate_policy(actual, policy) == [
        "system catalog operation missing policy: unknownOperation",
        "system catalog field missing policy: agent.unclassified",
        "system catalog option stale policy: server.web_palette",
    ]
