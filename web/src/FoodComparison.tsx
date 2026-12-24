import { useResource } from "./api";
import {
  fieldAmount, foodName, foodPath, groupTitles, nutrientDisplayValue, nutrientLabel, nutrientUnit, type Food, type FoodFields, type NutrientGroup,
} from "./foodCatalog";
import { useLanguage } from "./i18n";
import type { Saved } from "./types";
import { Dialog, ErrorBox } from "./ui";

export function FoodComparison({ firstId, secondId, onClose }: { firstId: string; secondId: string; onClose: () => void }) {
  const { language, t, quantity } = useLanguage();
  const fields = useResource<FoodFields>("/nutrition/fields");
  const first = useResource<Saved<Food>>(foodPath(firstId));
  const second = useResource<Saved<Food>>(foodPath(secondId));
  const left = first.data?.record;
  const right = second.data?.record;
  const signed = new Intl.NumberFormat(language, { useGrouping: false, signDisplay: "exceptZero", maximumSignificantDigits: 10 });

  return <Dialog title={t("compareIngredients")} onClose={onClose} className="food-comparison">
    <ErrorBox error={fields.error ?? first.error ?? second.error} />
    {(fields.pending || first.pending || second.pending) && <p role="status">{t("loadingFoods")}</p>}
    {fields.data && left && right && <>
      <p className="muted">{t(left.as_purchased || right.as_purchased ? "foodComparisonPurchasedHelp" : "foodComparisonHelp", { mass: fields.data.basis.mass_g })}</p>
      <div className="table-scroll food-comparison-scroll" tabIndex={0} role="region" aria-label={t("foodNutrient")}>
        <table>
          <colgroup><col className="food-comparison-measure" /><col span={2} /><col className="food-comparison-change" /></colgroup>
          <thead><tr>
            <th scope="col">{t("foodNutrient")}</th><th scope="col">{foodName(left)}</th><th scope="col">{foodName(right)}</th>
            <th scope="col">{t("foodDifference")}</th>
          </tr></thead>
          {(Object.entries(fields.data.groups) as [NutrientGroup, string[]][]).map(([group, keys]) => <tbody key={group}>
            <tr className="food-comparison-group"><th scope="rowgroup" colSpan={4}>{t(groupTitles[group])}</th></tr>
            {keys.map(key => {
              const leftAmount = fieldAmount(left.nutrients, group, key);
              const rightAmount = fieldAmount(right.nutrients, group, key);
              const unit = nutrientUnit(key);
              const a = leftAmount === null ? null : nutrientDisplayValue(leftAmount, unit);
              const b = rightAmount === null ? null : nutrientDisplayValue(rightAmount, unit);
              const difference = a === null || b === null ? null : b - a;
              return <tr key={key}>
                <th scope="row">{nutrientLabel(key, language)} <small className="muted">({unit})</small></th>
                <td>{a === null ? "—" : quantity(a)}</td><td>{b === null ? "—" : quantity(b)}</td>
                <td data-change={difference === null || difference === 0 ? undefined : difference > 0 ? "higher" : "lower"}>
                  {difference === null ? "—" : signed.format(difference)}
                </td>
              </tr>;
            })}
          </tbody>)}
        </table>
      </div>
    </>}
  </Dialog>;
}
