import { useRef } from "react";
import { useSearchParams } from "react-router-dom";
import { ArrowLeft, ArrowRight, RotateCcw } from "lucide-react";
import { useAnimeList } from "@/hooks/useAnimeList";
import { LoadError } from "@/design/PageState";
import { AnimeGrid } from "./AnimeGrid";
import { GlassSelect } from "@/design/GlassSelect";
import { FilterBar, SORTS } from "./FilterBar";
import { SearchAutocomplete } from "./SearchAutocomplete";

export function DiscoverPage() {
  const [params, setParams] = useSearchParams();
  const resultsHeading = useRef<HTMLHeadingElement>(null);
  const search = params.get("q")?.trim() ?? "";
  const genres = [...new Set(params.getAll("genre").map((name) => name.trim()).filter(Boolean))];
  const fanGenres = [...new Set(params.getAll("fan_genre").map((name) => name.trim()).filter(Boolean))];
  const count = genres.length + fanGenres.length;
  const genreMode = count > 1 && params.get("gmode") === "all" ? "all" : "any";
  const sortOptions = search ? [{ value: "relevance", label: "Best match" }, ...SORTS] : SORTS;
  const sort = sortOptions.find((option) => option.value === params.get("sort")) ?? sortOptions[0];
  const filters = params.getAll("filter");
  const quickFilters = [["starter", "Good place to start"], ["group", "Group franchises"], ["finished", "Finished"], ["short", "12 episodes or fewer"], ["movie", "Movie"]];
  function toggleFilter(key: string) {
    const next = new URLSearchParams(params);
    next.delete("page");
    if (filters.includes(key)) next.delete("filter", key);
    else next.append("filter", key);
    setParams(next, { preventScrollReset: true });
  }
  const requestedPage = Number(params.get("page"));
  const page = Number.isSafeInteger(requestedPage) && requestedPage > 0 ? requestedPage : 1;
  const { data, isLoading, isError, refetch, isFetching } = useAnimeList({
    page, search, genres, fanGenres, genreMode, filters, sort: sort.value, order: sort.value === "title" ? "asc" : "desc",
  });
  const filtered = Boolean(count || filters.length || search || sort.value !== SORTS[0].value);
  const featureFirst = page === 1 && !filtered;
  const beyondLastPage = Boolean(data && page > Math.max(1, data.pages));

  function update(key: string, value: string) {
    const next = new URLSearchParams(params);
    if (key !== "page") next.delete("page");
    if (value) next.set(key, value);
    else next.delete(key);
    setParams(next, { preventScrollReset: true });
  }

  function resetFilters() {
    setParams({}, { preventScrollReset: true });
  }

  function setGenres(nextGenres: string[], nextTags: string[]) {
    const next = new URLSearchParams(params);
    next.delete("page");
    next.delete("genre");
    next.delete("fan_genre");
    for (const name of nextGenres) next.append("genre", name);
    for (const name of nextTags) next.append("fan_genre", name);
    if (nextGenres.length + nextTags.length < 2) next.delete("gmode");
    setParams(next, { preventScrollReset: true });
  }

  function toggleGenre(key: "genre" | "fan_genre", name: string) {
    const selection = key === "genre" ? genres : fanGenres;
    const next = selection.includes(name) ? selection.filter((item) => item !== name) : [...selection, name];
    if (key === "genre") setGenres(next, fanGenres);
    else setGenres(genres, next);
  }

  function changePage(next: number) {
    update("page", next === 1 ? "" : String(next));
    resultsHeading.current?.focus({ preventScroll: true });
    resultsHeading.current?.scrollIntoView?.({ block: "start" });
  }

  const heading = search ? `Results for “${search}”` : count === 1 ? genres[0] || fanGenres[0] : count ? "Matching titles" : "Browse titles";

  return (
    <div className="catalog">
      <header className="catalog-masthead">
        <h1>Discover</h1>
        <SearchAutocomplete value={search} onSubmit={(query) => update("q", query)} />
      </header>
      <fieldset className="catalog-genre-group mb-4">
        <legend>What do you want to watch?</legend>
        <div className="catalog-genre-chips">{quickFilters.map(([key, label]) => (
          <button key={key} type="button" aria-pressed={filters.includes(key)} onClick={() => toggleFilter(key)}>{label}</button>
        ))}</div>
      </fieldset>
      <FilterBar genres={genres} fanGenres={fanGenres} mode={genreMode} onGenre={toggleGenre}
        onMode={(value) => update("gmode", value === "all" ? "all" : "")}
        onClear={() => setGenres([], [])} />
      <section aria-labelledby="catalog-results">
        <div className="catalog-toolbar">
          <div className="catalog-summary">
            <h2 id="catalog-results" ref={resultsHeading} tabIndex={-1}>{heading}</h2>
            {data && !isError && (
              <span aria-live="polite" className="catalog-count">
                {data.total.toLocaleString()} {data.total === 1 ? "title" : "titles"}
              </span>
            )}
          </div>
          <div className="catalog-results-tools">
            {filtered && <button type="button" className="catalog-reset" onClick={resetFilters}>
              <RotateCcw size={14} aria-hidden /> Reset
            </button>}
            <GlassSelect label="Sort by" value={sort.value} options={sortOptions}
              onChange={(next) => update("sort", next === sortOptions[0].value ? "" : next)} />
          </div>
        </div>
        {isError && !data ? (
          <LoadError title="The catalog couldn’t load." retry={() => refetch()} />
        ) : (
          <AnimeGrid anime={data?.anime ?? []} loading={isLoading} featureFirst={featureFirst}
            scoreSource={sort.value === "community_score" ? "community_score" : "api_score"}
            empty={
              <>
                <h3>{beyondLastPage ? "This page is empty." : filtered ? "No matching titles." : "The catalog is empty."}</h3>
                {beyondLastPage
                  ? <button type="button" className="catalog-action" onClick={() => changePage(1)}>Go to the first page</button>
                  : filtered && <button type="button" className="catalog-action" onClick={resetFilters}>Clear filters</button>}
              </>
            }
          />
        )}
        {data && !beyondLastPage && data.pages > 1 && (
          <nav className="catalog-pagination" aria-label="Pagination">
            <button type="button" disabled={page <= 1 || isFetching} onClick={() => changePage(page - 1)}>
              <ArrowLeft size={16} aria-hidden="true" /> Previous
            </button>
            <span>Page {page.toLocaleString()} of {data.pages.toLocaleString()}</span>
            <button type="button" disabled={page >= data.pages || isFetching} onClick={() => changePage(page + 1)}>
              Next <ArrowRight size={16} aria-hidden="true" />
            </button>
          </nav>
        )}
      </section>
      <footer className="catalog-attribution">
        Supplemental metadata from the <a href="https://github.com/manami-project/anime-offline-database">Anime Offline Database</a>
        {" and its "}<a href="https://github.com/cedya77/anime-offline-database">cedya77</a>
        {" and "}<a href="https://github.com/athanasso/anime-offline-database">athanasso</a> editions.
        {" "}<a href="https://opendatacommons.org/licenses/odbl/1-0/">ODbL 1.0</a>
        {" · "}<a href="https://opendatacommons.org/licenses/dbcl/1-0/">DbCL 1.0</a>
        {" · "}<a href="/api/catalog/open-data.jsonl.gz" download>Download catalog additions</a>
      </footer>
    </div>
  );
}
