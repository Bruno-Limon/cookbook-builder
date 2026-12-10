import { ChevronRight, Plus, X } from "lucide-react";
import { useId, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useResource } from "./api";
import { AssetChooser, AssetImport } from "./Assets";
import type { ArtworkOptions, Asset, Dietary, Ingredient, Instruction, Options, Origin, Recipe, Source } from "./types";
import { dietaryLabels, FieldError, label, MoveButtons, moved, numeric, optional, statuses, Thumbnail, truth } from "./ui";

type RecipeFieldsProps = { recipe: Recipe; update: (next: Recipe) => void; error: unknown };
type ArtworkFieldsProps = RecipeFieldsProps & { artwork?: ArtworkOptions };
const dietaryFields = Object.keys(dietaryLabels) as (keyof Dietary)[];

function withDietary(recipe: Recipe, field: keyof Dietary, value: Dietary[keyof Dietary], icon?: string): Recipe {
  return {
    ...recipe,
    dietary: { ...recipe.dietary, [field]: value },
    icons: icon && value !== true ? recipe.icons?.filter(id => id !== icon) : recipe.icons,
  };
}

function ListText({ title, values, onChange, multiline = false }: {
  title: string; values: string[]; onChange: (values: string[]) => void; multiline?: boolean;
}) {
  const [text, setText] = useState(values.join(multiline ? "\n" : ", "));
  function edit(value: string) {
    setText(value);
    onChange(value.split(multiline ? "\n" : ",").map(part => part.trim()).filter(Boolean));
  }
  return <label>{title}{multiline ? <textarea rows={3} value={text} onChange={event => edit(event.target.value)} />
    : <input value={text} onChange={event => edit(event.target.value)} />}</label>;
}

