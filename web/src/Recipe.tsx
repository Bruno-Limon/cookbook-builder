import { ArrowLeft, ArrowRight, BookPlus, CookingPot, Download, Menu, Save, ShoppingCart, Trash2, X } from "lucide-react";
import { lazy, Suspense, useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { api, apiUrl, json, saveRecord, useResource } from "./api";
import { CardDesignControls, CourseColorsPage, defaultCardDesign } from "./CardDesign";
import { hexColor } from "./ColorPicker";
import { CookingMode } from "./CookingMode";
import { DeleteRecipesDialog } from "./DeleteRecipes";
import { recipeStatusLabels } from "./display";
import type { FoodFields } from "./foodCatalog";
import { useLanguage } from "./i18n";
import { CardPreview } from "./Preview";
import { PrintButton } from "./Print";
import { RecipeArtwork, RecipeDetails, RecipeIngredients, RecipeMethod } from "./RecipeFields";
import { RecipeShoppingDialog } from "./RecipeShopping";
import { previewRecipeCalories, recipeWithWeightPrintLines, useRecipeCalories, type CalorieState } from "./recipeCalories";
import type { ArtworkOptions, Book, BookRow, CardDesign, CourseColors, Ingredient, Library, LibraryRow, Paged, PhotoCrop, Recipe, RecipeRow, Saved } from "./types";
import { DiagnosticMessage, Dialog, DisclosureMenu, ErrorBox, PageHeading, TabBar, useDirtyGuard } from "./ui";

const NutritionOverview = lazy(() => import("./NutritionOverview").then(module => ({ default: module.NutritionOverview })));
const tabs = [
  ["details", "details"], ["ingredients", "ingredients"], ["method", "method"], ["artwork", "artwork"],
] as const;
type Tab = typeof tabs[number][0];

function blankRecipe(): Recipe {
  return {
    id: crypto.randomUUID(), slug: null, name: "", alternative_names: [], language: "en", description: null,
    origins: [], classification: { category: null, course: [], tags: [] }, difficulty: null, servings: 1, yield: null,
    time: null, calories: null, ingredients: [], instructions: [], notes: [], images: [],
    dietary: { vegetarian: null, vegan: null, gluten_free: null, dairy_free: null },
    source: { type: "manual", file: null, slide: null, url: null, author: null, rights: null, raw_text: null },
    status: "draft", created_at: null, updated_at: null,
  };
}

export function RecipePage() {
  const { id = "new" } = useParams();
  const location = useLocation();
  const isNew = id === "new";
  const state = location.state as {
    ingredients?: Ingredient[]; recipeListQuery?: string; recipeListReturnQuery?: string; expandCard?: boolean;
  } | null;
  const listQuery = state?.recipeListQuery ?? "";
  const { data: list } = useResource<Paged<RecipeRow>>(isNew ? null : "/recipes" + listQuery);

  return <RecipeWorkspace key={isNew ? location.key : id} id={id} initialIngredients={isNew ? state?.ingredients : undefined}
    listQuery={listQuery} listReturnQuery={state?.recipeListReturnQuery} list={list?.items}
    initiallyExpanded={!isNew && state?.expandCard === true} />;
}

function RecipeWorkspace({ id, initialIngredients, listQuery, listReturnQuery, list, initiallyExpanded }: {
  id: string; initialIngredients?: Ingredient[]; listQuery: string; listReturnQuery?: string; list?: RecipeRow[]; initiallyExpanded: boolean;
}) {
  const { t } = useLanguage();
  const isNew = id === "new";
  const navigate = useNavigate();
  const [revision, setRevision] = useState(0);
  const [loadedRevision, setLoadedRevision] = useState(0);
  const [previewRevision, setPreviewRevision] = useState(0);
  const artwork = useResource<ArtworkOptions>("/options/artwork", previewRevision);
  const resource = useResource<Saved<Recipe>>(isNew ? null : "/recipes/" + id, revision);
  const designResource = useResource<Saved<CardDesign>>(isNew ? null : "/recipes/" + id + "/card-design", revision);
  const paletteResource = useResource<CourseColors>("/course-colors");
  const [draft, setDraft] = useState<Recipe | undefined>(() => isNew ? { ...blankRecipe(), ingredients: initialIngredients ?? [] } : undefined);
  const [tab, setTab] = useState<Tab>(initialIngredients?.length ? "ingredients" : "details");
  const [nutritionOpen, setNutritionOpen] = useState(false);
  const nutritionPanelId = useId();
  const nutritionButton = useRef<HTMLButtonElement>(null);
  const calories = useRecipeCalories(draft, previewRevision);
  const recipe = useMemo(() => draft && calories.data ? recipeWithWeightPrintLines(draft, calories.data) : draft,
    [draft, calories.data]);
  const [destination, setDestination] = useState("");
  const [token, setToken] = useState<string>();
  const [warnings, setWarnings] = useState<string[]>([]);
  const [dirty, setDirty] = useState(!!initialIngredients?.length);
  const [busy, setBusy] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [shoppingOpen, setShoppingOpen] = useState(false);
  const [cookbookOpen, setCookbookOpen] = useState(false);
  const [addedCookbook, setAddedCookbook] = useState<string>();
  const [cookingRecipe, setCookingRecipe] = useState<Recipe>();
  const [error, setError] = useState<unknown>();
  const [expanded, setExpanded] = useState(initiallyExpanded);
  const [design, setDesign] = useState(defaultCardDesign);
  const [savedDesign, setSavedDesign] = useState<Saved<CardDesign>>();
  const [photoEdit, setPhotoEdit] = useState<{ id: string; crop: PhotoCrop }>();
  const [courseColorsOpen, setCourseColorsOpen] = useState(false);
  const [courseColorsDirty, setCourseColorsDirty] = useState(false);
  const [updatedPalette, setUpdatedPalette] = useState<CourseColors>();
  const palette = updatedPalette ?? paletteResource.data;
  const accentColor = hexColor(design.accent_color ?? "");
  const invalidColor = design.accent_color !== null && !accentColor;
  const savedAppearance = savedDesign?.record ?? defaultCardDesign;
  const photoId = recipe?.images[0]?.asset_id;
  const crop = photoEdit?.id === photoId ? photoEdit?.crop : undefined;
  const titleAccent = design.title_accent;
  const titleAccentMatches = typeof titleAccent !== "object" || !recipe ||
    Array.from(recipe.name).slice(titleAccent.start).join("").startsWith(titleAccent.text);
  const activeTitleAccent = titleAccentMatches ? titleAccent : "auto";
  const titleAccentDirty = JSON.stringify(titleAccent) !== JSON.stringify(savedAppearance.title_accent) ||
    (!titleAccentMatches && recipe?.name !== resource.data?.record.name);
  const nextDesign = {
    ...design, accent_color: invalidColor ? savedAppearance.accent_color : accentColor ?? null,
    title_accent: activeTitleAccent,
  };
  const designDirty = invalidColor || nextDesign.image_side !== savedAppearance.image_side ||
    nextDesign.layout !== savedAppearance.layout || nextDesign.accent_color !== savedAppearance.accent_color ||
    nextDesign.show_ingredient_forms !== savedAppearance.show_ingredient_forms || titleAccentDirty;
  const recipeDirty = dirty || recipe !== draft;
  const hasChanges = recipeDirty || designDirty || !!crop;
  const designReady = isNew || (!!savedDesign && !designResource.pending);
  const designSavePending = !designReady && designDirty;
  const canSave = hasChanges || !token;
  const allowNavigation = useDirtyGuard(hasChanges || courseColorsDirty);
  const saved = resource.data;
  useEffect(() => {
    if (!saved) return;
    setDraft(saved.record);
    setLoadedRevision(revision);
    setToken(saved.token);
    setWarnings(saved.warnings ?? []);
    setDirty(false);
    setPhotoEdit(undefined);
    setError(undefined);
  }, [saved, revision]);
  useEffect(() => {
    if (!designResource.data) return;
    setSavedDesign(designResource.data);
    setDesign(designResource.data.record);
  }, [designResource.data]);

  const editFraming = useCallback((next: PhotoCrop | undefined) => {
    setPhotoEdit(photoId && next ? { id: photoId, crop: next } : undefined);
    setError(undefined);
  }, [photoId]);

  function update(next: Recipe) {
    if (next.images[0]?.asset_id !== photoId) setPhotoEdit(undefined);
    setDraft(next);
    setDirty(true);
    setError(undefined);
  }

  function openRecipe(row?: RecipeRow) {
    if (!row) return;
    const returnParams = listReturnQuery && new URLSearchParams(listReturnQuery);
    if (returnParams) returnParams.set("card", row.id);
    void navigate("/recipes/" + row.id, { state: { recipeListQuery: listQuery,
      recipeListReturnQuery: returnParams ? "?" + returnParams.toString() : undefined } });
  }

  async function save(navigateAfterCreate = true): Promise<string | null> {
    if (!recipe || !recipe.name.trim() || invalidColor || designSavePending) return null;
    if (!canSave) return recipe.id;
    setBusy(true);
    setError(undefined);
    try {
      const saveRecipe = recipeDirty || !token;
      if (saveRecipe) {
        // A save can arrive while the current weight conversion is still pending.
        const current = !calories.data && recipe.ingredients.some(row => row.print_mode === "weight")
          ? recipeWithWeightPrintLines(recipe, await previewRecipeCalories(recipe)) : recipe;
        const slug = recipe.name.normalize("NFKD").toLowerCase().replace(/[\u0300-\u036f]/g, "")
          .replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 100).replace(/-$/, "");
        const record = isNew && !token && !current.slug ? { ...current, slug: slug || "recipe" } : current;
        const location = isNew && !token && destination ? "libraries/" + destination + "/recipes" : "recipes";
        const result = await saveRecord(location, record, token);
        setDraft(result.record);
        setToken(result.token);
        setWarnings(result.warnings ?? []);
        setDirty(false);
      }
      if (designDirty) {
        const result = await api<Saved<CardDesign>>("/recipes/" + recipe.id + "/card-design",
          json({ record: nextDesign, token: savedDesign?.token ?? null }, "PUT"));
        setSavedDesign(result);
        setDesign(result.record);
      }
      if (photoId && crop) {
        await api("/assets/" + encodeURIComponent(photoId) + "/portrait", json(crop, "PUT"));
        setPhotoEdit(undefined);
      }
      if (designDirty || crop || saveRecipe) setPreviewRevision(current => current + 1);
      if (isNew && navigateAfterCreate) {
        allowNavigation();
        void navigate("/recipes/" + recipe.id, { replace: true });
      }
      return recipe.id;
    } catch (reason) {
      setError(reason);
      return null;
    } finally {
      setBusy(false);
    }
  }

  if (courseColorsOpen) {
    return <CourseColorsPage onBack={() => { setCourseColorsOpen(false); setCourseColorsDirty(false); }}
      onDirty={setCourseColorsDirty} onSaved={setUpdatedPalette} />;
  }
  const course = recipe?.classification.course[0] ?? "";
  const standardColor = palette?.record[course] ?? palette?.fallback ?? "#FF9900";
  const index = list?.findIndex(row => row.id === recipe?.id) ?? -1;
  const previous = index > 0 ? list?.[index - 1] : undefined;
  const next = index >= 0 ? list?.[index + 1] : undefined;
  const saveReady = !busy && !invalidColor && !!recipe?.name.trim() && !designSavePending;
  const saveLabel = t(busy ? "saving" : "save");

  return <>
    <PageHeading title={recipe?.name || t(isNew ? "newRecipe" : "recipe")}
      context={recipe ? t(recipeStatusLabels[recipe.status]) : undefined}
      back={{ to: "/recipes" + (listReturnQuery ?? ""), label: t("recipes") }}
      navigation={!isNew && <nav className="recipe-navigation" aria-label={t("recipeNavigation")}>
        <button type="button" className="button small" disabled={busy || !previous}
          title={previous?.name} onClick={() => openRecipe(previous)}>
          <ArrowLeft size={16} aria-hidden="true" />{t("previousRecipe")}
        </button>
        <button type="button" className="button small" disabled={busy || !next}
          title={next?.name} onClick={() => openRecipe(next)}>
          {t("nextRecipe")}<ArrowRight size={16} aria-hidden="true" />
        </button>
      </nav>}
      actions={recipe && <>
        <button type="button" className="button primary icon-button" aria-label={saveLabel} title={saveLabel}
          disabled={!saveReady || !canSave} onClick={() => void save()}><Save size={18} aria-hidden="true" /></button>
        <DisclosureMenu label={t("recipeActions")} indicator={<Menu size={21} aria-hidden="true" />}
          className="recipe-actions-menu" triggerClassName="icon-button" panelClassName="recipe-actions-panel">
          {close => <>
            <button type="button" className="button" aria-haspopup="dialog"
              disabled={busy || (!recipe.ingredients.length && !recipe.instructions.length)}
              onClick={() => { close(); setCookingRecipe(recipe); }}><CookingPot size={17} aria-hidden="true" />{t("cookingMode")}</button>
            <PrintButton kind="card" ready={saveReady && !!recipe.images.length} dirty={canSave} prepare={save} onStarted={close} />
            <button type="button" className="button" aria-haspopup="dialog" disabled={!saveReady || !recipe.ingredients.length}
              onClick={() => { close(); setError(undefined); setShoppingOpen(true); }}>
              <ShoppingCart size={16} aria-hidden="true" />{t("shoppingGenerate")}</button>
            <button type="button" className="button" aria-haspopup="dialog" disabled={busy || !token}
              onClick={() => { close(); setAddedCookbook(undefined); setCookbookOpen(true); }}>
              <BookPlus size={16} aria-hidden="true" />{t("addToCookbook")}</button>
            {!!token && <button type="button" className="button remove" aria-haspopup="dialog" disabled={busy}
              onClick={() => { close(); setConfirmDelete(true); }}><Trash2 size={16} />{t("deleteRecipe")}</button>}
          </>}
        </DisclosureMenu>
      </>} />
    <ErrorBox error={error ?? resource.error} />
    {addedCookbook && <p className="notice" role="status">{t("recipeAddedToCookbook", { name: addedCookbook })}</p>}
    {artwork.error != null && <p className="notice error" role="alert">
      {t("artworkLoadFailed")}
    </p>}
    {(error != null || designResource.error != null) && !isNew && <button className="button small" type="button" onClick={() => {
      if (!hasChanges || window.confirm(t("discardRecipe"))) setRevision(current => current + 1);
    }}>{t("reloadRecipe")}</button>}
    <div className={"workspace-grid recipe-editor-grid" + (expanded ? " preview-expanded" : "")}>
      {!expanded && <section className="editor-panel" aria-label={t("recipeEditor")}>
        {resource.pending && !recipe && <p role="status" className="editor-body muted">{t("loadingRecipe")}</p>}
        {recipe && <>
          <TabBar name="recipeFields" selected={tab} tabs={tabs} onSelect={setTab}>
            <button type="button" ref={nutritionButton} aria-pressed={nutritionOpen}
              aria-controls={nutritionOpen ? nutritionPanelId : undefined}
              onClick={() => setNutritionOpen(open => !open)}>{t("recipeNutrition")}</button>
          </TabBar>
          <fieldset className="editor-body" disabled={busy} key={loadedRevision}>
            {tab === "details" && <>
              {isNew && !token && <RecipeDestination value={destination} onChange={setDestination} />}
              <RecipeDetails recipe={recipe} update={update} error={error} artwork={artwork.data} calories={calories}
                titleAccent={{ value: activeTitleAccent, disabled: !designReady,
                  onChange: title_accent => setDesign(current => ({ ...current, title_accent })) }} />
            </>}
            {tab === "ingredients" && <RecipeIngredients recipe={recipe} update={update} error={error} calories={calories} />}
            {tab === "method" && <RecipeMethod recipe={recipe} update={update} error={error} />}
            {tab === "artwork" && <RecipeArtwork recipe={recipe} update={update} error={error} artwork={artwork.data}
              onAssetsChanged={() => setPreviewRevision(current => current + 1)} />}
          </fieldset>
          <footer className="editor-footer">
            <span className="muted" role="status">{t(hasChanges ? "unsaved" : token ? "saved" : "newDraft")}</span>
            {!!token && <a className="text-link" href={apiUrl("/recipes/" + recipe.id + "/json")}><Download size={15} />{t("recipeJson")}</a>}
          </footer>
        </>}
        {!!warnings.length && <ul className="workspace-warnings">{warnings.map((warning, index) => <li key={index}>
          <DiagnosticMessage message={warning} fallback="artworkProblem" />
        </li>)}</ul>}
      </section>}
      <CardPreview id={isNew ? undefined : id} draft={recipeDirty || isNew ? recipe : undefined} hidden={nutritionOpen}
        liveCalories={calories.data?.card_text}
        design={designDirty ? nextDesign : undefined} revision={previewRevision}
        expanded={expanded} onExpand={() => setExpanded(current => !current)}
        photoEditor={{ photoId, crop, disabled: busy, onChange: editFraming }}
        controls={recipe && <>
          <ErrorBox error={designResource.error} />
          <CardDesignControls value={design} standard={standardColor}
            disabled={busy || !designReady}
            onChange={setDesign} onCourseColors={() => setCourseColorsOpen(true)} />
        </>} />
      {nutritionOpen && <RecipeNutritionPanel id={nutritionPanelId} calories={calories} onClose={() => {
        setNutritionOpen(false);
        nutritionButton.current?.focus();
      }} />}
    </div>
    {confirmDelete && recipe && <DeleteRecipesDialog recipes={[{ id: recipe.id, name: recipe.name || t("thisRecipe") }]}
      onClose={() => setConfirmDelete(false)} onDeleted={() => {
        allowNavigation();
        void navigate("/recipes", { replace: true });
      }} />}
    {cookingRecipe && <CookingMode recipe={cookingRecipe}
      weights={cookingRecipe === recipe ? calories.data?.ingredients.map(row => row.grams) : undefined}
      onClose={() => setCookingRecipe(undefined)} />}
    {cookbookOpen && recipe && <RecipeCookbookDialog recipeId={recipe.id} onClose={() => setCookbookOpen(false)}
      onAdded={title => { setAddedCookbook(title); setCookbookOpen(false); }} />}
    {shoppingOpen && recipe && <RecipeShoppingDialog sourceName={recipe.name} recipeIds={[recipe.id]}
      servings={recipe.servings || 1} dirty={canSave} saveError={error} prepare={async () => Boolean(await save(false))} onClose={() => {
        setShoppingOpen(false);
        if (isNew && token && !hasChanges) {
          allowNavigation();
          void navigate("/recipes/" + recipe.id, { replace: true });
        }
      }} onSaved={listId => {
        allowNavigation();
        void navigate("/shopping-lists/" + listId);
      }} />}
  </>;
}

