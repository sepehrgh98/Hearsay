"use client";

import { useEffect, useState } from "react";
import { CheckCircle2, RefreshCw, Plus, ChevronDown } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { BusinessForm, PasteForm } from "@/components/business/forms";
import { LocationPicker, Progress, SourceList, SourcesProvider } from "@/components/business/sources";
import { Rows, SheetView } from "@/components/business/sheet";
import {
  get,
  write,
  load,
  errorText,
  date,
  type Business,
  type Fact,
  type Data,
  type Change,
  type Version,
} from "@/lib/businesses-api";
import { useEditorName } from "@/lib/editor-name";
import { fetchWorkspaceSession } from "@/app/(app)/reviews/reviews-api";

function Failure({ message, retry }: { message: string; retry: () => void }) {
  return (
    <div
      role="alert"
      className="my-8 flex flex-wrap items-center gap-3 rounded-xl border bg-surface p-5"
    >
      <span className="text-danger">{message}</span>
      <Button onClick={retry}>Retry</Button>
    </div>
  );
}

function History({ id, versions, actor }: { id: string; versions: Version[]; actor: string }) {
  const [snapshot, set] = useState<{ version: number; facts: Fact[] }>();
  if (!versions.length) return <p className="my-6">Your first confirmed version will appear here.</p>;
  return (
    <section className="mt-4">
      {versions.map((v, i) => (
        <div key={v.version} className="border-b py-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="font-semibold">
                Version {v.version}
                {!i && " · Current"}
              </h2>
              <p className="text-muted-foreground">
                {date(v.confirmed_at)} · {actor}
              </p>
            </div>
            <Button
              onClick={async () => {
                if (snapshot?.version === v.version) return set(undefined);
                try {
                  set(
                    await get<{ version: number; facts: Fact[] }>("/" + id + "/versions/" + v.version),
                  );
                } catch (e) {
                  toast.error(errorText(e));
                }
              }}
            >
              {snapshot?.version === v.version ? "Hide" : "View"}
            </Button>
          </div>
          {snapshot?.version === v.version && <Rows facts={snapshot.facts} />}
        </div>
      ))}
    </section>
  );
}

function Workspace({ business, actor }: { business: Business; actor: string }) {
  const [data, setData] = useState<Data>(),
    [error, fail] = useState(""),
    [refresh, bump] = useState(0);
  const [tab, select] = useState("Fact sheet"),
    [paste, setPaste] = useState(false);
  const id = business.id,
    base = "/" + id;
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function update() {
      try {
        const next = await load(id, controller.signal);
        if (controller.signal.aborted) return;
        setData(next);
        fail("");
        if (next.job?.status === "queued" || next.job?.status === "running")
          timer = setTimeout(update, 2000);
      } catch (e) {
        if (!controller.signal.aborted) fail(errorText(e));
      }
    }
    void update();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [id, refresh]);
  function reload() {
    bump((r) => r + 1);
  }
  if (error) return <Failure message={error} retry={reload} />;
  if (!data)
    return (
      <p className="my-6" role="status">
        Loading your fact sheet…
      </p>
    );
  const { sheet, job } = data;
  const reading = job?.status === "queued" || job?.status === "running";
  const change: Change = async (path, body, method) => {
    try {
      await write(
        base + path + (path.includes("?") ? "&" : "?") + "revision=" + sheet.revision,
        body,
        method,
      );
      if (path === "/location") toast.success("Location saved. Read the website again.");
      if (path === "/confirm") toast.success("Fact sheet confirmed.");
    } catch (e) {
      if (e instanceof Error && "status" in e && (e.status === 409 || e.status === 404)) {
        toast.error(errorText(e));
        setData(undefined);
        reload();
      }
      throw e;
    }
    reload();
  };
  async function start(text?: string) {
    await write(base + (text ? "/sources" : "/reads"), text ? { text } : undefined);
    select("Fact sheet");
    reload();
  }
  return (
    <SourcesProvider bid={id} sources={data.sources}>
      <div className="mb-6 mt-2 flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0 text-muted-foreground">
          <p className="break-words">
            {new URL(business.website).hostname} · {business.city}
          </p>
          {job?.finished_at && (
            <p className="mt-1 text-xs">
              {job.status === "failed" ? "Last attempt" : job.pasted ? "Text processed" : "Last read"}{" "}
              {date(job.finished_at)}
            </p>
          )}
        </div>
        {!reading && (
          <Button
            onClick={() =>
              start().catch((e) => {
                toast.error(errorText(e));
                reload();
              })
            }
          >
            <RefreshCw />
            {job ? "Read website again" : "Read website"}
          </Button>
        )}
      </div>
      <LocationPicker key={sheet.revision} sheet={sheet} change={change} />
      {reading ? (
        <Progress job={job} />
      ) : (
        <>
          {sheet.confirmed_at && (
            <div
              className={
                "mb-5 flex items-center gap-2 rounded-lg px-3 py-2 text-sm " +
                (sheet.changed ? "bg-review-bg text-review" : "bg-supported-bg text-supported")
              }
            >
              <CheckCircle2 className="shrink-0" size={16} />
              <span>
                {sheet.changed
                  ? "Unconfirmed changes · Version " + sheet.version + " is still in use"
                  : "Confirmed · Version " +
                    sheet.version +
                    " · " +
                    date(sheet.confirmed_at) +
                    " · " +
                    actor}
              </span>
            </div>
          )}
          {job?.status === "failed" && (
            <div role="alert" className="mb-4 rounded-lg bg-review-bg p-3 text-review">
              {job.stop_reason === "business_changed"
                ? "Business changed. Read again or "
                : "We couldn’t finish this read. Try again or "}
              <button onClick={() => setPaste(true)} className="underline">
                paste text
              </button>
              .
            </div>
          )}
          {job?.status === "completed" && job.complete && !job.facts_found && (
            <p role="status" className="mb-4 text-muted-foreground">No facts found on this read.</p>
          )}
          {job?.status === "completed" && job.complete === false && (
            <div role="status" className="mb-4 rounded-lg bg-review-bg p-3 text-review">
              <p className="font-medium">Some content was skipped</p>
              <p>
                {job.facts_found} {job.facts_found === 1 ? "fact" : "facts"} found.
                {" "}Your confirmed facts are unchanged.
              </p>
              {Object.entries(job.skipped ?? {}).map(([reason, count]) => (
                <p key={reason}>{skipLabels[reason] ?? "Skipped"} · {count}</p>
              ))}
              {!!job.location_counts?.uncertain && <p>Unclear location · {job.location_counts.uncertain}</p>}
              {!!job.omitted_lines && <p>Lines beyond the page limit · {job.omitted_lines}</p>}
              {job.stop_reason?.endsWith("_limit") && <p>Read limit reached.</p>}
              <button type="button" className="underline" onClick={() => select("Sources")}>
                View sources
              </button>
            </div>
          )}
          {!!job?.missing?.length && (
            <p className="mb-4 rounded-lg bg-review-bg p-3 text-review">
              Missing on the latest read · {job.missing.join(", ")}. Your confirmed facts are unchanged.
            </p>
          )}
          <nav aria-label="Business sections" className="flex gap-6 border-b">
            {["Fact sheet", "Sources", "History"].map((t) => (
              <button
                key={t}
                aria-current={t === tab ? "page" : undefined}
                className={
                  "border-b-2 py-3 font-medium " +
                  (t === tab
                    ? "border-brand text-brand"
                    : "border-transparent text-muted-foreground hover:text-foreground")
                }
                onClick={() => select(t)}
              >
                {t}
              </button>
            ))}
          </nav>
          {tab === "Fact sheet" ? (
            <SheetView data={data} change={change} />
          ) : tab === "Sources" ? (
            <SourceList paste={() => setPaste(true)} />
          ) : (
            <History id={id} versions={data.versions} actor={actor} />
          )}
        </>
      )}
      {paste && (
        <PasteForm close={() => setPaste(false)} submit={(form) => start(String(form.get("text")))} />
      )}
    </SourcesProvider>
  );
}

