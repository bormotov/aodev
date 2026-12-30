/** Order changes by declared creation date, undated entries last, then full name. */
export function orderChanges<
  T extends { name: string; created?: string | null },
>(items: readonly T[]): T[] {
  return [...items].sort((left, right) => {
    const leftCreated = left.created ?? null;
    const rightCreated = right.created ?? null;
    if (leftCreated && rightCreated) {
      if (leftCreated !== rightCreated)
        return rightCreated.localeCompare(leftCreated);
    } else if (leftCreated) {
      return -1;
    } else if (rightCreated) {
      return 1;
    }
    return left.name.localeCompare(right.name);
  });
}
