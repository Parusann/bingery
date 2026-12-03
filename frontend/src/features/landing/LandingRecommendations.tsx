import { useState } from "react";
import { ArrowUpRight, Bookmark, BookmarkCheck, ChevronDown, RefreshCw, X } from "lucide-react";
import { Link } from "react-router-dom";
import { useAnimeList } from "@/hooks/useAnimeList";
import { useRecommendations } from "@/hooks/useRecommendations";
import { useSetWatchStatus, useWatchlist } from "@/hooks/useWatchlist";
import { useAuth } from "@/stores/auth";
import type { AnimeSummary, Recommendation } from "@/types/models";
import "./landing-recommendations.css";

function titleOf(anime: AnimeSummary) {
  return anime.title_english || anime.title;
}

function Cover({ anime, eager = false }: { anime: AnimeSummary; eager?: boolean }) {
  const [failed, setFailed] = useState<string | null>(null);
  return anime.image_url && anime.image_url !== failed ? (
    <img src={anime.image_url} alt="" loading={eager ? "eager" : "lazy"} decoding="async"
      onError={() => setFailed(anime.image_url)} />
  ) : <span className="lp-cover-letter" aria-hidden="true">{titleOf(anime).trim().slice(0, 1)}</span>;
}

function SavePick({ anime, onSave }: { anime: AnimeSummary; onSave: () => void }) {
  const user = useAuth((state) => state.user);
  const list = useWatchlist();
  const save = useSetWatchStatus();
  if (!user) return (
    <Link to="/auth" state={{ returnTo: `/anime/${anime.id}` }} className="lp-pick-tool"
      aria-label="Sign in to save to watchlist" title="Sign in to save to watchlist">
      <Bookmark size={16} />
    </Link>
  );

  const saved = save.isSuccess || list.data?.entries.some((entry) => entry.anime.id === anime.id);
  if (saved) return (
    <Link to="/watchlist" aria-label="Saved to watchlist" title="Saved to watchlist" className="lp-pick-tool lp-pick-saved">
      <BookmarkCheck size={16} />
    </Link>
  );
  if (list.isError && !list.data) return (
    <button type="button" className="lp-pick-tool" onClick={() => void list.refetch()}
      title="Retry loading watchlist" aria-label="Retry loading watchlist"><RefreshCw size={15} /></button>
  );
  return (
    <>
      <button type="button" className="lp-pick-tool" title="Save to watchlist" aria-label="Save to watchlist"
        disabled={list.isLoading || save.isPending}
        onClick={() => { onSave(); save.mutate({ animeId: anime.id, status: "plan_to_watch" }); }}>
        <Bookmark size={16} />
      </button>
      {save.isError && <span className="lp-pick-error" role="alert">Couldn’t save. Try again.</span>}
    </>
  );
}

function catalogPick(anime: AnimeSummary): Recommendation {
  let reason = "Explore this title in the Bingery catalog.";
  if (anime.anilist_id === 9253 || titleOf(anime).toLowerCase() === "steins;gate") {
    reason = "A late-night experiment in Akihabara turns into a slow-burning time-travel thriller.";
  } else if (anime.api_score != null) {
    reason = `With a catalog rating of ${anime.api_score.toFixed(1)} out of 10, this is one of Bingery’s top-rated titles.`;
  }
  return { anime, reason, relevance_score: null };
}

