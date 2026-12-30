"""
Diet optimisation services.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import numpy as np
import numpy.typing as npt
import pulp

from server.config import NUTRIENT_MAP
from server.utils.nutrient_utils import standardise_nutrient_bounds

if TYPE_CHECKING:
    from collections.abc import Sequence

    import pandas as pd

MAX_OVERFLOW = 10


def analyse_feasibility(
    selected_foods: list[dict[str, Any]],
    max_servings: list[float],
    lower_bounds: pd.Series[float] | dict[str, float],
    upper_bounds: pd.Series[float] | dict[str, float],
    nutrient_goals: dict[str, Any],
) -> dict[str, Any]:
    """Analyse whether the selected foods can meet nutrient requirements."""
    lower_bounds_dict, upper_bounds_dict = standardise_nutrient_bounds(
        lower_bounds, upper_bounds
    )

    lower_bound_issues = analyse_lower_bound_feasibility(
        selected_foods, max_servings, lower_bounds_dict, nutrient_goals
    )

    upper_bound_issues = analyse_upper_bound_feasibility(
        selected_foods, upper_bounds_dict, nutrient_goals
    )

    is_lower_bounds_feasible = len(lower_bound_issues) == 0
    is_upper_bounds_feasible = len(upper_bound_issues) == 0
    is_feasible = is_lower_bounds_feasible and is_upper_bounds_feasible

    lower_bound_issues.sort(key=lambda x: x.get("shortfallPercentage", 0), reverse=True)
    upper_bound_issues.sort(key=lambda x: x.get("excessPercentage", 0), reverse=True)

    return {
        "analysis": "Feasibility analysis completed",
        "isLowerBoundsFeasible": is_lower_bounds_feasible,
        "isUpperBoundsFeasible": is_upper_bounds_feasible,
        "isFeasible": is_feasible,
        "lowerBoundIssues": lower_bound_issues,
        "upperBoundIssues": upper_bound_issues,
    }


def _make_lower_bound_issue(
    display_name: str,
    min_value: float,
    max_possible: float,
) -> dict[str, Any] | None:
    """Build a lower bound issue dict if max_possible falls short of min_value. Returns
    None if the bound is satisfied.
    """
    if max_possible >= min_value:
        return None
    shortfall = min_value - max_possible
    return {
        "nutrient": display_name,
        "required": min_value,
        "achievable": max_possible,
        "shortfall": shortfall,
        "shortfallPercentage": (shortfall / min_value) * 100,
    }


def analyse_lower_bound_feasibility(
    selected_foods: list[dict[str, Any]],
    max_servings: list[float],
    lower_bounds: dict[str, float],
    nutrient_goals: dict[str, Any],
) -> list[dict[str, Any]]:
    """Analyse lower bound feasibility for nutrients."""
    lower_bound_issues: list[dict[str, Any]] = []

    for nutrient, min_value in lower_bounds.items():
        if nutrient in ["protein", "carbohydrate", "fats", "fibre"]:
            continue

        max_possible = sum(
            (food["nutrients"].get(nutrient) or 0) * max_servings[i]
            for i, food in enumerate(selected_foods)
        )

        if issue := _make_lower_bound_issue(nutrient, min_value, max_possible):
            lower_bound_issues.append(issue)

    macro_display_names = {
        "protein": "Protein (g)",
        "carbohydrate": "Carbohydrates (g)",
        "fats": "Fats (g)",
        "fibre": "Fibre (g)",
    }

    for nutrient in ["protein", "carbohydrate", "fats", "fibre"]:
        if nutrient not in nutrient_goals:
            continue

        max_possible = sum(
            (food["nutrients"].get(nutrient) or 0) * max_servings[i]
            for i, food in enumerate(selected_foods)
        )

        if issue := _make_lower_bound_issue(
            macro_display_names[nutrient], nutrient_goals[nutrient], max_possible
        ):
            lower_bound_issues.append(issue)

    return lower_bound_issues


def analyse_upper_bound_feasibility(
    selected_foods: list[dict[str, Any]],
    upper_bounds: dict[str, float],
    nutrient_goals: dict[str, Any],
) -> list[dict[str, Any]]:
    """Analyse upper bound feasibility for nutrients. Flags any single food item that
    exceeds a limit on its own at 1 serving.
    """
    upper_bound_issues: list[dict[str, Any]] = []
    checked_nutrients: set[str] = set()

    def check_limit(
        nutrient_name: str,
        limit_value: float,
        display_name_override: str | None = None,
    ) -> None:
        for food in selected_foods:
            val = food["nutrients"].get(nutrient_name)

            if val is not None and val > limit_value:
                excess = val - limit_value
                excess_percentage = (
                    (excess / limit_value) * 100 if limit_value > 0 else 0
                )

                upper_bound_issues.append(
                    {
                        "nutrient": display_name_override or nutrient_name,
                        "foodItem": food.get("description", "Unknown Food Item"),
                        "limit": limit_value,
                        "minimum": val,
                        "excess": excess,
                        "excessPercentage": excess_percentage,
                    }
                )

    for nutrient, max_value in upper_bounds.items():
        display_name = "Saturated Fats (g)" if nutrient == "saturated_fats" else None
        check_limit(nutrient, max_value, display_name_override=display_name)
        checked_nutrients.add(nutrient)

    if "saturated_fats" in nutrient_goals and "saturated_fats" not in checked_nutrients:
        check_limit(
            "saturated_fats",
            nutrient_goals["saturated_fats"],
            display_name_override="Saturated Fats (g)",
        )

    return upper_bound_issues


def optimise_diet(
    selected_foods: list[dict[str, Any]],
    costs: npt.NDArray[np.float64],
    max_servings: list[float],
    nutrient_goals: dict[str, Any],
    lower_bounds: pd.Series[float] | dict[str, float],
    upper_bounds: pd.Series[float] | dict[str, float],
) -> dict[str, Any] | None:
    """Find the cheapest diet at the smallest overflow that is feasible."""
    overflow = find_minimum_overflow(
        selected_foods,
        max_servings,
        nutrient_goals,
        lower_bounds,
        upper_bounds,
    )
    if overflow is None:
        return None

    return solve_optimisation_problem(
        selected_foods,
        costs,
        max_servings,
        nutrient_goals,
        lower_bounds,
        upper_bounds,
        overflow,
    )


def find_minimum_overflow(
    selected_foods: list[dict[str, Any]],
    max_servings: list[float],
    nutrient_goals: dict[str, Any],
    lower_bounds: pd.Series[float] | dict[str, float],
    upper_bounds: pd.Series[float] | dict[str, float],
) -> tuple[int, ...] | None:
    """Smallest total overflow, ties broken by fats then carbohydrate."""
    overflow = [
        pulp.LpVariable(f"overflow_{i}", 0, MAX_OVERFLOW, cat=pulp.LpInteger)
        for i in range(3)
    ]
    prob, _ = build_problem(
        selected_foods,
        max_servings,
        nutrient_goals,
        lower_bounds,
        upper_bounds,
        overflow,
    )

    base = MAX_OVERFLOW + 1
    _protein, carbohydrate, fats = overflow
    prob.setObjective(base**2 * pulp.lpSum(overflow) + base * fats + carbohydrate)
    prob.solve(pulp.PULP_CBC_CMD(msg=False))

    if prob.status != pulp.LpStatusOptimal:
        return None

    return tuple(round(var.value() or 0) for var in overflow)


def solve_optimisation_problem(
    selected_foods: list[dict[str, Any]],
    costs: npt.NDArray[np.float64],
    max_servings: list[float],
    nutrient_goals: dict[str, Any],
    lower_bounds: pd.Series[float] | dict[str, float],
    upper_bounds: pd.Series[float] | dict[str, float],
    overflow_percentages: tuple[int, ...],
) -> dict[str, Any] | None:
    """Solve the diet optimisation problem with the given parameters."""
    prob, x = build_problem(
        selected_foods,
        max_servings,
        nutrient_goals,
        lower_bounds,
        upper_bounds,
        overflow_percentages,
    )
    prob.setObjective(pulp.lpSum([costs[i] * x[i] for i in range(len(x))]))
    prob.solve(pulp.PULP_CBC_CMD(msg=False))

    if prob.status == pulp.LpStatusOptimal:
        return format_optimisation_result(
            selected_foods, x, ["protein", "carbohydrate", "fats"], overflow_percentages
        )

    return None


def build_problem(
    selected_foods: list[dict[str, Any]],
    max_servings: list[float],
    nutrient_goals: dict[str, Any],
    lower_bounds: pd.Series[float] | dict[str, float],
    upper_bounds: pd.Series[float] | dict[str, float],
    overflow_percentages: Sequence[int | pulp.LpVariable],
) -> tuple[pulp.LpProblem, list[pulp.LpVariable]]:
    """Build the constraints; overflow may be fixed numbers or variables."""
    lower_bounds_dict, upper_bounds_dict = standardise_nutrient_bounds(
        lower_bounds, upper_bounds
    )

    nutrients = ["protein", "carbohydrate", "fats"]
    num_foods = len(selected_foods)

    prob = pulp.LpProblem("Diet_Optimisation", pulp.LpMinimize)

    x = []
    for i in range(num_foods):
        if selected_foods[i].get("requires_integer_servings", False):
            var = pulp.LpVariable(f"x_{i}", 0, max_servings[i], cat=pulp.LpInteger)
        else:
            var = pulp.LpVariable(f"x_{i}", 0, max_servings[i], cat=pulp.LpContinuous)
        x.append(var)

    y = [pulp.LpVariable(f"y_{i}", cat=pulp.LpBinary) for i in range(num_foods)]

    for i in range(num_foods):
        prob += x[i] <= max_servings[i] * y[i]
        prob += x[i] >= y[i]

        if selected_foods[i].get("must_include", False):
            prob += y[i] == 1

    for i, nutrient in enumerate(nutrients):
        nutrient_key = nutrient.lower().replace(" ", "_")
        if nutrient_key in nutrient_goals:
            goal = nutrient_goals[nutrient_key]
            values = [(food["nutrients"].get(nutrient) or 0) for food in selected_foods]
            overflow_factor = 1 + (overflow_percentages[i] / 100)

            prob += pulp.lpSum([values[j] * x[j] for j in range(num_foods)]) >= goal
            prob += (
                pulp.lpSum([values[j] * x[j] for j in range(num_foods)])
                <= goal * overflow_factor
            )

    if "saturated_fats" in nutrient_goals:
        sat_fat_values = [
            (food["nutrients"].get("saturated_fats") or 0) for food in selected_foods
        ]
        prob += (
            pulp.lpSum([sat_fat_values[j] * x[j] for j in range(num_foods)])
            <= nutrient_goals["saturated_fats"]
        )

    if "fibre" in nutrient_goals:
        fibre_values = [
            (food["nutrients"].get("fibre") or 0) for food in selected_foods
        ]
        prob += (
            pulp.lpSum([fibre_values[j] * x[j] for j in range(num_foods)])
            >= nutrient_goals["fibre"]
        )

    for nutrient in NUTRIENT_MAP:
        if nutrient not in nutrients:
            values = [(food["nutrients"].get(nutrient) or 0) for food in selected_foods]

            if nutrient in lower_bounds_dict:
                prob += pulp.lpSum(
                    [values[j] * x[j] for j in range(num_foods)]
                ) >= float(lower_bounds_dict[nutrient])

            if nutrient in upper_bounds_dict:
                prob += pulp.lpSum(
                    [values[j] * x[j] for j in range(num_foods)]
                ) <= float(upper_bounds_dict[nutrient])

    return prob, x


def format_optimisation_result(
    selected_foods: list[dict[str, Any]],
    x: list[pulp.LpVariable],
    nutrients: list[str],
    overflow_percentages: tuple[int, ...],
) -> dict[str, Any]:
    """Format the optimisation result for API response."""
    num_foods = len(selected_foods)
    servings = np.array([x[i].value() for i in range(num_foods)])

    food_items = [food["description"] for food in selected_foods]

    overflow_by_nutrient = dict(zip(nutrients, overflow_percentages, strict=False))

    return {
        "food_items": food_items,
        "servings": servings.tolist(),
        "overflow_by_nutrient": overflow_by_nutrient,
        "total_overflow": sum(overflow_percentages),
    }
