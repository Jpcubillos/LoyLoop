import { currentCustomerId } from "./customer-identity";
import { businessApi } from "./business-api";
import { supabase } from "@/lib/supabase";
import { isSupabaseConfigured, recoveryAuth } from "@/lib/supabase";
import { createCustomerAuth } from "@/lib/auth-service";

async function revokeBackendSession(
  scope: "local" | "global",
  reason: "logout" | "recovery",
) {
  await businessApi("/v1/session/revoke/", "POST", { scope, reason });
}

const customerAuth = createCustomerAuth(
  supabase,
  isSupabaseConfigured,
  recoveryAuth,
  currentCustomerId,
  revokeBackendSession,
);
export const signInWithEmail = customerAuth.signIn;
export const signUpWithEmail = customerAuth.signUp;
export const confirmRegistration = customerAuth.confirmRegistration;
export const resendRegistration = customerAuth.resendRegistration;
export const requestRecovery = customerAuth.requestRecovery;
export const recoverPassword = customerAuth.recoverPassword;
export const signOut = customerAuth.signOut;
export const verifyMfaCode = customerAuth.verifyMfaCode;

export async function getCurrentSession() {
  const { data, error } = await supabase.auth.getSession();
  if (error) throw error;
  return data.session;
}
