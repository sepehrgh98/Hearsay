import { useState, type ReactNode, type FormEvent } from "react";
import { Store } from "lucide-react";
import {
  Dialog,
  DialogContent,
  DialogTitle,
  DialogDescription,
  DialogFooter,
  DialogClose,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { days, errorText, groups, title, type Fact, type Change } from "@/lib/businesses-api";

const select = "h-9 w-full rounded-lg border border-input bg-surface px-2 text-sm font-normal";
function Field({ name, children }: { name: string; children: ReactNode }) {
  return (
    <label className="grid min-w-0 gap-1.5 text-[13px] font-medium">
      {name}
      {children}
    </label>
  );
}

function useSubmit(submit: (form: FormData) => Promise<void>) {
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  async function send(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await submit(new FormData(e.currentTarget));
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return {
    send,
    busy,
    error: error && (
      <p role="alert" className="text-danger">
        {error}
      </p>
    ),
  };
}

export function BusinessForm({
  create,
  cancel,
}: {
  create: (data: object) => Promise<void>;
  cancel?: () => void;
}) {
  const { send, busy, error } = useSubmit(async (data) => {
    const url = String(data.get("website")).trim();
    data.set("website", url.includes("://") ? url : "https://" + url);
    await create(Object.fromEntries(data));
  });
  return (
    <form
      onSubmit={send}
      className="mx-auto my-12 grid w-full max-w-md gap-5 rounded-2xl border bg-surface p-6 shadow-sm sm:p-8"
    >
      <div className="grid size-11 place-items-center rounded-xl bg-supported-bg text-supported">
        <Store />
      </div>
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Add your business</h1>
        <p className="mt-2 text-muted-foreground">
          We’ll read your website and build a fact sheet for you to review.
        </p>
      </div>
      <Field name="Business name">
        <Input
          name="name"
          autoComplete="organization"
          placeholder="Rosa’s Bakery"
          maxLength={200}
          required
        />
      </Field>
      <Field name="Website">
        <Input name="website" inputMode="url" placeholder="rosasbakery.ca" maxLength={2048} required />
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field name="Business type">
          <select className={select} name="business_type" required defaultValue="">
            <option disabled value="">
              Choose type
            </option>
            {["restaurant", "bakery", "café", "shop", "other"].map((t) => (
              <option key={t} value={t}>
                {title(t)}
              </option>
            ))}
          </select>
        </Field>
        <Field name="City">
          <Input name="city" autoComplete="address-level2" maxLength={200} required />
        </Field>
      </div>
      {error}
      <Button variant="primary" disabled={busy}>
        {busy ? "Adding…" : "Read website"}
      </Button>
      {cancel ? (
        <Button type="button" variant="ghost" onClick={cancel}>
          Cancel
        </Button>
      ) : (
        <p className="text-center text-xs text-muted-foreground">Nothing will be published.</p>
      )}
    </form>
  );
}

export function Modal({
  heading,
  hint,
  action,
  children,
  close,
  submit,
  danger = false,
}: {
  heading: string;
  hint: string;
  action: string;
  children?: ReactNode;
  close: () => void;
  submit: (form: FormData) => Promise<void>;
  danger?: boolean;
}) {
  const { send, busy, error } = useSubmit(async (form) => {
    await submit(form);
    close();
  });
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !busy) close();
      }}
    >
      <DialogContent className="max-h-[95dvh] overflow-y-auto">
        <DialogTitle>{heading}</DialogTitle>
        <DialogDescription>{hint}</DialogDescription>
        <form onSubmit={send}>
          <div className="mt-4 grid gap-4">
            {children}
            {error}
          </div>
          <DialogFooter>
            <DialogClose asChild>
              <Button type="button" disabled={busy}>
                Cancel
              </Button>
            </DialogClose>
            <Button disabled={busy} variant={danger ? "danger" : "primary"}>
              {busy ? "Saving…" : action}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export type Edit = { category: string; name: string; fact?: Fact; conflict?: string };
