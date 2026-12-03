import { useState } from "react";
import { api } from "@/lib/api";
export function Subscribe({lang}:{lang:"sub"|"dub"|"both"}) {
  const [link,setLink]=useState("");
  const [message,setMessage]=useState("");
  const [busy,setBusy]=useState(false);
  async function change(remove:boolean) {
    setBusy(true);
    try {
      if (remove) { await api.revokeCalendar(); setLink(""); setMessage("Your calendar links were revoked."); }
      else { const res=await api.calendarLink(lang); setLink(new URL(res.path, new URL(api.base,location.origin)).href); setMessage(""); }
    } catch {setMessage("Couldn’t update your link. Try again.");} finally {setBusy(false);}
  }
  return <details className="mb-5 text-sm"><summary className="cursor-pointer text-amber">Subscribe to my shows</summary>
    <p className="my-2">Use this private link in your calendar app. Anyone with the link can see releases for your followed shows.</p>
    <button className="rounded-pill border border-border px-3 py-2" disabled={busy} onClick={()=>change(false)}>Get {lang==="both"?"sub + dub":lang} calendar link</button>
    <button className="ml-4 underline" disabled={busy} onClick={()=>change(true)}>Revoke all links</button>
    {link && <label className="mt-2 block">Calendar subscription URL<input readOnly value={link} onFocus={e=>e.target.select()} className="block w-full rounded border border-border bg-surface p-2"/></label>}
    <span role="status">{message}</span></details>;
}
