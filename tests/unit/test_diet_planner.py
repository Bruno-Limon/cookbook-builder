from datetime import date
from uuid import uuid4

import pytest
from jsonschema import Draft202012Validator, FormatChecker
from pydantic import ValidationError

from src.cli import PROJECT
from src.models.diet_planner import CustomReference, DietPlan, DietProfile, PlannedIngredient, PlannedMeal
from src.models.nutrition import CalorieAmount, FattyAcids, FoodEntry, Minerals, Nutrients, NUTRIENT_KEYS
from src.repositories.files import read_json
from src.services.diet_planner import NutrientTotal, nutrient_breakdown, report_nutrition
from src.services.diet_references import DailyReference, adult_references, adult_upper_limits, profile_references


def test_weekly_report_scales_ranges_and_keeps_known_subtotals(contracts, sample):
    food = FoodEntry(
        id="grain", name="Grain", match="manual", grams_per_ml=.8,
        nutrients=Nutrients(energy_kcal=200, protein_g=20, dietary_fiber_g=0,
                           fatty_acids=FattyAcids(ala_g=2), minerals=Minerals(iron_mg=4)),
    )
    weight = {**sample["ingredients"][0], "food_id": food.id, "quantity": {"min": 100, "max": 150}}
    weight.pop("unit")
    volume = {**weight, "quantity": 25, "unit": "ml"}
    unresolved = {**weight, "food_id": None}
    recipe = contracts.recipe({**sample, "ingredients": [weight, volume, unresolved], "servings": 2, "calories": 500})
    monday = date(2026, 12, 14)
    sunday = date(2026, 12, 20)
    meals = (
        PlannedMeal(id=uuid4(), recipe_id=recipe.id, date=monday, servings=.5),
        PlannedMeal(id=uuid4(), recipe_id=recipe.id, date=sunday, servings=1),
        PlannedMeal(id=uuid4(), recipe_id=uuid4(), date=date(2026, 12, 21), servings=1),
    )

    def selected(ids):
        assert ids == {recipe.id}
        return {recipe.id: recipe}

    plan = DietPlan(entries=meals)
    foods = {food.id: food}
    result = report_nutrition(plan, sunday, "weekly", selected, foods)
    assert (result.start, result.end, result.days, result.planned_days) == (monday, sunday, 7, 2)
    assert [entry.meal.id for entry in result.entries] == [meal.id for meal in meals[:2]]
    assert all(entry.incomplete for entry in result.entries)
    assert result.totals["energy_kcal"] == NutrientTotal(CalorieAmount(375, 375), 0)
    assert result.totals["protein_g"] == NutrientTotal(CalorieAmount(18, 25.5), 2)
    assert result.totals["dietary_fiber_g"] == NutrientTotal(CalorieAmount(0, 0), 2)
    assert result.totals["water_g"] == NutrientTotal(None, 2)
    assert list(result.contributions) == [meal.id for meal in meals[:2]]
    first, second = (result.contributions[meal.id] for meal in meals[:2])
    assert first["protein_g"] == NutrientTotal(CalorieAmount(6, 8.5), 1)
    assert second["protein_g"] == NutrientTotal(CalorieAmount(12, 17), 1)
    assert first["water_g"] == NutrientTotal(None, 1)
    assert list(result.daily_totals) == [date(2026, 12, day) for day in range(14, 21)]
    assert result.daily_totals[monday] == first
    assert result.daily_totals[sunday] == second
    assert result.daily_totals[date(2026, 12, 16)]["protein_g"] == NutrientTotal(CalorieAmount(0, 0), 0)
    assert result.daily_totals[date(2026, 12, 16)]["water_g"] == NutrientTotal(CalorieAmount(0, 0), 0)
    assert result.totals["minerals.iron_mg"].amount.max == pytest.approx(5.1)
    assert result.totals["fatty_acids.ala_g"].amount.min == pytest.approx(1.8)
    assert not result.daily_references
    assert not result.daily_upper_limits

    def available(ids):
        assert ids == {meal.recipe_id for meal in meals[1:]}
        return {recipe.id: recipe}

    tuesday = date(2026, 12, 15)
    rolling = report_nutrition(plan, sunday, "weekly", available, foods, week_start=tuesday)
    assert (rolling.start, rolling.end, rolling.days, rolling.planned_days) == (tuesday, date(2026, 12, 21), 7, 2)
    assert [entry.meal.id for entry in rolling.entries] == [meal.id for meal in meals[1:]]
    assert rolling.totals["energy_kcal"] == NutrientTotal(CalorieAmount(250, 250), 1)
    assert rolling.totals["protein_g"] == NutrientTotal(CalorieAmount(12, 17), 2)
    assert rolling.contributions[meals[2].id]["protein_g"] == NutrientTotal(None, 1)
    assert rolling.daily_totals[sunday]["protein_g"] == NutrientTotal(CalorieAmount(12, 17), 1)
    assert rolling.daily_totals[date(2026, 12, 21)]["protein_g"] == NutrientTotal(None, 1)

    daily = report_nutrition(plan, sunday, "daily", selected, foods)
    assert daily.daily_totals == {sunday: daily.totals}
    protein = nutrient_breakdown(plan, sunday, "protein_g", selected, foods)
    assert protein.total == daily.totals["protein_g"]
    assert [entry.meal_id for entry in protein.recipes] == [meals[1].id]
    assert [row.amount for row in protein.recipes[0].ingredients] == [CalorieAmount(10, 15), CalorieAmount(2, 2), None]
    assert [row.grams for row in protein.recipes[0].ingredients] == [
        CalorieAmount(50, 75), CalorieAmount(10, 10), CalorieAmount(50, 75),
    ]
    fiber = nutrient_breakdown(plan, sunday, "dietary_fiber_g", selected, foods)
    assert [row.amount for row in fiber.recipes[0].ingredients] == [CalorieAmount(0, 0), CalorieAmount(0, 0), None]
    energy = nutrient_breakdown(plan, sunday, "energy_kcal", selected, foods)
    assert energy.total == NutrientTotal(CalorieAmount(250, 250), 0)
    assert energy.recipes[0].manual_energy
    assert energy.recipes[0].ingredients[0].amount == CalorieAmount(100, 150)


