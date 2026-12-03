import { useQuery } from "@tanstack/react-query";
import { useAuth } from "@/stores/auth";
import { api } from "@/lib/api";

export function useScheduleWeek(
  week: string,
  lang: "sub" | "dub" | "both" = "both",
  mine = false,
) {
  const userId = useAuth((state) => state.user?.id);
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
  return useQuery({
    queryKey: ["schedule-week", week, lang, mine, tz,userId],
    queryFn: () => api.getScheduleWeek(week, lang, mine, tz),
    staleTime: 60_000,
    enabled: (!mine || !!userId) && Boolean(week),
  });
}
