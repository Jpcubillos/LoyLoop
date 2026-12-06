// Prevent CSV formula execution and quote all values. No email, phone or auth IDs.
export function csvCell(value: string | number): string {
  let text=String(value);
  if (/^[\s\uFEFF]*[=+@-]/.test(text) || /^[\t\r\n]/.test(text)) text="'"+text;
  return '"'+text.replace(/"/g,'""')+'"';
}
export function membershipCsv(rows: {customerName:string;tier:string;pointsAccumulated:number;stamps:number}[]):string {
  return [["Cliente","Nivel","Puntos acumulados","Sellos activos"],...rows.map(m=>[m.customerName,m.tier,m.pointsAccumulated,m.stamps])].map(row=>row.map(csvCell).join(",")).join("\r\n");
}
