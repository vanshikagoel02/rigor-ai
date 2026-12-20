import { useState } from "react";
import {
  useParams,
  useSearchParams,
  useLocation,
  Link,
} from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import {
  FileText,
  Plus,
  Upload,
  Search,
  Database,
  Layers3,
  RefreshCw,
  Trash2,
  ArrowUpRight,
  Play,
  BookOpen,
  FolderOpen,
} from "lucide-react";
import {
  api,
  useGet,
  useJob,
  Row,
  Heading,
  Badge,
  Tabs,
  Table,
  Notice,
  Busy,
  Raw,
  Downloads,
  fmt,
} from "./shared";
import { AuditView, Trace } from "./inspect";
const methods = ["BM25", "Dense", "Hybrid", "Hybrid + reranker"];
function BaseSelect({
  list,
  value,
  onChange,
}: {
  list: Row[];
  value: string;
  onChange: (s: string) => void;
}) {
  return (
    <label>
      Knowledge base
      <select
        aria-label="Knowledge base"
        value={value}
        onChange={(e) => onChange(e.target.value)}
      >
        <option value="">Select a collection</option>
        {list.map((x) => (
          <option key={x.id} value={x.id}>
            {x.name}
          </option>
        ))}
      </select>
    </label>
  );
}
export function Library() {
  const bases = useGet<Row[]>("knowledge-bases"),
    cache = useQueryClient();
  const [id, set] = useState(""),
    [name, n] = useState(""),
    [newBase, creating] = useState(false),
    [err, error] = useState(""),
    [filter, search] = useState(""),
    [type, filterType] = useState("All types"),
    [inspect, open] = useState(""),
    [tab, change] = useState("Documents");
  const key = id || bases.data?.[0]?.id || "",
    base = bases.data?.find((x) => x.id === key);
  const docs = useGet<Row[]>("knowledge-bases/" + key + "/documents", !!key);
  const detail = useGet(
    "knowledge-bases/" + key + "/documents/" + inspect,
    !!key && !!inspect,
  );
  const job = useJob();
  const all = docs.data || [],
    shown = all.filter(
      (d) =>
        d.name.toLowerCase().includes(filter.toLowerCase()) &&
        (type === "All types" || d.format === type),
    );
  function upload(files: FileList | null) {
    if (!files?.length || !key || job.isPending) return;
    const data = new FormData();
    Array.from(files).forEach((f) => data.append("files", f));
    job.mutate({ path: "knowledge-bases/" + key + "/documents", body: data });
  }
  return (
    <>
      <Heading
        title="Knowledge bases"
        sub="Organize source documents and inspect the passages available for retrieval."
      >
        <button onClick={() => creating(!newBase)} className="btn primary">
          <Plus size={16} />
          Create collection
        </button>
      </Heading>
      {newBase && (
        <form
          className="panel toolbar"
          onSubmit={async (e) => {
            e.preventDefault();
            try {
              const r = await api("knowledge-bases", "POST", { name });
              await cache.invalidateQueries();
              set(r.id);
              open("");
              creating(false);
              n("");
              error("");
            } catch (ex) {
              error(String(ex));
            }
          }}
        >
          <label>
            Collection name
            <input
              autoFocus
              required
              maxLength={100}
              value={name}
              onChange={(e) => n(e.target.value)}
            />
          </label>
          <button className="primary">Create</button>
        </form>
      )}
      <Notice
        error={err || bases.error || docs.error || detail.error || job.error}
      />
      <div className="metrics">
        {[
          ["Collections", bases.data?.length ?? "—"],
          ["Documents", all.length],
          ["Indexed passages", all.reduce((s, d) => s + d.chunks, 0)],
          [
            "Source size",
            Math.round(all.reduce((s, d) => s + d.bytes, 0) / 1024) + " KB",
          ],
        ].map(([label, v]) => (
          <div className="metric" key={label}>
            <div>
              <Database size={15} />
              {label}
            </div>
            <strong>{v}</strong>
          </div>
        ))}
      </div>
      <section className="panel">
        <div className="sectionHead">
          <div>
            <p className="eyebrow">
              <Layers3 size={13} /> Source collection
            </p>
            <h2>{base?.name || "Document library"}</h2>
          </div>
          <BaseSelect
            list={bases.data || []}
            value={key}
            onChange={(s) => {
              set(s);
              open("");
              job.reset();
            }}
          />
        </div>
        {key ? (
          <>
            <Tabs
              items={["Documents", "Add documents"]}
              active={tab}
              set={change}
            />
            {tab === "Add documents" ? (
              <label
                className="drop"
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  upload(e.dataTransfer.files);
                }}
              >
                <Upload />
                <b>Drop documents here or choose files</b>
                <small>
                  PDF, DOCX, TXT, Markdown · up to{" "}
                  {JSON.parse(base?.config || "{}").max_mb || 8} MB per file
                </small>
                <input
                  type="file"
                  multiple
                  accept=".pdf,.docx,.txt,.md,.markdown"
                  disabled={job.isPending}
                  onChange={(e) => {
                    upload(e.target.files);
                    e.target.value = "";
                  }}
                />
              </label>
            ) : (
              <>
                <div className="toolbar">
                  <input
                    aria-label="Search documents"
                    placeholder="Search documents…"
                    value={filter}
                    onChange={(e) => search(e.target.value)}
                  />
                  <select
                    aria-label="Document type"
                    value={type}
                    onChange={(e) => filterType(e.target.value)}
                  >
                    <option>All types</option>
                    {Array.from(new Set(all.map((x) => x.format))).map((x) => (
                      <option key={x}>{x}</option>
                    ))}
                  </select>
                  <button
                    disabled={job.isPending}
                    onClick={() =>
                      job.mutate({
                        path: "knowledge-bases/" + key + "/rebuild",
                      })
                    }
                  >
                    <RefreshCw size={14} />
                    Rebuild index
                  </button>
                  <button onClick={() => change("Add documents")}>
                    <Upload size={14} />
                    Add documents
                  </button>
                </div>
                {shown.length ? (
                  <div className="scroll">
                    <table>
                      <thead>
                        <tr>
                          {[
                            "Document",
                            "Type",
                            "Pages",
                            "Chunks",
                            "Status",
                            "Added",
                            "",
                          ].map((x) => (
                            <th key={x}>{x}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {shown.map((d) => (
                          <tr key={d.id}>
                            <td>
                              <button
                                className="textBtn"
                                onClick={() => open(d.id)}
                              >
                                <FileText size={15} />
                                {d.name}
                              </button>
                            </td>
                            <td>{d.format.toUpperCase()}</td>
                            <td>{d.pages ?? "—"}</td>
                            <td>{d.chunks}</td>
                            <td>
                              <Badge value={d.status} />
                            </td>
                            <td>{new Date(d.uploaded).toLocaleDateString()}</td>
                            <td>
                              <button
                                aria-label={"Remove " + d.name}
                                disabled={job.isPending}
                                onClick={() => {
                                  if (
                                    confirm(
                                      "Remove " +
                                        d.name +
                                        " and its indexed passages?",
                                    )
                                  ) {
                                    open("");
                                    job.mutate({
                                      path:
                                        "knowledge-bases/" +
                                        key +
                                        "/documents/" +
                                        d.id,
                                      method: "DELETE",
                                    });
                                  }
                                }}
                              >
                                <Trash2 size={14} />
                              </button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <div className="empty">
                    <FolderOpen />
                    <strong>No matching documents</strong>
                  </div>
                )}
              </>
            )}
          </>
        ) : (
          <div className="empty">
            <LibraryIcon />
            <strong>Create your first collection</strong>
            <p>
              Add source files to enable retrieval and knowledge-base auditing.
            </p>
          </div>
        )}
        {job.isPending && <Busy text={job.state} />}{" "}
        {job.data?.documents
          ?.filter((document: Row) => document.error)
          .map((document: Row) => (
            <p role="alert" key={document.id} className="note">
              {document.name} — {document.error}
            </p>
          ))}
        {job.data && <Raw title="Index operation result" value={job.data} />}
      </section>
      {detail.data && (
        <section className="panel">
          <div className="sectionHead">
            <h2>{detail.data.name}</h2>
            <button onClick={() => open("")}>Close inspector</button>
          </div>
          <Notice error={detail.data.error} />
          {detail.data.chunks.map((p: Row) => (
            <details key={p.id}>
              <summary>
                {p.heading || "Passage " + p.position} · {p.tokens} tokens
              </summary>
              <code>
                {p.id} · chars {p.start}–{p.end}
              </code>
              <p>{p.original}</p>
            </details>
          ))}
        </section>
      )}
    </>
  );
}
function LibraryIcon() {
  return <Database size={25} />;
}
export function Experiment({ retrieval = false }: { retrieval?: boolean }) {
  const seed = useLocation().state as Row | null;
  const [uploadError, setUploadError] = useState("");
  const libs = useGet<Row[]>("knowledge-bases"),
    job = useJob();
  const [mode, setMode] = useState(
      retrieval || seed ? "Knowledge base" : "Supplied passages",
    ),
    [kb, setKB] = useState<string>(seed?.kb || ""),
    [q, setQ] = useState<string>(seed?.query || ""),
    [text, pass] = useState(""),
    [method, setMethod] = useState(methods[3]),
    [k, top] = useState(3),
    [tokens, budget] = useState(1200),
    [compare, setCompare] = useState(false),
    [lexical, lex] = useState(false),
    [aspects, setAspects] = useState("");
  const [signature, sig] = useState("");
  const handoff =
    seed && mode === "Knowledge base" && kb === seed.kb
      ? { passage_ids: seed.selected, revision: seed.version }
      : {};
  const input = {
    ...handoff,
    query: q,
    kb: mode === "Knowledge base" ? kb : null,
    passages:
      mode === "Supplied passages"
        ? text.split(/\n\s*\n/).filter((x) => x.trim())
        : [],
    method,
    top_k: k,
    tokens,
    lexical: mode === "Supplied passages" && lexical,
    aspects:
      mode === "Supplied passages" && aspects
        ? aspects.split("|").map((s) => s.trim())
        : null,
  };
  const stamp = JSON.stringify([input, compare]);
  const result = signature === stamp ? job.data : null;
  return (
    <>
      <Heading
        title={retrieval ? "Retrieval playground" : "Evidence audit"}
        sub={
          retrieval
            ? "Search indexed sources and compare how each retrieval method ranks the evidence."
            : "Check whether the available passages support each part of your question."
        }
      />
      <section className="panel">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            sig(stamp);
            job.mutate({
              path: retrieval
                ? "retrieval/" + (compare ? "compare" : "search")
                : "audits",
              body: input,
            });
          }}
        >
          {!retrieval && (
            <Tabs
              items={["Supplied passages", "Knowledge base"]}
              active={mode}
              set={setMode}
            />
          )}
          <label>
            Research question
            <input
              required
              maxLength={1500}
              placeholder="What are the application fee and submission deadline?"
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
          </label>
          {mode === "Knowledge base" ? (
            <div className="toolbar">
              <BaseSelect list={libs.data || []} value={kb} onChange={setKB} />
              <label>
                Retrieval method
                <select
                  value={method}
                  onChange={(e) => setMethod(e.target.value)}
                >
                  {methods.map((x) => (
                    <option key={x}>{x}</option>
                  ))}
                </select>
              </label>
              <label>
                Top K
                <input
                  type="number"
                  min={1}
                  max={16}
                  value={k}
                  onChange={(e) => top(+e.target.value)}
                />
              </label>
              <label>
                Token budget
                <input
                  type="number"
                  min={1}
                  max={8192}
                  value={tokens}
                  onChange={(e) => budget(+e.target.value)}
                />
              </label>
            </div>
          ) : (
            <>
              <label>
                Source passages
                <textarea
                  required
                  rows={5}
                  value={text}
                  onChange={(e) => pass(e.target.value)}
                  placeholder="Paste the source text. Separate passages with a blank line."
                />
              </label>
              <label>
                Import external context
                <input
                  type="file"
                  accept=".txt,.md,.pdf,.docx"
                  onChange={async (e) => {
                    const f = e.target.files?.[0];
                    if (!f) return;
                    const body = new FormData();
                    body.append("file", f);
                    try {
                      const r = await api("context", "POST", body);
                      pass((v: string) =>
                        [v, ...r.passages].filter(Boolean).join("\n\n"),
                      );
                      setUploadError("");
                    } catch (err) {
                      setUploadError(String(err));
                    }
                  }}
                />
              </label>
              <Notice error={uploadError} />
              <details>
                <summary>Audit configuration</summary>
                <label>
                  Manual aspects (optional, separated by |)
                  <input
                    value={aspects}
                    onChange={(e) => setAspects(e.target.value)}
                  />
                </label>
                <label className="check">
                  <input
                    type="checkbox"
                    checked={lexical}
                    onChange={(e) => lex(e.target.checked)}
                  />
                  Explicit lexical fallback
                </label>
              </details>
            </>
          )}
          {handoff.passage_ids && (
            <p className="note">
              {handoff.passage_ids.length} ranked passages from revision{" "}
              {handoff.revision} will be audited.
            </p>
          )}
          {retrieval && (
            <label className="check">
              <input
                type="checkbox"
                checked={compare}
                onChange={(e) => setCompare(e.target.checked)}
              />
              Compare all four methods
            </label>
          )}
          <button
            className="primary"
            disabled={
              job.isPending ||
              !q.trim() ||
              (mode === "Knowledge base" ? !kb : !text.trim())
            }
          >
            <Play size={15} />
            {retrieval ? "Run retrieval" : "Run evidence audit"}
          </button>
        </form>
        <Notice error={job.error || libs.error} />
        {job.isPending && <Busy text={job.state} />}
      </section>
      {result?.run_id && <Saved id={result.run_id} />}{" "}
      {result?.runs?.map((r: Row) => (
        <section className="panel" key={r.effective_strategy}>
          <div className="sectionHead">
            <h2>{r.effective_strategy}</h2>
            <small>
              {r.selected.length} selected ·{" "}
              {fmt(r.times["Total search"] * 1000)} ms
            </small>
          </div>
          {r.candidates
            .filter((c: Row) => c.final_rank)
            .map((c: Row) => (
              <details key={c.chunk}>
                <summary>
                  #{c.final_rank} · {c.filename} ·{" "}
                  {c.heading || "Source passage"}
                </summary>
                <p>{c.original}</p>
                <code>{c.location}</code>
                <Raw value={c} />
              </details>
            ))}
          <div className="actions">
            {r.selected.length > 0 && (
              <>
                <Link className="btn" to="/audit" state={r}>
                  Audit ranked passages
                </Link>
                <Link className="btn" to="/correction" state={r}>
                  Open in Correction Studio
                </Link>
              </>
            )}
          </div>
          <Raw value={r} title="Candidate rankings and timings" />
        </section>
      ))}
    </>
  );
}
export function Saved({ id }: { id: string }) {
  const q = useGet("audits/" + id);
  return q.data ? (
    <>
      <div className="reporthead">
        <small>Saved session · {id.slice(0, 8)}</small>
        <Downloads id={id} />
      </div>
      {q.data.final ? <Trace data={q.data} /> : <AuditView data={q.data} />}
    </>
  ) : (
    <>
      <Notice error={q.error} />
      {!q.error && <Busy />}
    </>
  );
}
export function Review() {
  const { id } = useParams();
  return (
    <>
      <Heading
        title="Session detail"
        sub="Historical snapshot of the evidence, model configuration, and decision at execution time."
      />
      <Saved id={id!} />
    </>
  );
}
export function Correction() {
  const seed = useLocation().state as Row | null;
  const [params] = useSearchParams(),
    list = useGet<Row[]>("corrections/demos"),
    libs = useGet<Row[]>("knowledge-bases");
  const [demo, set] = useState(params.get("demo") || "scholarship-multi-gap"),
    [mode, m] = useState(seed ? "Knowledge base" : "Symposium demos"),
    [q, setQ] = useState<string>(seed?.query || ""),
    [kb, base] = useState<string>(seed?.kb || ""),
    [text, p] = useState(""),
    [iterations, it] = useState(3),
    [calls, cl] = useState(8),
    [tokens, tk] = useState(1200),
    [enabled, en] = useState(true),
    [topK, setTop] = useState<number>(seed?.selected?.length || 2);
  const recorded = useGet(
      "corrections/demos/" + demo,
      mode === "Symposium demos",
    ),
    job = useJob(),
    [last, ls] = useState("");
  const stamp = JSON.stringify([
    mode,
    demo,
    kb,
    q,
    text,
    iterations,
    calls,
    tokens,
    enabled,
    topK,
  ]);
  const live = last === stamp && job.data?.run_id;
  return (
    <>
      <Heading
        title="Correction Studio"
        sub="Diagnose missing evidence and inspect each proposed change before release."
      />
      <section className="panel">
        <Tabs
          items={["Symposium demos", "Knowledge base", "Supplied passages"]}
          active={mode}
          set={m}
        />
        {mode === "Symposium demos" ? (
          <div className="toolbar">
            <label>
              Research scenario
              <select value={demo} onChange={(e) => set(e.target.value)}>
                {list.data?.map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.name}
                  </option>
                ))}
              </select>
            </label>
            <button
              className="primary"
              disabled={job.isPending}
              onClick={() => {
                ls(stamp);
                job.mutate({ path: "corrections/demos/" + demo + "/run" });
              }}
            >
              <Play size={14} />
              Run live demo
            </button>
            {live && (
              <button onClick={() => ls("")}>View recorded trace</button>
            )}
          </div>
        ) : (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              ls(stamp);
              job.mutate({
                path: "corrections",
                body: {
                  ...(seed && mode === "Knowledge base" && kb === seed.kb
                    ? { passage_ids: seed.selected, revision: seed.version }
                    : {}),
                  query: q,
                  kb: mode === "Knowledge base" ? kb : null,
                  passages:
                    mode === "Supplied passages"
                      ? text.split(/\n\s*\n/).filter((x) => x.trim())
                      : [],
                  iterations,
                  calls,
                  tokens,
                  enabled,
                  top_k: topK,
                },
              });
            }}
          >
            <label>
              Research question
              <input
                required
                value={q}
                onChange={(e) => setQ(e.target.value)}
              />
            </label>
            {mode === "Knowledge base" ? (
              <BaseSelect list={libs.data || []} value={kb} onChange={base} />
            ) : (
              <label>
                Passages separated by blank lines
                <textarea
                  required
                  value={text}
                  onChange={(e) => p(e.target.value)}
                />
              </label>
            )}
            <div className="toolbar">
              {[
                ["Iterations", iterations, it, 8],
                ["Search calls", calls, cl, 32],
                ["Token budget", tokens, tk, 8192],
                ["Initial passages", topK, setTop, 16],
              ].map(([name, v, setter, max]) => (
                <label key={String(name)}>
                  {String(name)}
                  <input
                    type="number"
                    min="1"
                    max={Number(max)}
                    value={Number(v)}
                    onChange={(e) =>
                      (setter as (n: number) => void)(+e.target.value)
                    }
                  />
                </label>
              ))}
            </div>
            <label className="check">
              <input
                type="checkbox"
                checked={enabled}
                onChange={(e) => en(e.target.checked)}
              />
              Enable corrective retrieval
            </label>
            <button
              className="primary"
              disabled={job.isPending || (mode === "Knowledge base" && !kb)}
            >
              Run correction
            </button>
          </form>
        )}
        <Notice error={list.error || recorded.error || job.error} />
        {job.isPending && <Busy text={job.state} />}
      </section>
      {live ? (
        <Saved id={live} />
      ) : mode === "Symposium demos" && recorded.data ? (
        <>
          <div className="reporthead">
            <span className="badge">Recorded research trace</span>
            <small>Published Phase 3 demonstration</small>
          </div>
          <Trace key={demo} data={recorded.data} />
        </>
      ) : null}
    </>
  );
}
