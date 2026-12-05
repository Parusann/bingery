import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "@/lib/api";
import { useAuth } from "@/stores/auth";

function useContribution() {
  const id = useAuth(s => s.user?.id);
  return useQuery({queryKey:["guide-contribution", id], queryFn:api.getConsent, enabled:!!id, staleTime:300000});
}

export function ContributionChoice() {
  const id = useAuth(s => s.user?.id);
  const choice = useContribution();
  const qc = useQueryClient();
  const save = useMutation({mutationFn:api.setConsent, onSuccess:value => qc.setQueryData(["guide-contribution",id],value)});
  if (!id) return null;
  return <details className="my-5 rounded-xl border border-border bg-surface/60 px-4 py-3">
    <summary className="cursor-pointer text-sm font-medium">Help improve Bingery’s future AI</summary>
    <p className="text-sm text-text-muted mt-3 max-w-prose">If you opt in, Bingery saves new Guide prompts, replies and reply ratings. We link a Guide pick to the reply where you saw it and record when you save it, start it, mark it as already seen or ask for fewer picks like it. We also record actions on For You picks and later watchlist status changes for picks you saw. These examples may later be used to train Bingery’s own model. Leave personal details out of prompts. Turning this off deletes your contributed examples.</p>
    <label className="flex gap-2 items-center py-3"><input type="checkbox" checked={!!choice.data?.enabled} disabled={!choice.data || save.isPending}
      onChange={e => save.mutate(e.target.checked)} /> Contribute my future examples</label>
    {(choice.isError || save.isError) && <p role="alert">Couldn’t load or save your choice. <button onClick={() => void choice.refetch()}>Retry</button></p>}
  </details>;
}

const labels = {save:"Save", seen:"Already seen", less:"Less like this", watching:"Start watching", undo_less:"Undo"};
const notices = {save:"Saved to your list.", seen:"Marked as seen.", less:"You’ll see fewer picks like this.", watching:"Added to Watching.", undo_less:"Preference removed."};
type Action = keyof typeof labels;

export function PickActions({id,surface,responseId}: {id:number;surface:"guide"|"for_you";responseId?:string}) {
  const uid = useAuth(s=>s.user?.id);
  const consent=useContribution();
  const qc=useQueryClient();
  const ref=useRef<HTMLDivElement>(null);
  const [done,setDone]=useState<Action|null>(null);
  const change=useMutation({mutationFn:(action:Action)=>api.pick(id,surface,action,responseId), onSuccess:(_,action)=>{
    setDone(action);
    for (const key of ["watchlist","watchlist-stats","anime-detail","stats-overview","schedule-week"])
      void qc.invalidateQueries({queryKey:[key]});
    void qc.invalidateQueries({queryKey:["recommendations"],refetchType:"none"});
  }});
  useEffect(()=>{
    if (!uid || !consent.data?.enabled || !ref.current || !window.IntersectionObserver) return;
    const observer=new IntersectionObserver(entries=>{
      if (entries.some(e=>e.isIntersecting)) {
        observer.disconnect();
        void api.pick(id,surface,"shown",responseId).catch(()=>undefined);
      }
    });
    observer.observe(ref.current);
    return ()=>observer.disconnect();
  },[uid,consent.data?.enabled,id,surface,responseId]);
  if (!uid) return <Link to="/auth" className="text-sm text-amber underline">Sign in to save</Link>;
  const actions:Action[] = done==="less" ? ["undo_less"] : ["save","watching","seen","less"];
  return <div ref={ref} className="mt-2">
    <div className="flex flex-wrap gap-1">{actions.map(a=><button key={a} type="button" disabled={change.isPending || done===a}
      className="rounded-full border border-border px-3 py-1.5 text-xs hover:border-amber/60 focus-visible:outline-amber"
      onClick={()=>change.mutate(a)}>{labels[a]}</button>)}</div>
    <span role="status" className="text-xs text-text-muted">{change.isError ? "Couldn’t save. Try again." : done ? notices[done] : ""}</span>
  </div>;
}
