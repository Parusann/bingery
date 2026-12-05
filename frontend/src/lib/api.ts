import type {
  AnimeDetailResponse,
  AnimeListResponse,
  AuthResponse,
  AutocompleteResponse,
  ChatRequest,
  FavoriteResponse,
  RatingsResponse,
  RecommendationsResponse,
  RegisterPendingResponse,
  ReviewResponse,
  SimilarResponse,
  RelatedResponse,
  WatchStatsResponse,
  WatchStatusResponse,
  WatchlistResponse,
} from "@/types/api";
import type { ChatFeedback, ChatResponse } from "@/types/models";
import { useNsfw } from "@/stores/nsfw";

// Endpoints whose anime payloads should respect the global NSFW toggle.
const NSFW_AWARE_PREFIXES = ["/anime", "/search", "/seasonal", "/recommend", "/schedule"];

function applyNsfwParam(path: string): string {
  if (!useNsfw.getState().visible) return path;
  if (!NSFW_AWARE_PREFIXES.some((p) => path.startsWith(p))) return path;
  if (/[?&]include_nsfw=/.test(path)) return path;
  return path + (path.includes("?") ? "&" : "?") + "include_nsfw=true";
}

// Honor VITE_API_URL when set — needed when the frontend is hosted on a
// different origin from the backend (e.g. Cloudflare Pages frontend + Fly.io
// backend). Set it to the backend origin without the /api suffix; we add
// /api here. Strips trailing slashes so both forms work.
//
// The Vite dev proxy and the production Flask server both expose /api on
// the page's origin. An explicit origin is only needed for split deployments.
const ENV_API_URL = import.meta.env.VITE_API_URL?.replace(/\/+$/, "");
const BASE = ENV_API_URL
  ? ENV_API_URL.endsWith("/api") ? ENV_API_URL : ENV_API_URL + "/api"
  : "/api";

const TOKEN_KEY = "bingery_token";

export class ApiError extends Error {
  status: number;
  code?: string;
  constructor(message: string, status: number, code?: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

// Registered by the auth store: called when a non-auth endpoint answers
// 401 with a token attached, i.e. the token expired or was revoked
// mid-session. Lets the app leave the zombie "authenticated" state.
let unauthorizedHandler: (() => void) | null = null;
export function onUnauthorized(handler: (() => void) | null) {
  unauthorizedHandler = handler;
}

function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

function setToken(token: string | null) {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* ignore */
  }
}

async function request<T>(
  path: string,
  init: RequestInit = {}
): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...((init.headers as Record<string, string>) ?? {}),
  };
  const t = getToken();
  if (t) headers["Authorization"] = `Bearer ${t}`;

  const res = await fetch(BASE + applyNsfwParam(path), { ...init, headers });
  const text = await res.text();
  // Non-JSON bodies (proxy HTML error pages, empty 502s) must surface as
  // ApiError, not a raw SyntaxError from JSON.parse.
  let data: any = {};
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      if (res.ok) throw new ApiError("The server returned an unreadable response.", res.status);
      data = {};
    }
  }
  if (!res.ok) {
    if (res.status === 401 && t && t === getToken() && !path.startsWith("/auth/")) {
      setToken(null);
      unauthorizedHandler?.();
    }
    throw new ApiError(
      data?.error ?? `Request failed (${res.status})`,
      res.status,
      typeof data?.stop_reason === "string" ? data.stop_reason : undefined,
    );
  }
  return data as T;
}

