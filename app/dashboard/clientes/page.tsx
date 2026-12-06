import { Users, Search } from "lucide-react";
import Link from "next/link";
import { dashboardBusiness, backendRequest, BackendError } from "@/lib/backend/server";
import { LocalTierSettings } from "@/components/local-tier-settings";
import { MembershipExport } from "@/components/membership-export";

type Member = { id:string; customerName:string; pointsAccumulated:number; tier:string; stamps:number; status:string; joinedAt:string };
type Page = {items:Member[];page:number;hasNext:boolean};
const tiers = ["Miembro","Frecuente","Distinguido","VIP"];
function queryLink(q:string,tier:string,page:number) {
  return `?${new URLSearchParams({q,tier,page:String(page)})}`;
}
export default async function ClientesPage({searchParams}:{searchParams:Promise<{q?:string;tier?:string;page?:string}>}) {
  const params = await searchParams;
  const q = typeof params.q === "string" ? params.q.trim().slice(0,100) : "";
  const tier = typeof params.tier === "string" && tiers.includes(params.tier) ? params.tier : "";
  const page = Math.floor(Math.min(100000,Math.max(1,Number(params.page)||1)));
  const business = await dashboardBusiness();
  let result:Page;
  try {
    const filters = new URLSearchParams({page:String(Math.floor(page))});
    if(q) filters.set("q",q);
    if(tier) filters.set("tier",tier);
    result = await backendRequest<Page>(`/v1/businesses/${business.id}/memberships/?${filters.toString()}`);
  } catch(error) {
    if (error instanceof BackendError && error.status===401) {
      const {redirect}=await import("next/navigation");
      redirect("/login?next=%2Fdashboard%2Fclientes");
    }
    return <div role="alert" className="rounded-lg border border-line bg-white p-6"><h1 className="text-xl font-black">Clientes</h1><p className="mt-2 text-muted">{error instanceof BackendError && error.status===403?"Tu rol no permite consultar los clientes de este comercio.":"No pudimos cargar los clientes. Intenta nuevamente."}</p><Link className="btn-secondary mt-4 inline-flex" href="/dashboard/clientes">Volver a intentar</Link></div>;
  }
  return <>
    <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
      <div><h1 className="text-2xl font-black">Clientes</h1><p className="mt-1 text-muted">Membresías de {business.name}</p></div>
      <MembershipExport members={result.items} />
    </div>
    <form className="mb-4 flex flex-wrap items-end gap-3" method="get">
      <label className="grid flex-1 gap-1 text-sm font-bold">Buscar por nombre
        <input name="q" defaultValue={q} maxLength={100} placeholder="Nombre del cliente" className="rounded-lg border border-line bg-white px-3 py-2 font-normal" />
      </label>
      <label className="grid gap-1 text-sm font-bold">Nivel
        <select name="tier" defaultValue={tier} className="rounded-lg border border-line bg-white px-3 py-2 font-normal"><option value="">Todos</option>{tiers.map(t=><option key={t}>{t}</option>)}</select>
      </label>
      <button className="btn-primary" type="submit"><Search className="h-4 w-4"/>Buscar</button>
    </form>
    <div className="rounded-lg border border-line bg-white p-4"><Users className="h-5 w-5 text-brand-500"/><p className="mt-2 font-bold">{result.items.length} membresías en esta página</p><p className="text-sm text-muted">Los puntos acumulados determinan el nivel y no se gastan. Sellos independientes.</p></div>
    <LocalTierSettings businessId={business.id}/>
    <div className="mt-6 overflow-x-auto rounded-lg border border-line bg-white">
      <table className="w-full min-w-[650px] text-left text-sm">
        <thead className="border-b border-line bg-slate-50 text-xs uppercase text-muted"><tr>{["Cliente","Nivel","Puntos acumulados","Sellos activos","Estado","Inscripción"].map(t=><th key={t} scope="col" className="px-4 py-3">{t}</th>)}</tr></thead>
        <tbody className="divide-y divide-line">{result.items.map(m=><tr key={m.id}><td className="px-4 py-3 font-bold">{m.customerName}</td><td className="px-4 py-3">{m.tier}</td><td className="px-4 py-3 font-bold text-brand-700">{m.pointsAccumulated}</td><td className="px-4 py-3">{m.stamps}</td><td className="px-4 py-3">Miembro</td><td className="px-4 py-3">{new Date(m.joinedAt).toLocaleDateString("es-CO",{timeZone:"America/Bogota"})}</td></tr>)}</tbody>
      </table>
      {!result.items.length && <p className="p-6 text-center text-muted">No encontramos miembros para estos filtros.</p>}
    </div>
    <nav aria-label="Páginas de clientes" className="mt-4 flex items-center justify-between gap-3">
      {page>1?<Link className="btn-secondary" href={queryLink(q,tier,page-1)}>Anterior</Link>:<span/>}
      <span className="text-sm">Página {result.page}</span>
      {result.hasNext?<Link className="btn-secondary" href={queryLink(q,tier,page+1)}>Siguiente</Link>:<span/>}
    </nav>
  </>;
}
