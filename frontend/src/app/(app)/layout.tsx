import { Sidebar } from "@/components/app-shell/sidebar";

/** Every product page sits next to the sidebar (ADR 0034). */
export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen w-full flex-col md:flex-row">
      <a
        href="#content"
        className="sr-only z-50 rounded-lg bg-surface px-3 py-2 text-sm font-medium shadow focus:not-sr-only focus:fixed focus:left-3 focus:top-3"
      >
        Skip to content
      </a>
      <Sidebar />
      <div id="content" tabIndex={-1} className="flex min-w-0 flex-1 flex-col outline-none">{children}</div>
    </div>
  );
}
