import { ArrowRight, Sparkles } from "lucide-react";
import { Link } from "react-router-dom";
import starGaze from "@/assets/star-gaze.svg";
import { LandingHills } from "./LandingHills";
import { LandingRecommendation, TopRatedRail } from "./LandingRecommendations";
import { LandingSections } from "./LandingSections";
import { LandingSearch } from "./LandingSearch";
import "./landing.css";

export function LandingPage() {
  return (
    <div className="landing">
      <div className="landing-first-screen">
        <section className="landing-hero" aria-labelledby="landing-title">
          <LandingHills />
          <div className="landing-stage landing-hero-grid">
            <div className="landing-intro">
              <div className="landing-brand" role="img" aria-label="Bingery">
                <img src={starGaze} alt="" width={96} height={96} />
                <span className="landing-wordmark"><span>B</span>ingery</span>
              </div>
              <p className="landing-tagline">Anime · <span>quietly</span> curated</p>
              <h1 id="landing-title">Discover what<br />you’ll <em>actually love.</em></h1>
              <p className="landing-description">Track what you watch, rate what matters, and discover your next favorite series — without the trending-page noise.</p>
              <div className="landing-actions">
                <Link className="landing-primary" to="/discover"><ArrowRight size={17} aria-hidden /> Start browsing</Link>
                <Link to="/chat"><Sparkles size={16} aria-hidden /> Ask the guide</Link>
              </div>
            </div>
            <LandingRecommendation />
          </div>
        </section>
        <TopRatedRail />
      </div>
      <div className="landing-stage"><LandingSections /></div>
      <LandingSearch />
    </div>
  );
}
