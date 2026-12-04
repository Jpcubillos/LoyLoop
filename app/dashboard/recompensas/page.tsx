import { CommercialOfferManager } from "@/components/commercial-offer-manager";
import { getCafeCentral, getDashboardRewards } from "@/lib/data/dashboard";

export default async function RecompensasPage() {
  const [business, rewards] = await Promise.all([getCafeCentral(), getDashboardRewards()]);
  return <CommercialOfferManager kind="reward" businessId={business?.id ?? ""} initialItems={rewards} />;
}
