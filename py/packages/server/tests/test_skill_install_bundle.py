from __future__ import annotations

import base64
from hashlib import sha1

import pytest
from aodev_server.skill_installation import bundle
from aodev_server.skill_installation.bundle import SkipWarning, load_skill_bundle
from aodev_server.skill_installation.github import InvalidSkillSource
from test_skill_install_github import FOLDER, ORIGIN, TREE, directory, fixture, source, tree

HEADER = b"---\nname: ' review '\ndescription: Review code\n---\n"
MODES = {"symlink.md": "120000", "tool.txt": "100755", "vendor": "160000"}


def canned_skill(entry: bytes, *, path: str = "SKILL.md", **files: bytes):
    parts = {path: entry, **files}
    results = fixture()
    root = []
    nested = []
    for relative, content in parts.items():
        sha = sha1(content, usedforsecurity=False).hexdigest()
        mode = MODES.get(relative, "100644")
        location = relative.split("/")
        rows = root if len(location) == 1 else nested
        rows.append({"path": location[-1], "mode": mode, "sha": sha, "size": len(content)})
        if mode == "100644":
            results[f"/git/blobs/{sha}".encode()] = {
                "sha": sha,
                "size": len(content),
                "encoding": "base64",
                "content": base64.b64encode(content).decode(),
            }
    if nested:
        root.append(directory("references"))
        results[f"/git/trees/{FOLDER}".encode()] = tree(FOLDER, *nested)
    results[f"/git/trees/{TREE}".encode()] = tree(TREE, *root)
    return source(results)


async def test_collects_transitive_references_without_copying_unreferenced_files():
    body = b"Read [the guide][guide] and `references/table.csv`.\n\n[guide]: references/guide.md\n"
    guide = b"[Design](../design.txt)\n[Skill](../SKILL.md)\n[CSV](table.csv)\n"
    github = canned_skill(
        HEADER + body,
        **{
            "references/guide.md": guide,
            "references/table.csv": b"letters,numbers\na,1\n",
            "design.txt": b"design",
            "other.md": b"unreferenced",
        },
    )

    reviewed = await load_skill_bundle(github, ORIGIN)

    assert (reviewed.name, reviewed.description, reviewed.body) == (
        "review",
        "Review code",
        body.decode(),
    )
    assert {file.path: file.content for file in reviewed.files} == {
        "SKILL.md": HEADER + body,
        "references/guide.md": guide,
        "references/table.csv": b"letters,numbers\na,1\n",
        "design.txt": b"design",
    }
    assert reviewed.warnings == ()


async def test_lists_why_references_were_skipped():
    references = {
        "execute.sh": "script",
        "looks-like-text.txt": "script",
        "tool.txt": "executable",
        "image.png": "binary",
        "bad.txt": "binary",
        "control.txt": "binary",
        "symlink.md": "symlink",
        "vendor": "submodule",
        "missing.txt": "missing",
        "container.html": "unsupported_type",
        "../outside.md": "unsafe_path",
        "%2e%2e/outside.md": "unsafe_path",
        "references%2Ftable.csv": "unsafe_path",
        "/etc/passwd": "unsafe_path",
        ".installer.json": "unsafe_path",
        "https://elsewhere.invalid/file.md": "external",
        "javascript:danger": "external",
    }
    body = " ".join(f"[file]({path})" for path in references).encode()
    github = canned_skill(
        HEADER + body,
        **{
            "execute.sh": b"echo hello\n",
            "looks-like-text.txt": b"#!/bin/sh\n",
            "tool.txt": b"script",
            "image.png": b"binary",
            "bad.txt": b"\xff",
            "control.txt": b"hello\x00",
            "symlink.md": b"elsewhere",
            "vendor": b"submodule",
            "container.html": b"data",
        },
    )

    reviewed = await load_skill_bundle(github, ORIGIN)

    assert [file.path for file in reviewed.files] == ["SKILL.md"]
    assert set(reviewed.warnings) == {
        SkipWarning(path, reason) for path, reason in references.items()
    }


async def test_rejects_case_and_unicode_aliases_and_reserved_entry_path():
    body = (
        b"[one](Guide.md) [two](guide.md) [three](Caf%C3%A9.md) "
        b"[four](Cafe%CC%81.md) [five](SKILL.md)"
    )
    github = canned_skill(
        HEADER + body,
        path="manifest.md",
        **{name: b"text" for name in ("Guide.md", "guide.md", "Café.md", "Café.md", "SKILL.md")},
    )

    reviewed = await load_skill_bundle(github, ORIGIN + "/blob/main/manifest.md")

    assert [file.path for file in reviewed.files] == ["SKILL.md", "Guide.md", "Café.md"]
    assert reviewed.warnings == (
        SkipWarning("guide.md", "unsafe_path"),
        SkipWarning("Cafe%CC%81.md", "unsafe_path"),
        SkipWarning("SKILL.md", "unsafe_path"),
    )


@pytest.mark.parametrize(
    "header",
    [
        b"No frontmatter\n",
        b"---\nname: reviewed\n---\n",
        b"---\nname: ' '\ndescription: yes\n---\n",
        b"---\nname: reviewed\ndescription: \xff\n---\n",
        b"---\nname: reviewed\ndescription: text\nrecursive: &r [*r]\n---\n",
        b"---\nname: reviewed\ndescription: text\n",
    ],
)
async def test_requires_importable_entry(header):
    with pytest.raises(InvalidSkillSource):
        await load_skill_bundle(canned_skill(header), ORIGIN)


async def test_preserves_entry_bytes_and_reviews_the_body_disk_discovery_will_read():
    raw = b"---\r\nname: review\r\ndescription: |\r\n  ---\r\n---\r\n\r\nbody\r\n"

    reviewed = await load_skill_bundle(canned_skill(raw), ORIGIN)

    assert reviewed.description == "---\n"
    assert reviewed.body == "body\n"
    assert reviewed.files[0].content == raw


@pytest.mark.parametrize("limit", ["MAX_FILES", "MAX_BUNDLE_BYTES", "_MAX_REFERENCES"])
async def test_limit_exhaustion_prevents_an_incomplete_review(monkeypatch, limit):
    body = b"[a](one.md) [b](two.md)\n"
    value = len(HEADER + body) + 1 if limit == "MAX_BUNDLE_BYTES" else 1
    monkeypatch.setattr(bundle, limit, value)
    github = canned_skill(HEADER + body, **{"one.md": b"one", "two.md": b"two"})

    with pytest.raises(InvalidSkillSource, match="limit"):
        await load_skill_bundle(github, ORIGIN)
