import "./shell.css";
import { useState } from "react";
import { Outlet, ScrollRestoration, useLocation } from "react-router-dom";
import { CarryGuestPicks } from '@/features/for-you/TastePreview';
import { Header } from "./Header";
import { BottomTabBar } from "./BottomTabBar";
import { MoreSheet } from "./MoreSheet";

export default function AppShell() {
  const home = useLocation().pathname === "/";
  const [sheet, setSheet] = useState<"more" | "account" | null>(null);
  const openMore = () => setSheet("more");
  return (
    <div className="app-shell min-h-screen text-text">
      <a href="#main-content" className="skip-link">Skip to content</a>
      <Header moreOpen={sheet === "more"} onOpenMore={openMore}
        accountOpen={sheet === "account"} onOpenAccount={() => setSheet("account")} />
      <main id="main-content" tabIndex={-1} className={home ? "home-main" : "mx-auto max-w-7xl px-4 py-5 pb-24 md:px-6 md:py-9"}>
        <CarryGuestPicks /><Outlet />
      </main>
      <BottomTabBar onOpenMore={openMore} moreOpen={sheet === "more"} />
      <MoreSheet view={sheet} onClose={() => setSheet(null)} />
      <ScrollRestoration />
    </div>
  );
}
