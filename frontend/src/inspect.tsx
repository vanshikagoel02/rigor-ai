import { useState } from "react";
import {
  ResponsiveContainer,
  LineChart,
  Line,
  Tooltip,
  CartesianGrid,
  XAxis,
  YAxis,
} from "recharts";
import { ScanLine, FileText, ChevronRight, GitBranch } from "lucide-react";
import { Row, Tabs, Badge, fmt, pct, Raw, Table } from "./shared";
export function AuditView({
  data,
  release = true,
}: {
  data: Row;
  release?: boolean;
}) {
  const [tab, set] = useState("Evidence reader"),
    [index, pick] = useState(0);
  const chunks: Row[] = data.chunks || [],
    c = chunks[index] || chunks[0],
    aspects: Row[] = data.aspects || [];
  const spans: Row[] = c ? c.evidence || [] : [];
  const cuts: number[] = c
    ? Array.from(
        new Set<number>([
          0,
          c.text.length,
          ...spans.flatMap((s) => [s.start, s.end]),
        ]),
      ).sort((a, b) => a - b)
    : [];
  return (
    <section className="panel auditview">
      <div className="sectionHead">
        <div>
          <p className="eyebrow">
            <ScanLine size={13} /> Evidence audit
          </p>
          <h2>{data.query}</h2>
        </div>
        <Badge value={data.decision} />
      </div>
      <div className="weights">
        <div>
          <small>Integrity score</small>
          <strong>
            {data.score == null ? "Unavailable" : fmt(data.score)}
          </strong>
          {data.score != null && <progress max="100" value={data.score} />}
        </div>
        {Object.entries({
          R: "Relevance",
          C: "Coverage",
          S: "Sufficiency",
          D: "Redundancy",
          X: "Conflict risk",
        }).map(([k, label]) => (
          <div key={k}>
            <small>{label}</small>
            <strong>{pct(data.metrics[k])}</strong>
            {data.metrics[k] != null && (
              <progress max="1" value={data.metrics[k]} />
            )}
          </div>
        ))}
      </div>
      <small>
        {aspects.filter((a) => a.status === "supported").length}/
        {aspects.length} aspects supported · {data.conflicts.length} conflicts ·{" "}
        {fmt(data.seconds, 3)} s. Redundancy and conflict risk reduce the score.
      </small>
      <Tabs
        items={["Evidence reader", "Coverage matrix", "Diagnostics"]}
        active={tab}
        set={set}
      />
      {tab === "Evidence reader" ? (
        <div className="reader">
          <div className="sourceList">
            <h4>Source passages</h4>
            {chunks.map((x, i) => (
              <button
                key={x.id}
                className={c?.id === x.id ? "chosen" : ""}
                onClick={() => pick(i)}
              >
                <FileText size={15} />
                <span>{x.source.filename || "Passage " + (i + 1)}</span>
              </button>
            ))}
          </div>
          <article>
            <p className="eyebrow">Passage {c?.rank ?? "—"}</p>
            <h3>{c?.source.filename || "Source text"}</h3>
            <div className="prose">
              {c
                ? cuts
                    .slice(1)
                    .map((end, i) =>
                      spans.some((s) => s.start <= cuts[i] && end <= s.end) ? (
                        <mark key={end}>{c.text.slice(cuts[i], end)}</mark>
                      ) : (
                        <span key={end}>{c.text.slice(cuts[i], end)}</span>
                      ),
                    )
                : "No passage selected."}
            </div>
            <small>{c?.source.location}</small>
          </article>
          <div className="inspector">
            <h4>Evidence inspector</h4>
            {aspects.map((a) => {
              const cell = a.matrix.find((x: Row) => x.chunk === c?.id);
              return (
                <div className="finding" key={a.id}>
                  <b>{a.text}</b>
                  <Badge value={cell?.status || "unsupported"} />
                  <small> {a.reason}</small>
                  {cell && <Raw title="Span assessment" value={cell} />}
                  {cell?.answer && (
                    <p>
                      {cell.answer.text}{" "}
                      <small>
                        {" "}
                        [{cell.answer.start}, {cell.answer.end})
                      </small>
                    </p>
                  )}
                </div>
              );
            })}
            {c && (
              <Raw title="Source metadata" value={{ id: c.id, ...c.source }} />
            )}
          </div>
        </div>
      ) : tab === "Coverage matrix" ? (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Query aspect</th>
                {chunks.map((x) => (
                  <th key={x.id}>{x.source.filename || x.id}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {aspects.map((a) => (
                <tr key={a.id}>
                  <td>{a.text}</td>
                  {a.matrix.map((v: Row) => (
                    <td key={v.chunk}>
                      <button
                        className="matrixCell"
                        title={a.reason}
                        onClick={() => {
                          pick(chunks.findIndex((x) => x.id === v.chunk));
                          set("Evidence reader");
                        }}
                      >
                        <Badge value={v.status} />
                      </button>
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <>
          <p>
            {data.sufficiency} · {data.mode} audit · {fmt(data.seconds, 3)}{" "}
            seconds
          </p>
          {[
            "conflicts",
            "duplicates",
            "irrelevant",
            "actions",
            "limitations",
            "models",
            "policy",
          ].map((k) => (
            <Raw key={k} title={k} value={data[k]} />
          ))}
        </>
      )}
      {release && (
        <div className="release">
          <h4>Evidence release</h4>
          {data.extractive_evidence?.passages?.length ? (
            data.extractive_evidence.passages.map((p: Row) => (
              <p key={p.aspect}>
                <b>{p.aspect}</b> · {p.text}
              </p>
            ))
          ) : (
            <p>Extractive evidence withheld by the audit decision.</p>
          )}
        </div>
      )}
    </section>
  );
}
function Timings({ data }: { data: Row }) {
  const entries: [string, number][] = [
    ...Object.entries(data.times).filter(([key]) => key !== "Total"),
    ...data.attempts.flatMap((a: Row) =>
      Object.entries(a.times).map(([key, value]) => [
        a.iteration + " · " + key,
        value,
      ]),
    ),
  ] as [string, number][];
  const total = entries.reduce((s, [, v]) => s + v, 0);
  let used = 0;
  return (
    <div className="stageTime">
      <h3>Measured stage durations</h3>
      {entries.map(([name, v], i) => {
        const start = used;
        used += v;
        return (
          <div className="timingRow" key={i}>
            <span>{name}</span>
            <div>
              <i
                style={{
                  marginLeft: (total ? (start / total) * 100 : 0) + "%",
                  width: (total ? (v / total) * 100 : 0) + "%",
                }}
              />
            </div>
            <code>{fmt(v * 1000, 2)} ms</code>
          </div>
        );
      })}
    </div>
  );
}
export function Trace({ data }: { data: Row }) {
  const [tab, set] = useState("Timeline");
  const stages = [
    { name: "Initial", retained: data.initial.score, proposal: null },
    ...data.attempts.map((a: Row, i: number) => ({
      name: "Attempt " + (i + 1),
      retained: a.accepted ? a.proposed.score : a.before.score,
      proposal: a.proposed.score ?? null,
    })),
  ];
  return (
    <section className="panel">
      <div className="sectionHead">
        <div>
          <p className="eyebrow">
            <GitBranch size={13} /> Correction trace
          </p>
          <h2>{data.query}</h2>
        </div>
        <Badge value={data.decision} />
      </div>
      <div className="weights">
        {[
          ["Initial RIS", fmt(data.initial.score)],
          ["Retained RIS", fmt(data.final.score)],
          ["Search calls", data.retrieval_calls],
          ["Attempts", data.attempts.length],
          ["Recovered aspects", data.recovered.length],
        ].map(([n, v]) => (
          <div key={n}>
            <small>{n}</small>
            <strong>{v}</strong>
          </div>
        ))}
      </div>
      <p className="release">{data.stop}</p>
      <Tabs
        items={[
          "Timeline",
          "Initial evidence",
          "Retained evidence",
          "Conflicts",
        ]}
        active={tab}
        set={set}
      />
      {tab === "Timeline" ? (
        <>
          <div className="legend">
            <i />
            Retained RIS
            <i />
            Proposed RIS
          </div>
          <ResponsiveContainer width="100%" height={165}>
            <LineChart data={stages} margin={{ right: 24, left: -18, top: 8 }}>
              <CartesianGrid strokeDasharray="3 4" vertical={false} />
              <XAxis dataKey="name" tick={{ fontSize: 11 }} />
              <YAxis domain={[0, 100]} tick={{ fontSize: 11 }} />
              <Tooltip />
              <Line
                dataKey="retained"
                name="Retained RIS"
                stroke="#157c79"
                strokeWidth={3}
              />
              <Line
                dataKey="proposal"
                name="Proposed RIS"
                stroke="#899575"
                strokeDasharray="4 3"
                dot={{ r: 5 }}
              />
            </LineChart>
          </ResponsiveContainer>
          <Timings data={data} />
          {data.attempts.map((a: Row) => (
            <div className="attempt" key={a.iteration}>
              <details open>
                <summary>
                  Attempt {a.iteration}{" "}
                  <Badge value={a.accepted ? "Accepted" : "Rejected"} />
                </summary>
                <p>{a.reason}</p>
                {a.subqueries.map((s: Row) => (
                  <div className="subquery" key={s.text}>
                    <ChevronRight size={14} />
                    {s.text}
                  </div>
                ))}
                <div className="chips">
                  <span>Added {a.added.length}</span>
                  <span>Removed {a.removed.length}</span>
                  <span>Retained {a.retained.length}</span>
                </div>
                {[
                  "failures",
                  "strategies",
                  "searches",
                  "candidates",
                  "added",
                  "removed",
                  "retained",
                  "times",
                ].map((k) => (
                  <Raw key={k} title={k} value={a[k]} />
                ))}
              </details>
            </div>
          ))}
          {!data.attempts.length && (
            <p>No correction attempt was required or enabled.</p>
          )}
        </>
      ) : tab === "Conflicts" ? (
        <>
          {data.conflicts.length === 0 ? (
            <p>No conflict pair recorded.</p>
          ) : (
            data.conflicts.map((f: Row, i: number) => (
              <div key={i} className="finding">
                <Badge value={f.status} />
                <blockquote>{f.first.text}</blockquote>
                <blockquote>{f.second.text}</blockquote>
                <Raw title="Conflicting sources" value={f.sources} />
              </div>
            ))
          )}
        </>
      ) : (
        <AuditView
          key={tab}
          data={tab === "Initial evidence" ? data.initial : data.final}
          release={false}
        />
      )}
      <Raw
        title="Missing aspects, limitations and trace metadata"
        value={{
          remaining: data.remaining,
          initial_failures: data.initial_failures,
          final_failures: data.final_failures,
          errors: data.errors,
          config: data.config,
          citations: data.citations,
        }}
      />
    </section>
  );
}
