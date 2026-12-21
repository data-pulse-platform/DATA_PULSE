import { useState } from "react";
import { NavLink } from "react-router-dom";
import {
  Activity,
  Boxes,
  CircleDotDashed,
  GitBranch,
  LayoutDashboard,
  Menu,
  ShieldCheck,
  Siren,
  X,
} from "lucide-react";

const navigation = [
  { name: "Overview", to: "/overview", icon: LayoutDashboard },
  { name: "Data Assets", to: "/assets", icon: Boxes },
  { name: "Lineage", to: "/lineage", icon: GitBranch },
  { name: "Monitoring", to: "/monitoring", icon: Activity },
  { name: "Incidents", to: "/incidents", icon: Siren },
  { name: "Trust Center", to: "/trust", icon: CircleDotDashed },
  { name: "Governance", to: "/governance", icon: ShieldCheck },
];

export default function Sidebar() {
  const [open, setOpen] = useState(false);

  const navItems = (
    <nav className="mt-8 space-y-1" aria-label="Primary navigation">
      {navigation.map(({ name, to, icon: Icon }) => (
        <NavLink
          key={to}
          to={to}
          onClick={() => setOpen(false)}
          className={({ isActive }) =>
            [
              "flex h-11 items-center gap-3 rounded-lg px-3 text-sm font-medium transition-colors",
              isActive
                ? "bg-lavender text-ink"
                : "text-zinc-300 hover:bg-white/10 hover:text-white",
            ].join(" ")
          }
        >
          <Icon aria-hidden="true" size={18} strokeWidth={1.8} />
          <span>{name}</span>
        </NavLink>
      ))}
    </nav>
  );

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="fixed left-4 top-4 z-40 flex h-10 w-10 items-center justify-center rounded-lg bg-ink text-white shadow-sm lg:hidden"
        aria-label="Open navigation"
      >
        <Menu size={20} />
      </button>

      {open && (
        <button
          type="button"
          aria-label="Close navigation"
          onClick={() => setOpen(false)}
          className="fixed inset-0 z-40 bg-black/30 lg:hidden"
        />
      )}

      <aside
        className={[
          "fixed inset-y-0 left-0 z-50 w-[240px] bg-ink px-4 py-5 text-white transition-transform lg:sticky lg:top-0 lg:z-20 lg:h-screen lg:translate-x-0",
          open ? "translate-x-0" : "-translate-x-full",
        ].join(" ")}
      >
        <div className="flex h-12 items-center justify-between px-2">
          <NavLink
            to="/overview"
            className="flex items-center gap-3"
            onClick={() => setOpen(false)}
          >
            <div className="grid h-9 w-9 grid-cols-2 gap-1 rounded-lg bg-lavender p-2">
              <span className="rounded-sm bg-ink" />
              <span className="rounded-sm bg-white" />
              <span className="rounded-sm bg-white" />
              <span className="rounded-sm bg-ink" />
            </div>
            <span className="text-[15px] font-700 tracking-[0.08em]">DATA_PULSE</span>
          </NavLink>
          <button
            type="button"
            onClick={() => setOpen(false)}
            className="flex h-9 w-9 items-center justify-center rounded-lg text-zinc-300 hover:bg-white/10 lg:hidden"
            aria-label="Close navigation"
          >
            <X size={18} />
          </button>
        </div>
        {navItems}
      </aside>
    </>
  );
}
