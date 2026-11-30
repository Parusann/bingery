import { useState, type FormEvent } from "react";
import { Check, Compass, List, LockKeyhole, Star } from "lucide-react";
import { Link } from "react-router-dom";
import starGaze from "@/assets/star-gaze.svg";
import { useAnimeList } from "@/hooks/useAnimeList";
import { api, ApiError } from "@/lib/api";
import { FAN_GENRES } from "@/lib/genres";
import { useAuth } from "@/stores/auth";
import robotPoster from "./artwork/taste-robot.webp";
// Rendered from the original landing scene: https://prod.spline.design/kZDDjO5HuC9GJUM2/scene.splinecode
import robotMotion from "./artwork/taste-robot-motion.webp";
import "./landing-sections.css";

const quotes = [
  { initials: "AR", name: "Ayaka R.", handle: "@nightwalker", text: <>It just <em>got</em> me. Three picks in and I was watching something I’d have scrolled past everywhere else.</> },
  { initials: "JS", name: "Jordan S.", handle: "@slowburn", text: <>Finally a tracker that doesn’t feel like a spreadsheet. The fan-genre votes are weirdly addictive.</> },
  { initials: "MK", name: "Mira K.", handle: "@mira_watches", text: <>The guide knows the difference between “atmospheric” and “just slow.” That’s rare.</> },
];

const shelves = [
  { name: "Watching", count: 12, color: "#8ac7ac" },
  { name: "Plan", count: 47, color: "#efb593" },
  { name: "On hold", count: 3, color: "#b299cf" },
  { name: "Dropped", count: 8, color: "#8c8293" },
];

function Features() {
  return (
    <section className="bingery-features" id="features" aria-label="Rate, track and find anime">
      <Link className="bingery-feature" to="/discover?q=Erased">
        <span className="feature-label"><Star aria-hidden="true" />01 / Rate</span>
        <h3>Score it, then say <em>why</em>.</h3>
        <p>Ten-point ratings, optional reviews, and fan-genre votes that shape the catalog.</p>
        <div className="feature-example">
          <div className="feature-rated">
            <img src="https://s4.anilist.co/file/anilistcdn/media/anime/cover/large/bx21234-XmqW39aQ9o7O.jpg"
              alt="" width={40} height={58} loading="lazy" />
            <div><strong>Erased</strong><small>TV · 12 EP</small><div className="feature-score">
              <i aria-hidden="true" /><span>9 / 10</span>
            </div></div>
          </div>
          <div className="feature-tags"><small>Fan-genres</small><span>Slow burn</span><span>Atmospheric</span><span>+2</span></div>
        </div>
      </Link>
      <Link className="bingery-feature" to="/watchlist">
        <span className="feature-label"><List aria-hidden="true" />02 / Track</span>
        <h3>Your shelf, <em>your way</em>.</h3>
        <p>Watching, plan, on hold, dropped — private by default.</p>
        <div className="feature-example">
          <div className="feature-shelves">{shelves.map(({ name, count, color }) => (
            <div key={name}><small><i style={{ background: color }} />{name}</small><strong>{count}</strong></div>
          ))}</div>
          <div className="feature-private"><LockKeyhole size={13} aria-hidden="true" /> Private mode — nothing shared unless you say so.</div>
        </div>
      </Link>
      <Link className="bingery-feature" to="/chat">
        <span className="feature-label"><Compass aria-hidden="true" />03 / Find</span>
        <h3>A guide that <em>actually listens.</em></h3>
        <p>Ask in plain words. Get a pick, not a top 10 list.</p>
        <div className="feature-example feature-chat">
          <div>Something quiet for a rainy Sunday?</div>
          <div>Try <em>March Comes in Like a Lion</em> — winter melancholy, soft snow, room for breath.</div>
          <span aria-hidden="true">•••</span>
        </div>
      </Link>
    </section>
  );
}

