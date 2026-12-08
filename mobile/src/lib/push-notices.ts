import Constants from "expo-constants";
import { Platform } from "react-native";

import { businessApi } from "./business-api";

const endpoint = "/v1/me/notices/push/";
export const nativePushAvailable = Platform.OS === "ios" || Platform.OS === "android";

export async function enablePushNotices() {
  if (!nativePushAvailable) throw new Error("Los avisos push se activan desde la aplicación móvil.");
  const notifications = await import("expo-notifications");
  if (Platform.OS === "android") {
    await notifications.setNotificationChannelAsync("loyloop-activity", {
      name: "Actividad de LoyLoop",
      importance: notifications.AndroidImportance.DEFAULT,
    });
  }
  const current = await notifications.getPermissionsAsync();
  const permission = current.granted ? current : await notifications.requestPermissionsAsync();
  if (!permission.granted) {
    throw new Error("Activa el permiso de notificaciones en los ajustes del dispositivo. Tus avisos siguen disponibles en la app.");
  }
  const projectId = Constants.expoConfig?.extra?.eas?.projectId ?? Constants.easConfig?.projectId;
  if (typeof projectId !== "string") throw new Error("Esta compilación no tiene configurados los avisos push.");
  const { data: token } = await notifications.getExpoPushTokenAsync({ projectId });
  await businessApi(endpoint, "POST", { token });
}

export async function disablePushNotices() {
  await businessApi(endpoint, "DELETE");
}
