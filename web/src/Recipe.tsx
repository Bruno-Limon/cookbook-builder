import { Download, Save, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { saveRecord, useResource } from "./api";
import { DeleteRecipesDialog } from "./DeleteRecipes";
import { CardPreview } from "./Preview";
import { PrintButton } from "./Print";
import { RecipeArtwork, RecipeDetails, RecipeIngredients, RecipeMethod } from "./RecipeFields";
import type { ArtworkOptions, Library, LibraryRow, Recipe, Saved } from "./types";
import { Dialog, ErrorBox, label, PageHeading, TabBar, useDirtyGuard } from "./ui";

const tabs = [["details", "Details"], ["ingredients", "Ingredients"], ["method", "Method"], ["artwork", "Artwork"]] as const;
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
  return <RecipeWorkspace key={id} id={id} />;
}

function RecipeWorkspace({ id }: { id: string }) {
  const isNew = id === "new";
  const navigate = useNavigate();
  const [revision, setRevision] = useState(0);
  const [previewRevision, setPreviewRevision] = useState(0);
  const artwork = useResource<ArtworkOptions>("/options/artwork", previewRevision);
  const resource = useResource<Saved<Recipe>>(isNew ? null : "/recipes/" + id, revision);
  const [recipe, setRecipe] = useState<Recipe | undefined>(() => isNew ? blankRecipe() : undefined);
  const [destination, setDestination] = useState("");
  const [token, setToken] = useState<string>();
  const [warnings, setWarnings] = useState<string[]>([]);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [error, setError] = useState<unknown>();
  const [expanded, setExpanded] = useState(false);
  const [tab, setTab] = useState<Tab>("details");
  const allowNavigation = useDirtyGuard(dirty);
  const saved = resource.data;
  useEffect(() => {
    if (!saved) return;
    setRecipe(saved.record);
    setToken(saved.token);
    setWarnings(saved.warnings ?? []);
    setDirty(false);
    setError(undefined);
  }, [saved]);

  function update(next: Recipe) {
    setRecipe(next);
    setDirty(true);
    setError(undefined);
  }

  async function save(): Promise<string | null> {
    if (!recipe || !recipe.name.trim()) return null;
    if (!dirty && token) return recipe.id;
    setBusy(true);
    setError(undefined);
    try {
      const slug = recipe.name.normalize("NFKD").toLowerCase().replace(/[\u0300-\u036f]/g, "")
        .replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 100).replace(/-$/, "");
      const record = isNew && !recipe.slug ? { ...recipe, slug: slug || "recipe" } : recipe;
      const location = isNew && destination ? "libraries/" + destination + "/recipes" : "recipes";
      const result = await saveRecord(location, record, token);
      setRecipe(result.record);
      setToken(result.token);
      setWarnings(result.warnings ?? []);
      setDirty(false);
      if (isNew) {
        allowNavigation();
        void navigate("/recipes/" + result.record.id, { replace: true });
      }
      return result.record.id;
    } catch (reason) {
      setError(reason);
      return null;
    } finally {
      setBusy(false);
    }
  }

  return <>
    <PageHeading title={recipe?.name || (isNew ? "New recipe" : "Recipe")}
      context={recipe ? label(recipe.status) + " recipe" : undefined} back={{ to: "/recipes", label: "Recipes" }}
      actions={recipe && <>
        <PrintButton kind="card" ready={!busy && !!recipe.name.trim() && !!recipe.images.length}
          dirty={dirty || !token} prepare={save} />
        {!!token && <button type="button" className="button remove" disabled={busy}
          onClick={() => setConfirmDelete(true)}><Trash2 size={16} />Delete recipe</button>}
        <button type="button" className="button primary" disabled={busy || !recipe.name.trim() || (!dirty && !!token)}
          onClick={() => void save()}><Save size={16} />{busy ? "Saving…" : "Save"}</button>
      </>} />
    <ErrorBox error={error ?? resource.error} />
    {artwork.error != null && <p className="notice error" role="alert">
      Artwork options could not load. If you just updated Cookbook, restart its Python server and reload this tab.
    </p>}
    {error != null && !isNew && <button className="button small" type="button" onClick={() => {
      if (!dirty || window.confirm("Reload the saved recipe and discard your changes?")) setRevision(current => current + 1);
    }}>Reload saved recipe</button>}
    <div className={"workspace-grid recipe-editor-grid" + (expanded ? " preview-expanded" : "")}>
      {!expanded && <section className="editor-panel" aria-label="Recipe editor">
        {resource.pending && !recipe && <p role="status" className="editor-body muted">Loading recipe…</p>}
        {recipe && <>
          <TabBar name="Recipe fields" selected={tab} tabs={tabs} onSelect={setTab} />
          <fieldset className="editor-body" disabled={busy} key={revision}>
            {tab === "details" && <>
              {isNew && <RecipeDestination value={destination} onChange={setDestination} />}
              <RecipeDetails recipe={recipe} update={update} error={error} artwork={artwork.data} />
            </>}
            {tab === "ingredients" && <RecipeIngredients recipe={recipe} update={update} error={error} />}
            {tab === "method" && <RecipeMethod recipe={recipe} update={update} error={error} />}
            {tab === "artwork" && <RecipeArtwork recipe={recipe} update={update} error={error} artwork={artwork.data}
              onAssetsChanged={() => setPreviewRevision(current => current + 1)} />}
          </fieldset>
          <footer className="editor-footer">
            <span className="muted" role="status">{dirty ? "Unsaved changes" : token ? "Saved" : "New draft"}</span>
            {!!token && <a className="text-link" href={"/api/recipes/" + recipe.id + "/json"}><Download size={15} />Recipe JSON</a>}
          </footer>
        </>}
        {!!warnings.length && <ul className="workspace-warnings">{warnings.map(warning => <li key={warning}>{warning}</li>)}</ul>}
      </section>}
      <CardPreview id={isNew ? undefined : id} draft={dirty || isNew ? recipe : undefined}
        revision={previewRevision} expanded={expanded} onExpand={() => setExpanded(current => !current)} />
    </div>
    {confirmDelete && recipe && <DeleteRecipesDialog recipes={[{ id: recipe.id, name: recipe.name || "this recipe" }]}
      onClose={() => setConfirmDelete(false)} onDeleted={() => {
        allowNavigation();
        void navigate("/recipes", { replace: true });
      }} />}
  </>;
}

