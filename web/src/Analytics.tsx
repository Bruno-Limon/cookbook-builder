import Plotly from "plotly.js-dist-min";
import type { Data, Layout, PlotDatum } from "plotly.js";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { query, useDebounced, useResource } from "./api";
import { FilterBar, useFilters } from "./Catalog";
import { classificationLabel, dietaryFields, humanize, recipeCount, sourceTypes, statuses } from "./display";
import { nutrientDisplayValue, nutrientText } from "./foodCatalog";
import { useLanguage, type Localizer, type Translate } from "./i18n";
import { messages, type MessageKey } from "./messages";
import { useTheme } from "./Theme";
import type { Classification, Dietary, Origin, Status } from "./types";
import { ErrorBox, PageHeading, Pagination, TabBar } from "./ui";

type Bucket = string | number | null;
type Frequency = { value: Bucket; count: number };
type CrossFrequency = { x: Bucket; y: Bucket; count: number };
type Coverage = { present: number; missing: number };
type Numeric = { known: number; missing: number; minimum?: number | null; median?: number | null; mean?: number | null; maximum?: number | null };
type AnalyticsRow = {
  id: string; name: string; status: Status; origins: Origin[]; classification: Classification;
  time: number | null; calories: number | null; servings: number | null; difficulty: number | null; dietary: Dietary;
  ingredient_count: number; instruction_count: number; ingredient_names: string[]; missing_fields: string[];
  photo_count: number; icons: string[];
};
type Report = {
  recipe_count: number; ingredient_line_count: number; counts: Record<string, Frequency[]>;
  regions: { country: string | null; region: string; count: number }[];
  dietary: Record<string, { yes: number; no: number; unknown: number }>;
  numeric: Record<string, Numeric>; coverage: Record<string, Coverage>; ingredient_coverage: Record<string, Coverage>;
  course_by_country: CrossFrequency[]; difficulty_by_course: CrossFrequency[];
  pair_ingredients: string[]; ingredient_pairs: { first: string; second: string; count: number }[];
  recipes: AnalyticsRow[];
};

const groups = [
  ["overview", "overviewOrigins"], ["measures", "recipeMeasures"], ["ingredients", "ingredients"], ["coverage", "coverageHistory"],
] as const;
type Group = typeof groups[number][0];
const charts: Record<Group, readonly (readonly [string, MessageKey])[]> = {
  overview: [
    ["course", "recipesByCourse"], ["category", "recipesByCategory"], ["tag", "recipesByTag"],
    ["status", "editorialStatus"], ["country", "countries"], ["region", "regions"], ["origins_by_course", "countryByCourse"],
  ],
  measures: [
    ["time", "totalTime"], ["calories", "recordedCalories"], ["scatter", "timeAndCalories"],
    ["difficulty", "difficulty"], ["course_ratings", "difficultyByCourse"], ["servings", "servings"],
    ["ingredient_count", "ingredientLinesPerRecipe"], ["instruction_count", "stepsPerRecipe"], ["dietary", "dietaryDeclarations"],
  ],
  ingredients: [["ingredient", "ingredientNames"], ["ingredient_unit", "ingredientUnits"], ["pairs", "ingredientPairs"]],
  coverage: [
    ["coverage", "recipeFieldCoverage"], ["ingredient_coverage", "ingredientFieldCoverage"], ["dates", "creationAndUpdateDates"],
    ["language", "originalLanguage"], ["translation_language", "translationLanguage"], ["source_type", "sourceTypes"],
    ["icon", "attachedIcons"], ["photo_count", "photosPerRecipe"],
  ],
};

type Drill = { title: (copy: Localizer) => string; test: (row: AnalyticsRow) => boolean };
type Spec = {
  data: Data[]; horizontal?: boolean; stack?: boolean; height?: number; x?: string; y?: string;
  calorieAxis?: "x" | "y";
  values?: { name: string; count: number; value: Bucket }[];
  note?: string; numeric?: Numeric; drill?: (point: PlotDatum) => Drill | undefined;
};

