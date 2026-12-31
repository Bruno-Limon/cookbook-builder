import { BookCopy, BookOpen, CopyPlus, GripVertical, LibraryBig, Plus, Save, ShoppingCart, Trash2, X } from "lucide-react";
import { useMemo, useRef, useState, type CSSProperties } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { request, saveRecord, useResource } from "./api";
import { RecipePicker } from "./Catalog";
import { DeleteRecipesDialog, type RecipeRemoval, type RecipeToDelete } from "./DeleteRecipes";
import { cardCount, recipeCount } from "./display";
import { useLanguage } from "./i18n";
import { SheetPreview, useBookPreview } from "./Preview";
import { PrintButton } from "./Print";
import { RecipeShoppingDialog } from "./RecipeShopping";
import type { Book, BookRow, Library, LibraryRow, RecipeRow, Saved } from "./types";
import { Dialog, ErrorBox, MoveButtons, moved, PageHeading, SelectRecipePage, useDirtyGuard } from "./ui";

export function GroupsPage({ kind }: { kind: "cookbooks" | "libraries" }) {
  const { t } = useLanguage();
  const books = kind === "cookbooks";
  const [revision, setRevision] = useState(0);
  const [toDelete, setToDelete] = useState<BookRow>();
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<unknown>();
  const results = useResource<(BookRow | LibraryRow)[]>("/" + kind, revision);

  async function deleteBook(book: BookRow) {
    setDeleting(true);
    setDeleteError(undefined);
    try {
      await request("/cookbooks/" + book.id, { method: "DELETE" });
      setRevision(value => value + 1);
      setToDelete(undefined);
    } catch (reason) {
      setDeleteError(reason);
    } finally {
      setDeleting(false);
    }
  }

  return <>
    <PageHeading title={t(kind)} actions={<Link to={"/" + kind + "/new"} className="button primary">
      <Plus size={18} />{t(books ? "newCookbook" : "newLibrary")}</Link>} />
    <ErrorBox error={results.error} />
    {results.pending && <p className="muted" role="status">{t(books ? "loadingCookbooks" : "loadingLibraries")}</p>}
    <div className="group-list">
      {!books && <Link className="group-row" to="/recipes"><LibraryBig size={23} /><strong>{t("allRecipes")}</strong>
        <span className="muted">{t("workspaceCatalog")}</span></Link>}
      {results.data?.map(record => "title" in record
        ? <div className="cookbook-list-row" key={record.id}>
          <Link className="group-row" to={"/cookbooks/" + record.id}>
            <BookCopy size={23} /><strong>{record.title}</strong>
            <span className="muted">{cardCount(t, record.count)}</span>
          </Link>
          <button type="button" className="icon-button remove" aria-label={t("deleteNamed", { name: record.title })} title={t("deleteCookbook")}
            onClick={() => { setDeleteError(undefined); setToDelete(record); }}><Trash2 size={17} /></button>
        </div>
        : <Link className="group-row" key={record.id} to={"/libraries/" + record.id}>
          <LibraryBig size={23} /><strong>{record.name}</strong>
          <span className="muted">{recipeCount(t, record.count)}</span>
        </Link>)}
    </div>
    {books && results.data?.length === 0 && <p className="empty">{t("cookbooksEmpty")}</p>}
    {toDelete && <Dialog title={t("deleteCookbookTitle")} onClose={() => { if (!deleting) setToDelete(undefined); }}>
      <p>{t("deleteCookbookConfirm", { name: toDelete.title })}</p>
      <ErrorBox error={deleteError} />
      <footer className="dialog-actions">
        <button type="button" className="button" disabled={deleting} onClick={() => setToDelete(undefined)}>{t("cancel")}</button>
        <button type="button" className="button danger" disabled={deleting} onClick={() => void deleteBook(toDelete)}>
          {t(deleting ? "deleting" : "deleteCookbook")}
        </button>
      </footer>
    </Dialog>}
  </>;
}

function useSelection(): RecipeRow[] {
  const location = useLocation();
  return (location.state as { selection?: RecipeRow[] } | null)?.selection ?? [];
}

type Placement = { key: string; recipe: string };
const placement = (recipe: string): Placement => ({ key: crypto.randomUUID(), recipe });

export function BookPage() {
  const { id = "new" } = useParams();
  return <LoadBook key={id} id={id} />;
}

function LoadBook({ id }: { id: string }) {
  const { t } = useLanguage();
  const source = useResource<Saved<Book>>(id === "new" ? null : "/cookbooks/" + id);
  const selection = useSelection();
  if (id === "new" || source.data) return <BookEditor saved={source.data} selection={selection} />;
  return <><PageHeading title={t("cookbook")} back={{ to: "/cookbooks", label: t("cookbooks") }} />
    <ErrorBox error={source.error} />{source.pending && <p className="muted" role="status">{t("loadingCookbook")}</p>}</>;
}

