import type { BusinessSummary } from "./loyloop-data";

export function homeSections(businesses: BusinessSummary[]) {
  const organic = businesses.filter((business) => !business.sponsored && business.isAvailable !== false);
  const distance = (business: BusinessSummary) => business.distance ?? Number.POSITIVE_INFINITY;
  const rating = (business: BusinessSummary) => business.rating ?? 0;
  return {
    recommended: [...organic].sort((a, b) =>
      Number(!!a.isMember) - Number(!!b.isMember) ||
      distance(a) - distance(b) || rating(b) - rating(a),
    ).slice(0, 3),
    trending: [...organic].sort((a, b) => rating(b) - rating(a)).slice(0, 4),
  };
}
