import { businessApi } from "./business-api";
import AsyncStorage from "@react-native-async-storage/async-storage";
import { createBusinessApi } from "./business-api-client";
import { recoveryAuth, supabase } from "@/lib/supabase";
import { isDemo } from "@/lib/loyloop-data";
export type ProfileField = "name" | "phone" | "birthDate" | "avatar";
export async function updateProfile(field: ProfileField, value: string) {
  if (isDemo) {
    const saved = JSON.parse(
      (await AsyncStorage.getItem("loyloop.demo.profile")) || "{}",
    );
    await AsyncStorage.setItem(
      "loyloop.demo.profile",
      JSON.stringify({ ...saved, [field]: value }),
    );
    return;
  }
  if (field === "name" || field === "phone") {
    await businessApi("/v1/me/profile/", "PATCH", field === "name" ? { fullName: value } : { phone: value });
    return;
  }
  const map = {
    name: "full_name",
    phone: "phone",
    birthDate: "birth_date",
    avatar: "avatar_url",
  };
  const { error } = await supabase.auth.updateUser({
    data: { [map[field]]: value },
  });
  if (error) throw error;
}
export async function requestEmailChange(email: string) {
  if (isDemo)
    throw new Error(
      "Inicia sesión con una cuenta real para verificar un correo.",
    );
  const readiness=await businessApi<{ready:boolean}>("/account/readiness/");
  if(!readiness.ready) throw new Error("El servicio de perfil se esta actualizando. Intenta mas tarde.");
  const { error } = await supabase.auth.updateUser({
    email: email.trim().toLowerCase(),
  });
  if (error) throw error;
}
export async function verifyEmailChange(email: string, token: string) {
  const { data, error } = await supabase.auth.verifyOtp({
    email: email.trim().toLowerCase(),
    token: token.trim(),
    type: "email_change",
  });
  if (error) throw error;
  // Secure email change can require confirmation from both email addresses.
  if (data.user?.email?.toLowerCase() !== email.trim().toLowerCase())
    throw new Error(
      "Confirma también el cambio desde tu correo anterior y vuelve a intentarlo.",
    );
}
export { changePassword as updatePassword } from "./auth";
export async function uploadAvatar(base64: string) {
  if (isDemo) {
    await updateProfile("avatar", `data:image/jpeg;base64,${base64}`);
    return;
  }
  const { url } = await businessApi<{ url: string }>("/v1/me/avatar/", "POST", {
    filename: "avatar.jpg",
    contentType: "image/jpeg",
    dataBase64: base64,
  });
  await updateProfile("avatar", url);
}
export async function deleteAccount(password: string) {
  if (isDemo) throw new Error("La cuenta de demostración no se puede eliminar.");
  const { data: { session } } = await supabase.auth.getSession();
  const email = session?.user.email;
  if (!session || !email) throw new Error("Inicia sesión para eliminar tu cuenta.");
  if (!password) throw new Error("Ingresa tu contraseña actual.");
  await businessApi("/v1/auth/guard/", "POST", { action: "login", email });
  const { data, error } = await recoveryAuth.signInWithPassword({ email, password });
  const verified = data.session;
  try {
    if (error || !verified || verified.user.id !== session.user.id) {
      throw new Error("No pudimos verificar tu contraseña.");
    }
    const request = createBusinessApi(process.env.EXPO_PUBLIC_LOYLOOP_API_URL || "", async () => verified.access_token);
    await request("/v1/me/account/deletion-check/", "POST", {});
    if (session.user.user_metadata.avatar_url) await request("/v1/me/avatar/", "DELETE");
    await request("/v1/me/account/", "DELETE");
    await supabase.auth.signOut({ scope: "local" });
  } finally {
    if (verified) await recoveryAuth.signOut({ scope: "local" }).catch(() => {});
  }
}
