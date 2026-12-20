import React, { useState } from "react";
import { createRoot } from "react-dom/client";
import {
  BrowserRouter,
  NavLink,
  Route,
  Routes,
  useLocation,
  Link,
} from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  PanelsTopLeft,
  LibraryBig,
  ScanSearch,
  ScanLine,
  GitPullRequestArrow,
  ChartNoAxesCombined,
  History,
  Files,
  SlidersHorizontal,
  Cpu,
  PanelLeftClose,
  Menu,
  ChevronRight,
  Layers3,
  BookOpen,
  Hexagon,
} from "lucide-react";
import { useGet } from "./shared";
import { Overview, Benchmarks, HistoryPage, System } from "./research";
import { Library, Experiment, Correction, Review } from "./workspaces";
import "./style.css";
const groups = [
  {
    name: "Workspace",
    links: [
      ["/", "Overview", PanelsTopLeft],
      ["/library", "Knowledge Bases", LibraryBig],
      ["/retrieval", "Retrieval Playground", ScanSearch],
      ["/audit", "Evidence Audit", ScanLine],
      ["/correction", "Correction Studio", GitPullRequestArrow],
    ],
  },
  {
    name: "Research",
    links: [
      ["/benchmarks", "Benchmark Lab", ChartNoAxesCombined],
      ["/history", "Audit History", History],
      ["/reports", "Reports", Files],
    ],
  },
  {
    name: "System",
    links: [
      ["/settings", "Settings", SlidersHorizontal],
      ["/models", "Model Status", Cpu],
    ],
  },
] as const;
function Shell() {
  const [compact, set] = useState(false);
  const loc = useLocation();
  const group =
    groups.find((g) => g.links.some(([p]) => p === loc.pathname)) || groups[1];
  const title =
    group.links.find(([p]) => p === loc.pathname)?.[1] || "Session detail";
  const status = useGet("health");
  return (
    <div className={"shell " + (compact ? "compact" : "")}>
      <aside>
        <Link to="/" className="brand">
          <span className="logo">
            <Layers3 size={24} />
          </span>
          <b>
            RIGOR<span>-AI</span>
          </b>
        </Link>
        <div className="workspace">
          <span className="wicon">
            <Hexagon size={18} />
          </span>
          <div>
            <strong>Research workspace</strong>
            <small>Local environment</small>
          </div>
        </div>
        {groups.map((g) => (
          <nav key={g.name}>
            <h6>{g.name}</h6>
            {g.links.map(([p, n, I]) => (
              <NavLink end to={p} key={p} title={n}>
                <I size={17} />
                <span>{n}</span>
              </NavLink>
            ))}
          </nav>
        ))}
        <div className="sidefoot">
          <span className={"dot " + (!status.data ? "muted" : "")} />
          <span>
            {status.data ? "Local backend online" : "Connecting to backend"}
          </span>
        </div>
      </aside>
      <div className="body">
        <div className="top">
          <button
            className="icon"
            aria-label="Toggle navigation"
            onClick={() => set(!compact)}
          >
            {compact ? <Menu size={18} /> : <PanelLeftClose size={18} />}
          </button>
          <span className="vline" />
          <span>{group.name}</span>
          <ChevronRight size={13} />
          <b>{title}</b>
          <span className="spacer" />
          <Link className="quiet" to="/settings">
            <BookOpen size={15} /> Workspace settings
          </Link>
        </div>
        <main key={loc.pathname}>
          <Routes>
            <Route path="/" element={<Overview />} />
            <Route path="/library" element={<Library />} />
            <Route path="/retrieval" element={<Experiment retrieval />} />
            <Route path="/audit" element={<Experiment />} />
            <Route path="/correction" element={<Correction />} />
            <Route path="/benchmarks" element={<Benchmarks />} />
            <Route path="/history" element={<HistoryPage />} />
            <Route path="/reports" element={<HistoryPage reports />} />
            <Route path="/session/:id" element={<Review />} />
            <Route path="/settings" element={<System />} />
            <Route path="/models" element={<System models />} />
            <Route path="*" element={<Link to="/">Return to overview</Link>} />
          </Routes>
        </main>
      </div>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <QueryClientProvider client={new QueryClient()}>
      <BrowserRouter>
        <Shell />
      </BrowserRouter>
    </QueryClientProvider>
  </React.StrictMode>,
);
