export function localProgress(points: number) {
  const levels = [{at:0,name:"Miembro"},{at:100,name:"Frecuente"},{at:250,name:"Distinguido"},{at:500,name:"VIP"}];
  const safe = Number.isFinite(points) ? Math.max(0,points) : 0;
  const next = levels.find(level=>level.at>safe);
  const current = [...levels].reverse().find(level=>level.at<=safe)!;
  return {tier:current.name,nextTier:next?.name??null,remaining:next?next.at-safe:null};
}
export function identityDeadline(startedAt:number, expiresInSeconds:number) {
  if (!Number.isFinite(startedAt) || !Number.isInteger(expiresInSeconds) || expiresInSeconds<1 || expiresInSeconds>90)
    throw new Error("El servidor devolvió una vigencia inválida.");
  return startedAt+expiresInSeconds*1000;
}
export function externalMapUrls(location:{latitude?:number|null;longitude?:number|null;address:string}, platform:string) {
  const {latitude,longitude}=location;
  const valid=typeof latitude==="number" && Number.isFinite(latitude) && Math.abs(latitude)<=90 &&
    typeof longitude==="number" && Number.isFinite(longitude) && Math.abs(longitude)<=180;
  const address=location.address.trim();
  if(!valid && !address) return [];
  const query=encodeURIComponent(valid?`${latitude},${longitude}`:address);
  const google=`https://www.google.com/maps/search/?api=1&query=${query}`;
  return platform==="ios"?[`https://maps.apple.com/?q=${query}`,google]:[google];
}