function RecipeCookbookDialog({ recipeId, onClose, onAdded }: {
  recipeId: string; onClose: () => void; onAdded: (title: string) => void;
}) {
  const { t } = useLanguage();
  const formId = useId();
  const cookbooks = useResource<BookRow[]>("/cookbooks");
  const [target, setTarget] = useState("");
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const canSubmit = !busy && (target ? cookbooks.data?.some(book => book.id === target) : !!title.trim());

  async function add() {
    if (!canSubmit) return;
    setBusy(true);
    setError(undefined);
    try {
      const current = target ? await api<Saved<Book>>("/cookbooks/" + target) : undefined;
      const book = current
        ? { ...current.record, entries: [...current.record.entries, recipeId] }
        : { id: crypto.randomUUID(), title: title.trim(), entries: [recipeId] };
      const result = await saveRecord("cookbooks", book, current?.token);
      onAdded(result.record.title);
    } catch (reason) {
      setError(reason);
    } finally {
      setBusy(false);
    }
  }

  return <Dialog title={t("addToCookbook")} onClose={() => { if (!busy) onClose(); }} actions={<>
    <button className="button" type="button" disabled={busy} onClick={onClose}>{t("cancel")}</button>
    <button className="button primary" type="submit" form={formId} disabled={!canSubmit}>
      {t(busy ? "saving" : target ? "addToCookbook" : "createCookbook")}
    </button>
  </>}>
    <form id={formId} className="form-stack" onSubmit={event => { event.preventDefault(); void add(); }}>
      <label>{t("cookbook")}<select aria-label={t("cookbook")} value={target} disabled={busy} onChange={event => {
        setTarget(event.target.value);
        setError(undefined);
      }}>
        <option value="">{t("newCookbook")}</option>
        {cookbooks.data?.map(book => <option key={book.id} value={book.id}>{book.title}</option>)}
      </select></label>
      {cookbooks.pending && <p className="muted" role="status">{t("loadingCookbooks")}</p>}
      {!target && <label>{t("cookbookTitle")}<input value={title} required disabled={busy}
        onChange={event => { setTitle(event.target.value); setError(undefined); }} /></label>}
      <ErrorBox error={error ?? cookbooks.error} />
    </form>
  </Dialog>;
}

