import { localProgress } from "./mvp-membership";
import type { DiscoveryData, DiscoveryDetail } from "./discovery-types";
import { businessApi, discoveryApi } from "./business-api";
import AsyncStorage from "@react-native-async-storage/async-storage";
import { supabase } from "@/lib/supabase";
import { canClaimOffer, type OfferKind } from "@/lib/loyalty-rules";
import type { ClaimAction } from "@/lib/claims";
import { currentCustomerId } from "@/lib/customer-identity";

export const isDemo = process.env.EXPO_PUBLIC_DEMO_MODE === "true";
export type BusinessSummary = {
  id: string;
  slug: string;
  name: string;
  category: string;
  description: string;
  address: string;
  points: number;
  credit: string;
  tier: string;
  pointsToVip: number | null;
  nextTier?: string | null;
  tierRuleVersion?: number;
  isMember: boolean;
  isAvailable?: boolean;
  rating?: number;
  distance?: number;
  sponsored?: boolean;
  logoUrl?: string;
  customerSegment?: "inactive" | "at_risk" | "active" | "vip";
};
export type Offer = {
  id: string;
  businessSlug: string;
  businessName: string;
  title: string;
  description: string;
  kind: OfferKind;
  meta: string;
  available: boolean;
  isMember: boolean;
  requiredPoints?: number;
  requiredStamps?: number;
  progress?: number;
  goal?: number;
  points?: number;
  startsAt?: string;
  endsAt?: string;
  action?: ClaimAction;
  payload?: Record<string, unknown>;
  eligibleForAudience?: boolean;
  redemptionLimit?: number | null;
  remainingCapacity?: number | null;
  condition?: string;
};
export type RewardSummary = Offer;
export type BasicMission = {
  id: string;
  name: string;
  templateCode: string;
  description: string;
  goal: number;
  progress: number;
  status: "pending" | "completed";
  rewardPoints: number;
  onlyConfirmedActivities: boolean;
};