const skipLabels: Record<string, string> = {
  location_unresolved: "Location needs review",
  oversized: "Lines too long to read",
  section_limit: "Pages over the section limit",
  call_limit: "Sections beyond the call limit",
  timeout: "Timed out",
  unreadable: "Couldn’t read",
  interrupted: "Interrupted",
  invalid_response: "Invalid response",
  unavailable: "Model unavailable",
  blocked: "No safe text",
};

export default function BusinessPage() {
  const [list, setList] = useState<Business[]>(),
    [id, setId] = useState(""),
    [adding, add] = useState(false),
    [error, fail] = useState(""),
    [attempt, retry] = useState(0);
  const local = useEditorName(),
    [email, setEmail] = useState("");
  useEffect(() => {
    const c = new AbortController();
    get<Business[]>("", c.signal)
      .then((rows) => {
        if (!c.signal.aborted) {
          setList(rows);
          fail("");
          setId(sessionStorage.getItem("businessId") || "");
        }
      })
      .catch((e) => {
        if (!c.signal.aborted) fail(errorText(e));
      });
    fetchWorkspaceSession()
      .then((s) => setEmail(s.editorEmail || ""))
      .catch(() => {});
    return () => c.abort();
  }, [attempt]);
  function choose(id: string) {
    setId(id);
    sessionStorage.setItem("businessId", id);
  }
  const current = list?.find((b) => b.id === id) ?? list?.[0];
  async function create(body: object) {
    const b = await write<Business>("", body);
    try {
      await write("/" + b.id + "/reads");
    } catch (e) {
      toast.error(errorText(e));
    }
    setList((rows) => [...(rows || []), b]);
    choose(b.id);
    add(false);
  }
  return (
    <main className="mx-auto flex w-full max-w-5xl flex-1 flex-col px-4 pt-6 sm:px-8 sm:pt-9">
      <div className="mb-5 text-xs font-semibold uppercase tracking-widest text-muted-foreground">
        Business
      </div>
      {error ? (
        <Failure message={error} retry={() => retry((n) => n + 1)} />
      ) : !list ? (
        <p role="status">Loading businesses…</p>
      ) : adding || !current ? (
        <BusinessForm create={create} cancel={current ? () => add(false) : undefined} />
      ) : (
        <>
          <header className="flex items-center justify-between gap-2">
            <div className="relative min-w-0">
              <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
                <span className="truncate">{current.name}</span>
                <ChevronDown className="shrink-0" size={18} />
              </h1>
              <select
                aria-label="Switch business"
                value={current.id}
                onChange={(e) => choose(e.target.value)}
                className="absolute inset-0 w-full cursor-pointer opacity-0 focus-visible:opacity-100 focus-visible:bg-surface"
              >
                {list.map((b) => (
                  <option value={b.id} key={b.id}>
                    {b.name}
                  </option>
                ))}
              </select>
            </div>
            <Button variant="ghost" size="sm" onClick={() => add(true)}>
              <Plus />
              New business
            </Button>
          </header>
          <Workspace key={current.id} business={current} actor={email || local || "You"} />
        </>
      )}
    </main>
  );
}