const coverageLabels: Readonly<Record<string, MessageKey | undefined>> = {
  slug: "filenameSlug", alternative_names: "alternativeNames", language: "recipeLanguage", description: "description",
  "classification.category": "category", "classification.course": "course", "classification.tags": "tags",
  difficulty: "difficulty", servings: "servings", time: "time", calories: "calories", ingredients: "ingredients",
  instructions: "steps", notes: "notes", images: "photos", icons: "icons",
  "source.file": "sourceFilename", "source.page": "page", "source.card": "cardOnPage", "source.slide": "slide",
  "source.url": "sourceUrl", "source.author": "sourceAuthor", "source.rights": "sourceRights", "source.sha256": "checksum",
  "source.raw_text": "originalSourceText", "source.original_difficulty": "originalDifficulty", created_at: "createdAt",
  updated_at: "updatedAt", yield: "yield", "origins.country": "country", "origins.region": "region", "images.alt_text": "altText",
  "dietary.vegetarian": "vegetarian", "dietary.vegan": "vegan", "dietary.gluten_free": "gluten_free", "dietary.dairy_free": "dairy_free",
  translations: "translations", name: "name", quantity: "amount", unit: "unit", preparation: "preparation", group: "group", optional: "optional",
};
const plotlyMessages = [
  "plotDownload", "plotSnapshot", "plotSnapshotSuccess", "plotSnapshotError", "plotZoom", "plotPan", "plotZoomIn",
  "plotZoomOut", "plotAutoscale", "plotResetAxes", "plotToggleSpikes", "plotClosestHover", "plotCompareHover", "plotDoubleClick",
] as const;

function displayBucket(copy: Localizer, field: string, value: Bucket) {
  const { t, number, country } = copy;
  if (value === null) return t("unknown");
  if (typeof value === "number") return number(value);
  if (field === "course" || field === "category") return classificationLabel(t, value);
  if (field === "country") return country(value);
  const option = (field === "source_type" ? sourceTypes : field === "status" ? statuses : []).find(key => key === value);
  return option ? t(option) : humanize(value);
}

function ingredientLineCount(t: Translate, count: number) {
  return t(count === 1 ? "oneIngredientLineCount" : "ingredientLineCount", { count });
}

const bucketFilters: Partial<Record<string, (row: AnalyticsRow, value: Bucket) => boolean>> = {
  course: (row, value) => value === null ? !row.classification.course.length : row.classification.course.includes(String(value)),
  status: (row, value) => row.status === value,
  category: (row, value) => row.classification.category === value,
  country: (row, value) => value === null ? !row.origins.some(origin => !!origin.country) : row.origins.some(origin => origin.country === value),
  tag: (row, value) => value === null ? !row.classification.tags.length : row.classification.tags.includes(String(value)),
  ingredient: (row, value) => row.ingredient_names.includes(String(value)),
  difficulty: (row, value) => row.difficulty === value,
  photo_count: (row, value) => row.photo_count === value,
  icon: (row, value) => row.icons.includes(String(value)),
};

function bars(rows: Frequency[], key: string, copy: Localizer): Spec {
  const { t } = copy;
  const ingredientUnits = key === "ingredient_unit";
  const units = t(ingredientUnits ? "ingredientLines" : "recipes");
  const values = rows.map(row => ({ name: displayBucket(copy, key, row.value), value: row.value, count: row.count }));
  const visible = values.slice(0, 15).reverse();
  const filter = bucketFilters[key];
  return {
    data: visible.length ? [{
      type: "bar", orientation: "h", y: visible.map(row => row.name), x: visible.map(row => row.count),
      customdata: visible.map((_, index) => index),
      hovertext: visible.map(row => ingredientUnits ? ingredientLineCount(t, row.count) : recipeCount(t, row.count)),
      hovertemplate: "%{y}<br>%{hovertext}<extra></extra>",
    }] : [],
    values, horizontal: true, height: Math.max(220, visible.length * 29 + 55), x: units,
    note: values.length > visible.length ? t("firstRankedValues", { visible: visible.length, total: values.length }) : undefined,
    drill: filter ? point => {
      const item = visible[Number(point.customdata)];
      return item ? { title: current => displayBucket(current, key, item.value), test: row => filter(row, item.value) } : undefined;
    } : undefined,
  };
}

