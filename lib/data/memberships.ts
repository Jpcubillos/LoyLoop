import { pageRequest } from "@/lib/backend/server";

type CustomerMembership = {
  id: string;
  businessName: string;
  businessSlug: string;
  category: string;
  pointsAccumulated: number;
  creditBalanceCents: number;
};

export async function getCustomerBusinesses() {
  const memberships = await pageRequest<CustomerMembership[]>("/v1/me/memberships/");
  return memberships.map((row) => ({
    id: row.id,
    name: row.businessName,
    category: row.category,
    points: row.pointsAccumulated,
    credit: row.creditBalanceCents
      ? `$${Math.round(row.creditBalanceCents / 100).toLocaleString("es-CO")}`
      : "",
    href: `/c/${row.businessSlug}`,
  }));
}
