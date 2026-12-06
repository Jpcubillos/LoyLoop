import { dashboardBusiness as backendBusiness, backendRequest } from "@/lib/backend/server";

export type DashboardReward = {
  id: string;
  businessId?: string;
  name: string;
  type: string;
  typeValue: string;
  claimAction?: string | null;
  minimumTier?: string;
  minimumStamps?: number;
  locationScope?: string[];
  offerVersion?: number;
  description: string;
  requirement: string;
  audience: string;
  audienceSegment: string;
  pointsRequired: number;
  creditAmountCents: number;
  redemptionLimit?: number | null;
  redemptionsCount?: number;
  remainingQuota?: number | null;
  startsAtInput?: string;
  endsAtInput?: string;
  redeemed: number;
  active: boolean;
};

export type DashboardMission = {
  id: string;
  name: string;
  category: string;
  categoryValue: string;
  description: string;
  audience: string;
  audienceSegment: string;
  schedule: string;
  durationType: string;
  startsAtInput: string;
  endsAtInput: string;
  progress: number;
  goal: number;
  ruleVersion?: number;
  redemptionLimit?: number | null;
  reward: string;
  rewardPoints: number;
  active: boolean;
};

export type DashboardCampaign = {
  id: string;
  businessId?: string;
  name: string;
  type: string;
  typeValue: string;
  claimAction?: string | null;
  minimumTier?: string;
  minimumStamps?: number;
  locationScope?: string[];
  offerVersion?: number;
  description: string;
  audience: string;
  audienceSegment: string;
  schedule: string;
  durationType: string;
  startsAtInput: string;
  endsAtInput: string;
  discountPercent: number;
  rewardPoints: number;
  redemptionLimit?: number | null;
  redemptionsCount?: number;
  remainingQuota?: number | null;
  status: string;
  statusValue?: string;
  active?: boolean;
  tone: "green" | "blue" | "slate";
  reach: string;
  redemptions: string;
};

export type BusinessSettings = {
  vipPurchaseThreshold: number;
  atRiskDays: number;
  inactiveDays: number;
};

export type BusinessAwardRuleSettings = {
  pointsPerPurchase: number;
  stampsPerPurchase: number;
  stampsEnabled: boolean;
  minPurchaseCents: number;
  version: number;
  effectiveFrom?: string;
};

export type OpeningHoursMap = Record<string, { closed?: boolean; ranges?: { open: string; close: string }[] }>;

export type BusinessLocationItem = {
  id: string;
  name: string;
  address: string;
  city: string;
  latitude?: number | null;
  longitude?: number | null;
  opening_hours?: OpeningHoursMap;
  timezone?: string;
  is_primary?: boolean;
  active: boolean;
  maps_url?: string | null;
  updated_at?: string | null;
};

type BusinessProfile = {
  id: string;
  name: string;
  category: string;
  address: string | null;
  city: string | null;
  description: string | null;
  logo_url?: string | null;
  is_published?: boolean;
  timezone?: string;
  opening_hours?: OpeningHoursMap;
  maps_url?: string | null;
  available_categories?: string[];
  status?: string;
  locations?: BusinessLocationItem[];
  vip_purchase_threshold?: number;
  at_risk_days?: number;
  inactive_days?: number;
};

export async function getCafeCentral(): Promise<BusinessProfile | null> {
  const business = await backendBusiness();
  return backendRequest<BusinessProfile>(`/businesses/${business.id}/`, "GET");
}

export async function getBusinessSettings(): Promise<BusinessSettings> {
  const business = await getCafeCentral();

  return {
    vipPurchaseThreshold: business?.vip_purchase_threshold ?? 30,
    atRiskDays: business?.at_risk_days ?? 90,
    inactiveDays: business?.inactive_days ?? 180
  };
}

export async function getBusinessSecurityPolicy(): Promise<{ mfaRequired: boolean }> {
  const business = await backendBusiness();
  return backendRequest<{ mfaRequired: boolean }>(`/businesses/${business.id}/security/`);
}

export async function getBusinessAwardRules(): Promise<BusinessAwardRuleSettings> {
  const business = await backendBusiness();
  return backendRequest<BusinessAwardRuleSettings>(`/businesses/${business.id}/award-rules/`);
}

function getSegmentLabel(segment?: string) {
  const labels: Record<string, string> = {
    inactive: "Inactivo",
    at_risk: "En riesgo",
    active: "Activo",
    vip: "VIP"
  };

  return labels[segment ?? "active"] ?? "Activo";
}

function getScheduleLabel(durationType?: string, startsAt?: string | null, endsAt?: string | null) {
  if (durationType === "one_hour") return "1 hora";
  if (durationType === "custom") {
    const start = startsAt ? new Date(startsAt).toLocaleString("es-CO", { dateStyle: "short", timeStyle: "short" }) : "ahora";
    const end = endsAt ? new Date(endsAt).toLocaleString("es-CO", { dateStyle: "short", timeStyle: "short" }) : "sin cierre";
    return `${start} - ${end}`;
  }

  return "Tiempo indefinido";
}

