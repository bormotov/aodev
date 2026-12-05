# Design

## Context

`exec` obtains the executable from the first parsed token and resolves the working directory before calling the subprocess adapter. CPython can report `ENOENT` if the executable or its interpreter is missing, or if the working directory disappears before launch. In a local check, the exception's filename was `for` for the missing launch target and the directory path for a missing working directory.

## Goals / Non-Goals

The diagnostic should identify the executable or working directory from the reported launch failure. This applies to every executable name, including names that are also shell keywords.

## Decisions

- Use the directory validation error or, after validation, compare the structured `ENOENT` filename against the resolved working directory and parsed executable at the existing launch boundary. Attribute the failure only when the evidence identifies one target. A separate PATH lookup could race with launch or disagree with the child environment.
- Format executable failures with one template, such as “Could not launch executable 'whatever' (file not found).” Derive the label from the basename of the parsed executable. Bound the label, apply the existing credential redaction, and omit it if it is unsafe to display on one line. Keep the full exception, paths, and remaining arguments out of the reply.

## Risks / Trade-offs

The launch can fail with `ENOENT` for an existing executable whose interpreter is missing. “Could not launch” covers that case. When the OS or runtime supplies insufficient information to identify either target, use “Could not launch the executable (file not found)” only for a known executable failure. Use “Process launch failed (file not found)” when the target is ambiguous.
