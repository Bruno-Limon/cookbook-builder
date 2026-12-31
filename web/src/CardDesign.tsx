import { ArrowLeft, Palette, Save } from "lucide-react";
import { useEffect, useState } from "react";
import { api, json, useResource } from "./api";
import { ColorPicker, hexColor } from "./ColorPicker";
import { classificationLabel } from "./display";
import { useLanguage } from "./i18n";
import type { CardDesign, CourseColors } from "./types";
import { ErrorBox, PageHeading, TabBar } from "./ui";

export const defaultCardDesign: CardDesign = {
  image_side: "auto", layout: "auto", accent_color: null, title_accent: "auto", show_ingredient_forms: true,
};
const photoSides = [["auto", "automatic"], ["left", "left"], ["right", "right"]] as const;
const cardLayouts = [["auto", "automatic"], ["single", "single"], ["double", "double"]] as const;

export function CardDesignControls({ value, standard, disabled, onChange, onCourseColors }: {
  value: CardDesign; standard: string; disabled: boolean; onChange: (value: CardDesign) => void; onCourseColors: () => void;
}) {
  const { t } = useLanguage();
  return <fieldset className="card-design-controls" disabled={disabled}>
    <div className="card-design-layout">
      <div>
        <h3>{t("photoPosition")}</h3>
        <TabBar name="photoPosition" tabs={photoSides} selected={value.image_side}
          onSelect={image_side => onChange({ ...value, image_side })} />
      </div>
      <div>
        <h3>{t("cardSize")}</h3>
        <TabBar name="cardSize" tabs={cardLayouts} selected={value.layout}
          onSelect={layout => onChange({ ...value, layout })} />
      </div>
    </div>
    <label className="card-form-toggle">
      <input type="checkbox" checked={value.show_ingredient_forms}
        onChange={event => onChange({ ...value, show_ingredient_forms: event.target.checked })} />
      {t("showIngredientForms")}
    </label>
    <div className="card-accent-actions">
      <label>{t("cardAccent")}
        <select aria-label={t("cardAccent")} value={value.accent_color === null ? "course" : "custom"}
          onChange={event => onChange({ ...value, accent_color: event.target.value === "course" ? null : standard })}>
          <option value="course">{t("useCourseColor")}</option><option value="custom">{t("customColor")}</option>
        </select>
      </label>
      {value.accent_color === null && <span className="card-color-sample" aria-hidden="true" style={{ backgroundColor: standard }} />}
      <button type="button" className="button small" onClick={onCourseColors}><Palette size={15} />{t("editCourseColors")}</button>
    </div>
    {value.accent_color !== null && <ColorPicker value={value.accent_color} fallback={standard} disabled={disabled}
      onChange={accent_color => onChange({ ...value, accent_color })} />}
  </fieldset>;
}

export function CourseColorsPage({ onBack, onDirty, onSaved }: {
  onBack: () => void; onDirty: (dirty: boolean) => void; onSaved: (palette: CourseColors) => void;
}) {
  const { t } = useLanguage();
  const [revision, setRevision] = useState(0);
  const resource = useResource<CourseColors>("/course-colors", revision);
  const [palette, setPalette] = useState<CourseColors>();
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [selected, setSelected] = useState("");
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const courses = Object.keys(draft).sort();
  const course = courses.includes(selected) ? selected : courses[0];
  const colors = Object.fromEntries(courses.map(key => [key, hexColor(draft[key])]));
  const dirty = Boolean(palette) && courses.some(key => colors[key] !== palette?.record[key]);
  const valid = courses.every(key => !!colors[key]);
  useEffect(() => { onDirty(dirty); }, [dirty, onDirty]);
  useEffect(() => {
    if (!resource.data) return;
    setPalette(resource.data);
    setDraft(resource.data.record);
  }, [resource.data]);

  async function save() {
    if (!palette || !valid || !dirty) return;
    setBusy(true);
    setError(undefined);
    try {
      const saved = await api<CourseColors>("/course-colors", json({ record: colors, token: palette.token }, "PUT"));
      setPalette(saved);
      setDraft(saved.record);
      onSaved(saved);
    } catch (reason) {
      setError(reason);
    } finally {
      setBusy(false);
    }
  }

  return <>
    <button className="text-button back" type="button" disabled={busy} onClick={() => {
      if (!dirty || window.confirm(t("discardCourseColors"))) onBack();
    }}><ArrowLeft size={15} />{t("backToRecipe")}</button>
    <PageHeading title={t("courseColors")} actions={<button className="button primary" type="button"
      disabled={!dirty || !valid || busy} onClick={() => void save()}><Save size={16} />{t(busy ? "saving" : "saveCourseColors")}</button>} />
    <ErrorBox error={error ?? resource.error} />
    {resource.pending && <p className="muted" role="status">{t("loadingCourseColors")}</p>}
    {(error != null || resource.error != null) && <button className="button small" type="button" disabled={busy} onClick={() => {
      if (dirty && !window.confirm(t("discardCourseColors"))) return;
      setError(undefined); setPalette(undefined); setDraft({}); setRevision(current => current + 1);
    }}>{t("reloadCourseColors")}</button>}
    {palette && course && <fieldset className="course-colors-editor" disabled={busy}>
      <section className="editor-panel editor-body" aria-label={t("courses")}>
        <div className="course-color-list" role="group" aria-label={t("selectCourse")}>
          {courses.map(key => <button key={key} type="button" className="button" aria-pressed={key === course}
            onClick={() => setSelected(key)}>
            <span className="card-color-sample" style={{ backgroundColor: colors[key] ?? palette.record[key] }} aria-hidden="true" />
            {classificationLabel(t, key)}
          </button>)}
        </div>
      </section>
      <section className="editor-panel editor-body form-stack" aria-label={t("namedColor", { name: classificationLabel(t, course) })}>
        <div className="section-heading">
          <h2>{classificationLabel(t, course)}</h2>
          <button type="button" className="button small" disabled={colors[course] === palette.defaults[course]}
            onClick={() => setDraft({ ...draft, [course]: palette.defaults[course] })}>{t("resetColor")}</button>
        </div>
        <ColorPicker key={course} value={draft[course]} fallback={palette.record[course]} disabled={busy}
          onChange={value => setDraft({ ...draft, [course]: value })} />
        <p className="muted" role="status">{t(dirty ? "unsavedCourseColors" : "savedCourseColors")}</p>
      </section>
    </fieldset>}
  </>;
}