export function RecipeDetails({ recipe, update, error, artwork }: ArtworkFieldsProps) {
  const { data: options } = useResource<Options>("/options");
  const listId = useId();
  const regionListId = useId();
  const [course = "", ...otherCourses] = recipe.classification.course;
  const [origin = { country: null, region: null }, ...otherOrigins] = recipe.origins;
  const source = (edit: Partial<Source>) => update({ ...recipe, source: { ...recipe.source, ...edit } });
  function changeOrigin(edit: Partial<Origin>) {
    const next = { ...origin, ...edit };
    update({ ...recipe, origins: next.country || next.region || otherOrigins.length ? [next, ...otherOrigins] : [] });
  }
  return <div className="form-stack">
    <label>Recipe name<input value={recipe.name} onChange={event => update({ ...recipe, name: event.target.value })} />
      <FieldError error={error} path={["name"]} /></label>
    <label>Description<textarea rows={3} value={recipe.description ?? ""}
      onChange={event => update({ ...recipe, description: optional(event.target.value) })} /></label>
    <div className="form-grid">
      <label>Category<input list={listId} value={recipe.classification.category ?? ""} placeholder="e.g. salad"
        onChange={event => update({ ...recipe, classification: { ...recipe.classification, category: optional(event.target.value) } })} />
        <FieldError error={error} path={["classification", "category"]} />
      </label>
      <datalist id={listId}>{options?.categories.map(category => <option value={category} key={category} />)}</datalist>
      <label>Course<select aria-label="Course" value={course} onChange={event => {
        const selected = event.target.value;
        const next = selected ? [selected, ...otherCourses.filter(value => value !== selected)] : otherCourses;
        update({ ...recipe, classification: { ...recipe.classification, course: next } });
      }}>
        <option value="">Unspecified</option>
        {course && !options?.courses.includes(course) && <option value={course} disabled>{label(course)} (saved)</option>}
        {options?.courses.map(value => <option value={value} key={value}>{label(value)}</option>)}
      </select></label>
      <ListText title="Tags, comma separated" values={recipe.classification.tags}
        onChange={tags => update({ ...recipe, classification: { ...recipe.classification, tags } })} />
      <label>Editorial status<select value={recipe.status} onChange={event =>
        update({ ...recipe, status: event.target.value as Recipe["status"] })}>
        {statuses.map(status => <option value={status} key={status}>{label(status)}</option>)}
      </select></label>
    </div>
    <div className="form-grid">
      <label>Total time (min)<input type="number" min="0" step="1" value={recipe.time ?? ""}
        onChange={event => update({ ...recipe, time: numeric(event.target.value) })} />
        <FieldError error={error} path={["time"]} /></label>
      <label>Calories (kcal)<input type="number" min="0" step="any" value={recipe.calories ?? ""}
        onChange={event => update({ ...recipe, calories: numeric(event.target.value) })} />
        <FieldError error={error} path={["calories"]} /></label>
      <label>Servings<input type="number" min="0.01" step="any" value={recipe.servings ?? ""}
        onChange={event => update({ ...recipe, servings: numeric(event.target.value) })} /></label>
      <label>Difficulty<select value={recipe.difficulty ?? ""} onChange={event => update({ ...recipe, difficulty: numeric(event.target.value) })}>
        <option value="">Unknown</option>{[1, 2, 3, 4, 5].map(level => <option value={level} key={level}>{level} of 5</option>)}
      </select></label>
    </div>
    <section className="field-section">
      <h3>Origin</h3>
      <div className="form-grid">
        <label>Country<select aria-label="Country" value={origin.country ?? ""}
          onChange={event => changeOrigin({ country: optional(event.target.value) })}>
          <option value="">Unknown</option>
          {origin.country && !options?.countries.some(country => country.code === origin.country) && <option value={origin.country}>{origin.country}</option>}
          {options?.countries.map(country => <option value={country.code} key={country.code}>{country.name}</option>)}
        </select></label>
        <label>Region<input list={regionListId} value={origin.region ?? ""} placeholder="Choose or enter a region"
          onChange={event => changeOrigin({ region: optional(event.target.value) })} /></label>
        <datalist id={regionListId}>
          {origin.country && artwork?.regions[origin.country]?.map(region => <option value={region} key={region} />)}
        </datalist>
      </div>
      {otherOrigins.length > 0 && <p className="muted">Also recorded: {otherOrigins.map(item =>
        [item.region, options?.countries.find(country => country.code === item.country)?.name ?? item.country]
          .filter(Boolean).join(", ") || "Unknown").join(" · ")}</p>}
      <FieldError error={error} path={["origins"]} />
    </section>
    <section className="field-section">
      <h3>Dietary declarations</h3>
      <div className="form-grid">
        {dietaryFields.map(field => <label key={field}>{dietaryLabels[field]}
          <select aria-label={dietaryLabels[field]} value={recipe.dietary[field] === null ? "" : String(recipe.dietary[field])}
            onChange={event => update(withDietary(recipe, field, truth(event.target.value), artwork?.dietary_icons[field]))}>
            <option value="">Unknown</option><option value="true">Yes</option><option value="false">No</option>
          </select>
        </label>)}
      </div>
    </section>
    <details className="more-fields">
      <summary>Source, notes, and additional details</summary>
      <div className="form-stack">
        <div className="form-grid">
          <label>Recipe language<input value={recipe.language ?? ""} placeholder="en"
            onChange={event => update({ ...recipe, language: optional(event.target.value) })} /></label>
          <label>Filename slug<input value={recipe.slug ?? ""} placeholder="Generated from the name for new recipes"
            onChange={event => update({ ...recipe, slug: optional(event.target.value) })} /></label>
          <label>Yield<input value={recipe.yield ?? ""} onChange={event => update({ ...recipe, yield: optional(event.target.value) })} /></label>
          <label>Source type<select value={recipe.source.type} onChange={event => source({ type: event.target.value as Source["type"] })}>
            {["manual", "website", "book", "presentation", "file", "other"].map(type => <option value={type} key={type}>{label(type)}</option>)}
          </select></label>
          <label>Source author<input value={recipe.source.author ?? ""} onChange={event => source({ author: optional(event.target.value) })} /></label>
          <label>Source URL<input type="url" value={recipe.source.url ?? ""} onChange={event => source({ url: optional(event.target.value) })} /></label>
          <label>Source filename<input value={recipe.source.file ?? ""} onChange={event => source({ file: optional(event.target.value) })} /></label>
          <label>Source rights<input value={recipe.source.rights ?? ""} onChange={event => source({ rights: optional(event.target.value) })} /></label>
          <label>Slide<input type="number" min="1" step="1" value={recipe.source.slide ?? ""}
            onChange={event => source({ slide: numeric(event.target.value) })} /></label>
          <label>Page<input type="number" min="1" step="1" value={recipe.source.page ?? ""}
            onChange={event => source({ page: numeric(event.target.value) ?? undefined })} /></label>
          <label>Card on page<input type="number" min="1" max="3" step="1" value={recipe.source.card ?? ""}
            onChange={event => source({ card: numeric(event.target.value) ?? undefined })} /></label>
        </div>
        <ListText title="Alternative names, one per line" multiline values={recipe.alternative_names}
          onChange={alternative_names => update({ ...recipe, alternative_names })} />
        <ListText title="Notes, one per line" multiline values={recipe.notes} onChange={notes => update({ ...recipe, notes })} />
        <label>Original source text<textarea rows={3} value={recipe.source.raw_text ?? ""}
          onChange={event => source({ raw_text: optional(event.target.value) })} /></label>
      </div>
    </details>
  </div>;
}