export function LandingRecommendation() {
  const user = useAuth((state) => state.user);
  const recs = useRecommendations(!!user);
  const top = useAnimeList();
  const featuredSearch = useAnimeList({ search: "Steins;Gate", perPage: 5 });
  const featured = featuredSearch.data?.anime.find((anime) => anime.anilist_id === 9253 ||
    [anime.title, anime.title_english].some((title) => title?.toLowerCase() === "steins;gate"));
  const catalog = top.data?.anime ?? [];
  const guestPicks = (featured ? [featured, ...catalog.filter((anime) => anime.id !== featured.id)] : catalog).map(catalogPick);
  const accountPicks = user ? recs.data?.recommendations : undefined;
  const waitingForFirstPick = user ? recs.isLoading : featuredSearch.isLoading;
  const picks = waitingForFirstPick ? [] : accountPicks?.length ? accountPicks : guestPicks;
  const [selected, setSelected] = useState<number | null>(null);
  const [dismissed, setDismissed] = useState<number[]>([]);
  const [whyOpen, setWhyOpen] = useState(true);
  const [pinned, setPinned] = useState<Recommendation | null>(null);
  const available = pinned && !picks.some(p => p.anime.id === pinned.anime.id) ? [...picks, pinned] : picks;
  const remaining = available.filter((pick) => !dismissed.includes(pick.anime.id));
  const index = Math.max(0, remaining.findIndex((pick) => pick.anime.id === selected));
  const current = remaining[index];

  if (!current) {
    const loading = top.isLoading || featuredSearch.isLoading || (!!user && recs.isLoading);
    return (
      <section className="lp-pick lp-pick-empty" aria-label="Featured recommendation" aria-busy={loading}>
        <p>{loading ? "Finding a recommendation…" : picks.length ? "You’ve reached the end of these picks." : "No recommendations available right now."}</p>
        {!loading && (picks.length > 0 ? <button type="button" onClick={() => setDismissed([])}>Show picks again</button>
          : top.isError || featuredSearch.isError || recs.isError ? <button type="button" onClick={() => {
            void top.refetch(); void featuredSearch.refetch(); if (user) void recs.refetch();
          }}>Try again</button> : <Link to="/discover">Explore the catalog</Link>)}
      </section>
    );
  }

  const { anime } = current;
  const next = remaining[(index + 1) % remaining.length];
  const title = titleOf(anime);
  const detailUrl = `/anime/${anime.id}`;
  const metadata = [anime.format, anime.episodes && `${anime.episodes} ep`, anime.year].filter(Boolean).join(" · ");
  const tags = (anime.official_genres ?? anime.genres ?? []).map((genre) =>
    typeof genre === "string" ? genre : genre.name).filter(Boolean).slice(0, 3);
  const personalized = !!accountPicks?.length && recs.data?.source === "personalized";
  const badge = personalized && current.relevance_score != null ? `${Math.round(current.relevance_score * 100)}% match`
    : anime.api_score != null ? `${anime.api_score.toFixed(1)} / 10` : null;
  const behind = [remaining[(index + 2) % remaining.length], next];

  return (
    <section className="lp-pick" aria-label="Featured recommendation">
      <div className="lp-pick-head">
        <span>{personalized ? "Bingery thinks you’ll like" : "Bingery recommends"}</span>
        {badge && <span className="lp-pick-badge" title={personalized ? "Taste match" : "Catalog rating"}>{badge}</span>}
      </div>
      <div className="lp-pick-body">
        <div className="lp-pick-stack">
          {behind.map((item, layer) => item && item.anime.id !== anime.id && (
            <div className={`lp-pick-cover lp-pick-behind-${layer}`} key={layer} aria-hidden="true"><Cover anime={item.anime} /></div>
          ))}
          <Link className="lp-pick-cover lp-pick-front" to={detailUrl} aria-label={`View ${title}`}>
            <Cover anime={anime} eager /><span className="lp-pick-cover-title">{title}</span>
          </Link>
        </div>
        <div className="lp-pick-info">
          {metadata && <div className="lp-pick-meta">{metadata}</div>}
          <h2 aria-live="polite"><Link to={detailUrl}>{title}</Link></h2>
          {tags.length > 0 && <div className="lp-pick-tags">{tags.map((tag) => <span key={tag}>{tag}</span>)}</div>}
          <div className="lp-pick-why">
            <button type="button" aria-expanded={whyOpen} aria-controls="lp-pick-reason" onClick={() => setWhyOpen(!whyOpen)}>
              <ChevronDown size={14} /> Why?
            </button>
            <p id="lp-pick-reason" hidden={!whyOpen}>{current.reason}</p>
          </div>
        </div>
      </div>
      <div className="lp-pick-foot">
        <button type="button" className="lp-pick-next" disabled={remaining.length < 2}
          onClick={() => { setPinned(null); setSelected(next.anime.id); }}><RefreshCw size={14} />Show another</button>
        <div className="lp-pick-tools">
          <SavePick key={`${user?.id ?? "guest"}-${anime.id}`} anime={anime} onSave={() => { setPinned(current); setSelected(anime.id); }} />
          <button type="button" aria-label="Dismiss this recommendation" title="Dismiss this recommendation"
            className="lp-pick-tool" onClick={() => {
              setPinned(null);
              setDismissed((previous) => [...previous, anime.id]);
              setSelected(next.anime.id);
            }}><X size={16} /></button>
          <Link className="lp-pick-tool" to={detailUrl} aria-label="Open anime details" title="Open anime details"><ArrowUpRight size={17} /></Link>
        </div>
      </div>
    </section>
  );
}

export function TopRatedRail() {
  const top = useAnimeList();
  const titles = top.data?.anime ?? [];
  const loop = titles.length >= 12;
  const [paused, setPaused] = useState(false);
  return (
    <section className="lp-rail" aria-label="Top rated">
      <div className="lp-rail-head">
        <h2><Link to="/discover?sort=api_score">Top rated</Link></h2>
        {loop && <button type="button" className="lp-rail-pause" onClick={() => setPaused(!paused)}
          aria-label={paused ? "Play poster animation" : "Pause poster animation"}>{paused ? "Play" : "Pause"}</button>}
      </div>
      {titles.length > 0 ? <div className="lp-rail-scroll">
        <div className={`lp-rail-track ${loop ? "lp-rail-loop" : ""} ${paused ? "lp-rail-paused" : ""}`}>
          {(loop ? [false, true] : [false]).map((copy) => (
            <div className="lp-rail-group" key={String(copy)} aria-hidden={copy || undefined}>
              {titles.map((anime) => (
                <Link key={anime.id} to={`/anime/${anime.id}`} className="lp-rail-card"
                  aria-label={titleOf(anime)} tabIndex={copy ? -1 : undefined}>
                  <Cover anime={anime} />
                  <span className="lp-rail-caption"><span>{titleOf(anime)}</span>
                    {anime.api_score != null && <small>{anime.api_score.toFixed(1)}</small>}</span>
                </Link>
              ))}
            </div>
          ))}
        </div>
      </div> : <div className="lp-rail-empty">
        {top.isLoading ? "Loading posters…" : top.isError ? <button type="button" onClick={() => void top.refetch()}>Retry loading posters</button> : "The catalog is empty."}
      </div>}
    </section>
  );
}