function BookEditor({ saved, selection }: { saved?: Saved<Book>; selection: RecipeRow[] }) {
  const { t, number } = useLanguage();
  const navigate = useNavigate();
  const [id] = useState(() => saved?.record.id ?? crypto.randomUUID());
  const [title, setTitle] = useState(saved?.record.title ?? "");
  const [token, setToken] = useState(saved?.token);
  const [rows, setRows] = useState(() => [...(saved?.record.entries ?? []), ...selection.map(row => row.id)].map(placement));
  const [names, setNames] = useState(() => ({ ...saved?.names, ...Object.fromEntries(selection.map(row => [row.id, row.name])) }));
  const [dirty, setDirty] = useState(selection.length > 0);
  const [busy, setBusy] = useState(false);
  const [picker, setPicker] = useState(false);
  const [shoppingOpen, setShoppingOpen] = useState(false);
  const [error, setError] = useState<unknown>();
  const [sheet, setSheet] = useState(1);
  const [dragging, setDragging] = useState<string>();
  const allowNavigation = useDirtyGuard(dirty);
  const book: Book = useMemo(() => ({ id, title, entries: rows.map(row => row.recipe) }), [id, title, rows]);
  const preview = useBookPreview(book, sheet);
  const previewPane = useRef<HTMLElement>(null);
  const canSave = !!title.trim() && (rows.length > 0 || !!token);
  const bookReady = canSave && !!rows.length && !busy;
  const needsSave = dirty || !token;

  function showPlacementSheet(next: number) {
    setSheet(next);
    const pane = previewPane.current;
    const top = pane?.getBoundingClientRect().top;
    if (top !== undefined && (top < 0 || top + 60 > window.innerHeight)) {
      pane?.scrollIntoView({ block: "start" });
    }
  }

  function change(next: Placement[]) {
    setRows(next);
    setDirty(true);
    setSheet(1);
    setError(undefined);
  }

  async function save(openBook = true): Promise<string | null> {
    if (!canSave) return null;
    if (token && !dirty) return id;
    setBusy(true);
    setError(undefined);
    try {
      const result = await saveRecord("cookbooks", book, token);
      setToken(result.token);
      setNames(result.names ?? {});
      setDirty(false);
      if (openBook && (!token || selection.length)) {
        allowNavigation();
        void navigate("/cookbooks/" + id, { replace: true, state: null });
      }
      return id;
    } catch (reason) {
      setError(reason);
      return null;
    } finally {
      setBusy(false);
    }
  }

  function closeShopping() {
    setShoppingOpen(false);
    if (token && !dirty && (!saved || selection.length)) {
      allowNavigation();
      void navigate("/cookbooks/" + id, { replace: true, state: null });
    }
  }

  return <div className="book-editor">
    <PageHeading title={title || t("newCookbook")} context={t("cookbook")} back={{ to: "/cookbooks", label: t("cookbooks") }}
      actions={<><PrintButton kind="book" ready={bookReady} dirty={needsSave} prepare={save} />
        <button type="button" className="button" disabled={!bookReady} aria-haspopup="dialog" onClick={() => {
          setError(undefined);
          setShoppingOpen(true);
        }}><ShoppingCart size={16} aria-hidden="true" />{t("shoppingGenerate")}</button>
        <button type="button" className="button primary" disabled={!canSave || busy || !needsSave}
          onClick={() => void save()}><Save size={16} />{t(busy ? "saving" : "save")}</button></>} />
    <ErrorBox error={error} />
    <div className="workspace-grid book-grid">
      <section className="editor-panel" aria-label={t("cookbookEditor")}>
        <fieldset className="editor-body form-stack" disabled={busy}>
          <label>{t("cookbookTitle")}<input value={title} onChange={event => {
            setTitle(event.target.value);
            setDirty(true);
            setError(undefined);
          }} /></label>
          <div className="section-heading"><h3>{t("printOrder")}</h3><button className="button small" type="button"
            onClick={() => setPicker(true)}><Plus size={16} />{t("addRecipes")}</button></div>
          {!rows.length && <p className="empty small-empty">{t("printOrderEmpty")}</p>}
          <ol className="placement-list" role="list"
            style={{ "--placement-number-width": `${number(rows.length).length + 1}ch` } as CSSProperties}>
            {rows.map((entry, index) => {
              const name = names[entry.recipe] ?? t("missingRecipe");
              const placementSheet = preview.layout?.placement_sheets[index];
              return <li key={entry.key} draggable={!busy} className={dragging === entry.key ? "dragging" : ""}
                onDragStart={event => {
                  event.dataTransfer.setData("text/x-cookbook-placement", entry.key);
                  event.dataTransfer.effectAllowed = "move";
                  setDragging(entry.key);
                }}
                onDragEnd={() => setDragging(undefined)}
                onDragOver={event => { if (dragging) event.preventDefault(); }}
                onDrop={event => {
                  event.preventDefault();
                  const key = event.dataTransfer.getData("text/x-cookbook-placement");
                  const from = rows.findIndex(row => row.key === key);
                  if (from >= 0 && from !== index) change(moved(rows, from, index));
                  setDragging(undefined);
                }}>
                <span className="placement-number" aria-hidden="true">{number(index + 1)}.</span>
                <div className="placement-main">
                  <span className="placement-name"><GripVertical size={16} aria-hidden="true" />
                    {names[entry.recipe] ? <Link to={"/recipes/" + entry.recipe}>{name}</Link> : <span className="field-error" title={entry.recipe}>{name}</span>}
                  </span>
                  <div className="placement-actions">
                    {placementSheet !== undefined && <button className="button small placement-sheet" type="button"
                      aria-label={t("jumpToPlacement", { sheet: placementSheet, name })}
                      onClick={() => showPlacementSheet(placementSheet)}>{t("placementSheet", { sheet: placementSheet })}</button>}
                    <button className="icon-button" type="button" aria-label={t("repeatRecipe", { name })} onClick={() =>
                      change([...rows.slice(0, index + 1), placement(entry.recipe), ...rows.slice(index + 1)])}><CopyPlus size={16} /></button>
                    <MoveButtons index={index} total={rows.length} name={name}
                      onMove={(from, to) => change(moved(rows, from, to))}
                      onRemove={() => change(rows.filter(row => row.key !== entry.key))} />
                  </div>
                </div>
              </li>;
            })}
          </ol>
        </fieldset>
        <footer className="editor-footer"><span role="status" className="muted">{t(dirty ? "unsaved" : token ? "saved" : "newCookbook")}</span>
          <span className="muted">{cardCount(t, rows.length)}</span></footer>
      </section>
      <SheetPreview preview={preview} sheet={sheet} onSheet={setSheet} paneRef={previewPane} />
    </div>
    {shoppingOpen && <RecipeShoppingDialog sourceName={title} recipeIds={book.entries} cookbook dirty={needsSave}
      saveError={error} prepare={async () => Boolean(await save(false))} onClose={closeShopping} onSaved={listId => {
        allowNavigation();
        void navigate("/shopping-lists/" + listId, { replace: !saved || selection.length > 0 });
      }} />}
    {picker && <RecipePicker onClose={() => setPicker(false)} onAdd={picked => {
      setNames({ ...names, ...Object.fromEntries(picked.map(row => [row.id, row.name])) });
      change([...rows, ...picked.map(row => placement(row.id))]);
      setPicker(false);
    }} />}
  </div>;
}

