import { BackendError, usesDjango, pageRequest as backendRequest } from "@/lib/backend/server";
import { supabase } from "@/lib/supabase/client";

const db = supabase as any;

export type CafeCentralCustomerState = {
  points: number;
  creditCents: number;
  tier: string;
  currentStamps: number;
  requiredStamps: number;
  availableCampaigns: Array<{
    id: string;
    name: string;
    type: "discount_redeem" | "points_boost";
    description: string;
    discountPercent: number | null;
    rewardPoints: number;
  }>;
  availableRewards: Array<{
    id: string;
    name: string;
    type: "discount" | "points" | "credit" | "product";
    description: string;
    pointsRequired: number | null;
    creditAmountCents: number | null;
  }>;
  availableMissions: Array<{
    id: string;
    name: string;
    category: "frequency" | "referral" | "offpeak" | "minipay" | "review";
    description: string;
    goal: number;
    progress: number;
    rewardPoints: number;
  }>;
  history: Array<[string, string, string]>;
};

function formatEventValue(points: number, creditCents: number) {
  if (creditCents > 0) return `$${Math.round(creditCents / 100).toLocaleString("es-CO")}`;
  if (points > 0) return `+${points} pts`;
  if (points < 0) return `${points} pts`;
  return "";
}

function getDaysSince(dateValue?: string | null) {
  if (!dateValue) return Number.POSITIVE_INFINITY;
  const date = new Date(dateValue);
  if (Number.isNaN(date.getTime())) return Number.POSITIVE_INFINITY;
  return Math.floor((Date.now() - date.getTime()) / (1000 * 60 * 60 * 24));
}

function deriveCustomerSegment({
  purchaseCount,
  lastVisitAt,
  vipPurchaseThreshold,
  atRiskDays,
  inactiveDays
}: {
  purchaseCount: number;
  lastVisitAt?: string | null;
  vipPurchaseThreshold: number;
  atRiskDays: number;
  inactiveDays: number;
}) {
  const daysSinceLastVisit = getDaysSince(lastVisitAt);

  if (daysSinceLastVisit >= inactiveDays) return "inactive";
  if (daysSinceLastVisit >= atRiskDays) return "at_risk";
  if (purchaseCount >= vipPurchaseThreshold) return "vip";
  return "active";
}

