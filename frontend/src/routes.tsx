import { Suspense, lazy, useLayoutEffect, useRef, useState } from "react";
import { Navigate, Outlet, createBrowserRouter, useMatch } from "react-router-dom";
import AppShell from "@/layout/AppShell";
import { RouteSkeleton } from "@/layout/RouteSkeleton";
import { LandingPage } from "@/features/landing/LandingPage";

const AuthPage = lazy(() =>
  import("@/features/auth/AuthPage").then((m) => ({ default: m.AuthPage }))
);
const DiscoverPage = lazy(() =>
  import("@/features/discover/DiscoverPage").then((m) => ({ default: m.DiscoverPage }))
);
const AnimeDetailPage = lazy(() =>
  import("@/features/details/AnimeDetailPage").then((m) => ({ default: m.AnimeDetailPage }))
);
const WatchlistPage = lazy(() =>
  import("@/features/watchlist/WatchlistPage").then((m) => ({ default: m.WatchlistPage }))
);
const ForYouPage = lazy(() =>
  import("@/features/for-you/ForYouPage").then((m) => ({ default: m.ForYouPage }))
);
const ChatPage = lazy(() =>
  import("@/features/chat/ChatPage").then((m) => ({ default: m.ChatPage }))
);
const CollectionsListPage = lazy(() =>
  import("@/features/collections/CollectionsListPage").then((m) => ({
    default: m.CollectionsListPage,
  }))
);
const CollectionDetailPage = lazy(() =>
  import("@/features/collections/CollectionDetailPage").then((m) => ({
    default: m.CollectionDetailPage,
  }))
);
const StatsPage = lazy(() =>
  import("@/features/stats/StatsPage").then((m) => ({ default: m.StatsPage }))
);
const SeasonalPage = lazy(() =>
  import("@/features/seasonal/SeasonalPage").then((m) => ({ default: m.SeasonalPage }))
);
const ActivityPage = lazy(() =>
  import("@/features/activity/ActivityPage").then((m) => ({ default: m.ActivityPage }))
);
const ComparePage = lazy(() =>
  import("@/features/compare/ComparePage").then((m) => ({ default: m.ComparePage }))
);
const SchedulePage = lazy(() =>
  import("@/features/schedule/SchedulePage").then((m) => ({ default: m.SchedulePage }))
);
const DubReportsQueue = lazy(() =>
  import("@/features/admin/DubReportsQueue").then((m) => ({
    default: m.DubReportsQueue,
  }))
);
const WaitlistAdmin = lazy(() =>
  import("@/features/admin/WaitlistAdmin").then((m) => ({
    default: m.WaitlistAdmin,
  }))
);

const withSuspense = (node: React.ReactNode) => (
  <Suspense fallback={<RouteSkeleton />}>{node}</Suspense>
);

function GuideAndAnimeLayout() {
  const viewingChat = useMatch("/chat") !== null;
  const [visitedChat, setVisitedChat] = useState(viewingChat);
  const lastCard = useRef<HTMLAnchorElement | null>(null);
  useLayoutEffect(() => {
    if (viewingChat) {
      setVisitedChat(true);
      lastCard.current?.focus({ preventScroll: true });
    }
  }, [viewingChat]);

  // Keep the live conversation (including in-flight replies and unsent edits)
  // mounted while the reader opens a recommendation or explores related titles.
  return (
    <>
      {(viewingChat || visitedChat) && (
        <div
          hidden={!viewingChat}
          onClickCapture={(event) => {
            if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
            const link = event.target instanceof Element && event.target.closest("a");
            if (link) lastCard.current = link;
          }}
        >
          {withSuspense(<ChatPage />)}
        </div>
      )}
      <Outlet />
    </>
  );
}

export const router = createBrowserRouter([
  {
    path: "/",
    element: <AppShell />,
    errorElement: <main className="account-gate">
      <h1>Bingery couldn’t open this page.</h1>
      <button type="button" className="gate-primary mt-4" onClick={() => window.location.reload()}>Reload page</button>
      <a href="/" className="ml-5 text-sm underline">Go home</a>
    </main>,
    children: [
      { index: true, element: <LandingPage /> },
      { path: "auth", element: withSuspense(<AuthPage />) },
      { path: "discover", element: withSuspense(<DiscoverPage />) },
      {
        element: <GuideAndAnimeLayout />,
        children: [
          { path: "chat", element: <></> },
          { path: "anime/:id", element: withSuspense(<AnimeDetailPage />) },
        ],
      },
      { path: "watchlist", element: withSuspense(<WatchlistPage />) },
      { path: "for-you", element: withSuspense(<ForYouPage />) },
      { path: "collections", element: withSuspense(<CollectionsListPage />) },
      { path: "collections/share/:token", element: withSuspense(<CollectionDetailPage />) },
      { path: "collections/:id", element: withSuspense(<CollectionDetailPage />) },
      { path: "stats", element: withSuspense(<StatsPage />) },
      { path: "seasonal", element: withSuspense(<SeasonalPage />) },
      { path: "activity", element: withSuspense(<ActivityPage />) },
      { path: "compare", element: withSuspense(<ComparePage />) },
      { path: "schedule", element: withSuspense(<SchedulePage />) },
      { path: "admin/dub-reports", element: withSuspense(<DubReportsQueue />) },
      { path: "admin/waitlist", element: withSuspense(<WaitlistAdmin />) },
      { path: "*", element: <Navigate to="/" replace /> },
    ],
  },
]);