function RecipeNutritionPanel({ id, calories, onClose }: { id: string; calories: CalorieState; onClose: () => void }) {
  const { t } = useLanguage();
  const fields = useResource<FoodFields>("/nutrition/fields");
  const nutrition = calories.data?.nutrition ?? (calories.pending ? calories.lastData?.nutrition : undefined);
  const pending = calories.pending || fields.pending;
  const loading = <p className="muted" role="status">{t("recipeNutritionLoading")}</p>;

  return <aside id={id} className="editor-panel recipe-nutrition-pane" aria-label={t("recipeNutrition")}>
    <header className="section-heading recipe-nutrition-heading">
      <div>
        <strong>{t("recipeNutrition")}</strong>
        {nutrition && fields.data && <span className="muted proof-updating" role="status">
          {pending ? t("recipeNutritionLoading") : ""}
        </span>}
      </div>
      <button type="button" className="button small" onClick={onClose}>
        <X size={15} aria-hidden="true" />{t("closeNutrition")}
      </button>
    </header>
    <div className="editor-body recipe-nutrition-content" aria-busy={pending}>
      <Suspense fallback={loading}>
        {nutrition && fields.data ? <NutritionOverview fields={fields.data} recipe={nutrition} />
          : pending ? loading : <p className="notice error" role="alert">{t("recipeNutritionUnavailable")}</p>}
      </Suspense>
    </div>
  </aside>;
}