export async function getCafeCentralCustomerState(): Promise<CafeCentralCustomerState> {
  const fallback: CafeCentralCustomerState = {
    points: 120,
    creditCents: 500000,
    tier: "Cliente frecuente",
    currentStamps: 6,
    requiredStamps: 10,
    availableCampaigns: [
      {
        id: "demo-discount",
        name: "15% de descuento",
        type: "discount_redeem",
        description: "Disponible en tu proxima visita",
        discountPercent: 15,
        rewardPoints: 0
      },
      {
        id: "demo-points",
        name: "Puntos dobles",
        type: "points_boost",
        description: "Hoy de 3 p.m. a 5 p.m.",
        discountPercent: null,
        rewardPoints: 20
      }
    ],
    availableRewards: [
      {
        id: "demo-reward-stamps",
        name: "Cafe gratis con 10 sellos",
        type: "product",
        description: "Completa 10 compras registradas y reclama un cafe gratis.",
        pointsRequired: null,
        creditAmountCents: null
      },
      {
        id: "demo-reward-discount",
        name: "15% de descuento",
        type: "discount",
        description: "Disponible en tu proxima visita.",
        pointsRequired: 200,
        creditAmountCents: null
      }
    ],
    availableMissions: [
      {
        id: "demo-frequency",
        name: "Compra 2 veces esta semana",
        category: "frequency",
        description: "1/2 completado",
        goal: 2,
        progress: 50,
        rewardPoints: 50
      },
      {
        id: "demo-minipay",
        name: "Paga con MiniPay",
        category: "minipay",
        description: "0/1 completado",
        goal: 1,
        progress: 0,
        rewardPoints: 30
      }
    ],
    history: [
      ["Hoy", "Te uniste al club", "+20 pts"],
      ["Hoy", "Credito de bienvenida", "$5.000"],
      ["Ayer", "Compra registrada", "+15 pts"]
    ]
  };

  if (usesDjango) {
    try {
      const data = await backendRequest<any>("/discovery/cafe-central/", "GET");
      if (data) {
        const stamps = data.stamps;
        const membership = data.membership;
        return {
          points: membership?.points_balance ?? 0,
          creditCents: membership?.credit_balance_cents ?? 0,
          tier: membership?.tier ?? "Sin membresia",
          currentStamps: stamps?.current_stamps ?? 0,
          requiredStamps: stamps?.required_stamps ?? 10,
          availableCampaigns: (data.campaigns ?? []).map((c: any) => ({
            id: c.id,
            name: c.name,
            type: c.type,
            description: c.description ?? "",
            discountPercent: c.discount_percent,
            rewardPoints: c.reward_points ?? 0
          })),
          availableRewards: (data.rewards ?? []).map((r: any) => ({
            id: r.id,
            name: r.name,
            type: r.type,
            description: r.description ?? "",
            pointsRequired: r.points_required,
            creditAmountCents: r.credit_amount_cents
          })),
          availableMissions: (data.missions ?? []).map((m: any) => ({
            id: m.id,
            name: m.name,
            category: m.category,
            description: m.description ?? "",
            goal: m.goal ?? 1,
            progress: (data.progress ?? []).find((p: any) => p.mission_id === m.id)?.progress ?? 0,
            rewardPoints: m.reward_points ?? 0
          })),
          history: (data.activity ?? []).map((ev: any) => [
            "Reciente",
            ev.metadata?.label ?? ev.event_type,
            formatEventValue(ev.points_delta ?? 0, ev.credit_delta_cents ?? 0)
          ])
        };
      }
    } catch {
      // Fallback if not authenticated or offline
    }
  }

  const identity = usesDjango ? await backendRequest<{customer_id:string}>("/customer-identity/","POST",{}).catch(() => null) : null;

  const { data: business, error: businessError } = await db
    .from("businesses")
    .select("id, vip_purchase_threshold, at_risk_days, inactive_days")
    .eq("slug", "cafe-central")
    .maybeSingle();

  if (usesDjango && businessError) throw new Error("No pudimos cargar el comercio.");
  if (businessError || !business) return fallback;

  const { data: customer, error: customerError } = await db
    .from("customer_profiles")
    .select("id")
    .eq(identity ? "id" : "email", identity?.customer_id ?? "juan@loyloop.app")
    .maybeSingle();

  if (usesDjango && customerError) throw new Error("No pudimos cargar tu perfil.");
  if (customerError || !customer) return fallback;

  const { data: membership } = await db
    .from("business_memberships")
    .select("points_balance, credit_balance_cents, tier")
    .eq("business_id", business.id)
    .eq("customer_id", customer.id)
    .maybeSingle();

  const { data: stampCard } = await db
    .from("stamp_cards")
    .select("current_stamps, required_stamps")
    .eq("business_id", business.id)
    .eq("customer_id", customer.id)
    .eq("reward_name", "Cafe gratis con 10 sellos")
    .maybeSingle();

  const { data: events } = await db
    .from("loyalty_events")
    .select("event_type, points_delta, credit_delta_cents, metadata, created_at")
    .eq("business_id", business.id)
    .eq("customer_id", customer.id)
    .order("created_at", { ascending: false })
    .limit(3);

  const { data: behaviorEvents } = await db
    .from("loyalty_events")
    .select("event_type, created_at")
    .eq("business_id", business.id)
    .eq("customer_id", customer.id)
    .in("event_type", ["purchase", "stamp", "minipay_payment"])
    .order("created_at", { ascending: false });

  const purchaseCount = behaviorEvents?.length ?? 0;
  const lastVisitAt = behaviorEvents?.[0]?.created_at ?? null;
  const customerSegment = deriveCustomerSegment({
    purchaseCount,
    lastVisitAt,
    vipPurchaseThreshold: business.vip_purchase_threshold ?? 30,
    atRiskDays: business.at_risk_days ?? 90,
    inactiveDays: business.inactive_days ?? 180
  });
  const now = Date.now();

  const { data: campaigns, error: campaignsError } = await db
    .from("campaigns")
    .select("id, name, type, description, discount_percent, reward_points, audience_segment, duration_type, starts_at, ends_at")
    .eq("business_id", business.id)
    .eq("active", true)
    .in("status", ["active", "scheduled"])
    .order("created_at", { ascending: false });

  const campaignIds = campaigns?.map((campaign: any) => campaign.id) ?? [];
  const { data: redemptions } = campaignIds.length
    ? await db
        .from("campaign_redemptions")
        .select("campaign_id")
        .eq("customer_id", customer.id)
        .in("campaign_id", campaignIds)
    : { data: [] };

  const redeemedCampaignIds = new Set(redemptions?.map((item: any) => item.campaign_id) ?? []);
  if (usesDjango && campaignsError) throw new Error("No pudimos cargar las ofertas.");
  const availableCampaigns = campaignsError
    ? fallback.availableCampaigns
    : (campaigns ?? [])
        .filter((campaign: any) => campaign.audience_segment === customerSegment)
        .filter((campaign: any) => {
          if (campaign.duration_type === "indefinite") return true;
          const startsAt = campaign.starts_at ? new Date(campaign.starts_at).getTime() : 0;
          const endsAt = campaign.ends_at ? new Date(campaign.ends_at).getTime() : Number.POSITIVE_INFINITY;
          return startsAt <= now && endsAt >= now;
        })
        .filter((campaign: any) => !redeemedCampaignIds.has(campaign.id))
        .map((campaign: any) => ({
          id: campaign.id,
          name: campaign.name,
          type: campaign.type,
          description: campaign.description ?? "Campana disponible",
          discountPercent: campaign.discount_percent,
          rewardPoints: campaign.reward_points ?? 0
        }));

  const { data: missions, error: missionsError } = await db
    .from("missions")
    .select("id, name, category, description, goal, reward_points, audience_segment, duration_type, starts_at, ends_at")
    .eq("business_id", business.id)
    .eq("active", true)
    .order("created_at", { ascending: false });

  if (usesDjango && missionsError) throw new Error("No pudimos cargar las ofertas.");
  const availableMissions = missionsError
    ? fallback.availableMissions
    : (missions ?? [])
        .filter((mission: any) => mission.audience_segment === customerSegment)
        .filter((mission: any) => {
          if (mission.duration_type === "indefinite") return true;
          const startsAt = mission.starts_at ? new Date(mission.starts_at).getTime() : 0;
          const endsAt = mission.ends_at ? new Date(mission.ends_at).getTime() : Number.POSITIVE_INFINITY;
          return startsAt <= now && endsAt >= now;
        })
        .map((mission: any) => {
          const goal = mission.goal ?? 1;
          const progress = mission.category === "frequency" ? Math.min(50, 100 / goal) : 0;

          return {
            id: mission.id,
            name: mission.name,
            category: mission.category,
            description: progress > 0 ? `1/${goal} completado` : `0/${goal} completado`,
            goal,
            progress,
            rewardPoints: mission.reward_points ?? 0
          };
        });

  const { data: rewards, error: rewardsError } = await db
    .from("rewards")
    .select("id, name, type, description, points_required, credit_amount_cents, audience_segment")
    .eq("business_id", business.id)
    .eq("active", true)
    .order("created_at", { ascending: false });

  if (usesDjango && rewardsError) throw new Error("No pudimos cargar las ofertas.");
  const availableRewards = rewardsError
    ? fallback.availableRewards
    : (rewards ?? [])
        .filter((reward: any) => (reward.audience_segment ?? "active") === customerSegment)
        .map((reward: any) => ({
          id: reward.id,
          name: reward.name,
          type: reward.type,
          description: reward.description ?? "Beneficio disponible en este comercio.",
          pointsRequired: reward.points_required,
          creditAmountCents: reward.credit_amount_cents
        }));

  return {
    points: membership?.points_balance ?? fallback.points,
    creditCents: membership?.credit_balance_cents ?? fallback.creditCents,
    tier: membership?.tier ?? fallback.tier,
    currentStamps: stampCard?.current_stamps ?? fallback.currentStamps,
    requiredStamps: stampCard?.required_stamps ?? fallback.requiredStamps,
    availableCampaigns,
    availableRewards,
    availableMissions,
    history: events?.length
      ? events.map((event: any) => [
          "Reciente",
          event.metadata?.label ?? event.event_type,
          formatEventValue(event.points_delta, event.credit_delta_cents)
        ])
      : fallback.history
  };
}

