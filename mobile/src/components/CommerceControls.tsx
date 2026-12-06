import { useState } from "react";
import { Linking, Platform, Pressable, View } from "react-native";
import { palette as c } from "@/constants/loyloop";
import {
  Button,
  Icon,
  SettingRow,
  Sheet,
  Txt,
  ui,
} from "@/components/ui/loyloop";
import { externalMapUrls } from "@/lib/mvp-membership";
import type { BusinessDetail } from "@/lib/loyloop-data";
export const sortOptions = [
  "Más usados",
  "Nombre",
  "Mejor calificados",
  "Más cercanos",
] as const;
export type SortOrder = (typeof sortOptions)[number] | "Disponibles primero";
export function SortTrigger({
  value,
  onChange,
  options = sortOptions,
}: {
  value: SortOrder;
  onChange: (v: SortOrder) => void;
  options?: readonly SortOrder[];
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Pressable
        accessibilityRole="button"
        onPress={() => setOpen(true)}
        style={[
          ui.row,
          {
            alignSelf: "flex-start",
            paddingHorizontal: 14,
            paddingVertical: 9,
            borderRadius: 20,
            borderWidth: 1,
            borderColor: c.primary,
            backgroundColor: c.soft,
          },
        ]}
      >
        <Icon name="swap-vertical-outline" size={15} />
        <Txt size={11} weight="semibold">
          Ordenar por: {value}
        </Txt>
        <Icon name="chevron-down" size={13} />
      </Pressable>
      <Sheet visible={open} title="Ordenar por" onClose={() => setOpen(false)}>
        {options.map((option) => (
          <SettingRow
            key={option}
            icon={
              option === value ? "checkmark-circle-outline" : "ellipse-outline"
            }
            label={option}
            onPress={() => {
              onChange(option);
              setOpen(false);
            }}
          />
        ))}
      </Sheet>
    </>
  );
}
export function CategoryChip({
  label,
  active,
  onPress,
}: {
  label: string;
  active: boolean;
  onPress: () => void;
}) {
  const icon =
    label === "Cafés"
      ? "cafe-outline"
      : label === "Belleza"
        ? "cut-outline"
        : label === "Restaurantes"
          ? "restaurant-outline"
          : label === "Postres"
            ? "ice-cream-outline"
            : "grid-outline";
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ selected: active }}
      onPress={onPress}
      style={{
        minWidth: 65,
        padding: 12,
        gap: 7,
        alignItems: "center",
        backgroundColor: active ? "#F15361" : "#F6F7FA",
        borderRadius: 16,
      }}
    >
      <Icon name={icon} size={20} color={active ? "#fff" : c.ink} />
      <Txt size={10} weight="medium" color={active ? "#fff" : c.ink}>
        {label}
      </Txt>
    </Pressable>
  );
}
export function Locations({
  locations,
}: {
  locations: BusinessDetail["locations"];
}) {
  const [error, setError] = useState("");
  async function navigate(location: BusinessDetail["locations"][number]) {
    setError("");
    for (const target of externalMapUrls(location, Platform.OS)) {
      try { await Linking.openURL(target); return; } catch { /* Try the safe web fallback. */ }
    }
    setError("No pudimos abrir el mapa. Mantén presionada la dirección para copiarla.");
  }
  return (
    <View style={{ gap: 12 }}>
      {!locations.length && <Txt color={c.muted}>No hay sedes publicadas.</Txt>}
      {locations.map((location) => (
        <View key={location.id} style={[ui.card, { gap: 10 }]}>
          <View style={ui.row}>
            <Icon name="storefront-outline" />
            <Txt weight="bold" size={17} style={{ flex: 1 }}>
              {location.name}
            </Txt>
            {location.distance != null && (
              <Txt color={c.muted} size={11}>
                {location.distance} km
              </Txt>
            )}
          </View>
          <Txt selectable accessibilityLabel={`Dirección: ${location.address}. Mantén presionado para copiar.`} color={c.muted} size={12}>
            {location.address}
          </Txt>
          {!location.hours && <Txt size={11} color={c.muted}>Horario no publicado</Txt>}
          {location.hours && (
            <Txt size={11} color="#008957">
              Horario · {location.hours}
            </Txt>
          )}
          <Txt size={11} color={c.muted}>Mantén presionada la dirección para copiarla.</Txt>
          <Button
            title="Cómo llegar"
            icon="navigate-outline"
            variant="secondary"
            onPress={() => navigate(location)}
          />
        </View>
      ))}
      {!!error && <Txt color="#B83149">{error}</Txt>}
    </View>
  );
}
