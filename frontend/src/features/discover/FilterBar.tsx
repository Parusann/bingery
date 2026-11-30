import type { CSSProperties } from "react";
import { Check, SlidersHorizontal, X } from "lucide-react";
import { useCatalogGenres } from "@/hooks/useAnimeList";
import { genreColor } from "@/lib/genres";
import type { GenreMatchMode } from "@/types/models";

export const SORTS = [
  { value: "api_score", label: "Top rated" },
  { value: "community_score", label: "Community score" },
  { value: "year", label: "Newest releases" },
  { value: "episodes", label: "Most episodes" },
  { value: "title", label: "Title (A–Z)" },
];

type GenreKey = "genre" | "fan_genre";

interface Props {
  genres: string[];
  fanGenres: string[];
  mode: GenreMatchMode;
  onGenre: (key: GenreKey, name: string) => void;
  onMode: (mode: GenreMatchMode) => void;
  onClear: () => void;
}

function GenreGroup({ label, options, selection, onToggle }: {
  label: string; options: string[]; selection: string[]; onToggle: (name: string) => void;
}) {
  const names = Array.from(new Set([...options, ...selection])).sort((a, b) => a.localeCompare(b));
  if (!names.length) return null;
  return (
    <fieldset className="catalog-genre-group">
      <legend>{label}</legend>
      <div className="catalog-genre-chips">
        {names.map((name) => {
          const selected = selection.includes(name);
          return (
            <button type="button" key={name} aria-pressed={selected} onClick={() => onToggle(name)}
              style={{ "--genre-tint": genreColor(name) } as CSSProperties}>
              {selected ? <Check size={13} aria-hidden /> : <span aria-hidden />}
              {name}
            </button>
          );
        })}
      </div>
    </fieldset>
  );
}

export function FilterBar({ genres, fanGenres, mode, onGenre, onMode, onClear }: Props) {
  const options = useCatalogGenres();
  const count = genres.length + fanGenres.length;
  return (
    <section className="catalog-filters" aria-labelledby="genre-filter-title">
      <div className="catalog-genre-header">
        <h2 id="genre-filter-title"><SlidersHorizontal size={17} aria-hidden /> Filter by genre</h2>
        {count > 0 && <button type="button" className="catalog-clear-genres" onClick={onClear}>
          <X size={14} aria-hidden /> Clear genres ({count})
        </button>}
      </div>
      <GenreGroup label="Catalog genres" options={options.data?.genres ?? []} selection={genres}
        onToggle={(name) => onGenre("genre", name)} />
      <GenreGroup label="Fan tags" options={options.data?.fanGenres ?? []} selection={fanGenres}
        onToggle={(name) => onGenre("fan_genre", name)} />
      {options.isLoading && <p role="status" className="catalog-filter-note">Loading genres…</p>}
      {options.isError && <button type="button" className="catalog-reset" onClick={() => void options.refetch()}>Retry genre list</button>}
      {options.data && !options.data.genres.length && !options.data.fanGenres.length && !count &&
        <p className="catalog-filter-note">No genres available yet.</p>}
      {count > 1 && (
        <div className="catalog-match" role="group" aria-label="How to match selected genres and tags">
          {(["any", "all"] as const).map((value) => (
            <button key={value} type="button" aria-pressed={mode === value} onClick={() => onMode(value)}>
              {value === "any" ? "Match any" : "Match all"}
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
