import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { ArrowRight, AlertCircle, LoaderCircle } from "lucide-react";
import { Link } from "react-router-dom";
export type Row = Record<string, any>; // Engine diagnostics include configurable, method-specific fields.
export const fmt = (n: number | null | undefined, d = 1) =>
  n == null ? "—" : Number(n).toFixed(d);
export const pct = (n: number | null | undefined) =>
  n == null ? "—" : Math.round(n * 100) + "%";
export async function api<T = Row>(
  path: string,
  method = "GET",
  body?: unknown,
): Promise<T> {
  const form = body instanceof FormData;
  const r = await fetch("/api/" + path, {
    method,
    headers: body && !form ? { "Content-Type": "application/json" } : {},
    body: body ? (form ? body : JSON.stringify(body)) : undefined,
    signal: AbortSignal.timeout(90000),
  });
  const v = await r.json();
  if (!r.ok)
    throw Error(
      typeof v.detail === "string"
        ? v.detail
        : Array.isArray(v.detail)
          ? v.detail.map((e: Row) => e.msg).join(", ")
          : "Request failed",
    );
  return v;
}
export const useGet = <T = Row,>(path: string, enabled = true) =>
  useQuery<T>({
    queryKey: [path],
    queryFn: () => api<T>(path),
    enabled,
    retry: 1,
  });
export function useJob() {
  const cache = useQueryClient();
  const [state, setState] = useState("");
  const m = useMutation({
    mutationFn: async ({
      path,
      body,
      method = "POST",
    }: {
      path: string;
      body?: unknown;
      method?: string;
    }) => {
      setState("Submitting");
      const ticket = z
        .object({ id: z.string() })
        .parse(await api(path, method, body));
      for (;;) {
        const job = await api("jobs/" + ticket.id);
        if (job.status === "failed") throw Error(job.error);
        if (job.status === "completed") return job.result as Row;
        setState(job.status === "queued" ? "Queued" : "Running");
        await new Promise((r) => setTimeout(r, 350));
      }
    },
    onSuccess: () => cache.invalidateQueries(),
  });
  return { ...m, state };
}
export function Notice({ error }: { error: unknown }) {
  if (!error) return null;
  return (
    <p className="notice" role="alert">
      <AlertCircle size={16} />
      {error instanceof Error ? error.message : String(error)}
    </p>
  );
}
export function Busy({ text = "Loading workspace" }: { text?: string }) {
  return (
    <p className="busy" role="status">
      <LoaderCircle className="spin" size={16} />
      {text}…
    </p>
  );
}
export function Badge({ value }: { value: string }) {
  const tone = ["Sufficient", "indexed", "Available", "Accepted"].includes(
    value,
  )
    ? "green"
    : ["Insufficient", "failed", "Rejected"].includes(value)
      ? "red"
      : ["Needs correction", "Unavailable", "partial"].includes(value)
        ? "amber"
        : "";
  return <span className={"badge " + tone}>{value}</span>;
}
export function Heading({
  title,
  sub,
  children,
}: {
  title: string;
  sub: string;
  children?: React.ReactNode;
}) {
  return (
    <header className="heading">
      <div>
        <h1>{title}</h1>
        <p>{sub}</p>
      </div>
      <div className="actions">{children}</div>
    </header>
  );
}
export function More({ to, label }: { to: string; label: string }) {
  return (
    <Link className="more" to={to}>
      {label}
      <ArrowRight size={14} />
    </Link>
  );
}
export function Tabs({
  items,
  active,
  set,
}: {
  items: string[];
  active: string;
  set: (v: string) => void;
}) {
  return (
    <div className="tabs">
      {items.map((x) => (
        <button
          type="button"
          key={x}
          aria-pressed={active === x}
          className={active === x ? "selected" : ""}
          onClick={() => set(x)}
        >
          {x}
        </button>
      ))}
    </div>
  );
}
export function Raw({
  value,
  title = "Technical details",
}: {
  value: unknown;
  title?: string;
}) {
  return (
    <details>
      <summary>{title}</summary>
      <pre>{JSON.stringify(value, null, 2)}</pre>
    </details>
  );
}
export function Table({ rows, columns }: { rows: Row[]; columns?: string[] }) {
  const keys = columns || Object.keys(rows[0] || {});
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            {keys.map((k) => (
              <th key={k}>{k.replaceAll("_", " ")}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              {keys.map((k) => (
                <td key={k}>
                  {r[k] == null
                    ? "—"
                    : typeof r[k] === "number" && !Number.isInteger(r[k])
                      ? fmt(r[k], 3)
                      : String(r[k])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
export function Downloads({ id }: { id: string }) {
  return (
    <div className="actions">
      {["pdf", "json"].map((f) => (
        <a
          className="btn"
          key={f}
          href={"/api/reports/" + id + "/" + f}
          download
        >
          {f.toUpperCase()}
        </a>
      ))}
    </div>
  );
}
