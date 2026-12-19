import { useMemo, useState } from "react";

import { sortByConfig, type SortConfig } from "../lib/resultsHelpers";

export interface UseSortableDataReturn<T> {
  sortedItems: T[];
  requestSort: (key: string) => void;
  getSortIcon: (key: string) => string | null;
  sortConfig: SortConfig;
}

export const useSortableData = <T>(
  items: T[],
  getSortValue: (item: T, key: string) => string | number | null | undefined,
  config: SortConfig | null = null,
): UseSortableDataReturn<T> => {
  const [sortConfig, setSortConfig] = useState<SortConfig>(
    config ?? { key: null, direction: "ascending" },
  );

  const sortedItems = useMemo(
    () => sortByConfig(items, sortConfig, getSortValue),
    [items, sortConfig, getSortValue],
  );

  const requestSort = (key: string): void => {
    setSortConfig((prev) => ({
      key,
      direction:
        prev.key === key && prev.direction === "ascending"
          ? "descending"
          : "ascending",
    }));
  };

  const getSortIcon = (key: string): string | null => {
    if (sortConfig.key !== key) return null;
    return sortConfig.direction === "ascending" ? " ↑" : " ↓";
  };

  return { sortedItems, requestSort, getSortIcon, sortConfig };
};
