import { Bell, ChevronRight } from "lucide-react";

export default function Topbar({ title, breadcrumb }) {
  return (
    <header className="sticky top-0 z-30 flex h-16 items-center justify-between border-b border-zinc-200/80 bg-white px-4 pl-16 sm:px-6 lg:px-8 lg:pl-8">
      <div className="min-w-0">
        <div className="flex items-center gap-1 text-xs font-medium text-zinc-400">
          <span>DATA_PULSE</span>
          <ChevronRight size={12} />
          <span className="truncate">{breadcrumb}</span>
        </div>
        <h1 className="mt-0.5 truncate text-base font-700 text-ink">{title}</h1>
      </div>

      <div className="flex items-center gap-2 sm:gap-3">
        <button
          type="button"
          className="flex h-9 w-9 items-center justify-center rounded-lg border border-zinc-200 text-zinc-500 hover:bg-zinc-50"
          aria-label="Notifications"
        >
          <Bell size={17} />
        </button>
        <div className="flex items-center gap-2 border-l border-zinc-200 pl-2 sm:pl-3">
          <div className="grid h-9 w-9 place-items-center rounded-full bg-sage text-xs font-700 text-ink">
            DP
          </div>
          <div className="hidden sm:block">
            <p className="text-xs font-600 text-ink">Demo User</p>
            <p className="text-[11px] text-zinc-400">Workspace</p>
          </div>
        </div>
      </div>
    </header>
  );
}
