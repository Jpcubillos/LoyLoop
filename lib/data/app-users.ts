import { dashboardBusiness as backendBusiness, backendRequest } from "@/lib/backend/server";

export type AppUser = {
  id: string;
  email: string;
  fullName: string;
  accountType: "business" | "customer";
  businessRole: "owner" | "manager" | "cashier" | null;
  customerSegment: "inactive" | "at_risk" | "active" | "vip" | null;
  active: boolean;
  locationScope: string[];
};

export async function getAppUsers(): Promise<AppUser[]> {
  const business=await backendBusiness();
  const rows=await backendRequest<{id:string;email:string;full_name:string;business_role:AppUser["businessRole"];active:boolean;location_scope?:string[]}[]>(`/businesses/${business.id}/staff/`);
  return rows.map(user=>({id:user.id,email:user.email,fullName:user.full_name,accountType:"business",businessRole:user.business_role,customerSegment:null,active:user.active,locationScope:user.location_scope ?? []}));
}
