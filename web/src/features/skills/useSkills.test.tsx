// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { createApi } from "../../api/client";
import { useSkills } from "./useSkills";

const skill = (id: string, name = id) => ({
  id,
  name,
  description: `${name} description`,
  body: "",
});

function Harness({
  api,
  selected = [],
}: {
  api: ReturnType<typeof createApi>;
  selected?: string[];
}) {
  const result = useSkills(api, "server", selected);
  return (
    <>
      <ul>
        {result.skills.map((item) => (
          <li key={item.id}>{item.name}</li>
        ))}
      </ul>
      {selected.map((id) => (
        <p key={id}>{result.selectedById.get(id)?.name ?? id}</p>
      ))}
      <button type="button" onClick={() => void result.query.fetchNextPage()}>
        More
      </button>
      {result.query.isError && (
        <button type="button" onClick={() => void result.query.refetch()}>
          Retry
        </button>
      )}
    </>
  );
}

afterEach(cleanup);

it("loads pages without duplicate rows and resolves selected IDs outside loaded pages", async () => {
  const get = vi.fn(
    async (
      path: string,
      options?: {
        params?: { query?: { cursor?: string }; path?: { skill_id?: string } };
      },
    ) => {
      if (path === "/skills/{skill_id}")
        return {
          data: skill(options?.params?.path?.skill_id ?? "", "Unloaded"),
        };
      return options?.params?.query?.cursor
        ? { data: { items: [skill("two"), skill("one")], next_cursor: null } }
        : { data: { items: [skill("one")], next_cursor: "next" } };
    },
  );
  const api = { GET: get } as unknown as ReturnType<typeof createApi>;
  render(
    <QueryClientProvider client={new QueryClient()}>
      <Harness api={api} selected={["outside"]} />
    </QueryClientProvider>,
  );
  expect(await screen.findByText("Unloaded")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "More" }));
  expect(await screen.findByText("two")).toBeTruthy();
  expect(screen.getAllByText("one")).toHaveLength(1);
  expect(get).toHaveBeenCalledWith("/skills/{skill_id}", {
    params: { path: { skill_id: "outside" } },
  });
});

it("allows retry after a page request fails", async () => {
  let failed = false;
  const get = vi.fn(async () => {
    if (!failed) {
      failed = true;
      throw new Error("offline");
    }
    return { data: { items: [], next_cursor: null } };
  });
  render(
    <QueryClientProvider
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
    >
      <Harness api={{ GET: get } as unknown as ReturnType<typeof createApi>} />
    </QueryClientProvider>,
  );
  expect(await screen.findByRole("button", { name: "Retry" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByRole("button", { name: "More" })).toBeTruthy();
});
