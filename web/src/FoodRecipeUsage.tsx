import { Link } from "react-router-dom";
import { useResource } from "./api";
import { foodName, foodPath, type FoodChoice } from "./foodCatalog";
import { useLanguage } from "./i18n";
import { Dialog, ErrorBox } from "./ui";

function IngredientRecipes({ food }: { food: FoodChoice }) {
  const { t, number } = useLanguage();
  const { data, error, pending } = useResource<{ items: { id: string; name: string }[] }>(foodPath(food.id) + "/recipes");
  const count = data?.items.length;

  return <section className="food-usage-section" aria-label={foodName(food)}>
    <div className="section-heading">
      <h3>{foodName(food)}</h3>
      {count !== undefined && <span className="muted">{t(count === 1 ? "oneRecipe" : "manyRecipes", { count: number(count) })}</span>}
    </div>
    <ErrorBox error={error} />
    {pending && <p role="status">{t("findingRecipes")}</p>}
    {data && (data.items.length ? <ul className="reference-list">
      {data.items.map(recipe => <li key={recipe.id}><Link to={"/recipes/" + recipe.id}>{recipe.name}</Link></li>)}
    </ul> : <p className="muted">{t("noFoodRecipeReferences")}</p>)}
  </section>;
}

export function FoodRecipeUsage({ foods, onClose }: { foods: FoodChoice[]; onClose: () => void }) {
  const { t } = useLanguage();
  return <Dialog title={t("foodRecipeReferences")} onClose={onClose} className="food-recipe-usage">
    <p className="muted">{t("foodRecipeReferencesHelp")}</p>
    {foods.map(food => <IngredientRecipes key={food.id} food={food} />)}
  </Dialog>;
}