def test_adult_references_match_documented_bases_and_age_groups():
    profile = DietProfile(age=40, height_cm=170, weight_kg=60, sex="female", activity="low_active")
    values = profile_references(profile)
    energy = values["energy_kcal"]
    assert energy.kind == "macros"
    assert energy.low == pytest.approx(1586.7505)
    assert energy.high == pytest.approx(2337.77)
    assert values["protein_g"] == DailyReference(48, "rda")
    assert values["dietary_fiber_g"] == DailyReference(25, "ai")
    assert values["total_fat_g"].kind == "amdr"
    assert values["minerals.sodium_mg"] == DailyReference(1500, "ai_cdrr", 2300)

    older = profile.model_copy(update={"age": 71, "smokes": True, "vegetarian": True})
    values = adult_references(older)
    assert values["dietary_fiber_g"] == DailyReference(21, "ai")
    assert values["minerals.calcium_mg"] == DailyReference(1200, "rda")
    assert values["minerals.iron_mg"] == DailyReference(14.4, "rda")
    assert values["vitamins.vitamin_c_mg"] == DailyReference(110, "rda")
    assert values["vitamins.vitamin_d_total_mcg"] == DailyReference(20, "rda")


def test_custom_calories_override_the_macro_derived_energy_reference():
    macros = {
        "protein_g": CustomReference(low=100),
        "total_carbohydrate_g": CustomReference(low=120, high=144),
        "total_fat_g": CustomReference(low=80, high=100),
        "dietary_fiber_g": CustomReference(low=38),
    }
    profile = DietProfile(age=40, height_cm=170, weight_kg=60, sex="female", activity="low_active",
                          custom_references=macros)
    assert profile_references(profile)["energy_kcal"] == DailyReference(1600, "macros", 1876)
    for calories in (CustomReference(low=1700), CustomReference(low=1700, high=1900), CustomReference(low=0, high=2000)):
        custom = profile.model_copy(update={"custom_references": {**macros, "energy_kcal": calories}})
        references = profile_references(custom)
        assert references["energy_kcal"] == DailyReference(calories.low, "custom", calories.high)
        assert references["protein_g"] == DailyReference(100, "custom")
        assert references["dietary_fiber_g"] == DailyReference(38, "custom")
        assert profile_references(custom.model_copy(update={"custom_references": macros}))["energy_kcal"] == DailyReference(1600, "macros", 1876)


