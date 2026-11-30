import { Search } from "lucide-react";
import { Link, useLocation } from "react-router-dom";
import starGaze from "@/assets/star-gaze.svg";
import { LandingSound } from "@/features/landing/LandingSound";
import { useAuth } from "@/stores/auth";
import { NavBar, type NavigationProps } from "./NavBar";
import { NsfwToggle } from "./NsfwToggle";

export function Header({ accountOpen, onOpenAccount, ...navigation }: NavigationProps & {
  accountOpen: boolean;
  onOpenAccount: () => void;
}) {
  const user = useAuth((s) => s.user);
  const { pathname, search, hash } = useLocation();
  return (
    <header className={pathname === "/" ? "site-header home-header" : "site-header"}>
      <div className="header-inner mx-auto flex h-14 md:h-16 items-center gap-4 px-4 md:px-6">
        <Link to="/" aria-label="Bingery — home" className="brand-wordmark">
          <img src={starGaze} alt="" width={32} height={32} className="brand-mark" />
          Bingery
        </Link>
        <div className="header-nav-slot hidden md:block"><NavBar {...navigation} /></div>
        <div className="ml-auto flex items-center gap-3">
          {pathname === "/" && <LandingSound />}
          <div className="hidden md:block"><NsfwToggle /></div>
          <Link
            to={pathname === "/discover" ? { pathname, search, hash: "#catalog-search" } : "/discover#catalog-search"}
            onClick={() => { if (pathname === "/discover") document.getElementById("catalog-search")?.focus(); }}
            aria-label="Search catalog"
            className="md:hidden p-2 text-text-muted"
          >
            <Search size={20} aria-hidden />
          </Link>
          {user ? (
            <button type="button" className="account-avatar" onClick={onOpenAccount}
              aria-label="Account menu" aria-haspopup="dialog" aria-expanded={accountOpen}
              title={user.display_name || user.username}>
              {(user.display_name || user.username).slice(0, 1).toUpperCase()}
            </button>
          ) : pathname !== "/auth" && (
            <Link to="/auth" state={{ returnTo: pathname === "/" ? "/discover" : pathname + search + hash }} className="nav-signin">Sign in</Link>
          )}
        </div>
      </div>
    </header>
  );
}
