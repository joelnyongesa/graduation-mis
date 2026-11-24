"""Configuration of the two demo programmes, shared by `seed_demo` and the test factories.

Synthetic: the eligibility questions illustrate the configuration format and are not the
targeting criteria of any real programme. Only the top-level region names are real places.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

KENYA: dict[str, Any] = {
    "name": "Kenya Graduation Programme (demo)",
    "short_name": "Kenya",
    "code": "KEN-GRAD",
    "code_prefix": "KEN",
    "country_code": "KE",
    "currency": "KES",
    "timezone": "Africa/Nairobi",
    "admin_level_names": ["County", "Sub-county", "Ward", "Village"],
    # Synthetic targeting threshold and seed-capital plan (not any real programme's policy).
    "eligibility_threshold": 5,
    "seed_capital_tranches": 2,
    "seed_capital_tranche_amount": Decimal("15000.00"),
    "eligibility_questions": {
        "questions": [
            {
                "key": "no_livestock",
                "label": "Household owns no livestock",
                "type": "boolean",
                "points": 3,
            },
            {
                "key": "meals_per_day",
                "label": "Meals the household ate yesterday",
                "type": "choice",
                "options": [
                    {"value": "one", "label": "One or none", "points": 3},
                    {"value": "two", "label": "Two", "points": 1},
                    {"value": "three_plus", "label": "Three or more", "points": 0},
                ],
            },
            {
                "key": "roof_material",
                "label": "Main roof material",
                "type": "choice",
                "options": [
                    {"value": "grass", "label": "Grass or thatch", "points": 2},
                    {"value": "iron_sheet", "label": "Iron sheet", "points": 0},
                ],
            },
            {
                "key": "female_headed",
                "label": "Household is headed by a woman",
                "type": "boolean",
                "points": 2,
            },
        ]
    },
}

KADUNA: dict[str, Any] = {
    "name": "Kaduna Graduation Programme (demo)",
    "short_name": "Kaduna, Nigeria",
    "code": "NGA-KAD-GRAD",
    "code_prefix": "NGA",
    "country_code": "NG",
    "currency": "NGN",
    "timezone": "Africa/Lagos",
    "admin_level_names": ["State", "LGA", "Ward", "Community"],
    "eligibility_threshold": 5,
    "seed_capital_tranches": 2,
    "seed_capital_tranche_amount": Decimal("100000.00"),
    "eligibility_questions": {
        "questions": [
            {
                "key": "no_farmland",
                "label": "Household has no access to farmland",
                "type": "boolean",
                "points": 3,
            },
            {
                "key": "meals_per_day",
                "label": "Meals the household ate yesterday",
                "type": "choice",
                "options": [
                    {"value": "one", "label": "One or none", "points": 3},
                    {"value": "two", "label": "Two", "points": 1},
                    {"value": "three_plus", "label": "Three or more", "points": 0},
                ],
            },
            {
                "key": "children_out_of_school",
                "label": "A school-age child is not in school",
                "type": "boolean",
                "points": 2,
            },
            {
                "key": "house_walls",
                "label": "Main wall material",
                "type": "choice",
                "options": [
                    {"value": "mud", "label": "Mud", "points": 2},
                    {"value": "block", "label": "Cement block", "points": 0},
                ],
            },
        ]
    },
}

DEMO_PROGRAMMES: dict[str, dict[str, Any]] = {"kenya": KENYA, "kaduna": KADUNA}

# Livelihoods and graduation settings for the demo, in each programme's currency. Synthetic: these
# amounts and thresholds are invented to exercise the system and are not any programme's policy.
DEMO_LIVELIHOODS: dict[str, dict[str, Any]] = {
    "kenya": {
        "tranche_amount": 15_000,
        "saving_range": (200, 800),
        "criteria": [
            ("monthly_income", "gte", 6_000),
            ("monthly_savings", "gte", 500),
            ("asset_value", "gte", 30_000),
            ("food_secure", "is_true", None),
            ("children_in_school", "is_true", None),
            ("has_active_business", "is_true", None),
            ("is_savings_group_member", "is_true", None),
        ],
    },
    "kaduna": {
        "tranche_amount": 100_000,
        "saving_range": (1_000, 5_000),
        "criteria": [
            ("monthly_income", "gte", 40_000),
            ("monthly_savings", "gte", 3_000),
            ("asset_value", "gte", 150_000),
            ("food_secure", "is_true", None),
            ("children_in_school", "is_true", None),
            ("has_active_business", "is_true", None),
            ("is_savings_group_member", "is_true", None),
        ],
    },
}
