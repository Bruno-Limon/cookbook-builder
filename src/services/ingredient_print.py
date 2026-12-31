"""Format recipe ingredient wording for cards without changing saved recipe data."""

import re
from dataclasses import dataclass
from fractions import Fraction

from src.models.nutrition import FoodEntry
from src.models.recipe import Ingredient


_NUMBER = r"[0-9]+(?:[.,][0-9]+)?"
_AMOUNT = re.compile(rf"^\s*(?P<lower>{_NUMBER})(?:(?P<separator>\s*[-–—]\s*)(?P<upper>{_NUMBER}))?(?=\s|$)")
_METRIC_UNIT = re.compile(r"^\s*(?:mg|g|kg|ml|l)\b", re.IGNORECASE)
_PLURAL_HOUSEHOLD_UNIT = re.compile(r"^(\s+(?:teaspoon|tablespoon|cup|ounce|pound))s\b", re.IGNORECASE)


@dataclass(frozen=True)
class IngredientPrintLine:
    before: str
    form: str | None = None
    after: str = ""


type IngredientPrintLines = tuple[tuple[str | None, IngredientPrintLine], ...]


def _simple_fraction(text: str) -> str:
    decimal = text.replace(",", ".")
    _, _, digits = decimal.partition(".")
    if not digits or len(decimal) > 24:
        return text
    amount = Fraction(decimal)
    fraction = amount.limit_denominator(8)
    # Allow rounding within the displayed precision, with a maximum error of 0.005.
    tolerance = Fraction(1, 2 * 10 ** max(2, len(digits)))
    if fraction.denominator == 1 or abs(amount - fraction) > tolerance:
        return text
    whole, numerator = divmod(fraction.numerator, fraction.denominator)
    part = f"{numerator}/{fraction.denominator}"
    return f"{whole} {part}" if whole else part


def _fractional_amount(line: str) -> str:
    match = _AMOUNT.match(line)
    if not match:
        return line
    remainder = line[match.end():]
    if _METRIC_UNIT.match(remainder):
        return line
    lower = _simple_fraction(match["lower"])
    if match["upper"]:
        amount = lower + match["separator"] + _simple_fraction(match["upper"])
    else:
        amount = lower
        if "/" in lower and " " not in lower:
            remainder = _PLURAL_HOUSEHOLD_UNIT.sub(r"\1", remainder)
    return line[:match.start("lower")] + amount + remainder


def _find_phrase(line: str, phrase: str) -> re.Match[str] | None:
    return re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", line, re.IGNORECASE)


def format_ingredient_line(line: str, ingredient: Ingredient, food: FoodEntry | None) -> IngredientPrintLine:
    line = _fractional_amount(line)
    if not food or not food.form or not line.strip() or _find_phrase(line, food.form):
        return IngredientPrintLine(line)
    for name in dict.fromkeys((ingredient.name, food.name)):
        if name and (match := _find_phrase(line, name)):
            end = match.end()
            return IngredientPrintLine(line[:end], food.form, line[end:])
    return IngredientPrintLine(line.rstrip(), food.form)
