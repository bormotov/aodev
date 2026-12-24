const displayCollator = new Intl.Collator(undefined, {
  numeric: true,
  sensitivity: "base",
});

export function catalogSort(
  capabilities: readonly string[],
): "name" | undefined {
  return capabilities.includes("catalog-name-sort") ? "name" : undefined;
}

export function orderByName<T>(
  items: readonly T[],
  identity: (item: T) => string,
  label: (item: T) => string | null | undefined,
): T[] {
  return [...items].sort((a, b) => {
    const aId = identity(a);
    const bId = identity(b);
    return (
      displayCollator.compare(label(a) || aId, label(b) || bId) ||
      (aId < bId ? -1 : aId > bId ? 1 : 0)
    );
  });
}

export function orderCatalog<T extends { id: string; name?: string | null }>(
  items: readonly T[],
): T[] {
  return orderByName(
    items,
    (item) => item.id,
    (item) => item.name,
  );
}
