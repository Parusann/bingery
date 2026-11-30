import { useEffect, useId, useRef, useState } from "react";
import { Search, Star, X } from "lucide-react";
import { Input } from "@/design/Input";
import "@/design/glass-menu.css";
import { useSearch } from "@/hooks/useSearch";
import type { AnimeSummary } from "@/types/models";

interface Props {
  label: string;
  value: AnimeSummary | null;
  onChange: (next: AnimeSummary | null) => void;
}

export function AnimePicker({ label, value, onChange }: Props) {
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const clear = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const restoreFocus = useRef(false);
  const term = query.trim();
  const showList = open && term.length >= 2 && !value;
  const { results, loading } = useSearch(showList ? term : "");
  const matches = showList && !loading ? results.slice(0, 8) : [];
  const listId = id + "-titles";

  useEffect(() => {
    if (restoreFocus.current) {
      (value ? clear.current : input.current)?.focus();
      restoreFocus.current = false;
    }
  }, [value]);

  useEffect(() => {
    if (active >= 0) list.current?.children[active]?.scrollIntoView?.({ block: "nearest" });
  }, [active]);

  function choose(anime: AnimeSummary | null) {
    restoreFocus.current = true;
    setOpen(false);
    setQuery("");
    setActive(-1);
    onChange(anime);
  }

  if (value) {
    const title = value.title_english || value.title;
    return (
      <div className="rounded-lg border border-amber/25 bg-bg-elevated/60 shadow-e1 p-3 flex gap-3 items-start">
        {value.image_url
          ? <img src={value.image_url} alt="" className="w-14 h-20 object-contain rounded-sm" />
          : <div className="w-14 h-20 rounded-sm bg-surface" />}
        <div className="flex-1 min-w-0">
          <div className="font-mono text-micro uppercase text-amber mb-1">{label}</div>
          <div className="font-display text-body-lg leading-tight line-clamp-2">{title}</div>
          <div className="text-xs text-text-muted tnum mt-1 inline-flex items-center gap-1">
            {value.year}
            {value.api_score != null && <>
              {value.year && " · "}
              <Star className="h-3 w-3 text-gold" fill="currentColor" aria-label="Score" />
              {value.api_score.toFixed(1)}
            </>}
          </div>
        </div>
        <button ref={clear} type="button" onClick={() => choose(null)}
          className="grid place-items-center h-11 w-11 text-text-muted rounded-md hover:text-text hover:bg-surface-strong focus-visible:outline-amber"
          aria-label={`Clear ${label}`} title={`Clear ${title}`}>
          <X size={16} aria-hidden />
        </button>
      </div>
    );
  }

  return (
    <div className="relative" onBlur={(event) => {
      if (!event.currentTarget.contains(event.relatedTarget)) {
        setOpen(false);
        setActive(-1);
      }
    }}>
      <Input ref={input} id={id} label={label} role="combobox" aria-autocomplete="list"
        aria-expanded={showList} aria-controls={showList ? listId : undefined}
        aria-activedescendant={matches[active] ? listId + "-" + matches[active].id : undefined}
        autoComplete="off" placeholder="Search anime…" leading={<Search size={16} className="text-text-muted" aria-hidden />}
        value={query} onFocus={() => setOpen(true)} onChange={(event) => {
          setQuery(event.target.value); setOpen(true); setActive(-1);
        }}
        onKeyDown={(event) => {
          if (event.nativeEvent.isComposing) return;
          if (event.key === "Escape" && open) {
            event.preventDefault(); setOpen(false); setActive(-1);
          } else if (term.length >= 2 && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
            event.preventDefault(); setOpen(true);
            if (matches.length) {
              const direction = event.key === "ArrowDown" ? 1 : -1;
              const from = active < 0 && direction === -1 ? 0 : active;
              setActive((from + direction + matches.length) % matches.length);
            }
          } else if (event.key === "Enter" && matches[active]) {
            event.preventDefault(); choose(matches[active]);
          }
        }}
      />
      {showList && (
        <div className="glass-menu-surface absolute inset-x-0 top-full z-20 mt-2 p-1.5">
          {!matches.length && <p role="status" className="p-2 text-sm text-text-muted">
            {loading ? "Searching…" : "No suggestions. Try another title."}
          </p>}
          <ul ref={list} role="listbox" id={listId} aria-label={`${label} suggestions`}
            className="max-h-[min(19rem,42dvh)] overflow-y-auto overscroll-contain">
            {matches.map((anime, index) => (
              <li key={anime.id} role="option" id={listId + "-" + anime.id} aria-selected={active === index}
                onMouseDown={(event) => event.preventDefault()} onClick={() => choose(anime)}
                className="flex cursor-pointer items-center gap-3 rounded-lg p-2 hover:bg-white/[.06] aria-selected:bg-amber/10 aria-selected:text-amber-hi">
                <span className="grid h-12 w-9 shrink-0 place-items-center overflow-hidden rounded bg-surface">
                  {anime.image_url && <img src={anime.image_url} alt="" className="h-full w-full object-cover" />}
                </span>
                <div className="min-w-0">
                  <div className="line-clamp-2 text-sm font-medium">{anime.title_english || anime.title}</div>
                  <div className="text-xs text-text-muted">{[anime.year, anime.format, anime.api_score != null ? anime.api_score.toFixed(1) + " / 10" : null].filter(Boolean).join(" · ")}</div>
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