export type ExploreBusiness = {
  id: string;
  slug: string;
  name: string;
  category: string;
  description: string;
  address: string;
  city?: string;
  logoUrl?: string;
  isAvailable: boolean;
  isMember: boolean;
  points: number;
  tier: string;
  benefit?: string;
  distance?: string;
};

export type ExploreCatalogResult = {
  items: ExploreBusiness[];
  categories: string[];
  pagination: {
    page: number;
    pageSize: number;
    total: number;
    totalPages: number;
    hasNext: boolean;
    hasPrev: boolean;
  };
};

export async function getExploreCatalog(params?: {
  search?: string;
  category?: string;
  tab?: "all" | "memberships";
  page?: number;
  pageSize?: number;
}): Promise<ExploreCatalogResult> {
  const search = params?.search?.trim() ?? "";
  const category = params?.category?.trim() ?? "";
  const tab = params?.tab ?? "all";
  const page = params?.page ?? 1;
  const pageSize = params?.pageSize ?? 10;

  if (usesDjango) {
    try {
      const queryParts: string[] = [];
      if (search) queryParts.push(`search=${encodeURIComponent(search)}`);
      if (category && category !== "Todos") queryParts.push(`category=${encodeURIComponent(category)}`);
      if (tab === "memberships") queryParts.push("membership=member");
      queryParts.push(`page=${page}`);
      queryParts.push(`page_size=${pageSize}`);
      const qs = queryParts.length ? `?${queryParts.join("&")}` : "";

      const data = await backendRequest<any>(`/discovery/${qs}`);
      const catalog = data.catalog ?? [];
      const rewards = data.rewards ?? [];
      const campaigns = data.campaigns ?? [];

      const items: ExploreBusiness[] = catalog.map((b: any) => {
        const reward = rewards.find((r: any) => r.business_id === b.id);
        const campaign = campaigns.find((c: any) => c.business_id === b.id);
        const benefit = campaign?.name || reward?.name || (b.is_member ? `${b.points_balance} pts acumulados` : "Únete al comercio");

        return {
          id: b.id,
          slug: b.slug,
          name: b.name,
          category: b.category,
          description: b.description || "",
          address: b.address || "",
          city: b.city || "",
          logoUrl: b.logo_url,
          isAvailable: b.is_available ?? true,
          isMember: Boolean(b.is_member),
          points: b.points_balance ?? 0,
          tier: b.tier || "Miembro",
          benefit,
          distance: "Cerca de ti"
        };
      });

      const rawCategories = Array.isArray(data.available_categories) && data.available_categories.length > 0
        ? data.available_categories
        : catalog.map((c: any) => c.category);
      const categories = ["Todos", ...Array.from(new Set(rawCategories.filter(Boolean))) as string[]];

      return {
        items,
        categories,
        pagination: data.pagination ?? {
          page,
          pageSize,
          total: items.length,
          totalPages: 1,
          hasNext: false,
          hasPrev: false,
        }
      };
    } catch {
      // return fallback
    }
  }

  return {
    items: [
      {
        id: "demo-cafe",
        slug: "cafe-central",
        name: "Cafe Central",
        category: "Cafeteria",
        description: "Café de especialidad, postres y recompensas para clientes frecuentes.",
        address: "Cra. 7 #45-12, Bogotá",
        isAvailable: true,
        isMember: true,
        points: 120,
        tier: "Frecuente",
        benefit: "$5.000 credito",
        distance: "350 m"
      }
    ],
    categories: ["Todos", "Cafeteria"],
    pagination: {
      page: 1,
      pageSize,
      total: 1,
      totalPages: 1,
      hasNext: false,
      hasPrev: false,
    }
  };
}

