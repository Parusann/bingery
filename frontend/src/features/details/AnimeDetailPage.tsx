import { useEffect, useRef } from "react";
import { ArrowLeft } from "lucide-react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { ApiError } from "@/lib/api";
import { GlassCard } from "@/design/GlassCard";
import { Skeleton } from "@/design/Skeleton";
import { useAnimeDetail, useSimilar, useRelated } from "@/hooks/useAnimeDetail";
import { WatchStatusSelector } from "@/features/watchlist/WatchStatusSelector";
import { AddToCollection } from "@/features/collections/AddToCollection";
import { useAuth } from "@/stores/auth";
import { DetailHero } from "./DetailHero";
import { DubReportButton } from "./DubReportButton";
import { FanGenreBars } from "./FanGenreBars";
import { NextEpisodeWidget } from "./NextEpisodeWidget";
import { RatingPanel } from "./RatingPanel";
import { SimilarStrip } from "./SimilarStrip";
import { RelatedStrip } from "./RelatedStrip";

export function AnimeDetailPage() {
  const { key, state } = useLocation();
  const navigate = useNavigate();
  const backButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    backButton.current?.focus({ preventScroll: true });
  }, [key]);

  return (
    <>
      {state?.fromGuide === true && (
        <button
          ref={backButton}
          type="button"
          onClick={() => navigate(-1)}
          className="mb-4 inline-flex min-h-11 items-center gap-2 rounded-pill border border-amber/30 bg-surface px-4 text-sm font-medium text-amber-hi transition-colors hover:border-amber/60 hover:bg-amber/[0.08] focus-visible:outline-amber"
        >
          <ArrowLeft size={16} aria-hidden="true" />
          Back to chat
        </button>
      )}
      <AnimeDetail />
    </>
  );
}

function AnimeDetail() {
  const { id } = useParams();
  const numericId = id && /^\d+$/.test(id) && Number.isSafeInteger(Number(id)) && Number(id) > 0 ? Number(id) : undefined;
  const user = useAuth((s) => s.user);
  const detail = useAnimeDetail(numericId);
  const similar = useSimilar(numericId);
  const related = useRelated(numericId);

  const missing = !numericId || (detail.error instanceof ApiError && detail.error.status === 404);
  if (missing || (detail.isError && !detail.data)) {
    return (
      <div className="py-20 text-center">
        <h1 className="font-display text-display mb-3">{missing ? "Title not found" : "This title couldn’t load."}</h1>
        <div className="flex justify-center items-center gap-5 text-sm">
          {!missing && <button type="button" className="text-amber py-2" onClick={() => detail.refetch()}>Try again</button>}
          <Link className="text-amber py-2 hover:underline" to="/discover">Browse the catalog</Link>
        </div>
      </div>
    );
  }
  if (!detail.data) {
    // Skeleton mirrors the hero anatomy: poster + title + meta + description.
    return (
      <div className="space-y-6">
        <div className="rounded-xl border border-border bg-surface p-4 sm:p-6 md:p-10">
          <div className="flex flex-col md:flex-row gap-6 md:gap-8">
            <Skeleton className="w-40 md:w-56 aspect-[2/3] shrink-0 self-center md:self-start" rounded="lg" />
            <div className="flex-1 space-y-3 min-w-0">
              <Skeleton className="h-10 w-2/3" />
              <Skeleton className="h-4 w-1/3" />
              <div className="flex gap-1.5 pt-1">
                <Skeleton className="h-6 w-16" rounded="full" />
                <Skeleton className="h-6 w-20" rounded="full" />
                <Skeleton className="h-6 w-14" rounded="full" />
              </div>
              <Skeleton className="h-24 w-full max-w-3xl" />
            </div>
          </div>
        </div>
        <Skeleton className="h-48" rounded="lg" />
      </div>
    );
  }
  const anime = detail.data.anime;
  const actions = user ? (
    <>
      <WatchStatusSelector
        key={`${anime.id}-${user.id}`}
        animeId={anime.id}
        current={anime.user_watch_status?.status ?? null}
        isFavorite={anime.user_watch_status?.is_favorite ?? false}
        watched={anime.user_watch_status?.episodes_watched ?? 0}
        total={anime.episodes}
      />
      <AddToCollection animeId={anime.id} />
    </>
  ) : null;

  return (
    <article>
      <DetailHero anime={anime} actions={actions} />
      <NextEpisodeWidget animeId={anime.id} />
      {user ? (
        <div className="mt-3">
          <DubReportButton animeId={anime.id} />
        </div>
      ) : null}
      <div className="grid md:grid-cols-[1fr_420px] gap-8 mt-8">
        <section>
          <h2 className="font-display text-title mb-4">Community fan genres</h2>
          <GlassCard className="p-4 sm:p-6">
            {anime.fan_genres && anime.fan_genres.length ? (
              <FanGenreBars fanGenres={anime.fan_genres} />
            ) : (
              <p className="font-display italic text-text-muted">
                No fan-genre votes yet. Be the first.
              </p>
            )}
          </GlassCard>
          <RelatedStrip related={related.data?.related ?? []} />
        </section>
        <aside>
          <h2 className="font-display text-title mb-4">Your rating</h2>
          <GlassCard tone="warm" className="p-4 sm:p-6">
            <RatingPanel key={`${anime.id}-${user?.id || "guest"}`} anime={anime} />
          </GlassCard>
        </aside>
      </div>
      <SimilarStrip similar={similar.data?.similar ?? []} />
    </article>
  );
}
