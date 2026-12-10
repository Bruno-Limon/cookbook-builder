import Plotly from "plotly.js-dist-min";
import type { Data, Layout, PlotDatum } from "plotly.js";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { query, useDebounced, useResource } from "./api";
import { FilterBar, useFilters } from "./Catalog";
import type { Classification, Dietary, Origin, Status } from "./types";
import { dietaryLabels, ErrorBox, label, PageHeading, Pagination, TabBar } from "./ui";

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
  ["overview", "Overview & origins"], ["measures", "Recipe measures"], ["ingredients", "Ingredients"], ["coverage", "Coverage & history"],
] as const;
type Group = typeof groups[number][0];
const charts: Record<Group, readonly (readonly [string, string])[]> = {
  overview: [
    ["course", "Recipes by course"], ["category", "Recipes by category"], ["tag", "Recipes by tag"],
    ["status", "Editorial status"], ["country", "Countries"], ["region", "Regions"], ["origins_by_course", "Country by course"],
  ],
  measures: [
    ["time", "Total time"], ["calories", "Recorded calories"], ["scatter", "Time and calories"],
    ["difficulty", "Difficulty"], ["course_ratings", "Difficulty by course"], ["servings", "Servings"],
    ["ingredient_count", "Ingredient lines per recipe"], ["instruction_count", "Steps per recipe"], ["dietary", "Dietary declarations"],
  ],
  ingredients: [["ingredient", "Ingredient names"], ["ingredient_unit", "Ingredient units"], ["pairs", "Ingredient pairs"]],
  coverage: [
    ["coverage", "Recipe field coverage"], ["ingredient_coverage", "Ingredient field coverage"], ["dates", "Creation and update dates"],
    ["language", "Original language"], ["translation_language", "Translation language"], ["source_type", "Source types"],
    ["icon", "Attached icons"], ["photo_count", "Photos per recipe"],
  ],
};

type Drill = { title: string; test: (row: AnalyticsRow) => boolean };
type Spec = {
  data: Data[]; horizontal?: boolean; stack?: boolean; height?: number; x?: string; y?: string;
  values?: { name: string; count: number; value: Bucket }[];
  note?: string; numeric?: Numeric; drill?: (point: PlotDatum) => Drill | undefined;
};

const number = new Intl.NumberFormat("en", { maximumFractionDigits: 2 });
const displayBucket = (value: Bucket) => value === null ? "Unknown" : typeof value === "number" ? String(value) : label(value);
const scale: [number, string][] = [[0, "#f5f0e2"], [.33, "#b8cdb5"], [.66, "#669377"], [1, "#234d39"]];
const barColor = "#527b60";
const secondColor = "#9c673d";
const unknownColor = "#9a9d8b";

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

function bars(rows: Frequency[], key: string, units = "Recipes"): Spec {
  const values = rows.map(row => ({ name: displayBucket(row.value), value: row.value, count: row.count }));
  const visible = values.slice(0, 15).reverse();
  const filter = bucketFilters[key];
  return {
    data: visible.length ? [{
      type: "bar", orientation: "h", y: visible.map(row => row.name), x: visible.map(row => row.count),
      customdata: visible.map((_, index) => index), marker: { color: barColor },
      hovertemplate: "%{y}<br>%{x} " + units.toLowerCase() + "<extra></extra>",
    }] : [],
    values, horizontal: true, height: Math.max(220, visible.length * 29 + 55), x: units,
    note: values.length > visible.length ? "Showing the first " + visible.length + " of " + values.length + " values ranked by frequency." : undefined,
    drill: filter ? point => {
      const item = visible[Number(point.customdata)];
      return item ? { title: item.name, test: row => filter(row, item.value) } : undefined;
    } : undefined,
  };
}

