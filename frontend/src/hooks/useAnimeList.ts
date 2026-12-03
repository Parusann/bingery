import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useNsfw } from "@/stores/nsfw";
import type { GenreMatchMode } from "@/types/models";

interface Params {
  page?: number;
  perPage?: number;
  search?: string;
  genres?: string[];
  fanGenres?: string[];
  genreMode?: GenreMatchMode;
  filters?: string[];
  sort?: string;
  order?: "asc" | "desc";
}

export function useAnimeList(params: Params = {}) {
  const {
    page = 1,
    perPage = 24,
    search = "",
    genres = [],
    fanGenres = [],
    genreMode = "any",
    sort = "api_score",
    order = "desc",
  } = params;
  const qs = new URLSearchParams({
    page: String(page),
    per_page: String(perPage),
    sort,
    order,
  });
  for (const filter of params.filters ?? []) qs.append("filter", filter);
  if (search) qs.set("search", search);
  for (const name of genres) qs.append("genre", name);
  for (const name of fanGenres) qs.append("fan_genre", name);
  if (genreMode === "all" && genres.length + fanGenres.length > 1) qs.set("gmode", "all");
  const visible = useNsfw((state) => state.visible);
  const key = ["anime-list", qs.toString(), visible];
  return useQuery({
    queryKey: key,
    queryFn: () => api.getAnime("?" + qs.toString()),
  });
}

export function useCatalogGenres() {
  const visible = useNsfw((state) => state.visible);
  return useQuery({
    queryKey: ["catalog-genres", visible],
    queryFn: api.getCatalogGenres,
    select: (response) => ({
      genres: response.all.map((genre) => genre.name),
      fanGenres: response.fan_tags ?? [],
    }),
  });
}