function toDateTimeInput(value?: string | null) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toISOString().slice(0, 16);
}

export async function getDashboardRewards(): Promise<DashboardReward[]> {
  const business = await backendBusiness();
  const data = await backendRequest<any[]>(`/businesses/${business.id}/rewards/`, "GET");
  return (data ?? []).map((reward: any) => ({
    id: reward.id,
    businessId: business.id,
    name: reward.name,
    type: reward.type === "product" ? "Producto gratis" : reward.type === "discount" ? "Descuento" : reward.type === "credit" ? "Credito" : "Puntos",
    typeValue: reward.type,
    claimAction: reward.claim_action ?? null,
    minimumTier: reward.minimum_tier, minimumStamps: reward.minimum_stamps, locationScope: reward.location_scope, offerVersion: reward.offer_version,
    description: reward.description ?? "Beneficio disponible en este comercio.",
    requirement: reward.points_required ? `${reward.points_required} puntos acumulados (no se gastan)` : reward.description ?? "Disponible para miembros",
    audience: getSegmentLabel(reward.audience_segment),
    audienceSegment: reward.audience_segment ?? "active",
    pointsRequired: reward.points_required ?? 0,
    creditAmountCents: reward.credit_amount_cents ?? 0,
    redemptionLimit: reward.redemption_limit ?? null,
    redemptionsCount: reward.redemptions_count ?? 0,
    remainingQuota: reward.remaining_quota ?? null,
    startsAtInput: toDateTimeInput(reward.starts_at),
    endsAtInput: toDateTimeInput(reward.ends_at),
    redeemed: reward.redemptions_count ?? 0,
    active: Boolean(reward.active),
  }));
}

export async function getDashboardMissions(): Promise<DashboardMission[]> {
  const business = await backendBusiness();
  const data = await backendRequest<any[]>(`/businesses/${business.id}/missions/`, "GET");
  return (data ?? []).map((mission: any) => ({
    id: mission.id,
    name: mission.name,
    category: mission.category,
    categoryValue: mission.category,
    description: mission.description ?? "Sin descripcion",
    audience: getSegmentLabel(mission.audience_segment),
    audienceSegment: mission.audience_segment ?? "active",
    schedule: getScheduleLabel(mission.duration_type, mission.starts_at, mission.ends_at),
    durationType: mission.duration_type ?? "indefinite",
    startsAtInput: toDateTimeInput(mission.starts_at),
    endsAtInput: toDateTimeInput(mission.ends_at),
    progress: 0,
    goal: mission.goal ?? 1,
    ruleVersion: mission.rule_version ?? 1,
    redemptionLimit: mission.redemption_limit ?? null,
    reward: `+${mission.reward_points ?? 0} puntos`,
    rewardPoints: mission.reward_points ?? 0,
    active: Boolean(mission.active),
  }));
}

export async function getDashboardCampaigns(): Promise<DashboardCampaign[]> {
  const business = await backendBusiness();
  const data = await backendRequest<any[]>(`/businesses/${business.id}/campaigns/`, "GET");
  return (data ?? []).map((campaign: any) => {
    const redemptionCount = campaign.redemptions_count ?? 0;
    const isPoints = campaign.type === "points_boost";
    const isActive = Boolean(campaign.active);
    return {
      id: campaign.id,
      businessId: business.id,
      name: campaign.name,
      type: isPoints ? "Puntos" : "Descuento",
      typeValue: campaign.type,
      claimAction: campaign.claim_action ?? campaign.type,
      minimumTier: campaign.minimum_tier, minimumStamps: campaign.minimum_stamps, locationScope: campaign.location_scope, offerVersion: campaign.offer_version,
      description: campaign.description ?? "Campana comercial",
      audience: getSegmentLabel(campaign.audience_segment),
      audienceSegment: campaign.audience_segment ?? "active",
      schedule: getScheduleLabel(campaign.duration_type, campaign.starts_at, campaign.ends_at),
      durationType: campaign.duration_type ?? "indefinite",
      startsAtInput: toDateTimeInput(campaign.starts_at),
      endsAtInput: toDateTimeInput(campaign.ends_at),
      discountPercent: campaign.discount_percent ?? 0,
      rewardPoints: campaign.reward_points ?? 0,
      redemptionLimit: campaign.redemption_limit ?? null,
      redemptionsCount: redemptionCount,
      remainingQuota: campaign.remaining_quota ?? null,
      status: !isActive ? "Pausada" : campaign.status === "active" ? "Activa" : campaign.status === "scheduled" ? "Programada" : "Finalizada",
      statusValue: campaign.status ?? "active",
      active: isActive,
      tone: !isActive ? "slate" : campaign.status === "active" ? "green" : campaign.status === "scheduled" ? "blue" : "slate",
      reach: "-",
      redemptions: String(redemptionCount),
    };
  });
}