export type CommerceProfile = {
  business: {
    id: string;
    slug: string;
    name: string;
    category: string;
    description: string;
    address: string;
    city?: string;
    logoUrl?: string;
    openingHours?: Record<string, { closed?: boolean; ranges?: { open: string; close: string }[] }>;
    timezone?: string;
    mapsUrl?: string | null;
    isAvailable: boolean;
    isMember: boolean;
    points: number;
    tier: string;
    sedes: Array<{
      id: string;
      name: string;
      address: string;
      city?: string;
      latitude?: number | null;
      longitude?: number | null;
      openingHours?: Record<string, { closed?: boolean; ranges?: { open: string; close: string }[] }>;
      timezone?: string;
      isPrimary?: boolean;
      mapsUrl?: string | null;
    }>;
  };
  membership: {
    id: string;
    points: number;
    tier: string;
    joinedAt?: string;
  } | null;
  stamps: {
    currentStamps: number;
    requiredStamps: number;
    rewardName: string;
    eligible: boolean;
    condition?: string;
  } | null;
  rewards: Array<{
    id: string;
    name: string;
    type: string;
    description: string;
    pointsRequired: number;
    eligible: boolean;
    condition: string;
    remainingQuota?: number | null;
  }>;
  campaigns: Array<{
    id: string;
    name: string;
    type: string;
    description: string;
    discountPercent?: number | null;
    rewardPoints?: number;
    eligible: boolean;
    condition: string;
    remainingQuota?: number | null;
    alreadyRedeemed?: boolean;
    endsAt?: string | null;
  }>;
  missions: Array<{
    id: string;
    name: string;
    category: string;
    description: string;
    goal: number;
    rewardPoints: number;
    eligible: boolean;
    condition: string;
  }>;
  missionHistory?: Array<{ mission_id: string; name: string; goal: number; progress: number;
    status: "pending" | "completed" | "expired"; reward_awarded: boolean }>;
  basicMissions?: Array<{
    id: string;
    name: string;
    templateCode: string;
    description: string;
    goal: number;
    progress: number;
    status: "pending" | "completed";
    rewardPoints: number;
    completedAt?: string | null;
    hasCompletion?: boolean;
    onlyConfirmedActivities: boolean;
  }>;
  history: Array<[string, string, string]>;
};

