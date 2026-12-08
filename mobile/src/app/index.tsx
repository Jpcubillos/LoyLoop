import { Image } from "expo-image";
import { router } from "expo-router";
import { ScrollView, View } from "react-native";
import { useState } from "react";
import { CommerceCard } from "@/components/CommerceCard";
import { LevelBenefitCard } from "@/components/LevelBenefitCard";
import { MissionCard, PromotionCard, RewardCard } from "@/components/RewardCard";
import { ScanQrCta } from "@/components/ScanQrCta";
import {
  BrandCard,
  Button,
  Empty,
  Feedback,
  Icon,
  IconButton,
  Screen,
  SectionHeader,
  Sheet,
  Txt,
  ui,
} from "@/components/ui/loyloop";
import { artwork, palette as c } from "@/constants/loyloop";
import { useResource } from "@/hooks/use-resource";
import { getBusinesses, getRewards, getUserProfile, isDemo } from "@/lib/loyloop-data";
import { getCurrentSession } from "@/lib/auth";
import { businessApi } from "@/lib/business-api";
import { disablePushNotices, enablePushNotices, nativePushAvailable } from "@/lib/push-notices";
import { homeSections } from "@/lib/home-sections";
const isV1 = process.env.EXPO_PUBLIC_LOYLOOP_PHASE === "v1";
const catalogLoader = () => getBusinesses();
type Inbox = { enabled: boolean; items: { id: string; title: string; businessName: string; createdAt: string; pointsAwarded: number; stampsAwarded: number }[] };
async function loadNotices(): Promise<Inbox | null> {
  if (isDemo || !(await getCurrentSession())) return null;
  const result = await businessApi<Inbox>("/v1/me/notices/");
  if (typeof result.enabled !== "boolean" || !Array.isArray(result.items)) {
    throw new Error("No pudimos cargar tus novedades.");
  }
  return result;
}
async function loadPushPreference() {
  if (isDemo || !nativePushAvailable || !(await getCurrentSession())) return null;
  return businessApi<{ enabled: boolean; available: boolean }>("/v1/me/notices/push/");
}
const hasMemberSession = async () => isDemo || Boolean(await getCurrentSession());
const membershipsLoader = async () => await hasMemberSession() ? getBusinesses({ membership: "member" }) : [];
const offersLoader = async () => await hasMemberSession() ? getRewards() : [];
export default function HomeScreen() {
  const catalog = useResource(catalogLoader);
  const memberships = useResource(membershipsLoader);
  const profile = useResource(getUserProfile);
  const offers = useResource(offersLoader);
  const inbox = useResource(loadNotices);
  const push = useResource(loadPushPreference);
  const [notice, setNotice] = useState(false);
  const [savingNotices, setSavingNotices] = useState(false);
  const [noticeError, setNoticeError] = useState("");
  async function updateNotices() {
    if (!inbox.data || savingNotices) return;
    setSavingNotices(true);
    setNoticeError("");
    try {
      await businessApi("/v1/me/notices/", "PATCH", { enabled: !inbox.data.enabled });
      await inbox.reload();
    } catch {
      setNoticeError("No pudimos actualizar tus preferencias.");
    } finally {
      setSavingNotices(false);
    }
  }
  async function updatePush() {
    if (!push.data || savingNotices) return;
    setSavingNotices(true);
    setNoticeError("");
    try {
      if (push.data.enabled) await disablePushNotices();
      else await enablePushNotices();
      await push.reload();
    } catch (error) {
      setNoticeError(error instanceof Error ? error.message : "No pudimos cambiar los avisos push.");
    } finally {
      setSavingNotices(false);
    }
  }
  const explore = () =>
    router.push({ pathname: "/comercios", params: { tab: "explorar" } });
  const { recommended, trending } = homeSections(catalog.data ?? []);
  const benefits = (offers.data ?? []).filter((offer) => offer.kind !== "mission" && offer.available).slice(0, 4);
  const missions = isV1 ? (offers.data ?? []).filter((offer) => offer.kind === "mission") : [];
  return (
    <Screen background={c.canvas} padding={18}>
      <View
        style={[ui.row, { justifyContent: "space-between", marginBottom: 8 }]}
      >
        <View style={{ flex: 1 }}>
          <Txt size={22} weight="bold">
            ¡Hola, {profile.data?.name?.split(" ")[0] ?? "Explorador"}!
          </Txt>
          <Txt size={11} color={c.muted}>
            Qué bueno verte de nuevo
          </Txt>
        </View>
        <IconButton
          name="notifications-outline"
          label="Novedades"
          onPress={() => setNotice(true)}
        />
      </View>
      <Feedback loading={catalog.loading && !catalog.data} error={catalog.error} retry={catalog.reload} />
      {!!recommended.length && (
        <BrandCard style={{ gap: 14, padding: 20 }}>
          <View style={[ui.row, { minHeight: 84 }]}>
            <Txt
              color="#fff"
              size={26}
              weight="bold"
              style={{ flex: 1, lineHeight: 31 }}
            >
              Recomendados{"\n"}para ti
            </Txt>
            <Image
              source={artwork.discover}
              contentFit="contain"
              style={{ width: 88, height: 85 }}
            />
          </View>
          <View style={{ gap: 4 }}>
            {recommended.map((b) => (
              <CommerceCard key={b.id} business={b} variant="compact" />
            ))}
          </View>
          <Button
            title="Descubrir más comercios   →"
            onPress={explore}
            style={{
              backgroundColor: "#FFFFFF20",
              borderWidth: 1,
              borderColor: "#FFFFFF66",
            }}
          />
          <View style={[ui.row, { justifyContent: "center" }]}>
            <Icon name="sparkles-outline" color="#fff" size={15} />
            <Txt color="#fff" size={10}>
              Nuevos lugares para disfrutar
            </Txt>
          </View>
        </BrandCard>
      )}
      {catalog.data && !recommended.length && (
        <Empty title="Sin recomendaciones por ahora" description="Cuando haya comercios disponibles podrás descubrirlos aquí." />
      )}
      <ScanQrCta onPress={() => router.push("/escanear")} />
      <View style={{ gap: 14 }}>
        <SectionHeader title="Beneficios de tu nivel LoyLoop" compact />
        <Feedback loading={profile.loading} error={profile.error} retry={profile.reload} />
        {profile.data && <LevelBenefitCard profile={profile.data} variant="home" />}
      </View>
      <View style={{ gap: 16 }}>
        <SectionHeader
          title="Tus comercios"
          compact
          action="Ver todos →"
          onPress={() => router.push("/comercios")}
        />
        <ScrollView
          horizontal
          showsHorizontalScrollIndicator={false}
          contentContainerStyle={{ gap: 12 }}
        >
          {(memberships.data ?? []).map((b) => (
              <CommerceCard key={b.id} business={b} variant="bubble" />
            ))}
        </ScrollView>
        <Feedback loading={memberships.loading} error={memberships.error} retry={memberships.reload} />
        {memberships.data?.length === 0 && (
          <Empty
            title="Tu próximo lugar favorito te espera"
            description="Explora comercios y únete para empezar a disfrutar sus beneficios."
          />
        )}
      </View>
      <View style={{ gap: 15 }}>
        <SectionHeader
          title="En tendencia"
          compact
          action="Ver todos"
          onPress={explore}
        />
        <ScrollView
          horizontal
          showsHorizontalScrollIndicator={false}
          contentContainerStyle={{ gap: 8 }}
        >
          {trending.map((b) => (
            <CommerceCard key={b.id} business={b} variant="trending" />
          ))}
        </ScrollView>
        {catalog.data && !trending.length && (
          <Empty title="Sin comercios en tendencia" description="Explora el catálogo para descubrir lugares." />
        )}
      </View>
      <View style={{ gap: 14 }}>
          <SectionHeader
            title="Más beneficios"
            compact
            action="Ver todo →"
            onPress={() => router.push("/recompensas")}
          />
          <Feedback loading={offers.loading} error={offers.error} retry={offers.reload} />
          {offers.data && !benefits.length && (
            <Empty title="Sin beneficios disponibles" description="Cuando puedas usar un beneficio, lo verás aquí." />
          )}
          {benefits.map((offer) => offer.kind === "promotion" ? (
            <PromotionCard key={offer.id} offer={offer} />
          ) : <RewardCard key={offer.id} offer={offer} />)}
      </View>
      {!!missions.length && (
        <View style={{ gap: 12 }}>
          <SectionHeader
            title="Misiones V1 activas"
            compact
            action="Ver todas →"
            onPress={() => router.push("/recompensas")}
          />
          {missions.slice(0, 3).map((m) => (
            <MissionCard key={m.id} offer={m} />
          ))}
        </View>
      )}
      <Sheet
        visible={notice}
        title="Novedades"
        onClose={() => setNotice(false)}
      >
        <Feedback loading={inbox.loading} error={noticeError || inbox.error} retry={inbox.reload} />
        {inbox.data?.items.map((item) => <View key={item.id} style={ui.card}>
          <Txt weight="semibold">{item.title}</Txt>
          <Txt color={c.muted} size={12}>{item.businessName} · {new Date(item.createdAt).toLocaleDateString("es-CO")}</Txt>
          {item.pointsAwarded > 0 && <Txt size={12}>+{item.pointsAwarded} puntos acumulados</Txt>}
          {item.stampsAwarded > 0 && <Txt size={12}>+{item.stampsAwarded} sellos confirmados</Txt>}
        </View>)}
        {inbox.data === null && <Empty title="Sin avisos disponibles" description="Inicia sesión para consultar tus novedades." />}
        {inbox.data && !inbox.data.items.length && <Empty
          title={inbox.data.enabled ? "Todo al día" : "Avisos en la app desactivados"}
          description="Los avisos aparecen tras una unión, una actividad o un canje confirmados."
        />}
        {!isDemo && inbox.data && <Button
          title={inbox.data.enabled ? "Desactivar avisos en la app" : "Activar avisos en la app"}
          variant="secondary" loading={savingNotices} onPress={updateNotices}
        />}
        {!!push.error && <Feedback error={push.error} retry={push.reload} />}
        {push.data && (push.data.enabled || push.data.available) && <>
          <Txt size={12} color={c.muted}>Puedes activar avisos en este dispositivo. El buzón en la app seguirá disponible.</Txt>
          <Button title={push.data.enabled ? "Desactivar avisos push" : "Activar avisos push"}
            variant="secondary" loading={savingNotices} onPress={updatePush} />
        </>}
      </Sheet>
    </Screen>
  );
}
