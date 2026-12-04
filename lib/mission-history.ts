type MissionHistoryRow = {
  mission_id: string;
  business_id: string;
  business_name: string;
  business_slug: string;
  name: string;
  goal: number;
  progress: number;
  status: "pending" | "completed" | "expired";
  reward_awarded: boolean;
};

export function missionHistoryOffers<T extends { id: string }>(active: T[], history: MissionHistoryRow[] = []) {
  const startedIds = new Set(history.map((entry) => entry.mission_id));
  return [
    ...history.map((entry) => {
      const status = entry.status === "completed" ? "Completada" : entry.status === "expired" ? "Vencida" : "En curso";
      return {
        id: entry.mission_id,
        business_id: entry.business_id,
        business_name: entry.business_name,
        business_slug: entry.business_slug,
        name: entry.name,
        condition: `${entry.progress} / ${entry.goal} · ${status}${entry.reward_awarded ? " · Premio registrado" : ""}`,
        eligible: false,
      };
    }),
    ...active.filter((entry) => !startedIds.has(entry.id)),
  ];
}
