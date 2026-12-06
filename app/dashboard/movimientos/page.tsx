import { backendRequest, dashboardBusiness } from "@/lib/backend/server";
import { revalidatePath } from "next/cache";

type Movement = {id:string;membershipCustomerId:string;activityType:string;status:string;pointsAwarded:number;stampsAwarded:number;xpAwarded:number;actorId:string;reversedBy:string|null;locationSnapshot:{name?:string}|null;reversedAt:string|null;reversalReason:string|null;createdAt:string};
async function reverse(form: FormData) {
  "use server";
  const business=await dashboardBusiness();
  const id=String(form.get("id")??"");
  const reason=String(form.get("reason")??"").trim();
  if(!/^[a-f0-9-]{36}$/i.test(id)||reason.length<5||reason.length>200)throw new Error("Revisa la actividad y el motivo.");
  await backendRequest(`/v1/businesses/${business.id}/activities/${id}/reverse/`,"POST",{reason});
  revalidatePath("/dashboard/movimientos");
}
const date=(value:string)=>new Date(value).toLocaleString("es-CO",{timeZone:"America/Bogota"});
export default async function Movements() {
  const business=await dashboardBusiness();
  const rows=await backendRequest<Movement[]>(`/v1/businesses/${business.id}/activities/`);
  return <section className="space-y-4">
    <header><h1 className="text-2xl font-black">Movimientos y correcciones</h1><p className="text-muted">Últimas 100 actividades. Un reverso excepcional conserva la operación original y compensa sus efectos. No es un canje ni un gasto de puntos.</p></header>
    {!rows.length&&<p className="rounded-lg border p-4">No hay actividades registradas.</p>}
    {rows.map(row=><article key={row.id} className="rounded-xl border border-line bg-white p-4">
      <div className="flex flex-wrap justify-between gap-3"><div><h2 className="font-black">{row.activityType==="visit"?"Visita":"Compra"} · {row.status==="reversed"?"Reversada":"Confirmada"}</h2><p className="text-xs text-muted">{date(row.createdAt)} · {row.locationSnapshot?.name??"Sin sede histórica"}</p></div><p className="font-semibold">{row.pointsAwarded} puntos · {row.stampsAwarded} sellos · {row.xpAwarded} XP global</p></div>
      <details className="mt-3 text-xs text-muted"><summary>Identificadores de auditoría</summary><p className="break-all">Actividad: {row.id}</p><p className="break-all">Actor: {row.actorId}</p><p className="break-all">Cliente: {row.membershipCustomerId}</p></details>
      {row.reversedAt?<p className="mt-3 text-sm">Reverso: {row.reversalReason} · {date(row.reversedAt)} · Actor: {row.reversedBy}</p>:<form action={reverse} className="mt-3 flex flex-wrap items-end gap-2"><input type="hidden" name="id" value={row.id}/><label className="grid flex-1 gap-1 text-sm font-bold">Motivo excepcional<input name="reason" required minLength={5} maxLength={200} className="rounded-lg border p-2 font-normal" placeholder="Describe el error o fraude comprobado"/></label><label className="flex items-center gap-1 text-xs"><input type="checkbox" required/> Confirmo el reverso</label><button className="btn-secondary">Reversar</button></form>}
    </article>)}
  </section>;
}
