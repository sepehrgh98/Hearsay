import { useEffect, useState, createContext, useContext, type ReactNode } from "react";
import { ArrowUpRight, FileText, LoaderCircle, Check, TriangleAlert } from "lucide-react";
import { Dialog, DialogContent, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { get, citation, date, errorText, type Source, type Value, type Job, type Sheet, type Change, type EvidenceGroup } from "@/lib/businesses-api";

type Snapshot = Source & { sentences: string[] };
type Point = { id: string; index?: number; priceIndex?: number; locationIndex?: number };
const Evidence = createContext<{ bid: string; sources: Source[]; open: (point: Point) => void }>({
  bid: "",
  sources: [],
  open: () => {},
});
const label = (s: Source) => {
  if (s.kind === "pdf" && s.title.startsWith("/")) {
    const filename = s.title
      .split("/")
      .pop()
      ?.replace(/\.pdf$/i, "")
      .replaceAll("-", " ");
    return filename ? filename.charAt(0).toUpperCase() + filename.slice(1) + " PDF" : "PDF";
  }
  return s.title || s.address || "Source";
};
function useSnapshot(bid: string, id: string) {
  const [snapshot, set] = useState<Snapshot>();
  const [error, fail] = useState("");
  useEffect(() => {
    const c = new AbortController();
    get<Snapshot>("/" + bid + "/sources/" + id, c.signal)
      .then(set)
      .catch((e) => {
        if (!c.signal.aborted) fail(errorText(e));
      });
    return () => c.abort();
  }, [bid, id]);
  return { snapshot: snapshot?.id === id ? snapshot : undefined, error };
}

export function SourcesProvider({
  bid,
  sources,
  children,
}: {
  bid: string;
  sources: Source[];
  children: ReactNode;
}) {
  const [point, open] = useState<Point>();
  return (
    <Evidence.Provider value={{ bid, sources, open }}>
      {children}
      {point && <Panel key={point.id} point={point} close={() => open(undefined)} />}
    </Evidence.Provider>
  );
}
function Panel({ point, close }: { point: Point; close: () => void }) {
  const { bid } = useContext(Evidence);
  const { snapshot: s, error } = useSnapshot(bid, point.id);
  useEffect(() => {
    if (s) document.getElementById("quoted-line")?.scrollIntoView({ block: "center" });
  }, [s, point.index]);
  return (
    <Dialog
      open
      onOpenChange={(v) => {
        if (!v) close();
      }}
    >
      <DialogContent className="left-auto right-0 top-0 flex h-dvh max-w-lg translate-x-0 translate-y-0 flex-col rounded-none">
        <DialogTitle className="break-words pr-6">{s ? label(s) : "Source"}</DialogTitle>
        <DialogDescription>{s ? date(s.read_at) : error || "Loading…"}</DialogDescription>
        {s && (
          <>
            {s.address && (
              <a
                className="mt-2 truncate text-brand underline"
                href={s.address}
                target="_blank"
                rel="noopener noreferrer"
              >
                {s.address} ↗
              </a>
            )}
            {s.warnings.map((w, i) => (
              <p key={i} className="mt-2 text-review">
                {w}
              </p>
            ))}
            <div className="mt-4 flex-1 overflow-y-auto border-t pt-4">
              {s.sentences.map((line, i) => (
                <p
                  key={i}
                  id={i === point.index ? "quoted-line" : undefined}
                  className={
                    "flex gap-4 rounded-lg p-3 leading-6 " +
                    (i === point.index || i === point.priceIndex || i === point.locationIndex ? "bg-supported-bg font-medium text-supported" : "")
                  }
                >
                  <span className="w-6 shrink-0 text-xs tabular-nums text-muted-foreground">{i}</span>
                  <span className="min-w-0 break-words">{line}</span>
                  {i === point.locationIndex && <span className="ml-auto text-xs">Location</span>}
                  {point.priceIndex !== undefined && (i === point.index || i === point.priceIndex) && (
                    <span className="ml-auto text-xs font-medium">{i === point.index ? "Item" : "Price"}</span>
                  )}
                </p>
              ))}
            </div>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
function Quote({ id, index, priceIndex }: { id: string; index: number; priceIndex?: number }) {
  const { bid } = useContext(Evidence);
  const { snapshot, error } = useSnapshot(bid, id);
  return (
    <p className="break-words text-sm text-muted-foreground">
      {snapshot ? (
        <>
          “{snapshot.sentences[index]}”
          {priceIndex !== undefined && <> · “{snapshot.sentences[priceIndex]}”</>}
        </>
      ) : error || "Loading quote…"}
    </p>
  );
}
export function EvidenceLinks({ fact, quote = false }: { fact: Value; quote?: boolean }) {
  const { sources, open } = useContext(Evidence);
  const groups: EvidenceGroup[] = fact.evidence_groups ?? fact.citations.map((line) => ({ line }));
  return (
    <div className="flex min-w-0 flex-wrap gap-x-3 gap-y-1">
      {groups.map((group) => {
        const ref = "line" in group ? group.line : group.item;
        const priceIndex = "price" in group ? citation(group.price).index : undefined;
        const point = { ...citation(ref), priceIndex, locationIndex: group.location ? citation(group.location).index : undefined };
        const s = sources.find((row) => row.id === point.id);
        return (
          <div key={ref} className="min-w-0 max-w-full">
            {quote && <Quote {...point} />}
            <button
              className="flex max-w-full items-center gap-1 text-xs font-medium text-running hover:underline"
              onClick={() => open(point)}
            >
              <span className="truncate">{s ? label(s) : "Source"}</span>
              {priceIndex !== undefined && (
                <span className="shrink-0">· Lines {point.index}–{priceIndex}</span>
              )}
              <ArrowUpRight size={13} className="shrink-0" />
            </button>
          </div>
        );
      })}
    </div>
  );
}
export function SourceList({ paste }: { paste: () => void }) {
  const { sources, open } = useContext(Evidence);
  return (
    <section>
      <div className="my-5 flex items-center justify-between">
        <h2 className="text-lg font-semibold">Sources</h2>
        <Button onClick={paste}>Paste text</Button>
      </div>
      {!sources.length && <p>No sources yet.</p>}
      {sources.map((s) => (
        <button
          key={s.id}
          className="grid w-full grid-cols-[auto_1fr] items-center gap-3 border-t py-4 text-left hover:bg-muted sm:grid-cols-[auto_1fr_auto_auto]"
          onClick={() => open({ id: s.id })}
        >
          <FileText size={16} />
          <span className="min-w-0 break-words font-medium">
            {label(s)}
            <small className="block text-muted-foreground">
              {s.kind === "pdf" ? "PDF" : s.kind === "html" ? "Website" : "Text"}
            </small>
          </span>
          <span
            className={
              s.warnings.length
                ? "col-start-2 text-review sm:col-auto"
                : "col-start-2 text-supported sm:col-auto"
            }
          >
            {s.read_status !== "ok" ? "Needs text" : s.warnings.length ? "Review" : "Read"}
          </span>
          <span className="col-start-2 text-xs text-muted-foreground sm:col-auto">
            {date(s.read_at)}
          </span>
        </button>
      ))}
    </section>
  );
}
export function Progress({ job }: { job: Job }) {
  const { sources, open } = useContext(Evidence);
  return (
    <section className="mx-auto mt-10 max-w-xl rounded-xl border bg-surface p-6">
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <LoaderCircle className="animate-spin" size={18} />
        {job.pasted ? "Reading your text" : "Reading your website"}
      </h2>
      <progress
        aria-label="Pages read"
        className="my-4 h-2 w-full accent-primary"
        value={job.pages_read}
        max={Math.max(job.pages_discovered, 1)}
      />
      <p role="status">
        {job.pages_read} of {job.pages_discovered} pages
        {!!job.sections_done && <> · {job.sections_done} {job.sections_done === 1 ? "section" : "sections"} read</>}
        {" "}· {job.facts_found} facts found
      </p>
      <details open className="my-5 border-y py-4">
        <summary className="cursor-pointer font-medium">Activity</summary>
        {job.status === "queued" && <p className="mt-3">Waiting to start…</p>}
        {sources
          .filter((s) => s.job_id === job.id)
          .map((s) => (
            <button
              key={s.id}
              className="mt-3 flex w-full items-center gap-3 text-left"
              onClick={() => open({ id: s.id })}
            >
              {s.read_status === "ok" ? (
                <Check size={16} className="text-supported" />
              ) : (
                <TriangleAlert size={16} className="text-review" />
              )}
              <span className="truncate">{label(s)}</span>
              <time className="ml-auto text-xs text-muted-foreground">
                {new Date(s.read_at).toLocaleTimeString()}
              </time>
            </button>
          ))}
      </details>
      <p className="text-muted-foreground">You can leave this page. We’ll keep working.</p>
    </section>
  );
}

export function LocationPicker({ sheet, change }: { sheet: Sheet; change: Change }) {
  const { open } = useContext(Evidence);
  const [chosen, choose] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, fail] = useState("");
  const current = sheet.selected_location?.label ?? sheet.confirmed_address;
  if (!sheet.multiple_locations) return null;
  const choices = sheet.location_choices.filter((choice) => choice.label !== current);
  async function save() {
    fail("");
    setSaving(true);
    try {
      await change("/location", { candidate_id: chosen }, "PUT");
      choose("");
    } catch (e) {
      fail(errorText(e));
    } finally {
      setSaving(false);
    }
  }
  return (
    <section className="mb-5 rounded-xl border bg-surface p-4">
      <h2 className="font-semibold">{current || "Choose a location"}</h2>
      {current && sheet.version > 0 ? (
        <p className="mt-1 text-sm text-muted-foreground">Add a separate business for another location.</p>
      ) : choices.length ? (
        <details open={!current}>
          <summary className="mt-1 cursor-pointer text-sm">{current ? "Change location" : "We found several locations."}</summary>
          <fieldset disabled={saving} className="my-3 space-y-2">
            <legend className="sr-only">Business address</legend>
            {choices.map((choice) => (
              <div key={choice.id} className="flex flex-wrap items-center gap-3">
                <label className="flex min-w-0 items-center gap-2">
                  <input type="radio" name="location" checked={chosen === choice.id}
                    onChange={() => choose(choice.id)} />
                  <span className="break-words">{choice.label}</span>
                </label>
                <button className="text-sm text-running hover:underline"
                  onClick={() => open(citation(choice.citation))}>View source</button>
              </div>
            ))}
          </fieldset>
          <p className="mb-3 text-sm text-muted-foreground">
            This clears earlier website suggestions. Read again to get facts for this location.
          </p>
          <Button disabled={!chosen || saving} onClick={save}>Choose location</Button>
          {error && <p role="alert" className="mt-2 text-review">{error}</p>}
        </details>
      ) : !current ? (
        <p className="mt-1 text-sm">No clear address found. Paste the location and its details.</p>
      ) : null}
    </section>
  );
}
