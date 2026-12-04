import type { SupabaseClient } from "@supabase/supabase-js";
import {
  authErrorMessage,
  isNeutralEmailResponse,
  normalizeEmail,
  validateEmail,
  validateNewPassword,
} from "./auth-rules";
type AuthClient = Pick<SupabaseClient, "auth">;

export type SessionRevoker = (
  scope: "local" | "global",
  reason: "logout" | "recovery" | "password_change",
  accessToken?: string,
) => Promise<void>;

export function createCustomerAuth(
  client: AuthClient,
  configured: boolean,
  recoveryAuth = client.auth,
  bootstrapIdentity?: () => Promise<string | null>,
  revokeSession?: SessionRevoker,
  guardAuth?: (action: "login" | "signup" | "recovery" | "resend", email: string) => Promise<void>,
) {
  function requireService() {
    if (!configured)
      throw new Error("El acceso no está disponible. Inténtalo más tarde.");
  }
  async function prepareIdentity() {
    try {
      if (!bootstrapIdentity || !await bootstrapIdentity()) throw new Error("Missing backend identity");
    } catch {
      await client.auth.signOut({ scope: "local" });
      throw new Error("No pudimos preparar tu perfil. Intenta mas tarde o contacta con soporte.");
    }
  }
  return {
    async signIn(email: string, password: string) {
      requireService();
      validateEmail(email);
      if (!password) throw new Error("Ingresa tu contraseña.");
      await guardAuth?.("login", normalizeEmail(email));
      const { data, error } = await client.auth.signInWithPassword({
        email: normalizeEmail(email),
        password,
      });
      if (error || !data.session)
        throw new Error(authErrorMessage(error, "signin"));
      await prepareIdentity();
      return data.session;
    },
    async signUp(
      email: string,
      password: string,
      confirmation: string,
      name: string,
    ) {
      requireService();
      validateEmail(email);
      validateNewPassword(password, confirmation);
      await guardAuth?.("signup", normalizeEmail(email));
      const { data, error } = await client.auth.signUp({
        email: normalizeEmail(email),
        password,
        options: { data: { full_name: name.trim() } },
      });
      if (error && !isNeutralEmailResponse(error))
        throw new Error(authErrorMessage(error, "signup"));
      // Supabase can obfuscate an existing account: never inspect identities.
      if (data?.session) await prepareIdentity();
      return data?.session ?? null;
    },
    async confirmRegistration(email: string, token: string) {
      requireService();
      validateEmail(email);
      if (!/^\d{6,10}$/.test(token.trim()))
        throw new Error("Ingresa el código numérico de tu correo.");
      const { data, error } = await client.auth.verifyOtp({
        email: normalizeEmail(email),
        token: token.trim(),
        type: "signup",
      });
      if (error || !data.session)
        throw new Error(authErrorMessage(error, "verify"));
      await prepareIdentity();
      return data.session;
    },
    async resendRegistration(email: string) {
      requireService();
      validateEmail(email);
      await guardAuth?.("resend", normalizeEmail(email));
      const { error } = await client.auth.resend({
        type: "signup",
        email: normalizeEmail(email),
      });
      if (error && !isNeutralEmailResponse(error))
        throw new Error(authErrorMessage(error, "signup"));
    },
    async requestRecovery(email: string) {
      requireService();
      validateEmail(email);
      await guardAuth?.("recovery", normalizeEmail(email));
      const { error } = await recoveryAuth.resetPasswordForEmail(
        normalizeEmail(email),
      );
      if (error && !isNeutralEmailResponse(error))
        throw new Error(authErrorMessage(error, "recovery"));
    },
    async recoverPassword(
      email: string,
      token: string,
      password: string,
      confirmation: string,
    ) {
      requireService();
      validateEmail(email);
      validateNewPassword(password, confirmation);
      if (!/^\d{6,10}$/.test(token.trim()))
        throw new Error("Ingresa el código numérico de tu correo.");
      const { data, error } = await recoveryAuth.verifyOtp({
        email: normalizeEmail(email),
        token: token.trim(),
        type: "recovery",
      });
      if (error || !data.session)
        throw new Error(authErrorMessage(error, "verify"));
      try {
        const updated = await recoveryAuth.updateUser({ password });
        if (updated.error)
          throw new Error(authErrorMessage(updated.error, "password"));
      } finally {
        // Recovery never leaves a temporary session available as normal access.
        if (revokeSession) {
          await revokeSession("global", "recovery", data.session.access_token).catch(() => {});
        }
        const result = await recoveryAuth.signOut({ scope: "global" });
        if (result.error) await recoveryAuth.signOut({ scope: "local" });
        if (recoveryAuth !== client.auth) {
          const current = await client.auth.getSession();
          if (current.data.session?.user.id === data.session.user.id) {
            const cleared = await client.auth.signOut({ scope: "local" });
            if (cleared.error)
              throw new Error(authErrorMessage(cleared.error, "signout"));
          }
        }
      }
    },
    async changePassword(current: string, next: string) {
      requireService();
      const { data } = await client.auth.getSession();
      const email = data.session?.user.email;
      if (!email) throw new Error("Inicia sesión para cambiar tu contraseña.");
      await guardAuth?.("login", email);
      const confirmed = await client.auth.signInWithPassword({ email, password: current });
      if (confirmed.error || !confirmed.data.session)
        throw new Error("La contraseña actual no es correcta.");
      const { error } = await client.auth.updateUser({ password: next });
      if (error) throw new Error(authErrorMessage(error, "password"));

      const backendRevoked = await (revokeSession?.("global", "password_change")
        .then(() => true)
        .catch(() => false) ?? Promise.resolve(true));
      const signedOut = await client.auth.signOut({ scope: "global" });
      if (signedOut.error) await client.auth.signOut({ scope: "local" });
      if (!backendRevoked || signedOut.error)
        throw new Error("La contraseña cambió, pero no pudimos confirmar el cierre de todas las sesiones.");
    },
    async signOut() {
      if (revokeSession) {
        await revokeSession("local", "logout").catch(() => {});
      }
      const { error } = await client.auth.signOut({ scope: "local" });
      return {
        error: error ? new Error(authErrorMessage(error, "signout")) : null,
      };
    },
    async verifyMfaCode(factorId: string, code: string) {
      requireService();
      const normalized = code.trim();
      if (!/^\d{6}$/.test(normalized)) {
        throw new Error("Ingresa el código de 6 dígitos de tu autenticador.");
      }
      const mfa = (client.auth as AuthClient["auth"] & { mfa?: any }).mfa;
      if (!mfa) throw new Error("MFA no disponible en este cliente.");
      const { data: challenge, error: chErr } = await mfa.challenge({ factorId });
      if (chErr || !challenge) throw new Error("No pudimos iniciar el reto MFA.");
      const { error: verErr } = await mfa.verify({
        factorId,
        challengeId: challenge.id,
        code: normalized,
      });
      if (verErr) throw new Error("Código incorrecto o vencido.");
    },
  };
}
