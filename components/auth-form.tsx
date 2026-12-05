"use client";
import { syncBackendSession, backendClient } from "@/lib/backend/client";

import { useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Building2, KeyRound, ShieldCheck, Store, UserRound } from "lucide-react";
import { supabase } from "@/lib/supabase/client";
import { canAccessWorkspace, sanitizeNextPath, workspaceHome, type WorkspaceSession } from "@/lib/auth-access";

type AuthMode = "client" | "team" | "business";
type AuthStep = "credentials" | "mfa_verify" | "mfa_enroll" | "recovery_request" | "recovery_update";

type SessionInfo = WorkspaceSession;

const RECOVERY_NOTICE =
  "Si existe una cuenta asociada a ese correo, recibiras instrucciones para restablecer tu acceso.";

async function checkAuthGuard(action: "login" | "signup" | "recovery" | "resend" | "mfa_challenge", email: string) {
  const res = await fetch("/api/auth-guard", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action, email }),
  });
  if (res.status === 429) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.message || "Demasiados intentos. Espera unos minutos antes de volver a intentar.");
  }
}

export function AuthForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const [mode, setMode] = useState<AuthMode>("client");
  const [step, setStep] = useState<AuthStep>("credentials");
  const [clientAuthMode, setClientAuthMode] = useState<"login" | "signup">("signup");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [mfaCode, setMfaCode] = useState("");
  const [mfaFactorId, setMfaFactorId] = useState<string | null>(null);
  const [enrollQr, setEnrollQr] = useState<string | null>(null);
  const [enrollSecret, setEnrollSecret] = useState<string | null>(null);
  const [ownerName, setOwnerName] = useState("");
  const [businessName, setBusinessName] = useState("");
  const [phone, setPhone] = useState("");
  const [city, setCity] = useState("");
  const [category, setCategory] = useState("");
  const [leadMessage, setLeadMessage] = useState("");
  const [feedback, setFeedback] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const queryStep = searchParams.get("step");
    const queryMode = searchParams.get("mode");
    const reason = searchParams.get("reason");
    const reset = searchParams.get("reset");

    if (reason === "expired") {
      setFeedback("Tu sesion ha expirado o fue cerrada. Inicia sesion nuevamente.");
    } else if (reset === "ok") {
      setFeedback("Tu contrasena se actualizo y cerramos tus sesiones activas. Inicia sesion nuevamente.");
    }

    if (queryMode === "recovery") {
      setStep("recovery_update");
      return;
    }

    if (queryStep === "mfa") {
      setMode("team");
      void prepareMfaChallenge();
    }
  }, [searchParams]);

  async function ensureCustomerProfile() {
    await backendClient("/customer-identity/", "POST", {});
  }

  async function getAppUser() {
    return backendClient<SessionInfo>("/session/");
  }

  async function prepareMfaChallenge() {
    setLoading(true);
    setFeedback("");
    try {
      const { data: factorsData, error } = await supabase.auth.mfa.listFactors();
      if (error) throw new Error("No pudimos verificar tus factores de seguridad.");
      const verifiedTotp = factorsData?.totp?.find((f) => f.status === "verified");
      if (verifiedTotp) {
        setMfaFactorId(verifiedTotp.id);
        setStep("mfa_verify");
        return;
      }
      const { data: enrollData, error: enrollError } = await supabase.auth.mfa.enroll({
        factorType: "totp",
        friendlyName: "LoyLoop Authenticator",
      });
      if (enrollError || !enrollData) {
        throw new Error("No pudimos iniciar el enrolamiento MFA. Intenta nuevamente.");
      }
      setMfaFactorId(enrollData.id);
      setEnrollQr(enrollData.totp?.qr_code ?? null);
      setEnrollSecret(enrollData.totp?.secret ?? null);
      setStep("mfa_enroll");
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : "Error preparando MFA.");
    } finally {
      setLoading(false);
    }
  }

  async function finishAuthorizedNavigation(appUser: SessionInfo) {
    const fallbackPath = workspaceHome(appUser);
    const destination = sanitizeNextPath(searchParams.get("next"), fallbackPath);
    setFeedback("Sesion iniciada.");
    const route = new URL(destination, window.location.origin);
    router.push(route.origin === window.location.origin && canAccessWorkspace(route.pathname, appUser) ? destination : fallbackPath);
    router.refresh();
  }

  async function submitAuth() {
    if (loading) return;
    setLoading(true);
    setFeedback("");

    const cleanEmail = email.trim().toLowerCase();
    const isLogin = clientAuthMode === "login" || mode === "team";

    try {
      await checkAuthGuard(isLogin ? "login" : "signup", cleanEmail);

      const result = isLogin
        ? await supabase.auth.signInWithPassword({ email: cleanEmail, password })
        : await supabase.auth.signUp({ email: cleanEmail, password });

      if (result.error) {
        setFeedback(
          isLogin
            ? "No pudimos iniciar sesion. Verifica tus credenciales o recupera tu acceso."
            : "Si el correo puede registrarse, recibiras un enlace de confirmacion."
        );
        return;
      }

      if (!result.data.session) {
        setFeedback("Si el correo puede registrarse, revisa tu bandeja para confirmar tu cuenta.");
        return;
      }

      await syncBackendSession(result.data.session.access_token);
      let appUser = await getAppUser();
      if (mode === "client" && !appUser?.is_platform_admin && appUser?.account_type !== "business") {
        await ensureCustomerProfile();
        appUser = await getAppUser();
      }
      if (!appUser?.active) {
        await syncBackendSession(null, { scope: "local", reason: "logout" }).catch(() => {});
        await supabase.auth.signOut({ scope: "local" });
        setFeedback("Este usuario no esta activo en LoyLoop.");
        return;
      }

      if (mode === "team" && appUser.account_type !== "business" && !appUser.is_platform_admin) {
        await syncBackendSession(null, { scope: "local", reason: "logout" }).catch(() => {});
        await supabase.auth.signOut({ scope: "local" });
        setFeedback("Este correo no tiene acceso a un comercio ni a la administracion de LoyLoop.");
        return;
      }

      if (mode === "client" && (appUser.is_platform_admin || appUser.account_type !== "customer")) {
        await syncBackendSession(null, { scope: "local", reason: "logout" }).catch(() => {});
        await supabase.auth.signOut({ scope: "local" });
        setFeedback("Para esta cuenta, usa la opcion Equipo.");
        return;
      }

      if (appUser.mfa_required && !appUser.mfa_satisfied) {
        await prepareMfaChallenge();
        return;
      }

      await finishAuthorizedNavigation(appUser);
    } catch (error) {
      await syncBackendSession(null, { scope: "local", reason: "logout" }).catch(() => {});
      await supabase.auth.signOut({ scope: "local" }).catch(() => {});
      setFeedback(error instanceof Error ? error.message : "No se pudo completar el acceso.");
    } finally {
      setLoading(false);
    }
  }

  async function submitMfaVerification() {
    if (loading || !mfaFactorId) return;
    const code = mfaCode.replace(/\s+/g, "");
    if (!/^\d{6}$/.test(code)) {
      setFeedback("Ingresa el codigo de 6 digitos de tu autenticador.");
      return;
    }

    setLoading(true);
    setFeedback("");
    try {
      await checkAuthGuard("mfa_challenge", email.trim().toLowerCase());
      const { data: challenge, error: challengeErr } = await supabase.auth.mfa.challenge({ factorId: mfaFactorId });
      if (challengeErr || !challenge) {
        throw new Error("No pudimos iniciar la verificacion. Intenta nuevamente.");
      }
      const { error: verifyErr } = await supabase.auth.mfa.verify({
        factorId: mfaFactorId,
        challengeId: challenge.id,
        code,
      });
      if (verifyErr) {
        throw new Error("Codigo incorrecto o vencido. Revisa tu aplicacion autenticadora.");
      }

      const { data: refreshed } = await supabase.auth.getSession();
      if (!refreshed.session?.access_token) {
        throw new Error("No pudimos renovar tu sesion segura.");
      }
      await syncBackendSession(refreshed.session.access_token);
      const appUser = await getAppUser();
      if (!appUser.mfa_satisfied) {
        throw new Error("Tu sesion aun no cumple el nivel MFA requerido.");
      }
      setEnrollQr(null);
      setEnrollSecret(null);
      setMfaCode("");
      await finishAuthorizedNavigation(appUser);
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : "No pudimos verificar el codigo MFA.");
    } finally {
      setLoading(false);
    }
  }

  async function cancelMfa() {
    setLoading(true);
    await syncBackendSession(null, { scope: "local", reason: "logout" }).catch(() => {});
    await supabase.auth.signOut({ scope: "local" }).catch(() => {});
    setEnrollQr(null);
    setEnrollSecret(null);
    setMfaCode("");
    setMfaFactorId(null);
    setStep("credentials");
    setFeedback("Verificacion cancelada. Inicia sesion nuevamente cuando estes listo.");
    setLoading(false);
  }

  async function submitRecoveryRequest() {
    if (loading) return;
    const cleanEmail = email.trim().toLowerCase();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(cleanEmail)) {
      setFeedback("Ingresa un correo valido.");
      return;
    }
    setLoading(true);
    setFeedback("");
    try {
      await checkAuthGuard("recovery", cleanEmail);
      await supabase.auth.resetPasswordForEmail(cleanEmail, {
        redirectTo: `${window.location.origin}/login?mode=recovery`,
      });
      setFeedback(RECOVERY_NOTICE);
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : RECOVERY_NOTICE);
    } finally {
      setLoading(false);
    }
  }

  async function submitRecoveryUpdate() {
    if (loading) return;
    if (newPassword.length < 8) {
      setFeedback("Usa una contrasena de al menos 8 caracteres.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setFeedback("Las contrasenas no coinciden.");
      return;
    }
    setLoading(true);
    setFeedback("");
    try {
      const { data: current } = await supabase.auth.getSession();
      const recoveryToken = current.session?.access_token;
      const { error } = await supabase.auth.updateUser({ password: newPassword });
      if (error) {
        throw new Error("No pudimos actualizar tu contrasena. El enlace puede haber expirado o ya fue usado.");
      }
      if (recoveryToken) {
        await syncBackendSession(recoveryToken).catch(() => {});
      }
      await syncBackendSession(null, { scope: "global", reason: "recovery" }).catch(() => {});
      await supabase.auth.signOut({ scope: "global" }).catch(() => {});
      setNewPassword("");
      setConfirmPassword("");
      setStep("credentials");
      router.replace("/login?reset=ok");
    } catch (err) {
      await syncBackendSession(null, { scope: "local", reason: "logout" }).catch(() => {});
      await supabase.auth.signOut({ scope: "local" }).catch(() => {});
      setFeedback(err instanceof Error ? err.message : "No pudimos actualizar tu contrasena.");
    } finally {
      setLoading(false);
    }
  }

  async function submitBusinessLead() {
    if (loading) return;
    setLoading(true);
    setFeedback("");

    const values = {
      owner_name: ownerName,
      business_name: businessName,
      email,
      phone,
      city,
      category,
      message: leadMessage
    };
    let error: { message: string } | null = null;
    try {
      await backendClient("/business-leads/", "POST", values);
    } catch {
      error = { message: "No pudimos enviar la solicitud. Intenta mas tarde." };
    }

    setLoading(false);

    if (error) {
      setFeedback(error.message);
      return;
    }

    setOwnerName("");
    setBusinessName("");
    setPhone("");
    setCity("");
    setCategory("");
    setLeadMessage("");
    setFeedback("Solicitud enviada. Te contactaremos para activar el comercio.");
  }

  if (step === "mfa_verify" || step === "mfa_enroll") {
    return (
      <div className="w-full max-w-md rounded-[20px] border border-line bg-white p-6 shadow-soft">
        <div className="mb-5">
          <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl bg-brand-50 text-brand-600">
            <ShieldCheck className="h-5 w-5" />
          </span>
          <h1 className="mt-3 text-2xl font-black text-ink">
            {step === "mfa_enroll" ? "Configura verificacion en dos pasos" : "Verificacion en dos pasos (MFA)"}
          </h1>
          <p className="mt-2 text-sm leading-6 text-muted">
            {step === "mfa_enroll"
              ? "Escanea el codigo QR con tu aplicacion autenticadora e ingresa el codigo de 6 digitos para continuar."
              : "Ingresa el codigo de 6 digitos de tu aplicacion autenticadora para autorizar tu acceso."}
          </p>
        </div>

        {step === "mfa_enroll" && enrollQr && (
          <div className="mb-4 rounded-xl border border-brand-100 bg-brand-50/40 p-4 text-center">
            <img src={enrollQr} alt="Codigo QR de enrolamiento MFA" className="mx-auto h-40 w-40 rounded-lg bg-white p-2" />
            {enrollSecret && (
              <p className="mt-2 break-all text-xs font-mono text-muted">
                Clave manual: <span className="font-bold text-ink">{enrollSecret}</span>
              </p>
            )}
          </div>
        )}

        <div className="grid gap-4">
          <label className="grid gap-1 text-sm font-bold">
            Codigo de 6 digitos
            <input
              aria-label="Codigo de 6 digitos MFA"
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={6}
              className="rounded-xl border border-line bg-slate-50 px-3 py-2.5 text-center text-lg font-bold tracking-[0.3em] outline-none focus:border-brand-500"
              value={mfaCode}
              onChange={(e) => setMfaCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
              placeholder="000000"
            />
          </label>
          {feedback && (
            <p role="status" aria-live="polite" className="rounded-xl bg-brand-50 p-3 text-sm text-brand-700">
              {feedback}
            </p>
          )}
          <button type="button" className="btn-primary h-11" onClick={submitMfaVerification} disabled={loading}>
            {loading ? "Verificando..." : "Verificar y continuar"}
          </button>
          <button type="button" className="btn-secondary h-11" onClick={cancelMfa} disabled={loading}>
            Cancelar y cerrar sesion
          </button>
        </div>
      </div>
    );
  }

  if (step === "recovery_request" || step === "recovery_update") {
    return (
      <div className="w-full max-w-md rounded-[20px] border border-line bg-white p-6 shadow-soft">
        <div className="mb-5">
          <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl bg-brand-50 text-brand-600">
            <KeyRound className="h-5 w-5" />
          </span>
          <h1 className="mt-3 text-2xl font-black text-ink">
            {step === "recovery_request" ? "Recuperar acceso" : "Nueva contrasena"}
          </h1>
          <p className="mt-2 text-sm leading-6 text-muted">
            {step === "recovery_request"
              ? "Te enviaremos un enlace de un solo uso con vigencia limitada."
              : "Define una nueva contrasena segura. Al guardarla cerraremos tus sesiones activas."}
          </p>
        </div>

        {step === "recovery_request" ? (
          <div className="grid gap-4">
            <label className="grid gap-1 text-sm font-bold">
              Correo
              <input
                className="rounded-xl border border-line bg-slate-50 px-3 py-2 font-normal outline-none focus:border-brand-500"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                type="email"
                autoComplete="email"
              />
            </label>
            {feedback && (
              <p role="status" aria-live="polite" className="rounded-xl bg-slate-50 p-3 text-sm text-muted">
                {feedback}
              </p>
            )}
            <button type="button" className="btn-primary h-11" onClick={submitRecoveryRequest} disabled={loading}>
              {loading ? "Enviando..." : "Enviar enlace de recuperacion"}
            </button>
            <button
              type="button"
              className="btn-ghost h-10"
              onClick={() => {
                setStep("credentials");
                setFeedback("");
              }}
            >
              Volver al inicio de sesion
            </button>
          </div>
        ) : (
          <div className="grid gap-4">
            <label className="grid gap-1 text-sm font-bold">
              Nueva contrasena
              <input
                className="rounded-xl border border-line bg-slate-50 px-3 py-2 font-normal outline-none focus:border-brand-500"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                type="password"
                autoComplete="new-password"
              />
            </label>
            <label className="grid gap-1 text-sm font-bold">
              Confirmar contrasena
              <input
                className="rounded-xl border border-line bg-slate-50 px-3 py-2 font-normal outline-none focus:border-brand-500"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                type="password"
                autoComplete="new-password"
              />
            </label>
            {feedback && (
              <p role="status" aria-live="polite" className="rounded-xl bg-brand-50 p-3 text-sm text-brand-700">
                {feedback}
              </p>
            )}
            <button type="button" className="btn-primary h-11" onClick={submitRecoveryUpdate} disabled={loading}>
              {loading ? "Actualizando..." : "Guardar nueva contrasena"}
            </button>
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="w-full max-w-md rounded-[20px] border border-line bg-white p-6 shadow-soft">
      <div className="mb-6">
        <p className="text-sm font-bold text-brand-600">LoyLoop</p>
        <h1 className="mt-2 text-3xl font-black text-ink">
          {mode === "client" ? "Entrar como cliente" : mode === "team" ? "Acceso de equipos y administracion" : "Registrar comercio"}
        </h1>
        <p className="mt-2 text-sm leading-6 text-muted">
          {mode === "client"
            ? "Crea tu cuenta o inicia sesion para ver tus beneficios."
            : mode === "team"
              ? "Solo para duenos, administradores y cajeros creados por el comercio."
              : "Dejanos tus datos y te contactamos para activar tu negocio."}
        </p>
      </div>

      <div className="mb-5 grid grid-cols-3 gap-2">
        {[
          { value: "client", label: "Cliente", icon: UserRound },
          { value: "team", label: "Equipo", icon: Store },
          { value: "business", label: "Comercio", icon: Building2 }
        ].map((item) => (
          <button
            key={item.value}
            type="button"
            className={`grid place-items-center gap-1 rounded-xl border px-2 py-3 text-xs font-black ${mode === item.value ? "border-brand-500 bg-brand-50 text-brand-700" : "border-line bg-slate-50 text-muted"}`}
            onClick={() => {
              setMode(item.value as AuthMode);
              setFeedback("");
              setPassword("");
              if (item.value === "team") {
                setClientAuthMode("login");
              }
            }}
          >
            <item.icon className="h-4 w-4" />
            {item.label}
          </button>
        ))}
      </div>

      {mode === "client" && (
        <div className="grid gap-4">
          <div className="grid grid-cols-2 gap-2 rounded-xl bg-slate-100 p-1">
            <button type="button" className={`rounded-lg py-2 text-sm font-black ${clientAuthMode === "signup" ? "bg-white text-brand-700 shadow-sm" : "text-muted"}`} onClick={() => setClientAuthMode("signup")}>
              Crear cuenta
            </button>
            <button type="button" className={`rounded-lg py-2 text-sm font-black ${clientAuthMode === "login" ? "bg-white text-brand-700 shadow-sm" : "text-muted"}`} onClick={() => setClientAuthMode("login")}>
              Entrar
            </button>
          </div>
          <AuthFields email={email} password={password} setEmail={setEmail} setPassword={setPassword} />
          {feedback && <p role="status" aria-live="polite" className="rounded-xl bg-slate-50 p-3 text-sm text-muted">{feedback}</p>}
          <button type="button" className="btn-primary h-11" onClick={submitAuth} disabled={loading}>
            {loading ? "Procesando..." : clientAuthMode === "signup" ? "Crear cuenta cliente" : "Entrar"}
          </button>
          <button
            type="button"
            className="text-xs font-semibold text-brand-700 hover:underline"
            onClick={() => {
              setStep("recovery_request");
              setFeedback("");
            }}
          >
            ¿Olvidaste tu contrasena?
          </button>
        </div>
      )}

      {mode === "team" && (
        <div className="grid gap-4">
          <AuthFields email={email} password={password} setEmail={setEmail} setPassword={setPassword} />
          <p className="rounded-xl bg-amber-50 p-3 text-sm leading-6 text-amber-800">
            Los administradores y cajeros se crean desde Configuracion por el dueno del comercio. Los administradores requieren verificacion en dos pasos (MFA).
          </p>
          {feedback && <p role="status" aria-live="polite" className="rounded-xl bg-slate-50 p-3 text-sm text-muted">{feedback}</p>}
          <button type="button" className="btn-primary h-11" onClick={submitAuth} disabled={loading}>
            {loading ? "Procesando..." : "Entrar al panel"}
          </button>
          <button
            type="button"
            className="text-xs font-semibold text-brand-700 hover:underline"
            onClick={() => {
              setStep("recovery_request");
              setFeedback("");
            }}
          >
            Recuperar acceso del equipo
          </button>
        </div>
      )}

      {mode === "business" && (
        <div className="grid gap-4">
          <label className="grid gap-1 text-sm font-bold">
            Nombre del dueno
            <input className="rounded-xl border border-line bg-slate-50 px-3 py-2 font-normal outline-none focus:border-brand-500" value={ownerName} onChange={(event) => setOwnerName(event.target.value)} />
          </label>
          <label className="grid gap-1 text-sm font-bold">
            Nombre del comercio
            <input className="rounded-xl border border-line bg-slate-50 px-3 py-2 font-normal outline-none focus:border-brand-500" value={businessName} onChange={(event) => setBusinessName(event.target.value)} />
          </label>
          <label className="grid gap-1 text-sm font-bold">
            Correo
            <input className="rounded-xl border border-line bg-slate-50 px-3 py-2 font-normal outline-none focus:border-brand-500" value={email} onChange={(event) => setEmail(event.target.value)} type="email" />
          </label>
          <div className="grid grid-cols-2 gap-3">
            <label className="grid gap-1 text-sm font-bold">
              Telefono
              <input className="rounded-xl border border-line bg-slate-50 px-3 py-2 font-normal outline-none focus:border-brand-500" value={phone} onChange={(event) => setPhone(event.target.value)} />
            </label>
            <label className="grid gap-1 text-sm font-bold">
              Ciudad
              <input className="rounded-xl border border-line bg-slate-50 px-3 py-2 font-normal outline-none focus:border-brand-500" value={city} onChange={(event) => setCity(event.target.value)} />
            </label>
          </div>
          <label className="grid gap-1 text-sm font-bold">
            Categoria
            <input className="rounded-xl border border-line bg-slate-50 px-3 py-2 font-normal outline-none focus:border-brand-500" value={category} onChange={(event) => setCategory(event.target.value)} placeholder="Cafeteria, barberia, gimnasio..." />
          </label>
          <label className="grid gap-1 text-sm font-bold">
            Mensaje
            <textarea className="min-h-24 rounded-xl border border-line bg-slate-50 px-3 py-2 font-normal outline-none focus:border-brand-500" value={leadMessage} onChange={(event) => setLeadMessage(event.target.value)} placeholder="Cuantas sedes tienes, que problema quieres resolver..." />
          </label>
          {feedback && <p role="status" aria-live="polite" className="rounded-xl bg-slate-50 p-3 text-sm text-muted">{feedback}</p>}
          <button type="button" className="btn-primary h-11" onClick={submitBusinessLead} disabled={loading || !ownerName || !businessName || !email}>
            {loading ? "Enviando..." : "Solicitar activacion"}
          </button>
        </div>
      )}
    </div>
  );
}

function AuthFields({
  email,
  password,
  setEmail,
  setPassword
}: {
  email: string;
  password: string;
  setEmail: (value: string) => void;
  setPassword: (value: string) => void;
}) {
  return (
    <>
      <label className="grid gap-1 text-sm font-bold">
        Correo
        <input
          className="rounded-xl border border-line bg-slate-50 px-3 py-2 font-normal outline-none focus:border-brand-500"
          value={email}
          onChange={(event) => setEmail(event.target.value)}
          type="email"
          autoComplete="email"
        />
      </label>
      <label className="grid gap-1 text-sm font-bold">
        Contrasena
        <input
          className="rounded-xl border border-line bg-slate-50 px-3 py-2 font-normal outline-none focus:border-brand-500"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          type="password"
          autoComplete="current-password"
        />
      </label>
    </>
  );
}
