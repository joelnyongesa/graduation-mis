"""Configuration of the two demo programmes, shared by `seed_demo` and the test factories.

Synthetic: the eligibility questions illustrate the configuration format and are not the
targeting criteria of any real programme. Only the top-level region names are real places.
"""

from __future__ import annotations

from typing import Any

KENYA: dict[str, Any] = {
    "name": "Kenya Graduation Programme (demo)",
    "code": "KEN-GRAD",
    "code_prefix": "KEN",
    "country_code": "KE",
    "currency": "KES",
    "timezone": "Africa/Nairobi",
    "admin_level_names": ["County", "Sub-county", "Ward", "Village"],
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
    "code": "NGA-KAD-GRAD",
    "code_prefix": "NGA",
    "country_code": "NG",
    "currency": "NGN",
    "timezone": "Africa/Lagos",
    "admin_level_names": ["State", "LGA", "Ward", "Community"],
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
