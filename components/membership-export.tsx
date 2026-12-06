"use client";
import { Download } from "lucide-react";
import { membershipCsv } from "@/lib/membership-csv";
type Member = {customerName:string;tier:string;pointsAccumulated:number;stamps:number};
export function MembershipExport({members}:{members:Member[]}) {
  function download() {
    const url=URL.createObjectURL(new Blob(["\uFEFF",membershipCsv(members)],{type:"text/csv;charset=utf-8"}));
    const link=document.createElement("a");
    link.href=url; link.download="loyloop-miembros-pagina.csv";link.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  return <button type="button" className="btn-secondary" disabled={!members.length} onClick={download}><Download className="h-4 w-4"/>Exportar página</button>;
}
