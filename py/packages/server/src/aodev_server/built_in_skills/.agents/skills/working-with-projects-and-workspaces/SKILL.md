---
name: working-with-projects-and-workspaces
description: Load when a user needs to set up a workspace or project chat for a folder, or project Skills disappear after a directory change.
---

# Set up workspaces and project chats

- To select the active workspace, set `workspace.root` to an existing absolute directory in `System → Workspace` or the startup TOML file. Restart the server for the startup setting to take effect. A different canonical root selects a different workspace.
- In `Projects → Workspace-relative directory (optional)`, set the folder inside the workspace. Leave the field blank for a project that groups chats without a project Skill directory. In `New chat → Project`, select the project for the chat.
- To fix a moved folder, open the top-level `Projects` page and edit the project's saved directory. Saving this field applies on the next turn. If the directory is unavailable, the chat retains its project link and can fall back to eligible workspace, managed global, and built-in Skills. If the owning workspace is unavailable, only global and built-in sources are eligible. The tool working directory does not change the chat's project.
- To confirm a named project, use `system_get` with kind `project` and its ID, or `system_list` with kind `project` to find it. Use `system_list` with kind `config` for the effective workspace root when asked. Give the setup or repair steps once you have enough information.
