"""U.S./Canadian dietary references and supplemental adult intake guidance."""
from dataclasses import dataclass
from math import isfinite
from typing import Literal

from src.models.diet_planner import DietProfile

USDA_DRI = "https://www.nal.usda.gov/human-nutrition-and-food-safety/dri-calculator"
ENERGY_DRI = "https://www.nationalacademies.org/read/26818/chapter/7#100"
_DRI_ROOT = "https://www.canada.ca/en/health-canada/services/food-nutrition/healthy-eating/dietary-reference-intakes"
DRI_TABLES = f"{_DRI_ROOT}/tables.html"
FOLATE_DRI = "https://ods.od.nih.gov/factsheets/Folate-HealthProfessional/"
NIACIN_DRI = "https://ods.od.nih.gov/factsheets/Niacin-HealthProfessional/"

type ReferenceKind = Literal[
    "rda", "ai", "macros", "amdr", "ai_cdrr", "pri", "limit", "benchmark", "avoid", "approximate", "custom",
]
type UpperLimitScope = Literal[
    "total", "preformed_vitamin_a", "supplemental_alpha_tocopherol", "synthetic_niacin", "folic_acid",
    "supplemental_magnesium",
]


@dataclass(frozen=True)
class ReferenceSource:
    name: str
    url: str


@dataclass(frozen=True)
class DailyReference:
    low: float
    kind: ReferenceKind
    high: float | None = None
    source: ReferenceSource | None = None


@dataclass(frozen=True)
class DailyUpperLimit:
    amount: float
    source: ReferenceSource
    scope: UpperLimitScope = "total"


_VITAMIN_ULS = ReferenceSource("Health Canada", f"{_DRI_ROOT}/tables/reference-values-vitamins.html")
_MINERAL_ULS = ReferenceSource("Health Canada", f"{_DRI_ROOT}/tables/reference-values-elements.html")
_VITAMIN_E_UL = ReferenceSource("NIH", "https://ods.od.nih.gov/factsheets/VitaminE-HealthProfessional/")
_WHO_FATS = ReferenceSource("WHO", "https://www.who.int/news/item/17-07-2023-who-updates-guidelines-on-fats-and-carbohydrates")
_FAO_FATS = ReferenceSource("FAO", "https://www.fao.org/4/i1953e/i1953e00.pdf#page=26")
_ANSES_FATS = ReferenceSource("ANSES", "https://www.anses.fr/en/article/fats")
_AHA_SUGARS = ReferenceSource("AHA", "https://www.heart.org/en/healthy-living/healthy-eating/eat-smart/sugar/added-sugars")
_NUTRINET_SUGARS = ReferenceSource("NutriNet-Santé", "https://doi.org/10.1093/ajcn/nqaa246")
_EU_POLYOLS = ReferenceSource("EU", "https://eur-lex.europa.eu/eli/reg/2021/1175/oj/eng")
_EFSA_CAFFEINE = ReferenceSource("EFSA", "https://www.efsa.europa.eu/en/topics/topic/caffeine")
_IARC_ALCOHOL = ReferenceSource("IARC", "https://cancer-code-europe.iarc.who.int/wp-content/uploads/2025/10/European-Code-Against-Cancer-5th-edition.pdf")
_EU_LABEL = ReferenceSource("EU", "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=oj%3AJOC_2018_196_R")
_FDA_LABEL = ReferenceSource("FDA", "https://www.fda.gov/food/nutrition-facts-label/daily-value-nutrition-and-supplement-facts-labels")


# NASEM 2023, table 5-16. Coefficients multiply age in years, height in cm, and weight in kg.
_EER = {
    "male": {
        "inactive": (753.07, -10.83, 6.50, 14.10),
        "low_active": (581.47, -10.83, 8.30, 14.94),
        "active": (1004.82, -10.83, 6.52, 15.91),
        "very_active": (-517.88, -10.83, 15.61, 19.11),
    },
    "female": {
        "inactive": (584.90, -7.01, 5.72, 11.71),
        "low_active": (575.77, -7.01, 6.60, 12.14),
        "active": (710.25, -7.01, 6.54, 12.34),
        "very_active": (511.83, -7.01, 9.07, 12.56),
    },
}


