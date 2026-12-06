import { backendRequest, dashboardBusiness } from "@/lib/backend/server";

type Plan = {
  code: string; billing: string; interval: string; price: number | null; currency: string | null;
  capabilities: Record<string, boolean>; limits: Record<string, number>; configured: boolean;
};
const labels: Record<string,string> = {rewards:"Recompensas",campaigns:"Promociones",missions:"Misiones",staff:"Empleados",activities:"Actividades",claims:"Canjes",memberships:"Membresías"};
const statuses: Record<string,string> = {trial:"Prueba",active:"Activo",suspended:"Suspendido",cancelled:"Cancelado",unassigned:"Sin asignar"};
export default async function PlanPage() {
  const business = await dashboardBusiness();
  const [plans, assigned] = await Promise.all([
    backendRequest<Plan[]>("/v1/plans/"),
    backendRequest<{planCode:string|null;status:string}>(`/v1/businesses/${business.id}/plan/`),
  ]);
  return <section className="space-y-5">
    <header><h1 className="text-2xl font-black">Planes LoyLoop</h1><p className="text-muted">Suscripción mensual SaaS, sin comisión por venta. La asignación es manual; no se realizan cobros automáticos.</p></header>
    <p className="rounded-lg border border-line bg-white p-4 font-bold">Plan actual: {assigned.planCode??"Sin asignar"} · Estado: {statuses[assigned.status]??assigned.status}</p>
    <div className="grid gap-4 md:grid-cols-3">{plans.map(plan=><article key={plan.code} className={`rounded-xl border bg-white p-5 ${assigned.planCode===plan.code?"border-brand-500":"border-line"}`}>
      <h2 className="text-lg font-black">{plan.code}</h2>
      <p className="my-3 font-bold">{plan.price===null||!plan.currency?"Precio por configurar":new Intl.NumberFormat("es-CO",{style:"currency",currency:plan.currency}).format(plan.price/100)+" / mes"}</p>
      {Object.keys(plan.capabilities).length===0&&Object.keys(plan.limits).length===0?<p className="text-sm text-muted">Capacidades y límites pendientes de configuración comercial.</p>:<dl className="space-y-2 text-sm">
        {Object.entries(plan.capabilities).map(([key,allowed])=><div key={key}><dt>{labels[key]??key}</dt><dd>{allowed?"Incluido":"No disponible"}</dd></div>)}
        {Object.entries(plan.limits).map(([key,limit])=><div key={key}><dt>Límite de {labels[key]??key}</dt><dd>{limit.toLocaleString("es-CO")}</dd></div>)}
      </dl>}
    </article>)}</div>
  </section>;
}