def test_adult_upper_limits_follow_the_published_age_groups_and_intake_scopes():
    profile = DietProfile(age=50, height_cm=170, weight_kg=60, sex="female", activity="low_active")
    limits = adult_upper_limits(profile)
    assert {key: limit.amount for key, limit in limits.items() if limit.scope == "total"} == {
        "minerals.calcium_mg": 2500,
        "minerals.iron_mg": 45,
        "minerals.phosphorus_mg": 4000,
        "minerals.zinc_mg": 40,
        "minerals.copper_mg": 10,
        "minerals.manganese_mg": 11,
        "minerals.selenium_mcg": 400,
        "minerals.fluoride_mcg": 10_000,
        "minerals.molybdenum_mcg": 2000,
        "minerals.chloride_mg": 3600,
        "vitamins.vitamin_c_mg": 2000,
        "vitamins.vitamin_d_total_mcg": 100,
        "vitamins.vitamin_b6_mg": 100,
    }
    assert {key: (limit.amount, limit.scope) for key, limit in limits.items() if limit.scope != "total"} == {
        "minerals.magnesium_mg": (350, "supplemental_magnesium"),
        "vitamins.vitamin_a_rae_mcg": (3000, "preformed_vitamin_a"),
        "vitamins.vitamin_e_alpha_tocopherol_mg": (1000, "supplemental_alpha_tocopherol"),
        "vitamins.niacin_b3_mg": (35, "synthetic_niacin"),
        "vitamins.folate_total_b9_mcg": (1000, "folic_acid"),
    }
    assert limits.keys() <= NUTRIENT_KEYS
    for age, calcium, phosphorus in ((19, 2500, 4000), (51, 2000, 4000), (70, 2000, 4000), (71, 2000, 3000)):
        age_limits = adult_upper_limits(profile.model_copy(update={"age": age}))
        assert age_limits["minerals.calcium_mg"].amount == calcium
        assert age_limits["minerals.phosphorus_mg"].amount == phosphorus


def test_supplemental_references_respect_the_published_basis():
    profile = DietProfile(age=40, height_cm=170, weight_kg=60, sex="female", activity="low_active")
    values = profile_references(profile)
    energy = 2145.77
    expected = {
        "total_sugars_g": (90, None, "benchmark", "EU"),
        "sucrose_g": (0, 56, "approximate", "NutriNet-Santé"),
        "glucose_g": (0, 19, "approximate", "NutriNet-Santé"),
        "fructose_g": (0, 22, "approximate", "NutriNet-Santé"),
        "lactose_g": (0, 14, "approximate", "NutriNet-Santé"),
        "maltose_g": (0, 2.5, "approximate", "NutriNet-Santé"),
        "galactose_g": (0, .3, "approximate", "NutriNet-Santé"),
        "total_sugar_alcohols_g": (0, 20, "approximate", "EU"),
        "cholesterol_mg": (300, None, "benchmark", "FDA"),
        "caffeine_mg": (0, 400, "limit", "EFSA"),
        "alcohol_g": (0, 0, "avoid", "IARC"),
        "added_sugars_g": (0, .06 * energy / 4, "limit", "AHA"),
        "fatty_acids.saturated_g": (0, .10 * energy / 9, "limit", "WHO"),
        "fatty_acids.trans_g": (0, .01 * energy / 9, "limit", "WHO"),
        "fatty_acids.polyunsaturated_g": (.06 * energy / 9, .11 * energy / 9, "amdr", "FAO"),
        "fatty_acids.omega_3_total_g": (.005 * energy / 9, .02 * energy / 9, "amdr", "FAO"),
        "fatty_acids.omega_6_total_g": (.025 * energy / 9, .09 * energy / 9, "amdr", "FAO"),
        "fatty_acids.oleic_acid_g": (.15 * energy / 9, .20 * energy / 9, "pri", "ANSES"),
        "fatty_acids.epa_g": (.25, None, "pri", "ANSES"),
        "fatty_acids.dha_g": (.25, None, "pri", "ANSES"),
        "vitamins.folate_total_b9_mcg": (400, None, "approximate", "NIH"),
        "vitamins.niacin_b3_mg": (14, None, "approximate", "NIH"),
    }
    for nutrient, (low, high, kind, source) in expected.items():
        value = values[nutrient]
        assert value.low == pytest.approx(low)
        assert value.high == (pytest.approx(high) if high is not None else None)
        assert value.kind == kind
        assert value.source.name == source
        assert value.source.url.startswith("https://")
    male_values = adult_references(profile.model_copy(update={"sex": "male"}))
    assert male_values["vitamins.niacin_b3_mg"].low == 16
    assert NUTRIENT_KEYS - values.keys() == {
        "soluble_fiber_g", "insoluble_fiber_g", "starch_g",
        "fatty_acids.monounsaturated_g", "fatty_acids.dpa_g", "fatty_acids.arachidonic_acid_g",
        "vitamins.vitamin_d2_mcg", "vitamins.vitamin_d3_mcg",
    }