def adult_upper_limits(profile: DietProfile | None) -> dict[str, DailyUpperLimit]:
    """Return U.S./Canadian adult ULs per day in catalog mass units, with their intake scope."""
    if profile is None:
        return {}
    return {
        "minerals.calcium_mg": DailyUpperLimit(2000 if profile.age > 50 else 2500, _MINERAL_ULS),
        "minerals.iron_mg": DailyUpperLimit(45, _MINERAL_ULS),
        "minerals.magnesium_mg": DailyUpperLimit(350, _MINERAL_ULS, "supplemental_magnesium"),
        "minerals.phosphorus_mg": DailyUpperLimit(3000 if profile.age > 70 else 4000, _MINERAL_ULS),
        "minerals.zinc_mg": DailyUpperLimit(40, _MINERAL_ULS),
        "minerals.copper_mg": DailyUpperLimit(10, _MINERAL_ULS),
        "minerals.manganese_mg": DailyUpperLimit(11, _MINERAL_ULS),
        "minerals.selenium_mcg": DailyUpperLimit(400, _MINERAL_ULS),
        "minerals.fluoride_mcg": DailyUpperLimit(10_000, _MINERAL_ULS),
        "minerals.molybdenum_mcg": DailyUpperLimit(2000, _MINERAL_ULS),
        "minerals.chloride_mg": DailyUpperLimit(3600, _MINERAL_ULS),
        "vitamins.vitamin_a_rae_mcg": DailyUpperLimit(3000, _VITAMIN_ULS, "preformed_vitamin_a"),
        "vitamins.vitamin_c_mg": DailyUpperLimit(2000, _VITAMIN_ULS),
        "vitamins.vitamin_d_total_mcg": DailyUpperLimit(100, _VITAMIN_ULS),
        "vitamins.vitamin_e_alpha_tocopherol_mg": DailyUpperLimit(1000, _VITAMIN_E_UL, "supplemental_alpha_tocopherol"),
        "vitamins.niacin_b3_mg": DailyUpperLimit(35, _VITAMIN_ULS, "synthetic_niacin"),
        "vitamins.vitamin_b6_mg": DailyUpperLimit(100, _VITAMIN_ULS),
        "vitamins.folate_total_b9_mcg": DailyUpperLimit(1000, _VITAMIN_ULS, "folic_acid"),
    }