export type BusinessDetail = BusinessSummary & {
  currentStamps: number;
  requiredStamps: number;
  stampReward: string;
  rewards: Offer[];
  campaigns: Offer[];
  missions: Offer[];
  missionHistory?: { id: string; name: string; goal: number; progress: number;
    status: "pending" | "completed" | "expired"; rewardAwarded: boolean }[];
  basicMissions?: BasicMission[];
  locations: {
    id: string;
    name: string;
    address: string;
    hours?: string;
    distance?: number;
    latitude?: number | null;
    longitude?: number | null;
    mapsUrl?: string | null;
  }[];
};
export type UserProfile = {
  name: string;
  email: string;
  phone: string;
  birthDate: string;
  avatar: string;
  joinedAt: string;
  xp: number;
  level: string;
  nextLevel: string;
  nextXp: number;
  atMaxLevel?: boolean;
  badges: string[];
  globalBenefits: string[];
  authenticated: boolean;
};
export const fallbackBusinesses: BusinessSummary[] = [
  {
    id: "demo-cafe",
    slug: "cafe-central",
    name: "Café Central",
    category: "Cafés",
    description:
      "Café de especialidad, postres y recompensas para clientes frecuentes.",
    address: "Cra. 7 #45-12, Bogotá",
    points: 180,
    credit: "Café gratis",
    tier: "Frecuente",
    pointsToVip: 70,
    isMember: true,
    rating: 4.8,
    distance: 1.2,
  },
  {
    id: "demo-burger",
    slug: "burger-house",
    name: "Burger House",
    category: "Restaurantes",
    description: "Hamburguesas artesanales y momentos para compartir.",
    address: "Calle 85 #12-30, Bogotá",
    points: 0,
    credit: "2x puntos hoy",
    tier: "Miembro",
    pointsToVip: 100,
    isMember: false,
    rating: 4.8,
    distance: 0.8,
  },
  {
    id: "demo-ice",
    slug: "heladeria-dulce",
    name: "Heladería Dulce",
    category: "Postres",
    description: "Un antojo artesanal para alegrar tu día.",
    address: "Calle 70 #9-20, Bogotá",
    points: 0,
    credit: "15% de descuento",
    tier: "Miembro",
    pointsToVip: 100,
    isMember: false,
    rating: 4.9,
    distance: 1.5,
  },
  {
    id: "demo-barber",
    slug: "barberia-norte",
    name: "Barbería Norte",
    category: "Belleza",
    description: "Tu estilo, con beneficios en cada visita.",
    address: "Calle 80 #12-30, Bogotá",
    points: 320,
    credit: "15% de descuento",
    tier: "Distinguido",
    pointsToVip: 180,
    isMember: true,
    rating: 4.9,
    distance: 2.4,
  },
  {
    id: "demo-nispero",
    slug: "nispero-food",
    name: "Níspero Food",
    category: "Restaurantes",
    description: "Sabores colombianos en un lugar para volver.",
    address: "Carrera 13 #82-40, Bogotá",
    points: 0,
    credit: "20% de descuento",
    tier: "Miembro",
    pointsToVip: 100,
    isMember: false,
    rating: 4.8,
    distance: 0.5,
    sponsored: true,
  },
  {
    id: "demo-wash",
    slug: "green-wash",
    name: "Green Wash",
    category: "Servicios",
    description: "Cuida tu vehículo y disfruta más beneficios.",
    address: "Av. 19 #104-22, Bogotá",
    points: 45,
    credit: "2x puntos",
    tier: "Miembro",
    pointsToVip: 55,
    isMember: true,
    rating: 4.7,
    distance: 3.2,
  },
];
export function nextCommerceTier(points: number) {
  return localProgress(points).nextTier ?? "VIP";
}
async function customerId() {
  return currentCustomerId();
}
export async function getBusinesses(params?: {
  query?: string;
  category?: string;
  membership?: "all" | "member";
  page?: number;
  pageSize?: number;
}): Promise<BusinessSummary[]> {
  if (isDemo) {
    const joined: string[] = JSON.parse(
      (await AsyncStorage.getItem("loyloop.demo.memberships")) || "[]",
    );
    const businesses = fallbackBusinesses.map((b) => ({
      ...b,
      isMember: b.isMember || joined.includes(b.slug),
      isAvailable: true,
    }));
    return params?.membership === "member" ? businesses.filter((b) => b.isMember) : businesses;
  }
  const query = new URLSearchParams({ page_size: String(params?.pageSize ?? 100) });
  if (params?.query) query.set("q", params.query);
  if (params?.category && params.category !== "Todos") query.set("category", params.category);
  if (params?.membership === "member") query.set("membership", "member");

  const businesses = new Map<string, BusinessSummary>();
  for (let page = params?.page ?? 1; ; page++) {
    query.set("page", String(page));
    const request = params?.membership === "member" ? businessApi : discoveryApi;
    const result = await request<DiscoveryData>(`/discovery/?${query}`);
    for (const business of mapBusinessPage(result)) businesses.set(business.id, business);
    if (params?.page !== undefined || !result.pagination?.hasNext) break;
  }
  return [...businesses.values()];
}