function Waitlist() {
  const [email, setEmail] = useState("");
  const [sending, setSending] = useState(false);
  const [result, setResult] = useState<"added" | "already" | null>(null);
  const [error, setError] = useState("");
  async function requestInvite(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (sending || result) return;
    setError("");
    setSending(true);
    try {
      const reply = await api.joinWaitlist({ email: email.trim().toLowerCase() });
      setResult(reply.status);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn’t request your invite. Please try again.");
    } finally {
      setSending(false);
    }
  }
  return (
    <section className="home-invite" id="waitlist" aria-labelledby="invite-heading">
      <div>
        <span className="home-kicker">Early access</span>
        <h2 id="invite-heading">Get an <em>invite</em> when<br /> the next wave opens.</h2>
        <p>We let people in slowly so the taste signal stays clean. We’ll email you when it’s your turn.</p>
        <ul className="invite-perks">{["Personal recommendations", "Fan-genre voting", "Your own watchlist"].map(perk => (
          <li key={perk}><Check size={14} aria-hidden="true" />{perk}</li>
        ))}</ul>
      </div>
      <form onSubmit={requestInvite} className="home-invite-form">
        {result ? (
          <p role="status" className="invite-response"><Check size={17} aria-hidden="true" />
            {result === "added" ? "You’re on the list. Watch your inbox." : "You’re already on the list. We’ll be in touch."}</p>
        ) : (
          <>
            <div className="home-invite-fields">
              <label className="sr-only" htmlFor="home-invite-email">Email address</label>
              <input type="email" id="home-invite-email" autoComplete="email" placeholder="you@somewhere.jp" required
                maxLength={120} value={email} disabled={sending} onChange={event => { setEmail(event.target.value); setError(""); }}
                aria-describedby={error ? "home-invite-error" : undefined} />
              <button disabled={sending}>{sending ? "Requesting…" : "Request invite"}</button>
            </div>
            {error && <p className="invite-error" id="home-invite-error" role="alert">{error}</p>}
          </>
        )}
      </form>
    </section>
  );
}

const footLinks = [
  { heading: "Product", links: [["Discover", "/discover"], ["Seasonal", "/seasonal"], ["Schedule", "/schedule"], ["Collections", "/collections"]] },
  { heading: "You", links: [["Watchlist", "/watchlist"], ["Stats", "/stats"], ["Activity", "/activity"], ["Compare", "/compare"]] },
  { heading: "Guide", links: [["Ask the guide", "/chat"], ["For you", "/for-you"], ["Taste model", "#taste-model"]] },
  { heading: "Bingery", links: [["Features", "#features"], ["Community", "#community"]] },
];

export function LandingSections() {
  const { data } = useAnimeList({ perPage: 24 });
  const user = useAuth(state => state.user);
  const [robotMotionFailed, setRobotMotionFailed] = useState(false);
  return (
    <div className="home-sections">
      <section className="taste-panel" id="taste-model" aria-labelledby="taste-heading">
        <div className="taste-copy">
          <span className="home-kicker">Built around what you feel</span>
          <h2 id="taste-heading">A taste model that<br /> <em>actually listens.</em></h2>
          <p>Bingery learns the texture of what moves you — mood, pacing, the kind of quiet a story keeps — not just the genres next to it on a shelf.</p>
          <dl className="taste-stats">
            <div><dt>Series indexed</dt><dd>{data ? data.total.toLocaleString() : "—"}</dd></div>
            <div><dt>Fan-genres</dt><dd>{FAN_GENRES.length}</dd></div>
            <div><dt>Rating scale</dt><dd>1–10</dd></div>
          </dl>
        </div>
        <picture className="taste-robot">
          {!robotMotionFailed && (
            <source media="(prefers-reduced-motion: no-preference)" srcSet={robotMotion} type="image/webp" />
          )}
          <img src={robotPoster} alt="" width={688} height={768} loading="lazy" decoding="async"
            onError={() => setRobotMotionFailed(true)} />
        </picture>
      </section>
      <Features />
      <section className="home-quotes" id="community" aria-label="Community testimonials">
        {quotes.map(quote => (
          <figure key={quote.handle}>
            <blockquote>{quote.text}</blockquote>
            <figcaption><span className="quote-initials" aria-hidden="true">{quote.initials}</span>
              <span>{quote.name}<small>{quote.handle}</small></span></figcaption>
          </figure>
        ))}
      </section>
      {!user && <Waitlist />}
      <footer className="home-foot" role="contentinfo" aria-label="Bingery footer">
        <div>
          <Link to="/" className="home-foot-brand"><img src={starGaze} alt="" width={22} height={22} />Bingery</Link>
          <p>Made for anime, by people who watch too much. Quietly, on purpose.</p>
        </div>
        {footLinks.map(group => (
          <nav key={group.heading} aria-label={`Footer ${group.heading}`}><h3>{group.heading}</h3>
            <ul>{group.links.map(([label, href]) => (
              <li key={href}>{href.startsWith("#") ? <a href={href}>{label}</a> : <Link to={href}>{label}</Link>}</li>
            ))}
            {group.heading === "Bingery" && !user && <li><a href="#waitlist">Request an invite</a></li>}</ul>
          </nav>
        ))}
        <div className="home-foot-credit"><span>© {new Date().getFullYear()} Bingery · Built slowly</span>
          <span>Founder, Creator &amp; Developer — <strong>Parusan Natheeswaran</strong></span>
          <span>All taste, no algorithm soup</span></div>
      </footer>
    </div>
  );
}