def adult_references(profile: DietProfile) -> dict[str, DailyReference]:
    """Return daily values in the units of the corresponding catalog fields."""
    male = profile.sex == "male"
    age = profile.age
    over_50 = age > 50
    over_70 = age > 70
    intercept, years, height, weight = _EER[profile.sex][profile.activity]
    energy = intercept + years * age + height * profile.height_cm + weight * profile.weight_kg

    rda = {
        "protein_g": .8 * profile.weight_kg,
        "minerals.calcium_mg": 1200 if over_70 or (over_50 and not male) else 1000,
        "minerals.iron_mg": (8 if male or over_50 else 18) * (1.8 if profile.vegetarian else 1),
        "minerals.magnesium_mg": (400 if age <= 30 else 420) if male else (310 if age <= 30 else 320),
        "minerals.phosphorus_mg": 700,
        "minerals.zinc_mg": 11 if male else 8,
        "minerals.copper_mg": .9,
        "minerals.selenium_mcg": 55,
        "minerals.molybdenum_mcg": 45,
        "vitamins.vitamin_a_rae_mcg": 900 if male else 700,
        "vitamins.vitamin_c_mg": (90 if male else 75) + (35 if profile.smokes else 0),
        "vitamins.vitamin_d_total_mcg": 20 if over_70 else 15,
        "vitamins.vitamin_e_alpha_tocopherol_mg": 15,
        "vitamins.thiamin_b1_mg": 1.2 if male else 1.1,
        "vitamins.riboflavin_b2_mg": 1.3 if male else 1.1,
        "vitamins.vitamin_b6_mg": (1.7 if male else 1.5) if over_50 else 1.3,
        "vitamins.vitamin_b12_mcg": 2.4,
    }
    ai = {
        "dietary_fiber_g": (30 if over_50 else 38) if male else (21 if over_50 else 25),
        "water_g": 3700 if male else 2700,
        "fatty_acids.linoleic_acid_g": (14 if over_50 else 17) if male else (11 if over_50 else 12),
        "fatty_acids.ala_g": 1.6 if male else 1.1,
        "minerals.potassium_mg": 3400 if male else 2600,
        "minerals.manganese_mg": 2.3 if male else 1.8,
        "minerals.fluoride_mcg": 4000 if male else 3000,
        "minerals.chloride_mg": 1800 if over_70 else 2000 if over_50 else 2300,
        "vitamins.vitamin_k_phylloquinone_mcg": 120 if male else 90,
        "vitamins.pantothenic_acid_b5_mg": 5,
        "vitamins.biotin_b7_mcg": 30,
    }
    targets = {key: DailyReference(value, "rda") for key, value in rda.items()}
    targets.update({key: DailyReference(value, "ai") for key, value in ai.items()})
    targets.update({
        "minerals.sodium_mg": DailyReference(1500, "ai_cdrr", 2300),
        "total_sugars_g": DailyReference(90, "benchmark", source=_EU_LABEL),
        # Rounded 75th-percentile intakes from the adult cohort, used as planning markers.
        "sucrose_g": DailyReference(0, "approximate", 56, _NUTRINET_SUGARS),
        "glucose_g": DailyReference(0, "approximate", 19, _NUTRINET_SUGARS),
        "fructose_g": DailyReference(0, "approximate", 22, _NUTRINET_SUGARS),
        "lactose_g": DailyReference(0, "approximate", 14, _NUTRINET_SUGARS),
        "maltose_g": DailyReference(0, "approximate", 2.5, _NUTRINET_SUGARS),
        "galactose_g": DailyReference(0, "approximate", .3, _NUTRINET_SUGARS),
        "total_sugar_alcohols_g": DailyReference(0, "approximate", 20, _EU_POLYOLS),
        "cholesterol_mg": DailyReference(300, "benchmark", source=_FDA_LABEL),
        "caffeine_mg": DailyReference(0, "limit", 400, _EFSA_CAFFEINE),
        "alcohol_g": DailyReference(0, "avoid", 0, _IARC_ALCOHOL),
        "fatty_acids.epa_g": DailyReference(.25, "pri", source=_ANSES_FATS),
        "fatty_acids.dha_g": DailyReference(.25, "pri", source=_ANSES_FATS),
        # Catalog totals use food folate and preformed niacin as approximations of the reference units.
        "vitamins.folate_total_b9_mcg": DailyReference(400, "approximate", source=ReferenceSource("NIH", FOLATE_DRI)),
        "vitamins.niacin_b3_mg": DailyReference(16 if male else 14, "approximate", source=ReferenceSource("NIH", NIACIN_DRI)),
    })
    if isfinite(energy) and energy >= 1:
        fat_grams = energy / 9
        targets.update({
            "total_carbohydrate_g": DailyReference(.45 * energy / 4, "amdr", .65 * energy / 4),
            "total_fat_g": DailyReference(.20 * energy / 9, "amdr", .35 * energy / 9),
            "added_sugars_g": DailyReference(0, "limit", .06 * energy / 4, _AHA_SUGARS),
            "fatty_acids.saturated_g": DailyReference(0, "limit", .10 * fat_grams, _WHO_FATS),
            "fatty_acids.trans_g": DailyReference(0, "limit", .01 * fat_grams, _WHO_FATS),
            "fatty_acids.polyunsaturated_g": DailyReference(.06 * fat_grams, "amdr", .11 * fat_grams, _FAO_FATS),
            "fatty_acids.omega_3_total_g": DailyReference(.005 * fat_grams, "amdr", .02 * fat_grams, _FAO_FATS),
            "fatty_acids.omega_6_total_g": DailyReference(.025 * fat_grams, "amdr", .09 * fat_grams, _FAO_FATS),
            "fatty_acids.oleic_acid_g": DailyReference(.15 * fat_grams, "pri", .20 * fat_grams, _ANSES_FATS),
        })
    return targets


def profile_references(profile: DietProfile | None) -> dict[str, DailyReference]:
    if profile is None:
        return {}
    references = adult_references(profile)
    references.update({
        key: DailyReference(amount.low, "custom", amount.high)
        for key, amount in profile.custom_references.items()
    })
    kcal_per_gram = {"protein_g": 4, "total_carbohydrate_g": 4, "total_fat_g": 9}
    if "energy_kcal" not in profile.custom_references and kcal_per_gram.keys() <= references.keys():
        macros = [(references[key], factor) for key, factor in kcal_per_gram.items()]
        low = sum(reference.low * factor for reference, factor in macros)
        high = sum((reference.low if reference.high is None else reference.high) * factor for reference, factor in macros)
        if isfinite(high):
            upper = high if any(reference.high is not None for reference, _ in macros) else None
            references["energy_kcal"] = DailyReference(low, "macros", upper)
    return references
