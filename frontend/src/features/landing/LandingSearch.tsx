import { useEffect, useRef, useState } from "react";
import { Search } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { Modal } from "@/design/Modal";
import { morePages, primaryPages } from "@/layout/navigation";

const destinations = [...primaryPages, ...morePages];

export function LandingSearch() {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const panel = useRef<HTMLDivElement>(null);
  const navigate = useNavigate();

  useEffect(() => {
    function shortcut(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        if (!open && document.querySelector("dialog[open]")) return;
        event.preventDefault();
        setQuery("");
        setOpen((value) => !value);
      }
    }
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, [open]);

  const term = query.trim();
  const matches = destinations.filter(({ label }) => label.toLowerCase().includes(term.toLowerCase()));
  const searchPath = "/discover?q=" + encodeURIComponent(term);
  return (
    <Modal open={open} onClose={() => setOpen(false)} label="Search Bingery">
      <div className="p-6" ref={panel} onKeyDown={(event) => {
        if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
        const items = Array.from(panel.current?.querySelectorAll("input, a") ?? []);
        const index = items.indexOf(document.activeElement as HTMLElement);
        const direction = event.key === "ArrowDown" ? 1 : -1;
        event.preventDefault();
        (items[(index + direction + items.length) % items.length] as HTMLElement)?.focus();
      }}>
        <h2 className="mb-4 font-display text-2xl">Search Bingery</h2>
        <form onSubmit={(event) => {
          event.preventDefault();
          if (term) navigate(searchPath);
          else if (matches.length) navigate(matches[0].to);
        }}>
          <input autoFocus aria-label="Find a series or page" className="w-full rounded-lg border border-border bg-bg p-3" value={query}
            onChange={(event) => setQuery(event.target.value)} placeholder="Find a series or jump to a page" />
        </form>
        <nav aria-label="Search results" className="landing-search-results">
          {term && <Link to={searchPath}><Search size={16} aria-hidden /> Search the catalog for “{term}”</Link>}
          {matches.map(({ to, label, Icon }) => <Link key={to} to={to}><Icon size={16} aria-hidden />{label}</Link>)}
        </nav>
      </div>
    </Modal>
  );
}
