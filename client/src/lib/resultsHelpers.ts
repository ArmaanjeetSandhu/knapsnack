import type { NutrientMap, FoodItem } from "../services/api";

export interface OptimisationApiResult {
  food_items: string[];
  servings: number[];
  overflow_by_nutrient?: Record<string, number>;
  total_overflow?: number;
}

export interface ResultItem {
  food: string;
  servings: number;
  servingSize: number;
  totalServing: number;
  cost: number;
  nutrients: NutrientMap;
}

export interface ResultTotals {
  cost: number;
  nutrients: NutrientMap;
}

export interface ConsistentResults {
  items: ResultItem[];
  totals: ResultTotals;
}

export interface NutrientRow {
  name: string;
  value: number;
  unit: string;
}

export type SortDirection = "ascending" | "descending";

export interface SortConfig {
  key: string | null;
  direction: SortDirection;
}

export const bankersRound = (num: number, decimalPlaces = 0): number => {
  const m = Math.pow(10, decimalPlaces);
  const n = +(decimalPlaces ? num * m : num).toFixed(8);
  const i = Math.floor(n);
  const f = n - i;
  const e = 1e-8;
  const roundedToEven = i % 2 === 0 ? i : i + 1;
  const r = f > 0.5 - e && f < 0.5 + e ? roundedToEven : Math.round(n);
  return decimalPlaces ? r / m : r;
};

export const calculateConsistentResults = (
  results: OptimisationApiResult,
  selectedFoods: FoodItem[],
): ConsistentResults => {
  const totals: ResultTotals = { cost: 0, nutrients: {} };

  const items = results.food_items
    .map((foodName, index): ResultItem | null => {
      const rawServings = results.servings[index];
      const roundedServings = bankersRound(rawServings, 1);
      if (roundedServings <= 0) return null;

      const food = selectedFoods.find((f) => f.description === foodName);
      if (!food) return null;

      const servingSize = Number.parseFloat(String(food.servingSize)) || 100;
      const totalServing = roundedServings * servingSize;
      const price = Number.parseFloat(String(food.price ?? 0)) || 0;
      const cost = roundedServings * price;
      totals.cost += cost;

      const itemNutrients: NutrientMap = {};
      Object.entries(food.nutrients).forEach(([key, value]) => {
        const nutrientValue = (value * totalServing) / 100;
        itemNutrients[key] = nutrientValue;
        totals.nutrients[key] = (totals.nutrients[key] ?? 0) + nutrientValue;
      });

      return {
        food: foodName,
        servings: roundedServings,
        servingSize,
        totalServing,
        cost,
        nutrients: itemNutrients,
      };
    })
    .filter((item): item is ResultItem => item !== null);

  return { items, totals };
};

export const sortByConfig = <T>(
  items: T[],
  config: SortConfig,
  getSortValue: (item: T, key: string) => string | number | null | undefined,
): T[] => {
  const key = config.key;
  if (!key) return [...items];

  return [...items].sort((a, b) => {
    const aValue = getSortValue(a, key);
    const bValue = getSortValue(b, key);

    if (aValue == null || bValue == null) return 0;
    if (aValue < bValue) return config.direction === "ascending" ? -1 : 1;
    if (aValue > bValue) return config.direction === "ascending" ? 1 : -1;
    return 0;
  });
};

export const formatValue = (value: number): number => value;
