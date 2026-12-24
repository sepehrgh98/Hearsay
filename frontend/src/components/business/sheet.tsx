import { useState } from "react";
import { ChevronDown, Plus, Pencil, Trash2, TriangleAlert, ArrowRight } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  display,
  title,
  days,
  groups,
  missingField,
  errorText,
  type Change,
  type Fact,
  type Data,
  type Suggestion,
} from "@/lib/businesses-api";
import { EvidenceLinks } from "./sources";
import { FactForm, Modal, type Edit } from "./forms";

function Choice({
  options,
  save,
  custom,
}: {
  options: Fact[];
  save: (id: string) => Promise<void>;
  custom: () => void;
}) {
  const [selected, set] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <div
      className="rounded-xl border border-review-line bg-review-bg p-4"
      id={"choice-" + options[0].id}
    >
      <strong className="flex items-center gap-2 text-review">
        <TriangleAlert size={16} />
        {title(options[0].name)} · Which value is correct?
      </strong>
      {options.map((f) => (
        <div className="mt-3 rounded-lg bg-surface p-3" key={f.id}>
          <label className="flex cursor-pointer gap-2 font-semibold">
            <input
              type="radio"
              name={options[0].id}
              checked={selected === f.id}
              onChange={() => set(f.id)}
            />
            {display(f)}
          </label>
          <div className="ml-5 mt-1">
            <EvidenceLinks fact={f} quote />
          </div>
        </div>
      ))}
      <div className="mt-3 flex flex-wrap justify-between gap-2">
        <Button size="sm" onClick={custom}>
          Enter a different value
        </Button>
        <Button
          variant="primary"
          size="sm"
          disabled={!selected || busy}
          onClick={async () => {
            setBusy(true);
            try {
              await save(selected);
            } catch (e) {
              toast.error(errorText(e));
            } finally {
              setBusy(false);
            }
          }}
        >
          Save choice
        </Button>
      </div>
    </div>
  );
}
function Proposal({ item, old, change }: { item: Suggestion; old?: Fact; change: Change }) {
  const [busy, setBusy] = useState(false);
  const f = item.suggested_fact;
  async function act(action: string) {
    setBusy(true);
    try {
      await change("/suggestions/" + item.id + "/" + action);
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="mt-4 border-t pt-4">
      <strong>{title(f.name)}</strong>
      <div className="my-2 flex flex-wrap items-center gap-3">
        {old && (
          <>
            <span className="text-muted-foreground">{display(old)}</span>
            <ArrowRight size={16} />
          </>
        )}
        <b className="text-supported">{display(f)}</b>
      </div>
      <EvidenceLinks fact={f} quote />
      <div className="mt-2 flex justify-end gap-2">
        <Button
          aria-label={"Ignore " + f.name + " " + display(f)}
          size="sm"
          disabled={busy}
          onClick={() => act("ignore")}
        >
          Ignore
        </Button>
        <Button
          aria-label={"Accept " + f.name + " " + display(f)}
          size="sm"
          variant="primary"
          disabled={busy}
          onClick={() => act("accept")}
        >
          Accept
        </Button>
      </div>
    </div>
  );
}
export function Rows({
  facts,
  edit,
  remove,
}: {
  facts: Fact[];
  edit?: (fact: Fact) => void;
  remove?: (fact: Fact) => void;
}) {
  return (
    <>
      {Object.entries(groups).map(([category, heading]) => {
        const list = facts.filter((f) => f.category === category);
        if (!list.length) return null;
        if (category === "hours") list.sort((a, b) => days.indexOf(a.name) - days.indexOf(b.name));
        return (
          <details key={category} open className="group mt-5 rounded-xl border bg-surface">
            <summary className="flex cursor-pointer list-none items-center gap-2 px-4 py-3 font-semibold">
              {heading}
              <span className="text-xs font-normal text-muted-foreground">{list.length}</span>
              <ChevronDown className="ml-auto transition-transform group-open:rotate-180" size={16} />
            </summary>
            {list.map((f) => (
              <div
                key={f.id}
                className="grid grid-cols-[minmax(0,1fr)_minmax(4rem,35%)] items-center gap-1 border-t px-4 py-3 sm:grid-cols-[1fr_1.4fr_1fr_auto] sm:gap-3"
              >
                <span className="min-w-0 break-words text-muted-foreground">{title(f.name)}</span>
                <span className="col-start-1 min-w-0 break-words font-medium sm:col-auto">
                  {display(f)}
                </span>
                <EvidenceLinks fact={f} />
                {edit && remove && (
                  <div className="col-start-2 row-start-1 flex justify-end sm:col-auto sm:row-auto">
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={"Edit " + f.name}
                      onClick={() => edit(f)}
                    >
                      <Pencil />
                    </Button>
                    <Button
                      size="icon"
                      variant="ghost"
                      aria-label={"Remove " + f.name}
                      onClick={() => remove(f)}
                    >
                      <Trash2 />
                    </Button>
                  </div>
                )}
              </div>
            ))}
          </details>
        );
      })}
    </>
  );
}
export function SheetView({ data, change }: { data: Data; change: Change }) {
  const { sheet, suggestions } = data;
  const [edit, setEdit] = useState<Edit>(),
    [remove, setRemove] = useState<Fact>(),
    [confirm, setConfirm] = useState(false);
  const missing = sheet.coverage.missing,
    conflicts = Object.entries(sheet.disagreements);
  const blocked = new Set(conflicts.flatMap(([, options]) => options.map((f) => f.id)));
  const facts = sheet.facts.filter((f) => !blocked.has(f.id));
  const count = conflicts.length;
  const action = sheet.version ? "Confirm changes" : "Confirm fact sheet";
  return (
    <>
      <div className="my-5 flex flex-wrap gap-x-6 gap-y-2 text-muted-foreground">
        <span>
          <b className="text-foreground">{facts.length}</b> facts
        </span>
        <span>
          {count} disagreement{count === 1 ? "" : "s"}
        </span>
        <span>{missing.length} missing</span>
      </div>
      {suggestions.length > 0 && (
        <section className="mb-5 rounded-xl border bg-surface p-5">
          <h2 className="font-semibold">Suggested changes · {suggestions.length}</h2>
          <p className="text-muted-foreground">Accepted changes stay in your draft until you confirm.</p>
          {suggestions.map((item) => (
            <Proposal
              key={item.id}
              item={item}
              old={sheet.facts.find((f) => f.id === item.fact_id)}
              change={change}
            />
          ))}
        </section>
      )}
      <div className="grid gap-3">
        {conflicts.map(([key, options]) => (
          <Choice
            key={key}
            options={options}
            save={(id) => change("/disagreements/" + key + "/resolve?fact_id=" + id)}
            custom={() =>
              setEdit({ category: options[0].category, name: options[0].name, conflict: key })
            }
          />
        ))}
      </div>
      <Rows facts={facts} edit={(fact) => setEdit({ ...fact, fact })} remove={setRemove} />
      {missing.length > 0 && (
        <details open={facts.length < 10} className="my-6 rounded-xl border border-dashed p-4">
          <summary className="cursor-pointer font-semibold">
            Missing information · {missing.length}
          </summary>
          <p className="my-2 text-muted-foreground">
            We couldn’t find these details. You can confirm without them.
          </p>
          {missing.map((key) => (
            <div key={key} className="flex items-center justify-between border-t py-1.5">
              {title(key)}
              <Button
                size="sm"
                variant="ghost"
                aria-label={"Add " + key}
                onClick={() => setEdit(missingField(key))}
              >
                <Plus />
                Add
              </Button>
            </div>
          ))}
        </details>
      )}
      <footer className="sticky bottom-0 z-10 mt-6 flex flex-wrap items-center justify-between gap-2 border-t bg-background py-4">
        <Button size="sm" onClick={() => setEdit({ category: "basics", name: "" })}>
          <Plus />
          Add a fact
        </Button>
        {count > 0 && <span className="text-xs text-review">Resolve disagreements first</span>}
        <Button
          variant="primary"
          size="sm"
          disabled={!!count || !facts.length || !sheet.changed}
          onClick={() => setConfirm(true)}
        >
          {action}
        </Button>
      </footer>
      {edit && <FactForm edit={edit} change={change} close={() => setEdit(undefined)} />}
      {remove && (
        <Modal
          danger
          heading={"Remove " + remove.name + "?"}
          hint="This removes the fact from your draft. Confirmed versions stay available."
          action="Remove"
          close={() => setRemove(undefined)}
          submit={() => change("/facts/" + remove.id, undefined, "DELETE")}
        />
      )}
      {confirm && (
        <Modal
          heading="Confirm your fact sheet?"
          hint="Hearsay will use these facts to check what AI assistants say about your business."
          action={action}
          close={() => setConfirm(false)}
          submit={() => change("/confirm")}
        >
          <p>
            {facts.length} facts · {missing.length} missing details
          </p>
          {suggestions.length > 0 && (
            <p className="text-review">This will dismiss {suggestions.length} pending suggestions.</p>
          )}
        </Modal>
      )}
    </>
  );
}