const blankIngredient: Ingredient = { name: null, quantity: null, unit: null, original_text: "", preparation: null, group: null, optional: null };
const blankInstruction: Instruction = { text: "", group: null };

function RecipeRows<Row>({ title, rowLabel, field, rows, blank, printedText, onChange, error, children }: {
  title: string; rowLabel: string; field: "ingredients" | "instructions"; rows: Row[]; blank: Row;
  printedText: (row: Row) => string; onChange: (rows: Row[]) => void; error: unknown;
  children: (row: Row, change: (patch: Partial<Row>) => void, autoFocus: boolean) => ReactNode;
}) {
  const groupId = useId();
  const [expanded, setExpanded] = useState<number>();
  const [focusNew, setFocusNew] = useState(false);

  function show(index?: number, focus = false) {
    setExpanded(index);
    setFocusNew(focus);
  }

  return <div className="recipe-row-list">
    <div className="section-heading recipe-row-toolbar">
      <h3>{title}</h3>
      <button type="button" className="button small" onClick={() => {
        onChange([...rows, blank]);
        show(rows.length, true);
      }}><Plus size={15} />Add {rowLabel}</button>
    </div>
    {rows.map((row, index) => {
      const open = expanded === index;
      const name = rowLabel + " " + (index + 1);
      const panel = groupId + "-" + index;
      const change = (patch: Partial<Row>) => onChange(rows.map((item, position) => position === index ? { ...item, ...patch } : item));
      return <div className="recipe-edit-row" key={index}>
        <button type="button" className="recipe-row-summary" aria-expanded={open} aria-controls={panel}
          onClick={() => show(open ? undefined : index)}>
          <ChevronRight size={16} aria-hidden="true" />
          <span>{printedText(row) || label(name)}</span>
        </button>
        <div id={panel} className="recipe-row-fields" hidden={!open}>
          {open && <>
            <MoveButtons index={index} total={rows.length} name={name}
              onMove={(from, to) => {
                onChange(moved(rows, from, to));
                show(to);
              }}
              onRemove={() => {
                onChange(rows.filter((_, position) => position !== index));
                show();
              }} />
            {children(row, change, focusNew)}
          </>}
        </div>
        <FieldError error={error} path={[field, index]} />
      </div>;
    })}
  </div>;
}

export function RecipeIngredients({ recipe, update, error }: RecipeFieldsProps) {
  const unitId = useId();
  return <>
    <datalist id={unitId}><option value="g" /><option value="ml" /></datalist>
    <RecipeRows title="Ingredients" rowLabel="ingredient" field="ingredients" rows={recipe.ingredients} blank={blankIngredient}
      printedText={row => row.original_text} onChange={ingredients => update({ ...recipe, ingredients })} error={error}>
      {(row, change, autoFocus) => {
        const range = typeof row.quantity === "object" ? row.quantity : null;
        return <>
          <label>Line that prints<textarea aria-label="Line that prints" rows={2} autoFocus={autoFocus} value={row.original_text}
            onChange={event => change({ original_text: event.target.value })} /></label>
          <div className="form-grid">
            <label>Ingredient name<input value={row.name ?? ""} onChange={event => change({ name: optional(event.target.value) })} /></label>
            <label>Unit<input list={unitId} value={row.unit ?? ""} onChange={event => change({ unit: optional(event.target.value) })} /></label>
            {range ? <>
              <label>Minimum amount<input type="number" step="any" min="0" value={range.min ?? ""}
                onChange={event => change({ quantity: { ...range, min: numeric(event.target.value) } })} /></label>
              <label>Maximum amount<input type="number" step="any" min="0" value={range.max ?? ""}
                onChange={event => change({ quantity: { ...range, max: numeric(event.target.value) } })} /></label>
            </> : <label>Amount<input type="number" min="0" step="any" value={typeof row.quantity === "number" ? row.quantity : ""}
              onChange={event => change({ quantity: numeric(event.target.value) })} /></label>}
            <label>Quantity format<select value={range ? "range" : "amount"} onChange={event =>
              change({ quantity: event.target.value === "range" ? { min: null, max: null } : null })}>
              <option value="amount">Single amount</option><option value="range">Range</option>
            </select></label>
            <label>Group<input value={row.group ?? ""} onChange={event => change({ group: optional(event.target.value) })} /></label>
            <label>Preparation<input value={row.preparation ?? ""} onChange={event => change({ preparation: optional(event.target.value) })} /></label>
            <label>Optional<select value={row.optional === null ? "" : String(row.optional)}
              onChange={event => change({ optional: truth(event.target.value) })}>
              <option value="">Unknown</option><option value="true">Yes</option><option value="false">No</option>
            </select></label>
          </div>
        </>;
      }}
    </RecipeRows>
  </>;
}

