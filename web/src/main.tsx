import { Apple, BookCopy, BookOpen, ChartNoAxesColumn, Image, LibraryBig, NotebookPen } from "lucide-react";
import { lazy, Suspense } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, Link, Navigate, NavLink, Outlet, RouterProvider, useRouteError } from "react-router-dom";
import { AssetsPage } from "./Assets";
import { RecipesPage } from "./Catalog";
import { BookPage, GroupsPage, LibraryPage } from "./Groups";
import { PrintWorkspace } from "./Print";
import { RecipePage } from "./Recipe";
import { ErrorBox, PageHeading } from "./ui";
import "./style.css";

const VisualizationsPage = lazy(() => import("./Analytics"));
const navigation = [
  ["/recipes", "Recipes", NotebookPen],
  ["/cookbooks", "Cookbooks", BookCopy],
  ["/libraries", "Libraries", LibraryBig],
  ["/assets", "Assets", Image],
  ["/visualizations", "Visualizations", ChartNoAxesColumn],
  ["/nutrition", "Nutrition & diet", Apple],
] as const;

function Shell() {
  return <div className="app-shell">
    <aside className="sidebar">
      <Link to="/recipes" className="wordmark"><BookOpen size={23} strokeWidth={1.7} />Cookbook</Link>
      <nav aria-label="Cookbook sections">{navigation.map(([path, text, Icon]) =>
        <NavLink key={path} to={path}><Icon size={18} strokeWidth={1.7} aria-hidden="true" />{text}</NavLink>)}</nav>
    </aside>
    <main id="workspace">
      <PrintWorkspace><Outlet /></PrintWorkspace>
    </main>
  </div>;
}

function MissingPage() {
  return <><PageHeading title="Page unavailable" /><Link className="button" to="/recipes">Open recipes</Link></>;
}

function RouteError() {
  return <main className="standalone-error"><PageHeading title="Cookbook could not load" />
    <ErrorBox error={useRouteError()} /><Link to="/recipes" className="button">Open recipes</Link></main>;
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
    { path: "visualizations", element: <Suspense fallback={<p role="status">Loading visualizations…</p>}><VisualizationsPage /></Suspense> },
    { path: "nutrition", element: <><PageHeading title="Nutrition & diet" /><p className="muted">Planned</p></> },
    { path: "*", element: <MissingPage /> },
  ],
}]);

createRoot(document.getElementById("root")!).render(<RouterProvider router={router} />);