function mapBusinessPage(result: DiscoveryData): BusinessSummary[] {
  const catalog = { data: result.catalog };
  const memberships = { data: result.memberships };
  const activity = { data: result.activity };
  const rewards = { data: result.rewards };
  const campaigns = { data: result.campaigns };
  return (catalog.data ?? []).map((b) => {
    const now = Date.now();
    const campaign = campaigns.data?.find(
      (item) =>
        item.business_id === b.id &&
        (!item.starts_at || Date.parse(item.starts_at) <= now) &&
        (!item.ends_at || Date.parse(item.ends_at) > now),
    );
    const reward = rewards.data?.find((item) => item.business_id === b.id);
    const membership = memberships.data?.find((m) => m.business_id === b.id);
    const points = membership?.points_balance ?? 0;
    const visits = (activity.data ?? []).filter(
      (event) => event.business_id === b.id,
    );
    const daysSinceVisit = visits[0]?.created_at
      ? Math.floor((Date.now() - Date.parse(visits[0].created_at)) / 86_400_000)
      : Number.POSITIVE_INFINITY;
    const customerSegment: BusinessSummary["customerSegment"] =
      daysSinceVisit >= (b.inactive_days ?? 180)
        ? "inactive"
        : daysSinceVisit >= (b.at_risk_days ?? 90)
          ? "at_risk"
          : visits.length >= (b.vip_purchase_threshold ?? 30)
            ? "vip"
            : "active";
    return {
      ...b,
      description: b.description || "",
      address: b.address || "",
      logoUrl: b.logo_url,
      points,
      credit: campaign?.name || reward?.name || "",
      tier: membership?.tier ?? "Miembro",
      pointsToVip: membership ? (membership.pointsToNextTier === undefined ? localProgress(points).remaining : membership.pointsToNextTier) : null,
      nextTier: membership?.nextTier,
      tierRuleVersion: membership?.tierRuleVersion,
      isMember: !!membership,
      isAvailable: (b as any).is_available ?? true,
      customerSegment,
    };
  });
}
export async function joinBusiness(business: BusinessSummary, joinCode?: string) {
  if (isDemo) {
    const joined: string[] = JSON.parse(
      (await AsyncStorage.getItem("loyloop.demo.memberships")) || "[]",
    );
    await AsyncStorage.setItem(
      "loyloop.demo.memberships",
      JSON.stringify([...new Set([...joined, business.slug])]),
    );
    return;
  }
  await businessApi(`/v1/memberships/${business.id}/`, "POST", joinCode ? { joinCode } : {});
}
function demoDetail(b: BusinessSummary): BusinessDetail {
  const currentStamps = b.isMember ? (b.slug === "cafe-central" ? 7 : 4) : 0;
  const base = {
    businessSlug: b.slug,
    businessName: b.name,
    isMember: b.isMember,
  };
  const offers: Offer[] = [
    {
      ...base,
      id: `${b.slug}-welcome`,
      kind: "benefit",
      title: "15% de descuento",
      description: "Disfruta un beneficio especial en tu próxima visita.",
      meta: "Disponible para miembros",
      available: b.isMember,
      action: "discount_redeem",
      payload: { campaignName: "15% de descuento", discountPercent: 15 },
    },
    {
      ...base,
      id: `${b.slug}-stamps`,
      kind: "reward",
      title:
        b.slug === "cafe-central" ? "Café gratis" : "Una visita con recompensa",
      description: "Completa tu tarjeta de sellos y disfruta tu recompensa.",
      meta: `${currentStamps} / 10 sellos`,
      requiredStamps: 10,
      progress: currentStamps,
      goal: 10,
      available: currentStamps >= 10,
      action: "stamp_redeem",
    },
    {
      ...base,
      id: `${b.slug}-level`,
      kind: "reward",
      title: "Beneficio Distinguido",
      description:
        "Un 20% de descuento por tu fidelidad. Tus puntos no se gastan.",
      meta: "Al alcanzar 250 pts de fidelidad",
      requiredPoints: 250,
      available: b.isMember && b.points >= 250,
      action: "discount_redeem",
      payload: { campaignName: "Beneficio Distinguido", discountPercent: 20 },
    },
  ];
  return {
    ...b,
    currentStamps,
    requiredStamps: 10,
    stampReward: offers[1].title,
    rewards: offers,
    campaigns: [
      {
        ...base,
        id: `${b.slug}-double`,
        kind: "promotion",
        title: "2x puntos hoy",
        description:
          "Gana el doble de puntos en tus compras. Consulta las condiciones en el comercio.",
        meta: "Hoy",
        available: b.isMember,
        action: "points_boost",
        payload: { campaignName: "2x puntos hoy", rewardPoints: 20 },
      },
    ],
    missions: [
      {
        ...base,
        id: `${b.slug}-visits`,
        kind: "mission",
        title: "Compra 2 veces esta semana",
        description:
          "Registra tus compras en el comercio para completar esta misión.",
        meta: "+50 pts de fidelidad",
        available: false,
        points: 50,
        progress: b.isMember ? 1 : 0,
        goal: 2,
      },
      {
        ...base,
        id: `${b.slug}-branch`,
        kind: "mission",
        title: "Visita una sede nueva",
        description: "Conoce otro lugar de tu comercio favorito.",
        meta: "+75 pts de fidelidad",
        available: false,
        points: 75,
        progress: 0,
        goal: 1,
      },
    ],
    locations: [
      {
        id: "main",
        name: "Sede principal",
        address: b.address,
        hours: "7:00 – 21:00",
        distance: b.distance,
      },
    ],
  };
}
export async function getBusinessDetail(slug: string): Promise<BusinessDetail> {
  if (isDemo) {
    const business = (await getBusinesses()).find((b) => b.slug === slug);
    if (!business) throw new Error("No encontramos este comercio.");
    return demoDetail(business);
  }
  const phase = process.env.EXPO_PUBLIC_LOYLOOP_PHASE === "v1" ? "?phase=v1" : "";
  const result = await discoveryApi<DiscoveryDetail>(`/discovery/${slug}/${phase}`);
  const bRow = result.business;
  const business: BusinessSummary | undefined = bRow
    ? {
        id: bRow.id,
        slug: bRow.slug,
        name: bRow.name,
        category: bRow.category,
        description: bRow.description || "",
        address: bRow.address || "",
        logoUrl: bRow.logo_url,
        points: result.membership?.points_balance ?? 0,
        credit: "",
        tier: result.membership?.tier ?? "Miembro",
        pointsToVip: result.membership ? (result.membership.pointsToNextTier === undefined ? localProgress(result.membership.points_balance).remaining : result.membership.pointsToNextTier) : null,
        nextTier: result.membership?.nextTier,
        tierRuleVersion: result.membership?.tierRuleVersion,
        isMember: Boolean(result.membership),
        isAvailable: bRow.is_available ?? true,
        customerSegment: bRow.customer_segment ?? undefined,
      }
    : undefined;
  if (!business) throw new Error("No encontramos este comercio.");
  const stamps = { data: business.isMember ? result.stamps : null };
  const rewards = { data: result.rewards };
  const campaigns = { data: result.campaigns };
  const missions = { data: result.missions };
  const progress = { data: result.progress };
  const base = {
    businessSlug: slug,
    businessName: business.name,
    isMember: business.isMember,
  };
  const member = {
    isMember: business.isMember,
    points: business.points,
    stamps: stamps.data?.current_stamps ?? 0,
  };
  const matchesAudience = (segment?: string | null) =>
    !segment || segment === (business.customerSegment ?? "inactive");
  const isCurrent = (startsAt?: string | null, endsAt?: string | null) => {
    const now = Date.now();
    const start = startsAt ? Date.parse(startsAt) : Number.NEGATIVE_INFINITY;
    const end = endsAt ? Date.parse(endsAt) : Number.POSITIVE_INFINITY;
    return start <= now && end > now;
  };
  const rewardOffers: Offer[] = (rewards.data ?? [])
    .filter((r) => isCurrent(r.starts_at, r.ends_at))
    .map((r) => {
    const stampReward = r.claim_action === "stamp_redeem" || r.name === "Cafe gratis con 10 sellos";
    const requiredStamps = stampReward
      ? (stamps.data?.required_stamps ?? 10)
      : 0;
    const quotaAvailable =
      r.remaining_quota === undefined ||
      r.remaining_quota === null ||
      r.remaining_quota > 0;
    const candidate = {
      kind:
        r.points_required || stampReward
          ? ("reward" as const)
          : ("benefit" as const),
      requiredPoints: r.points_required ?? 0,
      requiredStamps,
      startsAt: r.starts_at || undefined,
      endsAt: r.ends_at || undefined,
      remainingCapacity: r.remaining_quota,
    };
    const action: ClaimAction | undefined = r.claim_action
      ? r.claim_action
      : stampReward
        ? "stamp_redeem"
        : r.type === "discount" || r.type === "product"
          ? "discount_redeem"
          : undefined;
    const audienceEligible = matchesAudience(r.audience_segment);
    const available =
      business.isMember &&
      audienceEligible &&
      quotaAvailable &&
      Boolean(action) &&
      (r.eligible ?? canClaimOffer(candidate, member));
    let meta = "";
    if (!quotaAvailable) {
      meta = "Cupo agotado";
    } else if (requiredStamps) {
      meta = `${member.stamps} / ${requiredStamps} sellos`;
    } else if (r.points_required) {
      meta = `Nivel: ${r.points_required} pts de fidelidad (no se descuentan)`;
    } else if (audienceEligible) {
      meta = "Disponible para miembros";
    } else {
      meta = `Disponible para clientes ${r.audience_segment === "vip" ? "VIP" : r.audience_segment === "at_risk" ? "en riesgo" : "inactivos"}`;
    }
    if (quotaAvailable && r.remaining_quota !== undefined && r.remaining_quota !== null) {
      meta += ` · Cupo: ${r.remaining_quota}`;
    }
    return {
      ...base,
      ...candidate,
      id: r.id,
      title: r.name,
      description: r.description || "",
      available,
      eligibleForAudience: audienceEligible,
      meta,
      action: available ? action : undefined,
      payload: { rewardId: r.id, campaignName: r.name },
      redemptionLimit: r.redemption_limit,
      remainingCapacity: r.remaining_quota,
      condition: r.condition || (r.points_required ? `${r.points_required} pts acumulados requeridos` : undefined),
    };
  });
  return {
    ...business,
    currentStamps: member.stamps,
    requiredStamps: stamps.data?.required_stamps ?? 10,
    stampReward: stamps.data?.reward_name || "Recompensa del comercio",
    rewards: rewardOffers,
    campaigns: (campaigns.data ?? [])
      .filter(
        (c) =>
          ["active", "scheduled"].includes(c.status) &&
          (c.status !== "scheduled" || Boolean(c.starts_at)) &&
          isCurrent(c.starts_at, c.ends_at),
      )
      .map((c) => {
        const audienceEligible = matchesAudience(c.audience_segment);
        const quotaAvailable =
          c.remaining_quota === undefined ||
          c.remaining_quota === null ||
          c.remaining_quota > 0;
        const candidate = {
          kind: "promotion" as const,
          startsAt: c.starts_at || undefined,
          endsAt: c.ends_at || undefined,
          remainingCapacity: c.remaining_quota,
        };
        const available =
          business.isMember &&
          audienceEligible &&
          quotaAvailable &&
          !c.already_redeemed &&
          (c.eligible ?? canClaimOffer(candidate, member));
        let meta = "";
        if (c.already_redeemed) {
          meta = "Ya canjeado";
        } else if (!quotaAvailable) {
          meta = "Cupo agotado";
        } else if (!audienceEligible) {
          meta = "Exclusivo para otros clientes";
        } else if (c.ends_at) {
          meta = `Hasta ${new Date(c.ends_at).toLocaleDateString("es-CO")}${c.remaining_quota !== undefined && c.remaining_quota !== null ? ` · Cupo: ${c.remaining_quota}` : ""}`;
        } else {
          meta = "Consulta vigencia en el comercio";
        }
        return {
          ...base,
          ...candidate,
          id: c.id,
          title: c.name,
          description: c.description || "",
          available,
          action: available ? (c.claim_action ?? c.type) : undefined,
          eligibleForAudience: audienceEligible,
          meta,
          payload: {
            campaignId: c.id,
            campaignName: c.name,
            discountPercent: c.discount_percent,
            rewardPoints: c.reward_points,
          },
          redemptionLimit: c.redemption_limit,
          remainingCapacity: c.remaining_quota,
          condition: c.condition,
        };
      }),
      missions: (missions.data ?? [])
      .filter((m) => isCurrent(m.starts_at, m.ends_at))
      .map((m) => {
        const audienceEligible = matchesAudience(m.audience_segment);
        return {
          ...base,
          id: m.id,
          kind: "mission",
          title: m.name,
          description: m.description || "",
          meta: !business.isMember
            ? `Únete para participar · +${m.reward_points} pts`
            : m.condition || (audienceEligible
              ? `+${m.reward_points} pts de fidelidad`
              : "Misión para otro segmento de clientes"),
          available: false,
          eligibleForAudience: audienceEligible,
          points:
            business.isMember && audienceEligible ? m.reward_points : undefined,
          goal: m.goal,
          condition: m.condition || `Meta: ${m.goal} compras o visitas (+${m.reward_points} pts)`,
          progress:
            business.isMember && audienceEligible
              ? (progress.data?.find((p) => p.mission_id === m.id)?.progress ??
                0)
              : 0,
        };
      }),
    missionHistory: (result.mission_history ?? []).map((mission) => ({
      id: mission.mission_id,
      name: mission.name,
      goal: mission.goal,
      progress: mission.progress,
      status: mission.status,
      rewardAwarded: mission.reward_awarded,
    })),
    basicMissions: (result.basic_missions ?? []).map((bm) => ({
      id: bm.id,
      name: bm.name,
      templateCode: bm.template_code,
      description: bm.description || "",
      goal: bm.goal || 1,
      progress: bm.progress || 0,
      status: bm.status === "completed" ? "completed" : "pending",
      rewardPoints: bm.reward_points || 0,
      onlyConfirmedActivities: bm.only_confirmed_activities !== false,
    })),
    locations: (result.business?.sedes ?? (business.address
      ? [{ id: business.id, name: "Sede principal", address: business.address, city: "" }]
      : [])).map((sede) => {
      const openingHours = (sede as { opening_hours?: Record<string, { closed?: boolean; ranges?: { open: string; close: string }[] }> }).opening_hours;
      const dayNames: Record<string,string> = {mon:"Lun",tue:"Mar",wed:"Mié",thu:"Jue",fri:"Vie",sat:"Sáb",sun:"Dom"};
      const hoursText = openingHours
        ? Object.entries(openingHours)
            .map(([day, entry]) => `${dayNames[day] ?? day}: ${entry?.closed ? "Cerrado" : (entry?.ranges ?? []).map(range=>`${range.open}–${range.close}`).join(", ") || "Sin horario"}`)
            .join(" · ")
        : undefined;
      return {
        id: sede.id,
        name: sede.name,
        address: sede.city ? `${sede.address}, ${sede.city}` : sede.address,
        hours: hoursText || undefined,
        latitude: (sede as { latitude?: number | null }).latitude ?? null,
        longitude: (sede as { longitude?: number | null }).longitude ?? null,
        mapsUrl: (sede as { maps_url?: string | null }).maps_url ?? null,
      };
    }),
  };
}
function missionOffers(detail: BusinessDetail): Offer[] {
  const history = detail.missionHistory ?? [];
  const participated = new Set(history.map((mission) => mission.id));
  return [
    ...history.map((mission): Offer => ({
      id: mission.id,
      businessSlug: detail.slug,
      businessName: detail.name,
      kind: "mission",
      title: mission.name,
      description: "",
      meta: mission.rewardAwarded ? "Premio registrado"
        : mission.status === "completed" ? "Completada" : mission.status === "expired" ? "Vencida" : "En curso",
      available: false,
      isMember: detail.isMember,
      progress: mission.progress,
      goal: mission.goal,
    })),
    ...detail.missions.filter((mission) => !participated.has(mission.id)),
  ];
}