function matrix(rows: CrossFrequency[], x: Bucket[], y: Bucket[], xField: "course" | "difficulty" | "ingredient",
  yField: "country" | "course" | "ingredient", copy: Localizer): Spec {
  const { t } = copy;
  const values = new Map(rows.map(row => [JSON.stringify([row.x, row.y]), row.count]));
  return {
    data: x.length && y.length ? [{ type: "heatmap",
      x: x.map(value => displayBucket(copy, xField, value)), y: y.map(value => displayBucket(copy, yField, value)),
      z: y.map(yValue => x.map(xValue => values.get(JSON.stringify([xValue, yValue])) ?? 0)),
      hovertemplate: "%{x} · %{y}<br>" + t("recipes") + ": %{z}<extra></extra>" }] : [],
    x: t(xField), y: t(yField), height: Math.max(290, y.length * 25 + 100),
  };
}

function plotSpecification(report: Report, key: string, copy: Localizer): Spec {
  const { t, country } = copy;
  const count = (field: string) => report.counts[field] ?? [];
  if (key === "region") {
    return bars(report.regions.map(region => ({
      value: [region.region, region.country && country(region.country)].filter(Boolean).join(" · "), count: region.count,
    })), key, copy);
  }
  if (key === "origins_by_course") {
    const countries = count("country").slice(0, 16);
    return { ...matrix(report.course_by_country, count("course").map(row => row.value), countries.map(row => row.value), "course", "country", copy),
      note: count("country").length > countries.length ? t("mostFrequentCountries", { count: countries.length }) : undefined };
  }
  if (key === "course_ratings") {
    const scores = count("difficulty").some(row => row.value === null) ? [1, 2, 3, 4, 5, null] : [1, 2, 3, 4, 5];
    return matrix(report.difficulty_by_course, scores, count("course").map(row => row.value), "difficulty", "course", copy);
  }
  if (key === "pairs") {
    const pairs = report.ingredient_pairs.flatMap(row => [
      { x: row.first, y: row.second, count: row.count }, { x: row.second, y: row.first, count: row.count },
    ]);
    return { ...matrix(pairs, report.pair_ingredients, report.pair_ingredients, "ingredient", "ingredient", copy),
      note: t("ingredientPairsHelp") };
  }
  if (key === "scatter") {
    const rows = report.recipes.filter(row => row.time !== null && row.calories !== null);
    return {
      data: rows.length ? [{ type: "scatter", mode: "markers", x: rows.map(row => row.time), y: rows.map(row => nutrientDisplayValue(row.calories!, "kcal")),
        text: rows.map(row => row.name), customdata: rows.map((_, index) => index), marker: { opacity: .7 },
        hovertemplate: "%{text}<br>%{x} min · %{y:.0f} kcal<extra></extra>" }] : [],
      x: t("totalTimeMinutes"), y: t("recordedCaloriesKcal"), calorieAxis: "y", height: 360,
      note: t(rows.length === 1 ? "oneRecipeHasBoth" : "recipesHaveBoth", { count: rows.length }),
      drill: point => {
        const row = rows[Number(point.customdata)];
        return row ? { title: () => row.name, test: candidate => candidate.id === row.id } : undefined;
      },
    };
  }
  if (key === "dietary") {
    const choices = ["yes", "no", "unknown"] as const;
    const values = dietaryFields.map(field => t(field));
    return {
      data: choices.map(part => ({
        type: "bar", orientation: "h", name: t(part), y: values, x: dietaryFields.map(field => report.dietary[field][part]),
        customdata: dietaryFields.map((_, index) => index),
      })),
      stack: true, horizontal: true, x: t("recipes"), height: 250,
      drill: point => {
        const field = dietaryFields[Number(point.customdata)];
        const choice = choices[point.curveNumber];
        const value = choice === "yes" ? true : choice === "no" ? false : null;
        return field && choice ? {
          title: current => current.t(field) + " · " + current.t(choice),
          test: row => row.dietary[field] === value,
        } : undefined;
      },
    };
  }
  if (key === "coverage" || key === "ingredient_coverage") {
    const entries = Object.entries(report[key]).reverse();
    return {
      data: (["present", "missing"] as const).map(part => ({
        type: "bar", orientation: "h", name: t(part), y: entries.map(([field]) => {
          const label = Object.hasOwn(coverageLabels, field) ? coverageLabels[field] : undefined;
          return label ? t(label) : humanize(field);
        }),
        x: entries.map(([, result]) => result[part]),
      })),
      horizontal: true, stack: true, height: Math.max(250, entries.length * 22 + 60),
      x: t(key === "coverage" ? "recipes" : "ingredientLines"),
    };
  }
  if (key === "dates") {
    const months = [...new Set([...count("created_month"), ...count("updated_month")].map(row => String(row.value)))].sort();
    return {
      data: months.length ? (["created_month", "updated_month"] as const).map((field, index) => {
        const counts = new Map(count(field).map(row => [String(row.value), row.count]));
        return { type: "bar", name: t(index ? "updated" : "created"), x: months, y: months.map(month => counts.get(month) ?? 0) };
      }) : [], x: t("utcMonth"), y: t("recipes"), height: 350,
    };
  }
  const numericLabels = {
    time: "totalTimeMinutes", calories: "recordedCaloriesKcal", servings: "servings",
    ingredient_count: "ingredientLines", instruction_count: "steps",
  } as const;
  if (Object.hasOwn(numericLabels, key)) {
    const field = key as keyof typeof numericLabels;
    const values = report.recipes.flatMap(row => row[field] === null ? [] : [field === "calories" ? nutrientDisplayValue(row[field], "kcal") : row[field]]);
    const counts = new Map<number, number>();
    for (const value of values) counts.set(value, (counts.get(value) ?? 0) + 1);
    const distinct = [...counts].sort(([first], [second]) => first - second);
    const calorieBins = field === "calories" && distinct.length > 12 ? {
      start: distinct[0][0], end: distinct[distinct.length - 1][0] + 1,
      size: Math.max(1, Math.ceil((distinct[distinct.length - 1][0] - distinct[0][0] + 1) / 16)),
    } : undefined;
    return {
      data: values.length ? distinct.length <= 12
        ? [{ type: "bar", x: distinct.map(([value]) => value), y: distinct.map(([, count]) => count),
          hovertext: distinct.map(([, count]) => recipeCount(t, count)), hovertemplate: "%{x}<br>%{hovertext}<extra></extra>" }]
        : [{ type: "histogram", x: values, xbins: calorieBins, hovertemplate: "%{x}<br>" + t("recipes") + ": %{y}<extra></extra>" }] : [],
      x: t(numericLabels[field]), y: t("recipes"), calorieAxis: field === "calories" ? "x" : undefined,
      numeric: report.numeric[field], height: 345,
    };
  }
  const frequencies = key === "difficulty" ? [...count(key)].sort((a, b) => Number(a.value ?? 6) - Number(b.value ?? 6)) : count(key);
  return bars(frequencies, key, copy);
}

