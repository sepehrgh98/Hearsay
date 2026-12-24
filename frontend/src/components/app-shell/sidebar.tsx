"use client";

import { BookOpen, FileText, Gauge, Inbox, LayoutDashboard, LogIn, Plus, Settings, Shield, Store, Menu, Zap } from "lucide-react";
import { Dialog, DialogTitle, DialogContent, DialogTrigger } from "@/components/ui/dialog";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

import {
  fetchWorkspaceSession, reviewRequest, WORKSPACE_SESSION_CHANGED, type ReviewJob, type WorkspaceSession,
} from "@/app/(app)/reviews/reviews-api";
import { initials, useEditorName } from "@/lib/editor-name";
import { cn } from "@/lib/utils";

const MAIN = [
  { href: "/", label: "Inbox", icon: Inbox, match: (p: string) => p === "/" },
  { href: "/reviews", label: "All reviews", icon: FileText, match: (p: string) => p === "/reviews" || /^\/reviews\/(?!new)/.test(p) },
  { href: "/quick-check", label: "Quick check", icon: Zap, match: (p: string) => p.startsWith("/quick-check") },
  { href: "/library", label: "Library", icon: BookOpen, match: (p: string) => p.startsWith("/library") },
  { href: "/business", label: "Business", icon: Store, match: (p: string) => p === "/business" },
  { href: "/dashboard", label: "Dashboard", icon: Gauge, match: (p: string) => p.startsWith("/dashboard") },
];

/** Left navigation for every app page (ADR 0034). */
export function Sidebar() {
  const pathname = usePathname();
  const name = useEditorName();
  const waiting = useWaitingCount(pathname);
  const session = useAdminSession(pathname);

  const [open, setOpen] = useState(false);
  const navigation = (
    <aside className="flex h-dvh overflow-y-auto w-56 shrink-0 flex-col gap-0.5 border-r border-border bg-sidebar px-3 py-4">
      <Link href="/" className="mb-5 flex items-center gap-2.5 px-2 pt-1 text-[15px] font-semibold">
        <span aria-hidden className="grid size-[26px] place-items-center rounded-[7px] bg-brand font-serif text-sm font-bold text-brand-foreground">E</span>
        EditoralFlow
      </Link>

      <Link
        href="/reviews/new"
        className="mb-4 flex items-center gap-2 rounded-lg bg-brand px-3 py-2 font-semibold text-brand-foreground hover:bg-brand/90"
      >
        <Plus className="size-4" />
        New review
      </Link>

      <nav aria-label="Main" className="flex flex-col gap-0.5">
        {session?.demo && session.editorEmail && (
          <NavLink href="/my-dashboard" active={pathname.startsWith("/my-dashboard")}>
            <LayoutDashboard className="size-4" />
            My Dashboard
          </NavLink>
        )}
        {MAIN.filter(({ href }) => href !== "/dashboard" || !session?.demo || session.admin).map(({ href, label, icon: Icon, match }) => (
          <NavLink key={href} href={href} active={match(pathname)}>
            <Icon className="size-4" />
            {label}
            {href === "/" && waiting > 0 && (
              <span className="ml-auto rounded-full bg-brand px-1.5 text-[11px] font-bold text-brand-foreground">
                {waiting}
                <span className="sr-only"> waiting for your decision</span>
              </span>
            )}
          </NavLink>
        ))}
      </nav>

      <div className="mt-auto flex flex-col gap-0.5">
        {session?.demo && (
          session.admin ? (
            <NavLink href="/admin" active={pathname === "/admin"}>
              <Shield className="size-4" />
              Admin
            </NavLink>
          ) : (
            <NavLink href="/sign-in" active={pathname === "/sign-in"}>
              <LogIn className="size-4" />
              {session.editorEmail ? "Account" : "Sign in"}
            </NavLink>
          )
        )}
        <NavLink href="/settings" active={pathname.startsWith("/settings")}>
          <Settings className="size-4" />
          Settings
        </NavLink>
        <Link href="/settings" className="mt-2 flex items-center gap-2.5 border-t border-border px-2.5 pt-3 text-sm">
          <span aria-hidden className="grid size-7 place-items-center rounded-full bg-running-bg text-[11px] font-bold text-running">
            {initials(name)}
          </span>
          <span className={cn("truncate", !name && "text-muted-foreground")}>{name || "Set your name"}</span>
        </Link>
      </div>
    </aside>
  );
  return <>
    <div className="sticky top-0 hidden h-screen md:block">{navigation}</div>
    <div className="border-b bg-sidebar p-3 md:hidden">
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogTrigger className="flex items-center gap-2 font-semibold"><Menu size={18} /> EditoralFlow</DialogTrigger>
        <DialogContent aria-describedby={undefined} className="left-0 top-0 w-fit translate-x-0 translate-y-0 rounded-none p-0">
          <DialogTitle className="sr-only">Navigation</DialogTitle>
          <div onClick={event => { if ((event.target as Element).closest("a")) setOpen(false); }}>{navigation}</div>
        </DialogContent>
      </Dialog>
    </div>
  </>;
}

function NavLink({ href, active, children }: { href: string; active: boolean; children: React.ReactNode }) {
  return (
    <Link
      href={href}
      aria-current={active ? "page" : undefined}
      className={cn(
        "flex items-center gap-2.5 rounded-md px-2.5 py-2 text-muted-foreground hover:bg-muted hover:text-foreground",
        active && "bg-muted font-semibold text-foreground",
      )}
    >
      {children}
    </Link>
  );
}

/** Reviews waiting for the editor; refreshed on every navigation. */
function useWaitingCount(pathname: string): number {
  const [count, setCount] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    reviewRequest<ReviewJob[]>("", { signal: controller.signal })
      .then((jobs) => setCount(jobs.filter((job) => job.status === "waiting_for_editor").length))
      .catch(() => {}); // the badge is optional; pages show their own errors
    return () => controller.abort();
  }, [pathname]);
  return count;
}


/** Demo-mode session: decides which sign-in and dashboard links show. */
function useAdminSession(pathname: string): WorkspaceSession | undefined {
  const [session, setSession] = useState<WorkspaceSession>();
  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => {
      fetchWorkspaceSession()
        .then((value) => {
          if (!controller.signal.aborted) setSession(value);
        })
        .catch(() => {});
    };

    refresh();
    window.addEventListener(WORKSPACE_SESSION_CHANGED, refresh);
    return () => {
      controller.abort();
      window.removeEventListener(WORKSPACE_SESSION_CHANGED, refresh);
    };
  }, [pathname]);
  return session;
}