function matrix(rows: CrossFrequency[], x: Bucket[], y: Bucket[], xTitle: string, yTitle: string): Spec {
  const values = new Map(rows.map(row => [JSON.stringify([row.x, row.y]), row.count]));
  return {
    data: x.length && y.length ? [{ type: "heatmap", x: x.map(displayBucket), y: y.map(displayBucket), colorscale: scale,
      z: y.map(yValue => x.map(xValue => values.get(JSON.stringify([xValue, yValue])) ?? 0)),
      hovertemplate: "%{x} · %{y}<br>%{z} recipes<extra></extra>" }] : [],
    x: xTitle, y: yTitle, height: Math.max(290, y.length * 25 + 100),
  };
}

function plotSpecification(report: Report, key: string): Spec {
  const count = (field: string) => report.counts[field] ?? [];
  if (key === "region") {
    return bars(report.regions.map(region => ({ value: [region.region, region.country].filter(Boolean).join(" · "), count: region.count })), key);
  }
  if (key === "origins_by_course") {
    const countries = count("country").slice(0, 16);
    return { ...matrix(report.course_by_country, count("course").map(row => row.value), countries.map(row => row.value), "Course", "Country"),
      note: count("country").length > countries.length ? "Showing the 16 countries with the most recipes." : undefined };
  }
  if (key === "course_ratings") {
    const scores = count("difficulty").some(row => row.value === null) ? [1, 2, 3, 4, 5, null] : [1, 2, 3, 4, 5];
    return matrix(report.difficulty_by_course, scores, count("course").map(row => row.value), "Difficulty", "Course");
  }
  if (key === "pairs") {
    const pairs = report.ingredient_pairs.flatMap(row => [
      { x: row.first, y: row.second, count: row.count }, { x: row.second, y: row.first, count: row.count },
    ]);
    return { ...matrix(pairs, report.pair_ingredients, report.pair_ingredients, "Ingredient", "Ingredient"),
      note: "The matrix pairs the most common ingredient names. Each pair counts once per recipe." };
  }
  if (key === "scatter") {
    const rows = report.recipes.filter(row => row.time !== null && row.calories !== null);
    return {
      data: rows.length ? [{ type: "scatter", mode: "markers", x: rows.map(row => row.time), y: rows.map(row => row.calories),
        text: rows.map(row => row.name), customdata: rows.map((_, index) => index), marker: { color: barColor, opacity: .7 },
        hovertemplate: "%{text}<br>%{x} min · %{y} kcal<extra></extra>" }] : [],
      x: "Total time (min)", y: "Recorded calories (kcal)", height: 360,
      note: rows.length + " recipes have both values.",
      drill: point => {
        const row = rows[Number(point.customdata)];
        return row ? { title: row.name, test: candidate => candidate.id === row.id } : undefined;
      },
    };
  }
  if (key === "dietary") {
    const fields = Object.keys(dietaryLabels) as (keyof Dietary)[];
    const values = fields.map(field => dietaryLabels[field]);
    return {
      data: (["yes", "no", "unknown"] as const).map((part, index) => ({
        type: "bar", orientation: "h", name: label(part), y: values, x: fields.map(field => report.dietary[field][part]),
        marker: { color: [barColor, secondColor, unknownColor][index] }, customdata: fields.map((_, index) => index),
      })),
      stack: true, horizontal: true, x: "Recipes", height: 250,
      drill: point => {
        const field = fields[Number(point.customdata)];
        const choice = point.data.name;
        const value = choice === "Yes" ? true : choice === "No" ? false : null;
        return field ? { title: dietaryLabels[field] + " · " + choice, test: row => row.dietary[field] === value } : undefined;
      },
    };
  }
  if (key === "coverage" || key === "ingredient_coverage") {
    const entries = Object.entries(report[key]).reverse();
    return {
      data: (["present", "missing"] as const).map((part, index) => ({
        type: "bar", orientation: "h", name: label(part), y: entries.map(([field]) => label(field)),
        x: entries.map(([, result]) => result[part]), marker: { color: [barColor, secondColor][index] },
      })),
      horizontal: true, stack: true, height: Math.max(250, entries.length * 22 + 60),
      x: key === "coverage" ? "Recipes" : "Ingredient lines",
    };
  }
  if (key === "dates") {
    const months = [...new Set([...count("created_month"), ...count("updated_month")].map(row => String(row.value)))].sort();
    return {
      data: months.length ? (["created_month", "updated_month"] as const).map((field, index) => {
        const counts = new Map(count(field).map(row => [String(row.value), row.count]));
        return { type: "bar", name: index ? "Updated" : "Created", x: months, y: months.map(month => counts.get(month) ?? 0),
          marker: { color: [barColor, secondColor][index] } };
      }) : [], x: "Month (UTC)", y: "Recipes", height: 350,
    };
  }
  const numericLabels = {
    time: "Total time (min)", calories: "Recorded calories (kcal)", servings: "Servings",
    ingredient_count: "Ingredient lines", instruction_count: "Steps",
  };
  if (Object.hasOwn(numericLabels, key)) {
    const field = key as keyof typeof numericLabels;
    const values = report.recipes.flatMap(row => row[field] === null ? [] : [row[field]]);
    const counts = new Map<number, number>();
    for (const value of values) counts.set(value, (counts.get(value) ?? 0) + 1);
    const distinct = [...counts].sort(([first], [second]) => first - second);
    return {
      data: values.length ? distinct.length <= 12
        ? [{ type: "bar", x: distinct.map(([value]) => value), y: distinct.map(([, count]) => count), marker: { color: barColor } }]
        : [{ type: "histogram", x: values, marker: { color: barColor } }] : [],
      x: numericLabels[field], y: "Recipes", numeric: report.numeric[field], height: 345,
    };
  }
  const frequencies = key === "difficulty" ? [...count(key)].sort((a, b) => Number(a.value ?? 6) - Number(b.value ?? 6)) : count(key);
  return bars(frequencies, key, key === "ingredient_unit" ? "Ingredient lines" : "Recipes");
}

