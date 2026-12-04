import { createHash } from "node:crypto";

type Bucket = {
  count: number;
  resetAt: number;
  blockedUntil: number;
};

const MAX_BUCKETS = 2000;
const WINDOW_MS = 10 * 60 * 1000;
const MAX_ATTEMPTS = 8;
const COOLDOWN_MS = 5 * 60 * 1000;

const buckets = new Map<string, Bucket>();

function hashKey(raw: string): string {
  return createHash("sha256").update(raw).digest("hex").slice(0, 32);
}

function prune(now: number) {
  if (buckets.size <= MAX_BUCKETS) return;
  buckets.forEach((v, k) => {
    if (v.resetAt <= now && v.blockedUntil <= now) {
      buckets.delete(k);
    }
  });
  if (buckets.size > MAX_BUCKETS) {
    buckets.clear();
  }
}

export function checkAuthRateLimit(action: string, email: string, now = Date.now()): { allowed: boolean; retryAfterSeconds: number } {
  prune(now);
  const normalized = email.trim().toLowerCase();
  const key = hashKey(`${action}:${normalized}`);
  const existing = buckets.get(key);

  if (existing && existing.blockedUntil > now) {
    return {
      allowed: false,
      retryAfterSeconds: Math.max(1, Math.ceil((existing.blockedUntil - now) / 1000)),
    };
  }

  if (!existing || existing.resetAt <= now) {
    buckets.set(key, { count: 1, resetAt: now + WINDOW_MS, blockedUntil: 0 });
    return { allowed: true, retryAfterSeconds: 0 };
  }

  existing.count += 1;
  if (existing.count > MAX_ATTEMPTS) {
    existing.blockedUntil = now + COOLDOWN_MS;
    return {
      allowed: false,
      retryAfterSeconds: Math.ceil(COOLDOWN_MS / 1000),
    };
  }
  return { allowed: true, retryAfterSeconds: 0 };
}

export function resetAuthRateLimitsForTest() {
  buckets.clear();
}