export function FactForm({ edit, change, close }: { edit: Edit; change: Change; close: () => void }) {
  const { fact, conflict } = edit;
  const [category, setCategory] = useState(edit.category);
  const [name, setName] = useState(edit.name);
  const raw = fact?.standard_value;
  const slots = Array.isArray(raw) ? raw : [];
  const [closed, setClosed] = useState(Array.isArray(raw) && !slots.length);
  const [periods, setPeriods] = useState(Math.max(1, slots.length));
  const weekly = category === "hours" && days.includes(name);
  const menu = category === "menu";
  const initial = typeof raw === "boolean" ? (raw ? "Yes" : "No") : (fact?.display_value ?? "");
  return (
    <Modal
      heading={conflict ? "Enter a different value" : fact ? "Edit fact" : "Add a fact"}
      hint="The source will be shown as Owner."
      action={conflict ? "Save choice" : "Save fact"}
      close={close}
      submit={async (data) => {
        let value = String(data.get("value") ?? "").trim();
        if (weekly)
          value = closed
            ? "Closed"
            : data
                .getAll("open")
                .map((o, i) => o + "-" + data.getAll("close")[i])
                .join(", ");
        if (menu && !value) value = name;
        await change(
          conflict ? "/disagreements/" + conflict + "/resolve" : fact ? "/facts/" + fact.id : "/facts",
          { category, name, value },
          fact ? "PATCH" : "POST",
        );
      }}
    >
      <Field name="Category">
        <select
          className={select}
          value={category}
          disabled={!!conflict}
          onChange={(e) => {
            setCategory(e.target.value);
            setName(e.target.value === "hours" ? days[0] : "");
          }}
        >
          {Object.entries(groups).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </select>
      </Field>
      <Field name={menu ? "Item" : category === "hours" ? "Day" : "Fact"}>
        {weekly ? (
          <select
            disabled={!!conflict}
            className={select}
            value={name}
            onChange={(e) => setName(e.target.value)}
          >
            {days.map((d) => (
              <option key={d} value={d}>
                {title(d)}
              </option>
            ))}
          </select>
        ) : (
          <Input
            required
            disabled={!!conflict}
            maxLength={200}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        )}
      </Field>
      {weekly ? (
        <>
          <label>
            <input type="checkbox" checked={closed} onChange={(e) => setClosed(e.target.checked)} />{" "}
            Closed
          </label>
          {!closed && (
            <>
              {Array.from({ length: periods }, (_, i) => (
                <div key={i} className="grid grid-cols-2 gap-3">
                  {(["open", "close"] as const).map((k) => (
                    <Field key={k} name={title(k)}>
                      <Input type="time" name={k} required defaultValue={slots[i]?.[k]} />
                    </Field>
                  ))}
                </div>
              ))}
              <div>
                <Button type="button" size="sm" onClick={() => setPeriods(periods + 1)}>
                  Add interval
                </Button>
                {periods > 1 && (
                  <Button type="button" size="sm" onClick={() => setPeriods(periods - 1)}>
                    Remove interval
                  </Button>
                )}
              </div>
            </>
          )}
        </>
      ) : (
        <Field name={menu ? "Price (optional)" : "Value"}>
          {category === "dietary" ? (
            <select name="value" required className={select} defaultValue={initial}>
              <option value="">Choose</option>
              <option>Yes</option>
              <option>No</option>
            </select>
          ) : (
            <Input
              name="value"
              maxLength={500}
              required={!menu}
              type={
                category === "basics" && name === "email"
                  ? "email"
                  : name === "phone"
                    ? "tel"
                    : name === "website"
                      ? "url"
                      : "text"
              }
              defaultValue={menu && initial === name ? "" : initial}
              placeholder={menu ? "$8.50" : category === "services" ? "Yes, No or details" : ""}
            />
          )}
        </Field>
      )}
    </Modal>
  );
}
export function PasteForm({
  close,
  submit,
}: {
  close: () => void;
  submit: (form: FormData) => Promise<void>;
}) {
  return (
    <Modal
      heading="Paste text"
      action="Read text"
      hint="Add a menu or other business details."
      close={close}
      submit={submit}
    >
      <Textarea name="text" required aria-label="Source text" className="min-h-48" />
    </Modal>
  );
}
