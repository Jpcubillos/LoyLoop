import { router } from "expo-router";
import { Button, Header, Screen, Txt } from "@/components/ui/loyloop";
import { palette as c } from "@/constants/loyloop";
export default function QrActions() {
  return <Screen tabs={false}>
    <Header title="Código QR" subtitle="Elige qué necesitas hacer" back />
    <Button title="Identificarme en un comercio" icon="qr-code-outline" onPress={()=>router.replace("/identificacion")} />
    <Txt color={c.muted}>Presenta tu código temporal para que el comercio registre una visita o compra.</Txt>
    <Button title="Usar un beneficio" icon="gift-outline" variant="secondary" onPress={()=>router.replace("/recompensas")} />
    <Txt color={c.muted}>Selecciona una recompensa o promoción elegible para generar su código de canje.</Txt>
    <Button title="Escanear QR del comercio" icon="camera-outline" variant="secondary" onPress={()=>router.replace("/escanear")} />
  </Screen>;
}
