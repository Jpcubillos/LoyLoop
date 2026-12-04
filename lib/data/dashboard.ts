import { usesDjango, dashboardBusiness as backendBusiness, backendRequest } from "@/lib/backend/server";
import { supabase } from "@/lib/supabase/client";
import {
  campaigns as fallbackCampaigns,
  rewards as fallbackRewards,
  missions as fallbackMissions
} from "@/lib/dashboard-data";

const db = supabase as any;

export type DashboardReward = {
  id: string;
  businessId?: string;
  name: string;
  type: string;
  typeValue: string;
  claimAction?: string | null;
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
  if (usesDjango) {
    const business = await backendBusiness();
    return backendRequest<BusinessProfile>(`/businesses/${business.id}/`, "GET");
  }

  const { data, error } = await db.from("businesses").select("*")
    .eq("slug", "cafe-central").maybeSingle();
  return error ? null : data;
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
  const selected = usesDjango ? await backendBusiness().catch(() => null) : null;
  if (!selected) return { mfaRequired: false };
  try {
    const res = await backendRequest<{ mfaRequired?: boolean }>(`/businesses/${selected.id}/security/`, "GET");
    return { mfaRequired: Boolean(res?.mfaRequired) };
  } catch {
    return { mfaRequired: false };
  }
}

export async function getBusinessAwardRules(): Promise<BusinessAwardRuleSettings> {
  const selected = usesDjango ? await backendBusiness().catch(() => null) : null;
  if (!selected) {
    return {
      pointsPerPurchase: 10,
      stampsPerPurchase: 1,
      stampsEnabled: true,
      minPurchaseCents: 0,
      version: 1,
    };
  }
  try {
    return await backendRequest<BusinessAwardRuleSettings>(`/businesses/${selected.id}/award-rules/`, "GET");
  } catch {
    return {
      pointsPerPurchase: 10,
      stampsPerPurchase: 1,
      stampsEnabled: true,
      minPurchaseCents: 0,
      version: 1,
    };
  }
}

function getFallbackCampaigns(): DashboardCampaign[] {
  return fallbackCampaigns.map((campaign) => ({
    id: campaign.name,
    name: campaign.name,
    type: "Campana",
    typeValue: "discount_redeem",
    description: "Campana demo lista para validar con QR.",
    audience: "Activo",
    audienceSegment: "active",
    schedule: "Tiempo indefinido",
    durationType: "indefinite",
    startsAtInput: "",
    endsAtInput: "",
    discountPercent: 15,
    rewardPoints: 0,
    status: campaign.status,
    tone: campaign.tone === "green" || campaign.tone === "blue" ? campaign.tone : "slate",
    reach: String(campaign.reach),
    redemptions: String(campaign.redemptions)
  }));
}