function Chart({ spec, title, onSelect }: { spec: Spec; title: string; onSelect: (drill: Drill) => void }) {
  const { language, t, number } = useLanguage();
  const { theme } = useTheme();
  const element = useRef<HTMLDivElement>(null);
  const handler = useRef(onSelect);
  useEffect(() => { handler.current = onSelect; }, [onSelect]);
  const [error, setError] = useState<unknown>();
  useEffect(() => {
    const target = element.current;
    if (!target || !spec.data.length) return;
    let active = true;
    const colors = getComputedStyle(target);
    const color = (token: string) => colors.getPropertyValue(token).trim();
    const gridColor = color("--line");
    const colorway = ["--chart-primary", "--chart-secondary", "--chart-unknown"].map(color);
    const colorscale: [number, string][] = [[0, color("--field")], [1, colorway[0]]];
    const data = spec.data.map(trace => trace.type === "heatmap" ? { ...trace, colorscale } : trace);
    const font = { family: "Segoe UI, system-ui, sans-serif", size: 12, color: colors.color };
    const decimal = language === "en" ? "." : ",";
    const thousands = language === "en" ? "," : ".";
    const layout: Partial<Layout> = {
      autosize: true, height: spec.height ?? 340, barmode: spec.stack ? "stack" : "group",
      paper_bgcolor: "transparent", plot_bgcolor: "transparent", font, colorway,
      separators: decimal + thousands,
      margin: { t: 12, r: 24, b: 55, l: 38 },
      xaxis: { title: { text: spec.x ?? "" }, automargin: true, gridcolor: gridColor, zerolinecolor: gridColor,
        tickformat: spec.calorieAxis === "x" ? ",.0f" : undefined },
      yaxis: { title: { text: spec.y ?? "" }, automargin: true, gridcolor: gridColor, zerolinecolor: gridColor,
        tickformat: spec.calorieAxis === "y" ? ",.0f" : undefined },
      legend: { orientation: "h", y: -.22 },
      modebar: { color: color("--muted"), activecolor: color("--accent-ink"), bgcolor: "transparent" },
      hoverlabel: { bgcolor: color("--field"), bordercolor: color("--control-line"), font: { color: font.color } },
    };
    setError(undefined);
    let observer: ResizeObserver | undefined;
    const localizedMonths = (month: "long" | "short") => {
      const format = new Intl.DateTimeFormat(language, { month, timeZone: "UTC" });
      return Array.from({ length: 12 }, (_, index) => format.format(Date.UTC(2020, index, 1)));
    };
    void Plotly.newPlot(target, data, layout, {
      responsive: true, displaylogo: false, modeBarButtonsToRemove: ["lasso2d", "select2d"],
      locale: language,
      locales: language === "en" ? {} : {
        [language]: {
          dictionary: Object.fromEntries(plotlyMessages.map(key => [messages[key][0], t(key)])),
          format: { months: localizedMonths("long"), shortMonths: localizedMonths("short"), date: "%d/%m/%Y", decimal, thousands },
        },
      },
    }).then(plot => {
      if (!active) return;
      if (spec.drill) plot.on("plotly_click", event => {
        const hit = event.points[0];
        const drill = hit && spec.drill?.(hit);
        if (drill) handler.current(drill);
      });
      observer = new ResizeObserver(() => { if (active && target.clientWidth) void Plotly.Plots.resize(plot); });
      observer.observe(target);
    }).catch(reason => { if (active) setError(reason); });
    return () => { active = false; observer?.disconnect(); Plotly.purge(target); };
  }, [spec, theme, language, t]);
  return <section className="chart-panel" aria-label={title}>
    <h2>{title}</h2>
    <ErrorBox error={error} />
    {spec.note && <p className="muted chart-note">{spec.note}</p>}
    {spec.numeric && <dl className="numeric-legend">
      {([["known", spec.numeric.known], ["missing", spec.numeric.missing], ["minimum", spec.numeric.minimum],
        ["median", spec.numeric.median], ["mean", spec.numeric.mean], ["maximum", spec.numeric.maximum]] as const).map(([field, value]) =>
        <div key={field}><dt>{t(field)}</dt><dd>{value == null ? "—" : spec.calorieAxis === "x" ? nutrientText(value, "kcal", number) : number(value)}</dd></div>)}
    </dl>}
    {spec.data.length ? <div ref={element} className="chart-plot" role="img" aria-label={t("namedChart", { name: title })} />
      : <p className="empty small-empty">{t("chartEmpty")}</p>}
    {!!spec.values?.length && <details className="more-fields">
      <summary>{t("chartValues")}</summary>
      <table className="chart-values"><thead><tr><th scope="col">{t("value")}</th><th scope="col">{t("count")}</th></tr></thead>
        <tbody>{spec.values.map((row, index) => <tr key={index}><td>{row.name}</td><td>{number(row.count)}</td></tr>)}</tbody>
      </table>
    </details>}
  </section>;
}

