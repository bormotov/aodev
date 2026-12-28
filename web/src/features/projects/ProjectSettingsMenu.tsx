import { routeHref } from "../../app/routes";
import { Menu } from "../../components/overlays";
import { text as ui } from "../../strings";
import type { Project } from "./useProjects";

export function ProjectSettingsMenu({
  project,
  closeNavigation,
}: {
  project: Pick<Project, "id" | "name">;
  closeNavigation?: () => void;
}) {
  return (
    <Menu.Root>
      <Menu.Trigger asChild>
        <button
          type="button"
          className="icon-btn project-settings-trigger"
          aria-label={ui.projectSettingsFor(project.name)}
          title={ui.projectSettingsFor(project.name)}
        >
          <span aria-hidden="true">···</span>
        </button>
      </Menu.Trigger>
      <Menu.Content>
        <Menu.Item asChild>
          <a
            href={routeHref({ name: "projects", projectId: project.id })}
            onClick={closeNavigation}
          >
            {ui.projectSettings}
          </a>
        </Menu.Item>
      </Menu.Content>
    </Menu.Root>
  );
}