function getFallbackRewards(): DashboardReward[] {
  return fallbackRewards.map((reward) => ({
    id: reward.name,
    name: reward.name,
    type: reward.type,
    typeValue: reward.type.toLowerCase().includes("descuento")
      ? "discount"
      : reward.type.toLowerCase().includes("credito")
        ? "credit"
        : reward.type.toLowerCase().includes("puntos")
          ? "points"
          : "product",
    description: reward.requirement,
    requirement: reward.requirement,
    audience: "Activo",
    audienceSegment: "active",
    pointsRequired: reward.requirement.includes("200") ? 200 : 0,
    creditAmountCents: reward.name.includes("$5.000") ? 500000 : 0,
    redeemed: reward.redeemed,
    active: reward.active
  }));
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

async function getCafeCentralForOffers() {
  const selected = usesDjango ? await backendBusiness() : null;
  const { data, error } = await db
    .from("businesses")
    .select("*")
    .eq(selected ? "id" : "slug", selected?.id ?? "cafe-central")
    .maybeSingle();

  if (error) throw error;
  if (!data) throw new Error("No se encontró Café Central en Supabase.");
  return data;
}

export async function getDashboardRewards(): Promise<DashboardReward[]> {
  if (usesDjango) {
    const business = await backendBusiness();
    const data = await backendRequest<any[]>(`/businesses/${business.id}/rewards/`, "GET");
    return (data ?? []).map((reward: any) => ({
      id: reward.id,
      businessId: business.id,
      name: reward.name,
      type: reward.type === "product" ? "Producto gratis" : reward.type === "discount" ? "Descuento" : reward.type === "credit" ? "Credito" : "Puntos",
      typeValue: reward.type,
      claimAction: reward.claim_action ?? null,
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

  const business = await getCafeCentralForOffers();
  if (!business) return [];

  const { data, error } = await db
    .from("rewards")
    .select("*")
    .eq("business_id", business.id)
    .order("created_at", { ascending: false });

  if (error) throw error;
  if (!data?.length) return [];

  return data.map((reward: any) => ({
    id: reward.id,
    businessId: business.id,
    name: reward.name,
    type: reward.type === "product" ? "Producto gratis" : reward.type === "discount" ? "Descuento" : reward.type === "credit" ? "Credito" : "Puntos",
    typeValue: reward.type,
    description: reward.description ?? "Beneficio disponible en este comercio.",
    requirement: reward.points_required ? `${reward.points_required} puntos` : reward.description ?? "Sin condicion",
    audience: getSegmentLabel(reward.audience_segment),
    audienceSegment: reward.audience_segment ?? "active",
    pointsRequired: reward.points_required ?? 0,
    creditAmountCents: reward.credit_amount_cents ?? 0,
    redemptionLimit: reward.redemption_limit ?? null,
    redemptionsCount: 0,
    remainingQuota: reward.redemption_limit ?? null,
    startsAtInput: toDateTimeInput(reward.starts_at),
    endsAtInput: toDateTimeInput(reward.ends_at),
    redeemed: 0,
    active: reward.active
  }));
}

export async function getDashboardMissions(): Promise<DashboardMission[]> {
  if (usesDjango) {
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

  const business = await getCafeCentralForOffers();
  if (!business) return [];

  const { data, error } = await db
    .from("missions")
    .select("*")
    .eq("business_id", business.id)
    .order("created_at", { ascending: false });

  if (error) throw error;
  if (!data?.length) return [];

  return data.map((mission: any) => ({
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
    reward: `+${mission.reward_points} puntos`,
    rewardPoints: mission.reward_points ?? 0,
    active: mission.active
  }));
}

export async function getDashboardCampaigns(): Promise<DashboardCampaign[]> {
  if (usesDjango) {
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

  const business = await getCafeCentralForOffers();
  if (!business) return [];

  const { data, error } = await db
    .from("campaigns")
    .select("*")
    .eq("business_id", business.id)
    .order("created_at", { ascending: false });

  if (error) throw error;
  if (!data?.length) return [];

  const campaignIds = data.map((campaign: any) => campaign.id);
  const { data: redemptions, error: redemptionsError } = await db
    .from("campaign_redemptions")
    .select("campaign_id")
    .in("campaign_id", campaignIds);
  if (redemptionsError) throw redemptionsError;

  return data.map((campaign: any) => {
    const redemptionCount = redemptions?.filter((item: any) => item.campaign_id === campaign.id).length ?? 0;
    const isPoints = campaign.type === "points_boost";

    return {
      id: campaign.id,
      businessId: business.id,
      name: campaign.name,
      type: isPoints ? "Puntos" : "Descuento",
      typeValue: campaign.type,
      description: campaign.description ?? "Campana activa",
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
      remainingQuota: campaign.redemption_limit != null ? Math.max(0, campaign.redemption_limit - redemptionCount) : null,
      status: campaign.status === "active" ? "Activa" : campaign.status === "scheduled" ? "Programada" : "Finalizada",
      statusValue: campaign.status ?? "active",
      active: Boolean(campaign.active ?? true),
      tone: campaign.status === "active" ? "green" : campaign.status === "scheduled" ? "blue" : "slate",
      reach: "Demo",
      redemptions: String(redemptionCount)
    };
  });
}
