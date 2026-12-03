import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { AnimePicker } from "@/features/compare/AnimePicker";
import { AnimeCard } from "@/features/discover/AnimeCard";
import { api } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import type { AnimeSummary } from "@/types/models";

const key="bingery-guest-picks-v1";
function draft(): (AnimeSummary|null)[] {
  try {
    const values:unknown=JSON.parse(localStorage.getItem(key) ?? "null");
    if (Array.isArray(values) && values.length===3 && values.every(v=>v===null || typeof v?.id==="number")) return values;
  } catch { /* Storage may be disabled. */ }
  return [null,null,null];
}

export function CarryGuestPicks() {
  const user=useAuth(s=>s.user);
  const qc=useQueryClient();
  const ids=draft().flatMap(a=>a ? [a.id] : []);
  useQuery({queryKey:["carry-guest-picks",user?.id,...ids],enabled:!!user && new Set(ids).size===3,
    queryFn:async()=>{
      await api.tastePreview(ids,true);
      try { localStorage.removeItem(key); } catch { /* Storage may be disabled. */ }
      await qc.invalidateQueries({queryKey:["recommendations"]});
      return true;
    },staleTime:Infinity});
  return null;
}

export function TastePreview() {
  const [seeds,setSeeds]=useState(draft);
  const ids=seeds.flatMap(a=>a ? [a.id] : []);
  const duplicate=new Set(ids).size!==ids.length;
  const picks=useQuery({queryKey:["guest-preview",...ids],enabled:ids.length===3 && !duplicate,queryFn:()=>api.tastePreview(ids)});
  function choose(index:number,anime:AnimeSummary|null) {
    const next=seeds.map((v,i)=>i===index?anime:v);
    setSeeds(next);
    try { localStorage.setItem(key,JSON.stringify(next)); } catch { /* In-memory preview still works. */ }
  }
  return <section><h1 className="font-display text-display">For you</h1>
    <p className="text-text-muted mb-6">Pick three anime you love to discover three to try next.</p>
    <div className="grid gap-3 md:grid-cols-3">{seeds.map((a,i)=><AnimePicker key={i} label={["First favorite","Second favorite","Third favorite"][i]} value={a} onChange={value=>choose(i,value)}/>)}</div>
    {duplicate && <p role="status">Choose a different title for each favorite.</p>}
    {picks.isFetching && <p role="status">Finding your picks…</p>}
    {picks.isError && <button onClick={()=>void picks.refetch()}>Retry recommendations</button>}
    {picks.data && <><h2 className="font-display text-title my-5">Three to try next</h2>
      <div className="grid gap-4 sm:grid-cols-3">{picks.data.recommendations.map((r,i)=><article key={r.anime.id}>
      <AnimeCard anime={r.anime} index={i}/><p className="text-sm text-text-muted mt-2">{r.reason}</p></article>)}</div>
      {picks.data.recommendations.length===0 && <p>These favorites have too little catalog information for a match. Try another favorite.</p>}
      <Link className="inline-block mt-4 text-amber underline" to="/auth">Sign in to keep these favorites</Link></>}
  </section>;
}
