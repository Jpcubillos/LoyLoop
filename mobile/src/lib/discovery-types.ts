// DRF read-model contracts. Identity is selected by the server, never by these DTOs.
export type CatalogueRow = {
  id: string;
  slug: string;
  name: string;
  category: string;
  description: string | null;
  address: string | null;
  logo_url?: string;
  vip_purchase_threshold: number;
  at_risk_days: number;
  inactive_days: number;
};
export type MembershipRow = {
  business_id: string;
  points_balance: number;
  tier: string;
  nextTier?: string | null;
  pointsToNextTier?: number | null;
  tierRuleVersion?: number;
};
export type ActivityRow = {
  id?: string;
  business_id: string;
  event_type: string;
  created_at: string;
  points_delta?: number;
  credit_delta_cents?: number;
  metadata?: Record<string, unknown>;
};
export type PreviewRow = { business_id: string; name: string; created_at: string };
export type Dates = { starts_at?: string | null; ends_at?: string | null };
export type Audience = { audience_segment?: string | null };
export type Quota = {
  redemption_limit?: number | null;
  remaining_quota?: number | null;
  redemptions_count?: number;
};

export type DiscoveryData = {
  catalog: CatalogueRow[];
  pagination?: { hasNext: boolean };
  memberships: MembershipRow[];
  activity: ActivityRow[];
  rewards: PreviewRow[];
  campaigns: (PreviewRow & Dates)[];
};

export type DiscoveryDetail = {
  business?: CatalogueRow & {
    is_available?: boolean;
    is_member?: boolean;
    points_balance?: number;
    tier?: string;
    customer_segment?: 'inactive' | 'at_risk' | 'vip' | 'active' | null;
    sedes?: Array<{
      id: string;
      name: string;
      address: string;
      city?: string;
      latitude?: number | null;
      longitude?: number | null;
      opening_hours?: Record<string, { closed?: boolean; ranges?: { open: string; close: string }[] }>;
      timezone?: string;
      is_primary?: boolean;
      maps_url?: string | null;
    }>;
  };
  stamps: {
    id?: string;
    current_stamps: number;
    required_stamps: number;
    reward_name: string;
    eligible?: boolean;
    condition?: string;
  } | null;
  membership?: {
    id: string;
    points_balance: number;
    credit_balance_cents?: number;
    tier: string;
    nextTier?: string | null;
    pointsToNextTier?: number | null;
    tierRuleVersion?: number;
    joined_at?: string | null;
  } | null;
  rewards: ({
    id: string;
    name: string;
    description?: string | null;
    points_required: number;
    type: "discount" | "points" | "credit" | "product";
    claim_action?: "stamp_redeem" | "discount_redeem" | "points_boost" | null;
    eligible?: boolean;
    condition?: string;
  } & Dates & Audience & Quota)[];
  campaigns: ({
    id: string;
    name: string;
    description?: string | null;
    status: string;
    type: "discount_redeem" | "points_boost";
    claim_action?: "discount_redeem" | "points_boost" | null;
    discount_percent: number | null;
    reward_points: number;
    eligible?: boolean;
    condition?: string;
    already_redeemed?: boolean;
  } & Dates & Audience & Quota)[];
  missions: ({
    id: string;
    name: string;
    description?: string | null;
    goal: number;
    reward_points: number;
    eligible?: boolean;
    condition?: string;
  } & Dates & Audience)[];
  mission_history?: {
    mission_id: string;
    name: string;
    goal: number;
    progress: number;
    status: "pending" | "completed" | "expired";
    reward_awarded: boolean;
  }[];
  basic_missions?: {
    id: string;
    name: string;
    template_code: string;
    description?: string | null;
    goal: number;
    progress: number;
    status: "pending" | "completed";
    reward_points: number;
    completed_at?: string | null;
    has_completion?: boolean;
    only_confirmed_activities?: boolean;
  }[];
  progress: {
    mission_id: string;
    progress: number;
    completed_at: string | null;
  }[];
  activity?: ActivityRow[];
};