function RecipeDestination({ value, onChange }: { value: string; onChange: (id: string) => void }) {
  const libraries = useResource<LibraryRow[]>("/libraries");
  const [created, setCreated] = useState<Library[]>([]);
  const [creating, setCreating] = useState(false);
  const options = [...(libraries.data ?? []), ...created.filter(item => !libraries.data?.some(row => row.id === item.id))];
  return <div className="recipe-destination">
    <label>Save in library
      <select aria-label="Save in library" value={value}
        onChange={event => event.target.value === "new" ? setCreating(true) : onChange(event.target.value)}>
        <option value="">All recipes</option>
        {options.map(library => <option value={library.id} key={library.id}>{library.name}</option>)}
        <option value="new">New library…</option>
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

  return <Dialog title="New library" onClose={() => { if (!saving) onClose(); }}>
    <form className="form-stack" onSubmit={event => { event.preventDefault(); void create(); }}>
      <label>Library name<input autoFocus required value={name} disabled={saving}
        onChange={event => setName(event.target.value)} /></label>
      <ErrorBox error={error} />
      <footer className="dialog-actions">
        <button type="button" className="button" disabled={saving} onClick={onClose}>Cancel</button>
        <button type="submit" className="button primary" disabled={saving || !name.trim()}>
          {saving ? "Creating…" : "Create library"}
        </button>
      </footer>
    </form>
  </Dialog>;
}