function RecipeDestination({ value, onChange }: { value: string; onChange: (id: string) => void }) {
  const { t } = useLanguage();
  const libraries = useResource<LibraryRow[]>("/libraries");
  const [created, setCreated] = useState<Library[]>([]);
  const [creating, setCreating] = useState(false);
  const options = [...(libraries.data ?? []), ...created.filter(item => !libraries.data?.some(row => row.id === item.id))];
  return <div className="recipe-destination">
    <label>{t("saveInLibrary")}
      <select aria-label={t("saveInLibrary")} value={value}
        onChange={event => event.target.value === "new" ? setCreating(true) : onChange(event.target.value)}>
        <option value="">{t("allRecipes")}</option>
        {options.map(library => <option value={library.id} key={library.id}>{library.name}</option>)}
        <option value="new">{t("newLibraryOption")}</option>
      </select>
    </label>
    <ErrorBox error={libraries.error} />
    {creating && <NewLibraryDialog onClose={() => setCreating(false)} onCreated={library => {
      setCreated(current => [...current, library]);
      onChange(library.id);
      setCreating(false);
    }} />}
  </div>;
}

function NewLibraryDialog({ onCreated, onClose }: { onCreated: (library: Library) => void; onClose: () => void }) {
  const { t } = useLanguage();
  const [id] = useState(() => crypto.randomUUID());
  const [name, setName] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<unknown>();

  async function create() {
    setSaving(true);
    setError(undefined);
    try {
      const saved = await saveRecord("libraries", { id, name: name.trim(), recipe_ids: [] });
      onCreated(saved.record);
    } catch (reason) {
      setError(reason);
    } finally {
      setSaving(false);
    }
  }

  return <Dialog title={t("newLibrary")} onClose={() => { if (!saving) onClose(); }}>
    <form className="form-stack" onSubmit={event => { event.preventDefault(); void create(); }}>
      <label>{t("libraryName")}<input autoFocus required value={name} disabled={saving}
        onChange={event => setName(event.target.value)} /></label>
      <ErrorBox error={error} />
      <footer className="dialog-actions">
        <button type="button" className="button" disabled={saving} onClick={onClose}>{t("cancel")}</button>
        <button type="submit" className="button primary" disabled={saving || !name.trim()}>
          {t(saving ? "creating" : "createLibrary")}
        </button>
      </footer>
    </form>
  </Dialog>;
}