export async function getRewards(): Promise<Offer[]> {
  const businesses = await getBusinesses({ membership: "member" });
  const details = [];
  for (let offset = 0; offset < businesses.length; offset += 8) {
    details.push(...await Promise.all(
      businesses.slice(offset, offset + 8).map((business) => getBusinessDetail(business.slug)),
    ));
  }
  return details
    .flatMap((d) => [...d.rewards, ...d.campaigns, ...missionOffers(d)])
    .filter((offer) => offer.eligibleForAudience !== false);
}
export async function getOffer(slug: string, id: string) {
  const detail = await getBusinessDetail(slug);
  const offer = [
    ...detail.rewards,
    ...detail.campaigns,
    ...missionOffers(detail),
  ].find((o) => o.id === id);
  if (!offer) throw new Error("Este beneficio ya no está disponible.");
  return { detail, offer };
}
export async function getUserProfile(): Promise<UserProfile> {
  if (isDemo) {
    const saved = JSON.parse(
      (await AsyncStorage.getItem("loyloop.demo.profile")) || "{}",
    );
    return {
      name: "Santiago Flórez",
      email: "santiago@ejemplo.com",
      phone: "+57 300 123 4567",
      birthDate: "2000-05-19",
      avatar: "",
      joinedAt: "2024-09-01",
      xp: 2450,
      level: "Oro",
      nextLevel: "Platino",
      nextXp: 3230,
      badges: ["Explorador", "Cliente frecuente", "Primer sello"],
      globalBenefits: [
        "Café gratis en comercios seleccionados",
        "2x puntos en restaurantes",
        "Descuentos exclusivos",
        "Acceso anticipado a nuevas promociones",
        "Beneficios premium y experiencias especiales",
      ],
      authenticated: false,
      ...saved,
    };
  }
  const {
    data: { session },
    error,
  } = await supabase.auth.getSession();
  if (error) throw error;
  const user = session?.user;
  const meta = user?.user_metadata ?? {};
  if (!user) throw new Error("Inicia sesión para consultar tu perfil.");
  const [profile, global] = await Promise.all([
    businessApi<{fullName:string;phone:string|null;email:string}>("/v1/me/profile/"),
    businessApi<{xp:number;level:string;nextLevel:string;nextXp:number;atMaxLevel:boolean}>("/v1/me/xp/"),
  ]);
  if (typeof profile.fullName !== "string" || typeof global.level !== "string" ||
      typeof global.nextLevel !== "string" || !Number.isFinite(global.xp) || !Number.isFinite(global.nextXp)) {
    throw new Error("No pudimos cargar los datos de tu perfil. Intenta nuevamente.");
  }
  return {
    name: profile.fullName,
    email: user?.email || "",
    phone: profile.phone || "",
    birthDate: meta.birth_date || "",
    avatar: meta.avatar_url || "",
    joinedAt: user?.created_at || "",
    xp: global.xp,
    level: global.level,
    nextLevel: global.nextLevel,
    nextXp: global.nextXp,
    atMaxLevel: global.atMaxLevel,
    badges: [],
    globalBenefits: [],
    authenticated: !!user,
  };
}
