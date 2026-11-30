import { useEffect, useRef, useState } from "react";
import { Volume2, VolumeX } from "lucide-react";

export function LandingSound() {
  const [enabled, setEnabled] = useState(() => {
    try { return localStorage.getItem("bingerySfx") === "on"; } catch { return false; }
  });
  const audio = useRef<AudioContext | null>(null);

  function chime() {
    if (!window.AudioContext) return;
    const context = audio.current ??= new AudioContext();
    void context.resume().catch(() => {});
    const tone = context.createOscillator();
    const volume = context.createGain();
    const start = context.currentTime;
    tone.frequency.setValueAtTime(410, start);
    tone.frequency.exponentialRampToValueAtTime(620, start + .09);
    volume.gain.setValueAtTime(.025, start);
    volume.gain.exponentialRampToValueAtTime(.001, start + .13);
    tone.connect(volume).connect(context.destination);
    tone.start(start);
    tone.stop(start + .14);
  }

  useEffect(() => () => { if (audio.current) void audio.current.close().catch(() => {}); }, []);
  useEffect(() => {
    if (!enabled) return;
    function playOnAction(event: MouseEvent) {
      if (event.target instanceof Element && event.target.closest(".landing a, .landing button")) chime();
    }
    document.addEventListener("click", playOnAction);
    return () => document.removeEventListener("click", playOnAction);
  }, [enabled]);

  return (
    <button type="button" aria-label="Landing page sounds" aria-pressed={enabled}
      title={enabled ? "Mute landing page sounds" : "Enable landing page sounds"} className="landing-sound"
      onClick={() => {
        const next = !enabled;
        setEnabled(next);
        try { localStorage.setItem("bingerySfx", next ? "on" : "off"); } catch { /* Works for this visit. */ }
        if (next) chime();
      }}>
      {enabled ? <Volume2 size={15} /> : <VolumeX size={15} />}
    </button>
  );
}
