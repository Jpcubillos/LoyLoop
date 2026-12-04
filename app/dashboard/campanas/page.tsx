import { CommercialOfferManager } from "@/components/commercial-offer-manager";
import { getCafeCentral, getDashboardCampaigns } from "@/lib/data/dashboard";

export default async function CampanasPage() {
  const [business, campaigns] = await Promise.all([getCafeCentral(), getDashboardCampaigns()]);
  return <CommercialOfferManager kind="campaign" businessId={business?.id ?? ""} initialItems={campaigns} />;
}
