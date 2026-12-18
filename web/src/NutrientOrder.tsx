import { groupTitles, nutrientKey, type FoodFields, type NutrientGroup } from "./foodCatalog";
import { useLanguage } from "./i18n";
import { nutrientLabel } from "./nutritionLabels";

export type NutrientOrderProps = {
  fields: FoodFields; value: string; onChange: (nutrient: string) => void;
};

export function NutrientOrder({ fields, value, onChange }: NutrientOrderProps) {
  const { t, language } = useLanguage();
  return <label className="nutrient-order">{t("plannerOrderBy")}
    <select aria-label={t("plannerOrderBy")} value={value} onChange={event => onChange(event.target.value)}>
      <option value="">{t("plannerDefaultOrder")}</option>
      {(Object.keys(groupTitles) as NutrientGroup[]).map(group => <optgroup key={group} label={t(groupTitles[group])}>
        {fields.groups[group].map(field => <option key={field} value={nutrientKey(group, field)}>
          {nutrientLabel(field, language)}
        </option>)}
      </optgroup>)}
    </select>
  </label>;
}