export const api = {
  getToken,
  setToken,
  base: BASE,

  health: () => request<{ status: "ok"; service: string }>("/health"),

  login: (body: { email: string; password: string }) =>
    request<AuthResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  register: (body: { email: string; password: string; username: string; display_name?: string; invite_code?: string }) =>
    request<RegisterPendingResponse>("/auth/register", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  verifyEmail: (body: { email: string; code: string }) =>
    request<AuthResponse>("/auth/verify", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  resendCode: (body: { email: string }) =>
    request<{ ok: true }>("/auth/resend", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  me: () => request<{ user: AuthResponse["user"] }>("/auth/me"),
  logout: () => {
    setToken(null);
  },

  joinWaitlist: (body: { email: string }) =>
    request<{ status: "added" | "already" }>("/waitlist", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  // Owner-only waitlist moderation (backend enforces 401/403).
  waitlistAdmin: () =>
    request<import("@/types/api").WaitlistAdminListResp>("/waitlist/admin"),
  waitlistAdminApprove: (id: number) =>
    request<import("@/types/api").WaitlistAdminEntryResp>(
      `/waitlist/admin/${id}/approve`,
      { method: "POST" }
    ),

  getAnime: (q = "") => request<AnimeListResponse>("/anime" + q),
  getCatalogGenres: () => request<{ all: { name: string }[]; fan_tags?: string[] }>("/anime/genres?catalog=true"),
  getAnimeDetail: (id: number) => request<AnimeDetailResponse>(`/anime/${id}`),
  getSimilar: (id: number) => request<SimilarResponse>(`/anime/${id}/similar`),
  getRelated: (id: number) => request<RelatedResponse>(`/anime/${id}/related`),
  submitReview: (
    id: number,
    body: { score: number; review?: string; genres?: string[] }
  ) =>
    request<ReviewResponse>(`/anime/${id}/review`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  autocomplete: (q: string) =>
    request<AutocompleteResponse>(`/search/autocomplete?q=${encodeURIComponent(q)}`),

  getWatchlist: (q = "") => request<WatchlistResponse>("/watchlist" + q),
  getWatchlistStats: () => request<WatchStatsResponse>("/watchlist/stats"),
  setWatchStatus: (
    animeId: number,
    body: { status: string; episodes_watched?: number }
  ) =>
    request<WatchStatusResponse>(`/watchlist/anime/${animeId}`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  toggleFavorite: (animeId: number) =>
    request<FavoriteResponse>(`/watchlist/anime/${animeId}/favorite`, {
      method: "POST",
    }),
  removeFromWatchlist: (animeId: number) =>
    request<{ ok: boolean }>(`/watchlist/anime/${animeId}`, {
      method: "DELETE",
    }),

  getMyRatings: () => request<RatingsResponse>("/ratings/me"),

  getConsent: () => request<{enabled: boolean}>("/taste/contributions"),
  setConsent: (enabled: boolean) => request<{enabled: boolean}>("/taste/contributions", { method: "PUT", body: JSON.stringify({enabled}) }),
  pick: (id: number, surface: string, action: string, responseId?: string) =>
    request<{ok: boolean}>(`/taste/picks/${id}`, {
      method: "POST", body: JSON.stringify({surface, action, response_id: responseId}),
    }),
  tastePreview: (ids: number[], save = false) => request<Pick<RecommendationsResponse, "recommendations">>("/taste/preview?" + ids.map(id => "seed=" + id).join("&"), {method: save ? "PUT" : "GET"}),
  getRecs: () => request<RecommendationsResponse>("/recommend/for-me"),

  chatMessage: (body: ChatRequest) =>
    request<ChatResponse>("/chat/message", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  saveChatFeedback: (token: string, feedback: ChatFeedback) =>
    request<ChatFeedback>("/chat/feedback", {
      method: "PUT",
      body: JSON.stringify({ feedback_token: token, ...feedback }),
    }),
  removeChatFeedback: (token: string) =>
    request<void>("/chat/feedback", {
      method: "DELETE",
      body: JSON.stringify({ feedback_token: token }),
    }),

  getCollections: () =>
    request<import("@/types/api").CollectionsListResponse>("/collections"),
  getCollection: (id: number) =>
    request<import("@/types/api").CollectionResponse>(`/collections/${id}`),
  getSharedCollection: (token: string) =>
    request<import("@/types/api").CollectionResponse>(`/collections/public/${token}`),
  createCollection: (body: {
    name: string;
    description?: string;
    is_public?: boolean;
  }) =>
    request<import("@/types/api").CollectionMutation>("/collections", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  updateCollection: (
    id: number,
    body: { name?: string; description?: string; is_public?: boolean }
  ) =>
    request<import("@/types/api").CollectionMutation>(`/collections/${id}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  deleteCollection: (id: number) =>
    request<{ ok: boolean }>(`/collections/${id}`, { method: "DELETE" }),
  addToCollection: (
    id: number,
    body: { anime_id: number; note?: string }
  ) =>
    request<{ item: import("@/types/models").CollectionItem }>(
      `/collections/${id}/items`,
      { method: "POST", body: JSON.stringify(body) }
    ),
  removeFromCollection: (id: number, animeId: number) =>
    request<{ ok: boolean }>(`/collections/${id}/items/${animeId}`, {
      method: "DELETE",
    }),

  getStatsOverview: () =>
    request<import("@/types/api").StatsOverviewResp>("/stats/overview"),
  getStatsHeatmap: () =>
    request<import("@/types/api").StatsHeatmapResp>("/stats/heatmap"),

  getSeasonal: (year?: number, season?: import("@/types/models").Season) =>
    request<import("@/types/api").SeasonalResp>(
      `/seasonal${year && season ? `?year=${year}&season=${season}` : ""}`
    ),

  getActivity: (page = 1) =>
    request<import("@/types/api").ActivityResp>(`/activity?page=${page}`),

  // Anime-vs-anime comparison. The user-vs-user path is dropped because
  // there's only one demo user; this hits the richer /api/compare?a=&b=
  // endpoint which returns side-by-side anime payloads plus the caller's
  // own ratings.
  compareAnime: (aId: number, bId: number) =>
    request<import("@/types/api").CompareResp>(
      `/compare?a=${aId}&b=${bId}`
    ),

  calendarLink: (lang:string) => request<{path:string}>("/schedule/subscription?lang="+lang,{method:"PUT"}),
  revokeCalendar: () => request<void>("/schedule/subscription",{method:"DELETE"}),
  getScheduleWeek: (
    week: string,
    lang: "sub" | "dub" | "both" = "both",
    mine = false,
    tz?: string,
  ) => {
    const params = new URLSearchParams({
      week,
      lang,
      mine: mine ? "1" : "0",
    });
    if (tz) params.set("tz", tz);
    return request<import("@/types/api").ScheduleWeekResp>(
      `/schedule/week?${params}`
    );
  },

  getAnimeEpisodes: (animeId: number) =>
    request<import("@/types/api").AnimeEpisodesResp>(`/anime/${animeId}/episodes`),

  createDubReport: (body: import("@/types/api").CreateDubReportRequest) =>
    request<import("@/types/api").DubReportResp>("/dub-reports", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  listDubReports: (status?: import("@/types/models").DubReportStatus) =>
    request<import("@/types/api").DubReportListResp>(
      "/dub-reports" + (status ? `?status=${status}` : "")
    ),

  updateDubReport: (
    id: number,
    body: import("@/types/api").UpdateDubReportRequest
  ) =>
    request<import("@/types/api").DubReportResp>(`/dub-reports/${id}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
};
