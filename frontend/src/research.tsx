import { useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowUpRight,
  ArrowRight,
  LibraryBig,
  ScanLine,
  Files,
  Activity,
  Cpu,
  GitPullRequestArrow,
  FlaskConical,
  GraduationCap,
  Undo2,
  Search,
  CheckCircle2,
  Database,
  HardDrive,
  CircleDot,
} from "lucide-react";
import {
  BarChart,
  Bar,
  CartesianGrid,
  XAxis,
  YAxis,
  ResponsiveContainer,
  Tooltip,
  AreaChart,
  Area,
} from "recharts";
import {
  Row,
  Badge,
  Heading,
  More,
  Tabs,
  Busy,
  Notice,
  Table,
  Downloads,
  useGet,
  fmt,
  pct,
  Raw,
} from "./shared";
const COLORS = ["#177c79", "#9dc9bd"];
function Bars({
  data,
  keys,
  domain,
}: {
  data: Row[];
  keys: string[];
  domain?: [number, number];
}) {
  return (
    <ResponsiveContainer width="100%" height={218}>
      <BarChart
        data={data}
        margin={{ top: 14, bottom: 0, right: 12, left: -22 }}
        barGap={4}
        barCategoryGap="28%"
      >
        <CartesianGrid
          vertical={false}
          strokeDasharray="3 4"
          stroke="#e1e7e8"
        />
        <XAxis
          dataKey="method"
          tickLine={false}
          axisLine={false}
          tick={{ fontSize: 11, fill: "#52656a" }}
          interval={0}
        />
        <YAxis
          domain={domain}
          axisLine={false}
          tickLine={false}
          tick={{ fontSize: 11, fill: "#647478" }}
        />
        <Tooltip cursor={{ fill: "#f0f6f4" }} />
        {keys.map((k, i) => (
          <Bar
            dataKey={k}
            key={k}
            fill={COLORS[i % 2]}
            radius={[4, 4, 0, 0]}
            maxBarSize={44}
          />
        ))}
      </BarChart>
    </ResponsiveContainer>
  );
}
export function Overview() {
  const libs = useGet<Row[]>("knowledge-bases"),
    runs = useGet<Row[]>("audits"),
    status = useGet("models/status"),
    bench = useGet("benchmarks/correction"),
    demo = useGet("corrections/demos/scholarship-multi-gap");
  const r = runs.data || [],
    score = r.filter((x) => x.score != null),
    ready = status.data?.models.filter((x: Row) => x.available).length;
  const counts = [
    {
      label: "Knowledge bases",
      v: libs.data?.length,
      sub: "Local collections",
      icon: LibraryBig,
    },
    {
      label: "Indexed documents",
      v: libs.data?.reduce((n, x) => n + (x.indexed_count ?? 0), 0),
      sub: "Across knowledge bases",
      icon: Files,
    },
    {
      label: "Completed sessions",
      v: runs.data?.length,
      sub: "Audits and corrections",
      icon: ScanLine,
    },
    {
      label: "Average integrity",
      v: score.length
        ? fmt(score.reduce((s, x) => s + x.score, 0) / score.length)
        : "—",
      sub: "Scored sessions · out of 100",
      icon: Activity,
    },
  ];
  const rows = (bench.data?.Controlled || [])
    .filter((x: Row) => x.split === "test")
    .map((x: Row) => ({
      method: x.method === "Naive expansion" ? "Expansion" : x.method,
      Controlled: Math.round(x.complete * x.answerable),
      Natural: Math.round(
        bench.data!.Natural.find(
          (n: Row) => n.split === "test" && n.method === x.method,
        ).complete * x.answerable,
      ),
    }));
  const ordered = ["Initial", "Expansion", "Targeted", "Full"]
    .map((m) => rows.find((r: Row) => r.method === m))
    .filter(Boolean);
  return (
    <>
      <Heading
        title="Workspace overview"
        sub="Monitor your collections, evidence audits, and research results."
      >
        <Link className="btn" to="/library">
          <Database size={15} />
          Knowledge bases
        </Link>
        <Link className="btn primary" to="/audit">
          <ScanLine size={16} />
          New audit
        </Link>
      </Heading>
      <Notice
        error={
          libs.error || runs.error || bench.error || status.error || demo.error
        }
      />
      <div className="metrics">
        {counts.map(({ label, v, sub, icon: I }) => (
          <div className="metric" key={label}>
            <div>
              <span className="miniIcon">
                <I size={16} />
              </span>
              {label}
            </div>
            <strong>{v ?? "—"}</strong>
            <small>{sub}</small>
          </div>
        ))}
      </div>
      <div className="dashboardGrid">
        <section className="panel chartPanel">
          <div className="sectionHead">
            <div>
              <p className="eyebrow">
                <FlaskConical size={13} /> Benchmark lab
              </p>
              <h2>Complete evidence recovery</h2>
              <p>Held-out questions with all required sources retrieved</p>
            </div>
            <Link
              className="icon"
              to="/benchmarks"
              aria-label="Open Benchmark Lab"
            >
              <ArrowUpRight size={18} />
            </Link>
          </div>
          <div className="legend">
            <i />
            Controlled start
            <i />
            Natural start<span>18 answerable cases</span>
          </div>
          {bench.data ? (
            <Bars
              data={ordered}
              keys={["Controlled", "Natural"]}
              domain={[0, 18]}
            />
          ) : (
            <Busy />
          )}
        </section>
        <section className="feature">
          <div className="featureTop">
            <span>
              <GitPullRequestArrow size={15} /> Correction Studio
            </span>
            <span className="recorded">Recorded demo</span>
          </div>
          <div
            className="radial"
            aria-label="Retained RIS"
            style={{
              background:
                "conic-gradient(#bce9bd " +
                (demo.data?.final.score ?? 0) +
                "%, #367173 0)",
            }}
          >
            <div>
              <strong>{fmt(demo.data?.final.score)}</strong>
              <small>RETAINED RIS</small>
            </div>
          </div>
          <h2>Scholarship gaps</h2>
          <p>
            Follow the search for a missing application deadline and financial
            benefit.
          </p>
          <Link to="/correction?demo=scholarship-multi-gap">
            Explore the trace <ArrowRight size={15} />
          </Link>
        </section>
      </div>
      <div className="dashboardGrid">
        <section className="panel">
          <div className="sectionHead">
            <div>
              <h2>Recent activity</h2>
              <p>Saved audits and corrective retrieval sessions</p>
            </div>
            <More to="/history" label="View history" />
          </div>
          {r.length ? (
            <div className="rows">
              {r.slice(0, 4).map((x) => (
                <Link to={"/session/" + x.id} key={x.id}>
                  <ScanLine size={16} />
                  <b>{x.query}</b>
                  <Badge value={x.decision} />
                </Link>
              ))}
            </div>
          ) : (
            <div className="empty">
              <ScanLine size={25} />
              <strong>Your first audit starts here</strong>
              <p>Run a question against evidence to create a session.</p>
              <More to="/audit" label="Open Evidence Audit" />
            </div>
          )}
        </section>
        <section className="panel">
          <div className="sectionHead">
            <div>
              <h2>Model readiness</h2>
              <p>
                {ready ?? "—"} of {status.data?.models.length ?? "—"} local
                models available
              </p>
            </div>
            <Cpu size={19} />
          </div>
          {(status.data?.models || []).map((x: Row) => (
            <div className="statusRow" key={x.role}>
              <span>
                {
                  (
                    {
                      encoder: "Semantic encoder",
                      qa: "Extractive QA",
                      nli: "Contradiction detector",
                      reranker: "Cross-encoder reranker",
                    } as Row
                  )[x.role]
                }
              </span>
              <Badge value={x.available ? "Available" : "Unavailable"} />
            </div>
          ))}
        </section>
      </div>
    </>
  );
}
export function Benchmarks() {
  const [phase, set] = useState("Correction"),
    [tab, tabSet] = useState("Controlled"),
    [split, splitSet] = useState("test"),
    [metric, measure] = useState("complete");
  const q = useGet(
    "benchmarks/" +
      (
        {
          Correction: "correction",
          Retrieval: "retrieval",
          Release: "release",
        } as Row
      )[phase],
  );
  const keys = Object.keys(q.data || {}),
    active = keys.includes(tab) ? tab : keys[0];
  const all: Row[] = q.data?.[active] || [],
    rows = all.filter((x) => x.split === split),
    columns = Object.keys(all[0] || {}).filter(
      (k) => !["split", "method"].includes(k),
    ),
    m = columns.includes(metric)
      ? metric
      : columns.includes("macro_f1")
        ? "macro_f1"
        : columns[0];
  return (
    <>
      <Heading
        title="Benchmark Lab"
        sub="Explore the published experiments and their independently labelled results."
      />
      <section className="panel">
        <Tabs
          items={["Release", "Retrieval", "Correction"]}
          active={phase}
          set={(v) => {
            set(v);
            splitSet("test");
          }}
        />
        <div className="toolbar">
          <label>
            Experiment
            <select
              value={active || ""}
              onChange={(e) => tabSet(e.target.value)}
            >
              {keys.map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
          </label>
          <label>
            Split
            <select value={split} onChange={(e) => splitSet(e.target.value)}>
              {Array.from(new Set(all.map((x) => x.split))).map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
          </label>
          <label>
            Metric
            <select value={m || ""} onChange={(e) => measure(e.target.value)}>
              {columns.map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
          </label>
        </div>
        <Notice error={q.error} />
        <h2>
          {phase === "Release"
            ? "Evidence release"
            : phase === "Retrieval"
              ? "Retrieval performance"
              : "Corrective retrieval"}
        </h2>
        <p className="note">
          {phase === "Release"
            ? "Authored evidence-release cases. False acceptance and false abstention are recorded separately."
            : phase === "Retrieval"
              ? "Controlled passages and a separate eight-question HotpotQA supplement."
              : "Controlled corpus with 28 held-out cases, including 18 answerable questions. Simpler expansion recovered more complete evidence on this sample."}
        </p>
        {q.data ? (
          <>
            <Bars data={rows} keys={[m]} />
            <Table rows={rows} />
          </>
        ) : (
          <Busy />
        )}
      </section>
    </>
  );
}
export function HistoryPage({ reports = false }: { reports?: boolean }) {
  const q = useGet<Row[]>(reports ? "reports" : "audits");
  const [search, set] = useState(""),
    [status, filter] = useState("All decisions"),
    [order, sort] = useState("Newest first");
  const rows = (q.data || []).filter(
    (x) =>
      x.query.toLowerCase().includes(search.toLowerCase()) &&
      (status === "All decisions" || x.decision === status),
  );
  if (order === "Oldest first") rows.reverse();
  return (
    <>
      <Heading
        title={reports ? "Reports centre" : "Audit history"}
        sub={
          reports
            ? "Download the evidence, decisions, and source references from completed sessions."
            : "Reopen a saved evidence snapshot and inspect its original decision."
        }
      />
      <section className="panel">
        <div className="toolbar">
          <input
            placeholder="Search questions"
            aria-label="Search questions"
            value={search}
            onChange={(e) => set(e.target.value)}
          />
          <select
            aria-label="Decision"
            value={status}
            onChange={(e) => filter(e.target.value)}
          >
            {[
              "All decisions",
              "Sufficient",
              "Needs correction",
              "Insufficient",
            ].map((x) => (
              <option key={x}>{x}</option>
            ))}
          </select>
          <select
            aria-label="Sort"
            value={order}
            onChange={(e) => sort(e.target.value)}
          >
            <option>Newest first</option>
            <option>Oldest first</option>
          </select>
        </div>
        <Notice error={q.error} />
        {rows.length ? (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  {[
                    "Question",
                    "Workspace",
                    "Decision",
                    "RIS",
                    "Completed",
                    reports ? "Exports" : "Duration",
                  ].map((x) => (
                    <th key={x}>{x}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id}>
                    <td>
                      <Link to={"/session/" + r.id}>{r.query}</Link>
                    </td>
                    <td>{r.kind}</td>
                    <td>
                      <Badge value={r.decision} />
                    </td>
                    <td>{fmt(r.score)}</td>
                    <td>{new Date(r.created).toLocaleString()}</td>
                    <td>
                      {reports ? (
                        <Downloads id={r.id} />
                      ) : (
                        fmt(r.seconds, 2) + " s"
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : q.isLoading ? (
          <Busy />
        ) : (
          <div className="empty">
            <Files size={26} />
            <strong>No matching sessions</strong>
            <More to="/audit" label="Run an audit" />
          </div>
        )}
      </section>
    </>
  );
}
export function System({ models = false }: { models?: boolean }) {
  const c = useGet("config"),
    s = useGet("models/status"),
    h = useGet("health");
  return (
    <>
      <Heading
        title={models ? "Model status" : "Workspace settings"}
        sub={
          models
            ? "Installed local inference assets and their pinned revisions."
            : "Read-only configuration used by the local research engine."
        }
      />
      <Notice error={s.error || c.error || h.error} />
      {!s.data || !c.data || !h.data ? (
        <Busy />
      ) : (
        <section className="panel">
          <h2>{models ? "Inference models" : "Runtime configuration"}</h2>
          <div className="toolbar">
            <Badge value={h.data.status} />
            <span>
              Version {h.data.version} · {h.data.provider} · {h.data.storage}
            </span>
          </div>
          {models ? (
            <>
              <Table
                rows={s.data.models}
                columns={["role", "name", "available", "loaded", "revision"]}
              />
              <p>English parser · {s.data.parser ? "Installed" : "Missing"}</p>
            </>
          ) : (
            <>
              <h3>Retrieval Integrity Score</h3>
              <div className="weights">
                {[
                  "Relevance",
                  "Coverage",
                  "Sufficiency",
                  "Non-redundancy",
                  "Consistency",
                ].map((x, i) => (
                  <div key={x}>
                    <small>{x}</small>
                    <strong>{pct(c.data!.policy.weights[i])}</strong>
                  </div>
                ))}
              </div>
              <p>
                Independent evidence gates control release. The score threshold
                is {c.data.policy.accept_score}.
              </p>
              {["policy", "retrieval", "correction"].map((k) => (
                <Raw key={k} title={k + " configuration"} value={c.data![k]} />
              ))}
            </>
          )}
        </section>
      )}
    </>
  );
}
