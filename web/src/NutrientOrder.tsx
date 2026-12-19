import { ArrowDownWideNarrow, ArrowUpNarrowWide } from "lucide-react";
import { groupTitles, nutrientKey, type FoodFields, type NutrientGroup, nutrientLabel } from "./foodCatalog";
import { useLanguage } from "./i18n";

export type NutrientSortDirection = "asc" | "desc";
export type NutrientOrderProps = {
  fields: FoodFields; value: string; onChange: (nutrient: string) => void;
  direction: NutrientSortDirection; onDirectionChange: (direction: NutrientSortDirection) => void;
};

export function NutrientOrder({ fields, value, onChange, direction, onDirectionChange }: NutrientOrderProps) {
  const { t, language } = useLanguage();
  const descending = direction === "desc";
  const label = t(descending ? "sortLowToHigh" : "sortHighToLow");
  const Icon = descending ? ArrowDownWideNarrow : ArrowUpNarrowWide;
  return <div className="nutrient-order"><label>{t("plannerOrderBy")}
    <select aria-label={t("plannerOrderBy")} value={value} onChange={event => onChange(event.target.value)}>
      <option value="">{t("plannerDefaultOrder")}</option>
      {(Object.keys(groupTitles) as NutrientGroup[]).map(group => <optgroup key={group} label={t(groupTitles[group])}>
        {fields.groups[group].map(field => <option key={field} value={nutrientKey(group, field)}>
          {nutrientLabel(field, language)}
        </option>)}
      </optgroup>)}
    </select>
  </label><button className="icon-button" type="button" title={label} aria-label={label} disabled={!value}
    onClick={() => onDirectionChange(descending ? "asc" : "desc")}><Icon size={18} aria-hidden="true" /></button></div>;
}