function Chart({ spec, title, onSelect }: { spec: Spec; title: string; onSelect: (drill: Drill) => void }) {
  const element = useRef<HTMLDivElement>(null);
  const handler = useRef(onSelect);
  useEffect(() => { handler.current = onSelect; }, [onSelect]);
  const [error, setError] = useState<unknown>();
  useEffect(() => {
    const target = element.current;
    if (!target || !spec.data.length) return;
    let active = true;
    const colors = getComputedStyle(target);
    const gridColor = getComputedStyle(target.parentElement!).borderTopColor;
    const font = { family: "Segoe UI, system-ui, sans-serif", size: 12, color: colors.color };
    const layout: Partial<Layout> = {
      autosize: true, height: spec.height ?? 340, barmode: spec.stack ? "stack" : "group",
      paper_bgcolor: "transparent", plot_bgcolor: "transparent", font,
      margin: { t: 12, r: 24, b: 55, l: 38 },
      xaxis: { title: { text: spec.x ?? "" }, automargin: true, gridcolor: gridColor },
      yaxis: { title: { text: spec.y ?? "" }, automargin: true, gridcolor: gridColor },
      legend: { orientation: "h", y: -.22 },
    };
    setError(undefined);
    let observer: ResizeObserver | undefined;
    void Plotly.newPlot(target, spec.data, layout, {
      responsive: true, displaylogo: false, modeBarButtonsToRemove: ["lasso2d", "select2d"],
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
  }, [spec]);
  return <section className="chart-panel" aria-label={title}>
    <h2>{title}</h2>
    <ErrorBox error={error} />
    {spec.note && <p className="muted chart-note">{spec.note}</p>}
    {spec.numeric && <dl className="numeric-legend">
      {([["Known", spec.numeric.known], ["Missing", spec.numeric.missing], ["Minimum", spec.numeric.minimum],
        ["Median", spec.numeric.median], ["Mean", spec.numeric.mean], ["Maximum", spec.numeric.maximum]] as const).map(([field, value]) =>
        <div key={field}><dt>{field}</dt><dd>{value == null ? "—" : number.format(value)}</dd></div>)}
    </dl>}
    {spec.data.length ? <div ref={element} className="chart-plot" role="img" aria-label={title + " chart"} />
      : <p className="empty small-empty">No recorded values for this chart.</p>}
    {!!spec.values?.length && <details className="more-fields">
      <summary>Chart values</summary>
      <table className="chart-values"><thead><tr><th scope="col">Value</th><th scope="col">Count</th></tr></thead>
        <tbody>{spec.values.map((row, index) => <tr key={index}><td>{row.name}</td><td>{number.format(row.count)}</td></tr>)}</tbody>
      </table>
    </details>}
  </section>;
}

function ReportView({ report }: { report: Report }) {
  const [group, setGroup] = useState<Group>("overview");
  const [chart, setChart] = useState(charts.overview[0][0]);
  const [page, setPage] = useState(0);
  const [drill, setDrill] = useState<Drill>();
  const spec = useMemo(() => plotSpecification(report, chart), [report, chart]);
  const title = charts[group].find(([key]) => key === chart)?.[1] ?? chart;
  const rows = drill ? report.recipes.filter(drill.test) : report.recipes;
  const pageSize = 20;
  if (!report.recipe_count) return <p className="empty">No recipes match these filters.</p>;
  return <>
    <p className="report-total" role="status"><strong>{number.format(report.recipe_count)}</strong> recipes
      <span> · </span><strong>{number.format(report.ingredient_line_count)}</strong> ingredient lines</p>
    <TabBar name="Visualization sections" selected={group} tabs={groups} onSelect={next => {
      setGroup(next); setChart(charts[next][0][0]); setDrill(undefined); setPage(0);
    }} />
    <label className="chart-select">Chart<select value={chart} onChange={event => {
      setChart(event.target.value); setDrill(undefined); setPage(0);
    }}>{charts[group].map(([key, name]) => <option value={key} key={key}>{name}</option>)}</select></label>
    <Chart spec={spec} title={title} onSelect={value => { setDrill(value); setPage(0); }} />
    {(group === "overview" || chart === "ingredient") && <p className="muted chart-count-note">A recipe can count in several categories.</p>}
    <div className="section-heading results-heading"><h2>Matching recipes <span className="muted">{rows.length}</span></h2>
      {drill && <button className="button small" type="button" onClick={() => { setDrill(undefined); setPage(0); }}>Clear selection · {drill.title}</button>}</div>
    {!rows.length ? <p className="empty small-empty">No matching recipes.</p> : <div className="table-scroll">
      <table><thead><tr><th scope="col">Recipe</th><th scope="col">Course</th><th scope="col">Time</th>
        <th scope="col">Calories</th><th scope="col">Ingredients</th><th scope="col">Steps</th></tr></thead><tbody>
        {rows.slice(page * pageSize, (page + 1) * pageSize).map(row => <tr key={row.id}>
          <td><Link to={"/recipes/" + row.id}>{row.name}</Link></td>
          <td>{row.classification.course.map(label).join(", ") || "—"}</td>
          <td>{row.time ?? "—"}</td><td>{row.calories ?? "—"}</td><td>{row.ingredient_count}</td><td>{row.instruction_count}</td>
        </tr>)}
      </tbody></table>
    </div>}
    <Pagination page={page} size={pageSize} total={rows.length} onPage={setPage} />
  </>;
}

export default function VisualizationsPage() {
  const { filters, set, setParams } = useFilters();
  const selection = useDebounced(query(filters), 220);
  const report = useResource<Report>("/analytics" + selection);
  return <>
    <PageHeading title="Visualizations" />
    <FilterBar filters={filters} onChange={set} onClear={() => setParams({}, { replace: true })} analytics />
    <ErrorBox error={report.error} />
    {report.pending && <p role="status" className="muted">Calculating the report…</p>}
    {report.data && <ReportView key={selection} report={report.data} />}
  </>;
}