export function RecipeMethod({ recipe, update, error }: RecipeFieldsProps) {
  return <RecipeRows title="Method" rowLabel="step" field="instructions" rows={recipe.instructions} blank={blankInstruction}
    printedText={row => row.text} onChange={instructions => update({ ...recipe, instructions })} error={error}>
    {(row, change, autoFocus) => <>
      <label>Instruction<textarea aria-label="Instruction" rows={3} autoFocus={autoFocus} value={row.text}
        onChange={event => change({ text: event.target.value })} /></label>
      <label>Group<input value={row.group ?? ""} onChange={event => change({ group: optional(event.target.value) })} /></label>
    </>}
  </RecipeRows>;
}

export function RecipeArtwork({ recipe, update, artwork, onAssetsChanged }: ArtworkFieldsProps & { onAssetsChanged: () => void }) {
  const [chooser, setChooser] = useState<"photo" | "icon">();
  const [addingFlag, setAddingFlag] = useState(false);
  const photo = recipe.images[0];
  const icons = recipe.icons ?? [];
  const badges = dietaryFields.flatMap(field => {
    const id = artwork?.dietary_icons[field];
    return id && recipe.dietary[field] === true && !icons.includes(id) ? [id] : [];
  });
  const displayOrder = [...icons, ...badges];

  function select(asset: Asset) {
    if (chooser === "icon") {
      if (asset.dietary_field) {
        update(withDietary(recipe, asset.dietary_field, true, asset.id));
        if (artwork?.dietary_icons[asset.dietary_field] !== asset.id) onAssetsChanged();
      } else if (!icons.includes(asset.id)) {
        update({ ...recipe, icons: [...icons, asset.id] });
      }
    } else {
      const alias = asset.variants["portrait-v1"]?.path.split("/").at(-1)?.replace(/\.[^.]+$/, "");
      if (!photo || (photo.asset_id !== asset.id && photo.asset_id !== alias)) {
        update({ ...recipe, images: [{ asset_id: asset.id, alt_text: null }] });
      }
    }
    setChooser(undefined);
  }
  return <div className="form-stack repeat-list">
    <div className="section-heading"><h3>Photo</h3>
      <button type="button" className="button small" onClick={() => setChooser("photo")}>
        {photo ? "Change photo" : <><Plus size={15} />Add photo</>}
      </button>
    </div>
    {photo && <div className="repeat-row">
      <div className="section-heading"><Thumbnail id={photo.asset_id} />
        <button type="button" className="icon-button remove" aria-label="Remove photo"
          onClick={() => update({ ...recipe, images: [] })}><X size={16} /></button></div>
      <label>Alternative text<input value={photo.alt_text ?? ""} onChange={event => update({ ...recipe,
        images: [{ ...photo, alt_text: optional(event.target.value) }],
      })} /></label>
    </div>}
    <div className="section-heading"><h3>Attached icons</h3><button className="button small" type="button"
      onClick={() => setChooser("icon")}><Plus size={15} />Add icon</button></div>
    <p className="muted">Adding a dietary badge sets its declaration to Yes. Removing it sets a Yes declaration to Unknown.</p>
    {displayOrder.map((icon, index) => {
      const field = dietaryFields.find(key => artwork?.dietary_icons[key] === icon);
      const name = field ? dietaryLabels[field] : "Icon " + (index + 1);
      function remove() {
        if (field && recipe.dietary[field] === true) update(withDietary(recipe, field, null, icon));
        else update({ ...recipe, icons: icons.filter(id => id !== icon) });
      }
      return <div className="artwork-line" key={icon}>
        <Thumbnail id={icon} />
        <Link to={"/assets?kind=icon&asset=" + encodeURIComponent(icon)}>{name}</Link>
        {field && recipe.dietary[field] === false && <span className="muted">Hidden on card</span>}
        <MoveButtons index={index} total={displayOrder.length} name={field ? name : name.toLowerCase()}
          onMove={(from, to) => update({ ...recipe, icons: moved(displayOrder, from, to) })} onRemove={remove} />
      </div>;
    })}
    <section className="field-section flag-assets">
      <h3>Flag assets</h3>
      <p className="muted">Uploads add shared flags to Assets. The recipe uses flags for the country and region selected in Details.</p>
      <button className="button small" type="button" onClick={() => setAddingFlag(true)}><Plus size={15} />Add flag to Assets</button>
    </section>
    {chooser && <AssetChooser kind={chooser} needsPortrait={chooser === "photo"}
      onSelect={select} onClose={() => setChooser(undefined)} />}
    {addingFlag && <AssetImport kind="flag" initialOrigin={recipe.origins[0]} onClose={() => setAddingFlag(false)}
      onImported={() => { setAddingFlag(false); onAssetsChanged(); }} />}
  </div>;
}
