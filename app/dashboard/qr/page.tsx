import { backendRequest, dashboardBusiness } from "@/lib/backend/server";
import { MerchantJoinQr } from "@/components/merchant-join-qr";

export default async function QrPage() {
  const business = await dashboardBusiness();
  const locations = await backendRequest<{id: string; name: string; active: boolean}[]>(
    `/v1/businesses/${business.id}/locations/`,
  );
  return <MerchantJoinQr business={business} locations={locations.filter((location) => location.active)} />;
}