export function LibraryPage() {
  const { id = "new" } = useParams();
  return <LoadLibrary key={id} id={id} />;
}

function LoadLibrary({ id }: { id: string }) {
  const { t } = useLanguage();
  const source = useResource<Saved<Library>>(id === "new" ? null : "/libraries/" + id);
  const selection = useSelection();
  if (id === "new" || source.data) return <LibraryEditor saved={source.data} selection={selection} />;
  return <><PageHeading title={t("library")} back={{ to: "/libraries", label: t("libraries") }} />
    <ErrorBox error={source.error} />{source.pending && <p className="muted" role="status">{t("loadingLibrary")}</p>}</>;
}

function LibraryEditor({ saved, selection }: { saved?: Saved<Library>; selection: RecipeRow[] }) {
  const { t } = useLanguage();
  const navigate = useNavigate();
  const [id] = useState(() => saved?.record.id ?? crypto.randomUUID());
  const [name, setName] = useState(saved?.record.name ?? "");
  const [token, setToken] = useState(saved?.token);
  const [rows, setRows] = useState(() => [...new Set([...(saved?.record.recipe_ids ?? []), ...selection.map(row => row.id)])]);
  const [names, setNames] = useState(() => ({ ...saved?.names, ...Object.fromEntries(selection.map(row => [row.id, row.name])) }));
  const [dirty, setDirty] = useState(selection.some(row => !saved?.record.recipe_ids.includes(row.id)));
  const [busy, setBusy] = useState(false);
  const [picker, setPicker] = useState(false);
  const [picked, setPicked] = useState(() => new Set<string>());
  const [toDelete, setToDelete] = useState<RecipeToDelete[]>();
  const [error, setError] = useState<unknown>();
  const allowNavigation = useDirtyGuard(dirty);
  const selectable = rows.filter(recipeId => names[recipeId]);

  function afterDelete(result: RecipeRemoval) {
    const deleted = new Set(result.deleted_ids);
    setRows(current => current.filter(recipeId => !deleted.has(recipeId)));
    setPicked(current => new Set([...current].filter(recipeId => !deleted.has(recipeId))));
    const changed = result.libraries.find(library => library.id === id);
    if (changed) {
      setToken(current => current === changed.previous_token ? changed.token : current);
    }
    setToDelete(undefined);
  }

  async function save() {
    setBusy(true);
    setError(undefined);
    try {
      const result = await saveRecord("libraries", { id, name, recipe_ids: rows }, token);
      setToken(result.token);
      setRows(result.record.recipe_ids);
      setNames(result.names ?? {});
      setDirty(false);
      if (!token || selection.length) {
        allowNavigation();
        void navigate("/libraries/" + id, { replace: true, state: null });
      }
    } catch (reason) {
      setError(reason);
    } finally {
      setBusy(false);
    }
  }
  return <>
    <PageHeading title={name || t("newLibrary")} context={t("library")} back={{ to: "/libraries", label: t("libraries") }}
      actions={<>{token && <Link to={"/recipes?library=" + id} className="button"><BookOpen size={16} />{t("browseRecipes")}</Link>}
        <button className="button primary" type="button" disabled={!name.trim() || busy || (!dirty && !!token)}
          onClick={() => void save()}><Save size={16} />{t(busy ? "saving" : "save")}</button></>} />
    <ErrorBox error={error} />
    <section className="editor-panel library-editor" aria-label={t("libraryEditor")}>
      <fieldset className="editor-body form-stack" disabled={busy}>
        <label>{t("libraryName")}<input value={name} onChange={event => {
          setName(event.target.value);
          setDirty(true);
        }} /></label>
        <div className="section-heading"><div className="recipe-cell">
          {!!selectable.length && <SelectRecipePage total={selectable.length}
            selected={selectable.filter(recipeId => picked.has(recipeId)).length}
            onChange={selected => setPicked(new Set(selected ? selectable : []))} />}
          <h3>{t("recipes")}</h3>
        </div><div className="actions">
          {picked.size >= 2 && <button className="button small remove" type="button"
            onClick={() => setToDelete(rows.filter(recipeId => picked.has(recipeId)).map(recipeId =>
              ({ id: recipeId, name: names[recipeId] ?? t("recipe") })))}>
            <Trash2 size={16} />{t("deleteSelected")}
          </button>}
          <button className="button small" type="button" onClick={() => setPicker(true)}><Plus size={16} />{t("addRecipes")}</button>
        </div></div>
        <p className="muted">{t("librarySaveHelp")}</p>
        {!rows.length && <p className="empty small-empty">{t("libraryEmpty")}</p>}
        <ul className="reference-list">{rows.map(recipe => <li key={recipe}>
          <div className="recipe-cell">
            {names[recipe] ? <>
              <input type="checkbox" aria-label={t("selectNamed", { name: names[recipe]! })} checked={picked.has(recipe)} onChange={() => {
                setPicked(current => {
                  const next = new Set(current);
                  if (next.has(recipe)) next.delete(recipe);
                  else next.add(recipe);
                  return next;
                });
              }} />
              <Link to={"/recipes/" + recipe}>{names[recipe]}</Link>
            </> : <span className="field-error" title={recipe}>{t("missingRecipe")}</span>}
          </div>
          <div className="row-actions">
            <button type="button" className="icon-button remove" aria-label={t("removeNamedFromLibrary", { name: names[recipe] ?? t("missingRecipe") })}
              title={t("removeFromLibrary")} onClick={() => {
                setRows(current => current.filter(id => id !== recipe));
                setPicked(current => new Set([...current].filter(id => id !== recipe)));
                setDirty(true);
              }}><X size={17} /></button>
            {names[recipe] && <button type="button" className="icon-button remove" aria-label={t("deleteNamed", { name: names[recipe]! })}
              title={t("deleteRecipe")} onClick={() => setToDelete([{ id: recipe, name: names[recipe] ?? t("recipe") }])}>
              <Trash2 size={16} />
            </button>}
          </div>
        </li>)}</ul>
      </fieldset>
      <footer className="editor-footer"><span role="status" className="muted">{t(dirty ? "unsaved" : token ? "saved" : "newLibrary")}</span>
        <span className="muted">{recipeCount(t, rows.length)}</span></footer>
    </section>
    {picker && <RecipePicker onClose={() => setPicker(false)} onAdd={picked => {
      const added = picked.filter(row => !rows.includes(row.id));
      if (added.length) {
        setRows([...rows, ...added.map(row => row.id)]);
        setNames({ ...names, ...Object.fromEntries(added.map(row => [row.id, row.name])) });
        setDirty(true);
      }
      setPicker(false);
    }} />}
    {toDelete && <DeleteRecipesDialog recipes={toDelete} onClose={() => setToDelete(undefined)} onDeleted={afterDelete} />}
  </>;
}