export async function getCommerceProfile(slug: string, phase?: string): Promise<CommerceProfile | null> {
  if (usesDjango) {
    try {
      const qs = phase ? `?phase=${encodeURIComponent(phase)}` : "";
      const data = await backendRequest<any>(`/discovery/${slug}/${qs}`);
      const b = data.business || {};
      const m = data.membership;
      const s = data.stamps;

      return {
        business: {
          id: b.id || "biz-unknown",
          slug: b.slug || slug,
          name: b.name || "Comercio",
          category: b.category || "General",
          description: b.description || "",
          address: b.address || "",
          city: b.city || "",
          logoUrl: b.logo_url,
          openingHours: b.opening_hours || {},
          timezone: b.timezone || "America/Bogota",
          mapsUrl: b.maps_url || null,
          isAvailable: b.is_available ?? true,
          isMember: Boolean(b.is_member ?? m),
          points: b.points_balance ?? m?.points_balance ?? 0,
          tier: b.tier ?? m?.tier ?? "Miembro",
          sedes: (b.sedes || (b.address ? [{ id: b.id, name: "Sede Principal", address: b.address, city: b.city || "" }] : [])).map((sede: any) => ({
            id: sede.id,
            name: sede.name,
            address: sede.address,
            city: sede.city || "",
            latitude: sede.latitude ?? null,
            longitude: sede.longitude ?? null,
            openingHours: sede.opening_hours || {},
            timezone: sede.timezone || b.timezone || "America/Bogota",
            isPrimary: Boolean(sede.is_primary),
            mapsUrl: sede.maps_url || null,
          })),
        },
        membership: m ? {
          id: m.id,
          points: m.points_balance ?? 0,
          tier: m.tier || "Miembro",
          joinedAt: m.joined_at,
        } : null,
        stamps: s ? {
          currentStamps: s.current_stamps ?? 0,
          requiredStamps: s.required_stamps ?? 10,
          rewardName: s.reward_name || "Recompensa de sellos",
          eligible: Boolean(s.eligible),
          condition: s.condition,
        } : null,
        rewards: (data.rewards || []).map((r: any) => ({
          id: r.id,
          name: r.name,
          type: r.type,
          description: r.description || "",
          pointsRequired: r.points_required || 0,
          eligible: Boolean(r.eligible),
          condition: r.condition || (r.points_required ? `${r.points_required} pts requeridos (permanentes)` : "Para miembros"),
          remainingQuota: r.remaining_quota,
        })),
        campaigns: (data.campaigns || []).map((c: any) => ({
          id: c.id,
          name: c.name,
          type: c.type,
          description: c.description || "",
          discountPercent: c.discount_percent,
          rewardPoints: c.reward_points,
          eligible: Boolean(c.eligible),
          condition: c.condition || "Promoción especial",
          remainingQuota: c.remaining_quota,
          alreadyRedeemed: Boolean(c.already_redeemed),
          endsAt: c.ends_at,
        })),
        missions: (data.missions || []).map((ms: any) => ({
          id: ms.id,
          name: ms.name,
          category: ms.category,
          description: ms.description || "",
          goal: ms.goal || 1,
          rewardPoints: ms.reward_points || 0,
          eligible: Boolean(ms.eligible),
          condition: ms.condition || `Meta: ${ms.goal}`,
        })),
        missionHistory: data.mission_history ?? [],
        basicMissions: (data.basic_missions || []).map((bm: any) => ({
          id: bm.id,
          name: bm.name,
          templateCode: bm.template_code || "confirmed_purchases",
          description: bm.description || "",
          goal: bm.goal || 1,
          progress: bm.progress || 0,
          status: bm.status === "completed" ? "completed" : "pending",
          rewardPoints: bm.reward_points || 0,
          completedAt: bm.completed_at ?? null,
          hasCompletion: Boolean(bm.has_completion),
          onlyConfirmedActivities: bm.only_confirmed_activities !== false,
        })),
        history: (data.activity || []).map((ev: any) => [
          "Reciente",
          ev.metadata?.label || ev.event_type,
          formatEventValue(ev.points_delta || 0, ev.credit_delta_cents || 0)
        ]),
      };
    } catch (error) {
      if (error instanceof BackendError && error.status === 404) return null;
      throw error;
    }
  }

  return {
    business: {
      id: "demo-cafe",
      slug: "cafe-central",
      name: "Cafe Central",
      category: "Cafeteria",
      description: "Café de especialidad, postres y recompensas para clientes frecuentes.",
      address: "Cra. 7 #45-12, Bogotá",
      city: "Bogotá",
      isAvailable: true,
      isMember: true,
      points: 120,
      tier: "Frecuente",
      sedes: [{ id: "demo-cafe", name: "Sede Principal", address: "Cra. 7 #45-12, Bogotá", city: "Bogotá" }],
    },
    membership: {
      id: "mem-demo",
      points: 120,
      tier: "Frecuente",
    },
    stamps: {
      currentStamps: 6,
      requiredStamps: 10,
      rewardName: "Cafe gratis con 10 sellos",
      eligible: false,
      condition: "6/10 sellos acumulados (sellos independientes)",
    },
    rewards: [
      {
        id: "rew-1",
        name: "Capuchino de la casa",
        type: "product",
        description: "Un capuchino mediano de grano especial",
        pointsRequired: 100,
        eligible: true,
        condition: "Requiere 100 puntos acumulados (no se descuentan)",
        remainingQuota: 10,
      }
    ],
    campaigns: [
      {
        id: "camp-1",
        name: "15% de descuento",
        type: "discount_redeem",
        description: "Descuento en compras mayores a $20.000",
        discountPercent: 15,
        eligible: true,
        condition: "15% de descuento",
        remainingQuota: 25,
      }
    ],
    missions: [],
    history: [
      ["Hoy", "Visita registrada", "+15 pts"],
      ["Ayer", "Café gratis", "Canjeado"]
    ]
  };
}

