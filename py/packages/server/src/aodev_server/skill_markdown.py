"""Read the Markdown body and optional YAML frontmatter shared by Skill readers."""

import re

_FRONTMATTER_END = re.compile(r"^---(?:\n|$)", re.MULTILINE)


def split_skill_markdown(text: str) -> tuple[str | None, str]:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.startswith("---\n"):
        return None, text
    closing = _FRONTMATTER_END.search(text, 4)
    if closing is None:
        raise ValueError("Skill frontmatter is not closed")
    return text[4 : closing.start()], text[closing.end() :].lstrip("\n")
