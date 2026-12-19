import { apiRequest, jsonPost } from "@/app/(app)/reviews/reviews-api";

export type Business = {
  id: string;
  name: string;
  website: string;
  business_type: string;
  city: string;
};
export type Job = {
  id: string;
  status: "queued" | "running" | "completed" | "failed";
  pages_read: number;
  pages_discovered: number;
  facts_found: number;
  finished_at: string | null;
  missing: string[] | null;
  warnings: string[] | null;
  pasted: boolean;
  stop_reason: string | null;
  complete: boolean | null;
  location_counts: Record<string, number> | null;
  sections_done: number | null;
  omitted_lines: number | null;
  skipped: Record<string, number> | null;
};
export type Source = {
  id: string;
  title: string;
  kind: string;
  address: string | null;
  warnings: string[];
  read_status: string;
  read_at: string;
  job_id: string | null;
};
export type Interval = { open: string; close: string };
export type EvidenceGroup = ({ line: string } | { item: string; price: string }) & {
  location?: string;
};
export type LocationChoice = { id: string; label: string; citation: string };
export type Value = {
  category: string;
  name: string;
  display_value: string;
  standard_value: Interval[] | boolean | string | { amount: string; currency: string | null };
  citations: string[];
  evidence_groups?: EvidenceGroup[] | null;
};
export type Fact = Value & { id: string };
export type Version = { version: number; confirmed_at: string; confirmed_by: string };
export type Sheet = {
  selected_location: LocationChoice | null;
  location_choices: LocationChoice[];
  multiple_locations: boolean;
  confirmed_address: string | null;
  location_revision: number;
  facts: Fact[];
  revision: number;
  version: number;
  confirmed_at: string | null;
  changed: boolean;
  disagreements: Record<string, Fact[]>;
  coverage: { missing: string[] };
};
export type Suggestion = { id: string; fact_id: string | null; suggested_fact: Value };
export type Data = {
  sheet: Sheet;
  job: Job | null;
  sources: Source[];
  versions: Version[];
  suggestions: Suggestion[];
};
export type Change = (path: string, body?: object, method?: string) => Promise<void>;
export function get<T>(path = "", signal?: AbortSignal) {
  return apiRequest<T>("/businesses" + path, { signal }, "Couldn’t load business data.");
}
export function write<T>(path: string, body?: object, method = "POST") {
  return apiRequest<T>(
    "/businesses" + path,
    { ...(body ? jsonPost(body) : {}), method },
    "Check the fields and try again.",
  );
}
export async function load(id: string, signal: AbortSignal): Promise<Data> {
  const base = "/" + id;
  // Observe completion before fetching the draft so the final poll sees published facts.
  const job = await get<Job | null>(base + "/reads", signal);
  const [sheet, sources, versions, suggestions] = await Promise.all([
    get<Sheet>(base + "/facts", signal),
    get<Source[]>(base + "/sources", signal),
    get<Version[]>(base + "/versions", signal),
    get<Suggestion[]>(base + "/suggestions", signal),
  ]);
  return { sheet, job, sources, versions, suggestions };
}
export const groups: Record<string, string> = {
  basics: "Basics",
  hours: "Hours",
  menu: "Menu and prices",
  dietary: "Dietary",
  services: "Services",
  about: "About",
  other: "Other",
};
export const days = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"];
export const title = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);
export const date = (text: string) =>
  new Date(text).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
export const errorText = (e: unknown) => (e instanceof Error ? e.message : "Please try again.");
export function display(f: Value) {
  const v = f.standard_value;
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (Array.isArray(v)) return v.map((s) => s.open + " – " + s.close).join(", ") || "Closed";
  return f.display_value;
}
export function missingField(key: string) {
  if (days.includes(key)) return { category: "hours", name: key };
  if (["menu", "prices"].includes(key)) return { category: "menu", name: "" };
  if (["vegan", "gluten-free"].includes(key)) return { category: "dietary", name: key };
  if (["delivery", "parking", "wheelchair access", "reservations", "takeout"].includes(key))
    return { category: "services", name: key };
  return { category: "basics", name: key };
}
export const citation = (ref: string) => {
  const [id, index] = ref.slice(1, -1).split(":");
  return { id, index: Number(index) };
};