def test_saved_plan_matches_the_portable_schema():
    schema = read_json(PROJECT / "schemas/diet-planner.schema.json")
    Draft202012Validator.check_schema(schema)
    plan = DietPlan(
        profile=DietProfile(
            age=40, height_cm=175, weight_kg=61, sex="male", activity="active",
            custom_references={"alcohol_g": CustomReference(low=0, high=0)},
        ),
        entries=(
            PlannedMeal(id=uuid4(), recipe_id=uuid4(), date=date(2026, 12, 15), servings=1.5),
            PlannedIngredient(id=uuid4(), food_id="grain", date=date(2026, 12, 15), grams=62.5),
        ),
    )
    document = plan.model_dump(mode="json")
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    validator.validate(document)
    assert DietPlan.model_validate(document) == plan
    validator.validate({**document, "entries": document["entries"][:1]})
    references = document["profile"].pop("custom_references")
    validator.validate(document)
    assert DietPlan.model_validate(document).profile.custom_references == {}

    document["profile"]["custom_references"] = {"unknown": {"low": 1}}
    assert not validator.is_valid(document)
    with pytest.raises(ValidationError, match="unknown nutrient"):
        DietPlan.model_validate(document)
    document["profile"]["custom_references"] = {"total_fat_g": {"low": 50, "high": 30}}
    with pytest.raises(ValidationError, match="the maximum must be at least the minimum"):
        DietPlan.model_validate(document)

    document["profile"]["custom_references"] = references
    document["entries"][1]["grams"] = 0
    assert not validator.is_valid(document)
    with pytest.raises(ValidationError):
        DietPlan.model_validate(document)
    document["entries"][1]["grams"] = 62.5
    document["entries"][0]["servings"] = 0
    assert not validator.is_valid(document)


def test_hotbar_portions_match_the_schema_and_keep_unique_references():
    schema = read_json(PROJECT / "schemas/diet-planner.schema.json")
    assert schema == {"$schema": "https://json-schema.org/draft/2020-12/schema", **DietPlan.model_json_schema()}
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    legacy = {"profile": None, "entries": []}
    validator.validate(legacy)
    assert DietPlan.model_validate(legacy).hotbar == ()

    item_id = str(uuid4())
    recipe = {"recipe_id": item_id, "servings": 1}
    ingredient = {"food_id": item_id, "grams": 62.5}
    record = {**legacy, "hotbar": [recipe, ingredient]}
    validator.validate(record)
    assert DietPlan.model_validate(record).model_dump(mode="json") == record

    counted = {**ingredient, "measurement": {"unit": "piece", "quantity": 2.5, "grams_per_unit": 25}}
    measured = {**legacy, "hotbar": [recipe, counted]}
    validator.validate(measured)
    assert DietPlan.model_validate(measured).model_dump(mode="json") == measured
    bad_unit = {**counted, "measurement": {**counted["measurement"], "unit": "g"}}
    assert not validator.is_valid({"hotbar": [bad_unit]})
    inconsistent = {**counted, "grams": 60}
    with pytest.raises(ValidationError, match="grams must match"):
        DietPlan.model_validate({"hotbar": [inconsistent]})

    for bad in ([{**ingredient, "grams": 0}], [{**recipe, "date": "2026-12-15"}], [recipe, recipe]):
        assert not validator.is_valid({"hotbar": bad})
        with pytest.raises(ValidationError):
            DietPlan.model_validate({"hotbar": bad})

    with pytest.raises(ValidationError, match="can only appear once"):
        DietPlan.model_validate({"hotbar": [ingredient, {**ingredient, "grams": 50}]})
