import { Apple, BookCopy, BookOpen, CalendarDays, ChartNoAxesColumn, Image, LibraryBig, ListChecks, NotebookPen } from "lucide-react";
import { lazy, Suspense } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, Link, Navigate, NavLink, Outlet, RouterProvider, useRouteError } from "react-router-dom";
import { spaceBase } from "./api";
import { AssetsPage } from "./Assets";
import { RecipesPage } from "./Catalog";
import { BookPage, GroupsPage, LibraryPage } from "./Groups";
import { LanguageProvider, useLanguage } from "./i18n";
import { PrintWorkspace } from "./Print";
import { RecipePage } from "./Recipe";
import { SidebarControls } from "./SidebarControls";
import { ThemeProvider } from "./Theme";
import { ErrorBox, PageHeading } from "./ui";
import "./themes.css";
import "./style.css";

const VisualizationsPage = lazy(() => import("./Analytics"));
const NutritionPage = lazy(() => import("./NutritionCatalog").then(module => ({ default: module.NutritionPage })));
const NutritionEditorPage = lazy(() => import("./Nutrition").then(module => ({ default: module.NutritionEditorPage })));
const DietPlannerPage = lazy(() => import("./DietPlanner"));
const ShoppingListPage = lazy(() => import("./ShoppingList"));
const navigation = [
  ["/recipes", "recipes", NotebookPen],
  ["/cookbooks", "cookbooks", BookCopy],
  ["/libraries", "libraries", LibraryBig],
  ["/assets", "assets", Image],
  ["/visualizations", "visualizations", ChartNoAxesColumn],
  ["/nutrition", "nutrition", Apple],
  ["/diet-planner", "dietPlanner", CalendarDays],
  ["/shopping-lists", "shoppingLists", ListChecks],
] as const;

function Shell() {
  const { t } = useLanguage();
  return <div className="app-shell">
    <aside className="sidebar">
      <div className="sidebar-heading">
        <Link to="/recipes" className="wordmark"><BookOpen size={23} strokeWidth={1.7} />Cookbook</Link>
      </div>
      <nav aria-label={t("sections")}>{navigation.map(([path, label, Icon]) =>
        <NavLink key={path} to={path}><Icon size={18} strokeWidth={1.7} aria-hidden="true" />{t(label)}</NavLink>)}</nav>
      <SidebarControls />
    </aside>
    <main id="workspace">
      <PrintWorkspace><Outlet /></PrintWorkspace>
    </main>
  </div>;
}

function MissingPage() {
  const { t } = useLanguage();
  return <><PageHeading title={t("pageUnavailable")} /><Link className="button" to="/recipes">{t("openRecipes")}</Link></>;
}

function RouteError() {
  const { t } = useLanguage();
  return <main className="standalone-error"><PageHeading title={t("appLoadFailed")} />
    <ErrorBox error={useRouteError()} /><Link to="/recipes" className="button">{t("openRecipes")}</Link></main>;
}

function VisualizationsRoute() {
  const { t } = useLanguage();
  return <Suspense fallback={<p role="status">{t("loadingVisualizations")}</p>}><VisualizationsPage /></Suspense>;
}

function NutritionRoute({ editor = false }: { editor?: boolean }) {
  const { t } = useLanguage();
  return <Suspense fallback={<p role="status">{t("loadingFoods")}</p>}>
    {editor ? <NutritionEditorPage /> : <NutritionPage />}
  </Suspense>;
}

function DietPlannerRoute() {
  const { t } = useLanguage();
  return <Suspense fallback={<p role="status">{t("plannerLoading")}</p>}><DietPlannerPage /></Suspense>;
}

function ShoppingListRoute() {
  const { t } = useLanguage();
  return <Suspense fallback={<p role="status">{t("shoppingLoading")}</p>}><ShoppingListPage /></Suspense>;
}

const router = createBrowserRouter([{
  path: "/", element: <Shell />, errorElement: <RouteError />,
  children: [
    { index: true, element: <Navigate to="/recipes" replace /> },
    { path: "recipes", element: <RecipesPage /> },
    { path: "recipes/:id", element: <RecipePage /> },
    { path: "cookbooks", element: <GroupsPage key="cookbooks" kind="cookbooks" /> },
    { path: "cookbooks/:id", element: <BookPage /> },
    { path: "libraries", element: <GroupsPage key="libraries" kind="libraries" /> },
    { path: "libraries/:id", element: <LibraryPage /> },
    { path: "assets", element: <AssetsPage /> },
    { path: "visualizations", element: <VisualizationsRoute /> },
    { path: "nutrition", element: <NutritionRoute /> },
    { path: "nutrition/new", element: <NutritionRoute editor /> },
    { path: "nutrition/:id", element: <NutritionRoute editor /> },
    { path: "diet-planner", element: <DietPlannerRoute /> },
    { path: "shopping-lists", element: <ShoppingListRoute /> },
    { path: "shopping-lists/:id", element: <ShoppingListRoute /> },
    { path: "*", element: <MissingPage /> },
  ],
}], { basename: spaceBase || "/" });

createRoot(document.getElementById("root")!).render(
  <LanguageProvider><ThemeProvider><RouterProvider router={router} /></ThemeProvider></LanguageProvider>,
);
