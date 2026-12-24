import { expect, it } from "vitest";
import { catalogSort, orderByName, orderCatalog } from "./catalogOrdering";

it("sorts names naturally with stable ordinal IDs and leaves the input intact", () => {
  const items = [
    { id: "z", name: "Tool 10" },
    { id: "b", name: "tool 02" },
    { id: "C", name: "TOOL 2" },
    { id: "apple", name: "" },
    { id: "a", name: "Ápple" },
  ];
  expect(orderCatalog(items).map(({ id }) => id)).toEqual([
    "a",
    "apple",
    "C",
    "b",
    "z",
  ]);
  expect(items.map(({ id }) => id)).toEqual(["z", "b", "C", "apple", "a"]);
});

it("sorts qualified references by display name and stable identity", () => {
  const refs = [
    ["/w/p/Review", "Review"],
    ["/Review", "review"],
    ["/a", "apple"],
  ];
  expect(
    orderByName(
      refs,
      ([id]) => id,
      ([, name]) => name,
    ),
  ).toEqual([refs[2], refs[1], refs[0]]);
  expect(catalogSort(["skills"])).toBeUndefined();
  expect(catalogSort(["skills", "catalog-name-sort"])).toBe("name");
});
