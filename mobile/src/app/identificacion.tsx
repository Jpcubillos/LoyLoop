import { router, useLocalSearchParams, useFocusEffect } from "expo-router";
import { useCallback, useEffect, useRef, useState } from "react";
import { View } from "react-native";
import { Button, Feedback, Header, Screen, Txt, ui } from "@/components/ui/loyloop";
import { LocalQrCode } from "@/components/QRClaimCard";
import { palette as c } from "@/constants/loyloop";
import { getBusinesses, isDemo } from "@/lib/loyloop-data";
import { useResource } from "@/hooks/use-resource";
import { businessApi } from "@/lib/business-api";
import { identityDeadline } from "@/lib/mvp-membership";
import { supabase } from "@/lib/supabase";
type Identity = {token:string;manualCode:string;businessId:string;membershipId:string;expiresInSeconds:number};
export default function IdentificationScreen() {
  const {businessId}=useLocalSearchParams<{businessId?:string}>();
  const load=useCallback(()=>getBusinesses({membership:"member"}),[]);
  const {data,loading,error,reload}=useResource(load);
  const [selected,setSelected]=useState(businessId??"");
  const [code,setCode]=useState<(Identity & {deadline:number})|null>(null);
  const [now,setNow]=useState(Date.now());
  const [busy,setBusy]=useState(false);
  const [failure,setFailure]=useState("");
  const generation=useRef(0);
  const lock=useRef(false);
  useFocusEffect(useCallback(()=>{
    const clear=()=>{generation.current++;lock.current=false;setCode(null);setBusy(false);};
    clear();
    const {data:{subscription}}=supabase.auth.onAuthStateChange(event=>{
      if(event==="SIGNED_OUT" || event==="SIGNED_IN") clear();
    });
    return ()=>{generation.current++;lock.current=false;subscription.unsubscribe();};
  },[]));
  useEffect(()=>{const timer=setInterval(()=>setNow(Date.now()),500);return ()=>clearInterval(timer);},[]);
  const member=data?.find(b=>b.id===selected && b.isMember);
  const remaining=code?Math.max(0,Math.ceil((code.deadline-now)/1000)):0;
  async function generate() {
    if(!member || lock.current || isDemo) return;
    lock.current=true;setBusy(true);setFailure("");setCode(null);
    const current=++generation.current;
    const started=Date.now();
    try {
      const value=await businessApi<Identity>("/v1/identity/issue/","POST",{businessId:member.id});
      if(value.businessId!==member.id || !/^[A-Za-z0-9_-]{30,128}$/.test(value.token) || !/^\d{16}$/.test(value.manualCode)) throw new Error("Respuesta de identificación inválida.");
      const deadline=identityDeadline(started,value.expiresInSeconds);
      if(current===generation.current){setNow(Date.now());setCode({...value,deadline});}
    } catch(err) {if(current===generation.current)setFailure(err instanceof Error?err.message:"No pudimos generar tu QR.");}
    finally {if(current===generation.current){lock.current=false;setBusy(false);}}
  }
  return <Screen tabs={false}>
    <Header title="Identificarme" subtitle="Código temporal de un solo uso. No es un canje." back />
    <Feedback loading={loading} error={error} retry={reload}/>
    {isDemo && <Txt color={c.muted}>La identificación real requiere una sesión y el backend Django.</Txt>}
    {!loading && !error && data?.length===0 && <><Txt>No tienes membresías disponibles.</Txt><Button title="Explorar comercios" onPress={()=>router.replace("/comercios")}/></>}
    {data?.filter(b=>b.isMember && b.isAvailable!==false).map(b=><Button key={b.id} title={b.name+(selected===b.id?" ✓":"")} variant={selected===b.id?"primary":"secondary"} disabled={busy} onPress={()=>{setSelected(b.id);setCode(null);setFailure("");}}/>)}
    <Feedback loading={busy} error={failure}/>
    {code && remaining>0 && member && code.businessId===member.id ? <View style={[ui.card,{alignItems:"center",gap:14}]}>
      <LocalQrCode value={code.token}/>
      <Txt weight="bold">{member.name}</Txt>
      <Txt selectable accessibilityLabel={`Código manual ${code.manualCode.split("").join(" ")}`} weight="bold" size={20}>{code.manualCode}</Txt>
      <Txt color={c.cta}>Expira en {remaining} s</Txt>
      <Txt color={c.muted} size={12}>El registro de la visita depende de la confirmación del comercio. Mostrar el QR no acredita puntos ni sellos.</Txt>
    </View> : <Button title={code?"Generar otro QR":"Generar QR"} disabled={!member || member.isAvailable===false || isDemo} loading={busy} onPress={generate}/>}
    {failure && <Button title="Iniciar sesión" variant="secondary" onPress={()=>router.push("/login")}/>}
  </Screen>;
}
