"""
Data access functions for nutrient databases.
"""

from __future__ import annotations

import os
from functools import cache
from typing import TYPE_CHECKING, Any, cast

import pandas as pd

if TYPE_CHECKING:
    from collections.abc import Callable

from server.config import (
    AGE_MIN,
    ELEMENTS_RDA_EXCLUDE,
    ELEMENTS_UL_EXCLUDE,
    MACROS_RDA_EXCLUDE,
    NUTRIENT_DB_PATH,
    VITAMINS_RDA_EXCLUDE,
    VITAMINS_UL_EXCLUDE,
)

LIFE_STAGE_GROUP_COL = "Life-Stage Group"
TOTAL_WATER_COL = "Total Water (L)"
MAGNESIUM_COL = "Magnesium (mg)"


@cache
def _load_nutrient_data(
    filename: str, columns_to_drop: tuple[str, ...]
) -> pd.DataFrame:
    """Read and process a nutrient CSV once, caching the result."""
    pd_any: Any = pd
    df = pd_any.read_csv(os.path.join(NUTRIENT_DB_PATH, filename)).replace("ND", None)
    if columns_to_drop:
        df.drop(columns=list(columns_to_drop), inplace=True)
    return cast("pd.DataFrame", df)


def load_process_nutrient_data(
    filename: str, columns_to_drop: list[str]
) -> pd.DataFrame:
    """
    Load and process a nutrient dataframe with standard processing.

    The CSV is read only once per filename/column combination; later calls
    return a copy of the cached frame.

    Args:
        filename: CSV filename in the nutrient database directory
        columns_to_drop: List of column names to drop

    Returns:
        Processed DataFrame
    """
    return _load_nutrient_data(filename, tuple(columns_to_drop)).copy()


def get_age_group(age: int, gender: str) -> str:
    """
    Determine the appropriate age-gender group for nutrient recommendations.

    Args:
        age: Age in years
        gender: 'm' for male, 'f' for female

    Returns:
        Age group string used in nutrient databases

    Raises:
        ValueError: If age is below AGE_MIN
    """
    if age < AGE_MIN:
        raise ValueError(f"Age must be at least {AGE_MIN}")

    gender_prefix = "Males" if gender.lower() == "m" else "Females"

    if age <= 30:
        return f"{gender_prefix} 19-30 y"
    if age <= 50:
        return f"{gender_prefix} 31-50 y"
    if age <= 70:
        return f"{gender_prefix} 51-70 y"
    return f"{gender_prefix} > 70 y"


def get_nutrient_bounds(
    age: int, gender: str
) -> tuple[pd.Series[float], pd.Series[float]]:
    """
    Calculate lower and upper bounds for nutrients based on age and gender.

    Args:
        age: Age in years
        gender: 'm' for male, 'f' for female

    Returns:
        Tuple of (lower_bounds, upper_bounds) as pandas Series
    """
    age_group = get_age_group(age, gender)

    vitamins_rda = load_process_nutrient_data("vitamins-RDAs.csv", VITAMINS_RDA_EXCLUDE)
    vitamins_ul = load_process_nutrient_data("vitamins-ULs.csv", VITAMINS_UL_EXCLUDE)
    elements_rda = load_process_nutrient_data("elements-RDAs.csv", ELEMENTS_RDA_EXCLUDE)
    elements_ul = load_process_nutrient_data("elements-ULs.csv", ELEMENTS_UL_EXCLUDE)
    macros_rda = load_process_nutrient_data("macros-RDAs.csv", MACROS_RDA_EXCLUDE)

    vitamin_lower = vitamins_rda[vitamins_rda[LIFE_STAGE_GROUP_COL] == age_group]
    element_lower = elements_rda[elements_rda[LIFE_STAGE_GROUP_COL] == age_group]
    macro_lower = macros_rda[macros_rda[LIFE_STAGE_GROUP_COL] == age_group]
    vitamin_upper = vitamins_ul[vitamins_ul[LIFE_STAGE_GROUP_COL] == age_group]
    element_upper = elements_ul[elements_ul[LIFE_STAGE_GROUP_COL] == age_group]

    if (
        vitamin_lower.empty
        or element_lower.empty
        or macro_lower.empty
        or vitamin_upper.empty
        or element_upper.empty
    ):
        raise ValueError(f"No nutrient data found for age group: {age_group}")

    lower_series_list: list[pd.Series[Any]] = [
        vitamin_lower.iloc[0],
        element_lower.iloc[0],
        macro_lower.iloc[0],
    ]
    upper_series_list: list[pd.Series[Any]] = [
        vitamin_upper.iloc[0],
        element_upper.iloc[0],
    ]

    lower_bounds = pd.concat(lower_series_list)
    upper_bounds = pd.concat(upper_series_list)

    lower_bounds = lower_bounds.drop(LIFE_STAGE_GROUP_COL)
    upper_bounds = upper_bounds.drop(LIFE_STAGE_GROUP_COL)

    pd_any: Any = pd
    safe_to_numeric = cast("Callable[[Any, str], pd.Series[Any]]", pd_any.to_numeric)

    lower_bounds = safe_to_numeric(lower_bounds, "coerce")
    upper_bounds = safe_to_numeric(upper_bounds, "coerce")

    if TOTAL_WATER_COL in lower_bounds:
        lower_bounds["Water (mL)"] = lower_bounds[TOTAL_WATER_COL] * 1000
        lower_bounds = lower_bounds.drop(TOTAL_WATER_COL)

    for nutrient in ["Folate (µg)", "Niacin (mg)", "Vitamin E (mg)"]:
        if pd.notna(upper_bounds[nutrient]) and pd.notna(lower_bounds[nutrient]):
            upper_bounds[nutrient] += lower_bounds[nutrient]

    if pd.notna(upper_bounds[MAGNESIUM_COL]) and pd.notna(lower_bounds[MAGNESIUM_COL]):
        upper_bounds[MAGNESIUM_COL] += lower_bounds[MAGNESIUM_COL]

    return lower_bounds, upper_bounds