export type CustomerBenefitItem = {
  id: string;
  kind: "reward" | "promotion" | "mission";
  title: string;
  description: string;
  businessId: string;
  businessName: string;
  businessSlug: string;
  condition: string;
  startsAt?: string | null;
  endsAt?: string | null;
  remainingQuota?: number | null;
  eligible: boolean;
  actionType: "stamp_add" | "stamp_redeem" | "discount_redeem" | "points_boost";
  payload: Record<string, unknown>;
};

export type CustomerBenefitsResult = {
  items: CustomerBenefitItem[];
  availableTabs: Array<"Todos" | "Recompensas" | "Promociones" | "Misiones">;
  stats: {
    totalPoints: number;
    totalStamps: number;
    availableCount: number;
  };
};

export async function getCustomerBenefits(phase?: string): Promise<CustomerBenefitsResult> {
  const isV1 = phase === "v1" || process.env.NEXT_PUBLIC_LOYLOOP_PHASE === "v1";
  const availableTabs: Array<"Todos" | "Recompensas" | "Promociones" | "Misiones"> = isV1
    ? ["Todos", "Recompensas", "Promociones", "Misiones"]
    : ["Todos", "Recompensas", "Promociones"];

  if (usesDjango) {
    try {
      const qs = phase ? `?phase=${encodeURIComponent(phase)}` : "";
      const data = await backendRequest<any>(`/discovery/${qs}`);
      const rewards = data.rewards || [];
      const campaigns = data.campaigns || [];
      const missions = isV1 ? (data.missions || []) : [];
      const memberships = data.memberships || [];

      const totalPoints = memberships.reduce((acc: number, m: any) => acc + (m.points_balance || 0), 0);

      const items: CustomerBenefitItem[] = [];

      // 1. Recompensas
      for (const r of rewards) {
        items.push({
          id: r.id,
          kind: "reward",
          title: r.name,
          description: r.description || "Recompensa del comercio",
          businessId: r.business_id,
          businessName: r.business_name || "Comercio",
          businessSlug: r.business_slug || "cafe-central",
          condition: r.condition || (r.points_required ? `${r.points_required} pts requeridos` : "Para miembros"),
          startsAt: r.starts_at,
          endsAt: r.ends_at,
          remainingQuota: r.remaining_quota,
          eligible: Boolean(r.eligible),
          actionType: r.claim_action || (r.name === "Cafe gratis con 10 sellos" ? "stamp_redeem" : "discount_redeem"),
          payload: { rewardId: r.id, name: r.name },
        });
      }

      // 2. Promociones
      for (const c of campaigns) {
        items.push({
          id: c.id,
          kind: "promotion",
          title: c.name,
          description: c.description || "Promoción especial",
          businessId: c.business_id,
          businessName: c.business_name || "Comercio",
          businessSlug: c.business_slug || "cafe-central",
          condition: c.condition || `${c.discount_percent || 0}% de descuento`,
          startsAt: c.starts_at,
          endsAt: c.ends_at,
          remainingQuota: c.remaining_quota,
          eligible: Boolean(c.eligible),
          actionType: c.claim_action || (c.type === "points_boost" ? "points_boost" : "discount_redeem"),
          payload: { campaignId: c.id, name: c.name },
        });
      }

      // 3. Misiones (solo si isV1)
      if (isV1) {
        for (const m of missions) {
          items.push({
            id: m.id,
            kind: "mission",
            title: m.name,
            description: m.description || "",
            businessId: m.business_id,
            businessName: m.business_name || "Comercio",
            businessSlug: m.business_slug || "cafe-central",
            condition: m.condition || `Meta: ${m.goal}`,
            startsAt: m.starts_at,
            endsAt: m.ends_at,
            eligible: Boolean(m.eligible),
            actionType: "stamp_add",
            payload: { missionId: m.id },
          });
        }
      }

      const availableCount = items.filter((item) => item.eligible).length;

      return {
        items,
        availableTabs,
        stats: {
          totalPoints,
          totalStamps: data.total_stamps ?? 0,
          availableCount,
        },
      };
    } catch (error) {
      throw error;
    }
  }

  // Fallback demo data
  return {
    items: [
      {
        id: "demo-reward-1",
        kind: "reward",
        title: "Capuchino de la casa",
        description: "Bebida caliente de especialidad",
        businessId: "demo-cafe",
        businessName: "Cafe Central",
        businessSlug: "cafe-central",
        condition: "Requiere 100 puntos acumulados (no se descuentan)",
        remainingQuota: 10,
        eligible: true,
        actionType: "stamp_redeem",
        payload: { rewardId: "demo-reward-1" },
      },
      {
        id: "demo-campaign-1",
        kind: "promotion",
        title: "15% de descuento",
        description: "En pastelería y repostería",
        businessId: "demo-cafe",
        businessName: "Cafe Central",
        businessSlug: "cafe-central",
        condition: "15% de descuento",
        remainingQuota: 20,
        eligible: true,
        actionType: "discount_redeem",
        payload: { campaignId: "demo-campaign-1" },
      },
    ],
    availableTabs,
    stats: {
      totalPoints: 120,
      totalStamps: 6,
      availableCount: 2,
    },
  };
}
