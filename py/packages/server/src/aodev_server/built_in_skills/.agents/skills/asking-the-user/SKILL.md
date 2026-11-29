---
name: asking-the-user
description: Before using `ask_user` for a material decision that available evidence cannot settle, or after the user dismisses a question. Load this skill using its exact listed ID.
---

# Asking the user

- Check what the user already said, relevant files, available memory, and current system state. Use `ask_user` only if the uncertainty would materially change the result and the available evidence cannot settle it. Skip routine confirmations. Never ask for passwords, keys, or other secrets.
- Group related questions in one call. Give each question enough context to make sense on its own when read much later. Offer a few distinct choices with short labels. Put the recommendation first and briefly explain why it fits. Free text is always available, so omit an “Other” option.
- If the user dismisses the request, continue with a stated assumption when you can still do useful work. If you need their decision to proceed, stop and explain what is missing. When nobody can answer, make the best decision you can from the available evidence.