function ReportView({ report }: { report: Report }) {
  const copy = useLanguage();
  const { t, number, quantity } = copy;
  const [group, setGroup] = useState<Group>("overview");
  const [chart, setChart] = useState(charts.overview[0][0]);
  const [page, setPage] = useState(0);
  const [drill, setDrill] = useState<Drill>();
  const spec = useMemo(() => plotSpecification(report, chart, copy), [report, chart, copy]);
  const title = t(charts[group].find(([key]) => key === chart)?.[1] ?? "chart");
  const rows = drill ? report.recipes.filter(drill.test) : report.recipes;
  const pageSize = 20;
  if (!report.recipe_count) return <p className="empty">{t("noMatchingFilters")}</p>;
  return <>
    <p className="report-total" role="status"><strong>{recipeCount(t, report.recipe_count)}</strong>
      <span> · </span><strong>{ingredientLineCount(t, report.ingredient_line_count)}</strong></p>
    <TabBar name="visualizationSections" selected={group} tabs={groups} onSelect={next => {
      setGroup(next); setChart(charts[next][0][0]); setDrill(undefined); setPage(0);
    }} />
    <label className="chart-select">{t("chart")}<select value={chart} onChange={event => {
      setChart(event.target.value); setDrill(undefined); setPage(0);
    }}>{charts[group].map(([key, name]) => <option value={key} key={key}>{t(name)}</option>)}</select></label>
    <Chart spec={spec} title={title} onSelect={value => { setDrill(value); setPage(0); }} />
    {(group === "overview" || chart === "ingredient") && <p className="muted chart-count-note">{t("severalCategories")}</p>}
    <div className="section-heading results-heading"><h2>{t("matchingRecipes")} <span className="muted">{number(rows.length)}</span></h2>
      {drill && <button className="button small" type="button" onClick={() => { setDrill(undefined); setPage(0); }}>
        {t("clearDrill", { name: drill.title(copy) })}
      </button>}</div>
    {!rows.length ? <p className="empty small-empty">{t("noMatchingRecipes")}</p> : <div className="table-scroll">
      <table><thead><tr><th scope="col">{t("recipe")}</th><th scope="col">{t("course")}</th><th scope="col">{t("time")}</th>
        <th scope="col">{t("calories")}</th><th scope="col">{t("ingredients")}</th><th scope="col">{t("steps")}</th></tr></thead><tbody>
        {rows.slice(page * pageSize, (page + 1) * pageSize).map(row => <tr key={row.id}>
          <td><Link to={"/recipes/" + row.id}>{row.name}</Link></td>
          <td>{row.classification.course.map(value => classificationLabel(t, value)).join(", ") || "—"}</td>
          <td>{row.time == null ? "—" : quantity(row.time)}</td><td>{row.calories == null ? "—" : nutrientText(row.calories, "kcal", quantity)}</td>
          <td>{number(row.ingredient_count)}</td><td>{number(row.instruction_count)}</td>
        </tr>)}
      </tbody></table>
    </div>}
    <Pagination page={page} size={pageSize} total={rows.length} onPage={setPage} />
  </>;
}

export default function VisualizationsPage() {
  const { t } = useLanguage();
  const { filters, set, setParams } = useFilters();
  const selection = useDebounced(query(filters), 220);
  const report = useResource<Report>("/analytics" + selection);
  return <>
    <PageHeading title={t("visualizations")} />
    <FilterBar filters={filters} onChange={set} onClear={() => setParams({}, { replace: true })} analytics />
    <ErrorBox error={report.error} />
    {report.pending && <p role="status" className="muted">{t("calculatingReport")}</p>}
    {report.data && <ReportView key={selection} report={report.data} />}
  </>;
}
