"use client";
import {useEffect,useState} from "react";
import {useRouter} from "next/navigation";
type Policy={version:number;thresholds:number[];effectiveFrom:string|null};
export function LocalTierSettings({businessId}:{businessId:string}) {
  const router=useRouter();
  const [policy,setPolicy]=useState<Policy|null>(null);
  const [values,setValues]=useState<string[]>([]);
  const [message,setMessage]=useState("");
  const [busy,setBusy]=useState(false);
  const url=`/api/backend/v1/businesses/${businessId}/tier-rules/`;
  async function load() {
    try {const res=await fetch(url,{cache:"no-store"});if(!res.ok)throw Error();const data=await res.json() as Policy;setPolicy(data);setValues(data.thresholds.map(String));}
    catch {setMessage("No pudimos cargar la regla de niveles.");}
  }
  useEffect(()=>{void load();},[businessId]);
  async function save(e:React.FormEvent) {
    e.preventDefault();if(!policy || busy)return;
    const thresholds=values.map(Number);
    if(thresholds.some(v=>!Number.isSafeInteger(v)||v<1||v>2147483647)||!(thresholds[0]<thresholds[1]&&thresholds[1]<thresholds[2])){setMessage("Introduce tres umbrales enteros positivos y crecientes.");return;}
    setBusy(true);setMessage("");
    try {
      const response=await fetch(url,{method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify({expectedVersion:policy.version,thresholds})});
      if(response.status===409){setMessage("La regla cambió. Se cargó su versión vigente; revisa los valores.");await load();return;}
      if(!response.ok)throw Error();
      const data=await response.json() as Policy;setPolicy(data);setValues(data.thresholds.map(String));setMessage("Regla guardada; se conservan los puntos y movimientos históricos.");router.refresh();
    } catch {setMessage("No pudimos guardar la regla. Verifica tu sesión y permisos.");} finally {setBusy(false);}
  }
  return <details className="mt-4 rounded-lg border border-line bg-white p-4"><summary className="cursor-pointer font-bold">Configurar niveles locales</summary>
    <p className="mt-2 text-sm text-muted">Versión {policy?.version??"—"}. Cambiar umbrales no modifica puntos ni canjes históricos.</p>
    {policy?<form onSubmit={save} className="mt-3 grid gap-3 sm:grid-cols-3">{["Frecuente","Distinguido","VIP"].map((level,i)=><label key={level} className="grid gap-1 text-sm font-bold">{level}<input type="number" required min={1} max={2147483647} step={1} disabled={busy} value={values[i]??""} onChange={e=>setValues(old=>old.map((v,j)=>i===j?e.target.value:v))} className="rounded-lg border border-line px-3 py-2 font-normal"/></label>)}<button type="submit" className="btn-primary" disabled={busy}>{busy?"Guardando…":"Guardar nueva versión"}</button></form>:<button type="button" className="btn-secondary mt-2" onClick={load}>Reintentar</button>}
    {values.length === 3 && values.every((value, i) =>
      /^[1-9][0-9]*$/.test(value) && (i === 0 || Number(value) > Number(values[i - 1]))) && (
      <ul className="mt-3 space-y-1 text-sm text-muted" aria-label="Vista previa de niveles">
        {values.map((value, i) => <li key={i}>{Number(value) - 1} → {value} puntos: {
          ["Miembro → Frecuente", "Frecuente → Distinguido", "Distinguido → VIP"][i]
        }</li>)}
      </ul>
    )}
    {message&&<p role="status" className="mt-2 text-sm">{message}</p>}
  </details>;
}
