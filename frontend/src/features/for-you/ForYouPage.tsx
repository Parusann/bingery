import { LoadError } from "@/design/PageState";
import { AnimeGrid } from "@/features/discover/AnimeGrid";
import { GlassCard } from "@/design/GlassCard";
import { Skeleton } from "@/design/Skeleton";
import { useAuth } from "@/stores/auth";
import { useRecommendations } from "@/hooks/useRecommendations";
import { BecauseYouLovedRow } from "./BecauseYouLovedRow";
import { TastePreview } from "./TastePreview";
import { PickActions, ContributionChoice } from "./PickActions";
import { AnimeCard } from "@/features/discover/AnimeCard";
import { TasteProfile } from "./TasteProfile";

export function ForYouPage() {
  const user = useAuth((s) => s.user);
  const recs = useRecommendations(!!user);

  if (!user) {
    return <TastePreview />;
  }

  if (recs.isError && !recs.data) return <LoadError title="Your recommendations couldn’t load." retry={() => recs.refetch()} />;



  return (
    <div>
      <div className="mb-6">
        <div className="font-mono text-micro uppercase text-amber mb-2">
          Personalized
        </div>
        <h1 className="font-display text-display">For you</h1>
      </div>
      {recs.isLoading ? (
        // Mirrors the TasteProfile card: heading row + genre bars.
        <GlassCard tone="warm" className="p-6 mb-8">
          <div className="flex items-baseline justify-between mb-4">
            <Skeleton className="h-6 w-32" />
            <Skeleton className="h-4 w-40" />
          </div>
          <div className="space-y-2.5">
            {Array.from({ length: 5 }).map((_, i) => (
              <Skeleton key={i} className="h-4 w-full" />
            ))}
          </div>
        </GlassCard>
      ) : (
        <TasteProfile profile={recs.data?.taste_profile ?? null} />
      )}
      {recs.data?.recommendations?.length ? (
        <section>
          <h2 className="font-display text-title mb-4">{recs.data.source === "popular" ? "Popular starting points" : "Picks for tonight"}</h2>
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            {recs.data.recommendations.map((r,i)=><article key={r.anime.id}>
              <AnimeCard anime={r.anime} index={i}/><p className="mt-2 text-sm text-text-muted">{r.reason}</p>
              <PickActions id={r.anime.id} surface="for_you"/>
            </article>)}
          </div>
        </section>
      ) : (
        <AnimeGrid
          anime={[]}
          loading={recs.isLoading}
          empty="Rate a few titles or browse the catalog for more anime."
        />
      )}
      <ContributionChoice />
      <BecauseYouLovedRow data={recs.data?.because_you_loved} />
    </div>
  );
}
