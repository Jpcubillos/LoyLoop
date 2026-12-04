"use client";
import { syncBackendSession, backendClient } from "@/lib/backend/client";

import { useEffect, useMemo, useRef, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { ShieldAlert } from "lucide-react";
import { supabase } from "@/lib/supabase/client";
import { canAccessDashboard, type BusinessRole } from "@/lib/auth-access";

type AccountType = "business" | "customer";

type SessionPayload = {
  email: string;
  account_type: AccountType | null;
  business_role: BusinessRole | null;
  active: boolean;
  mfa_required?: boolean;
  mfa_satisfied?: boolean;
};

export function AuthGate({
  children,
  allow
}: {
  children: React.ReactNode;
  allow: AccountType[];
}) {
  const router = useRouter();
  const pathname = usePathname();
  const [status, setStatus] = useState<"checking" | "allowed" | "denied">("checking");
  const [message, setMessage] = useState("Validando sesion...");
  const checkingRef = useRef<Promise<void> | null>(null);

  const allowKey = useMemo(() => allow.join(","), [allow]);

  useEffect(() => {
    let mounted = true;

    async function runCheck() {
      setStatus("checking");
      const { data: sessionData } = await supabase.auth.getSession();
      const sessionToken = sessionData.session?.access_token ?? null;
      const userEmail = sessionData.session?.user.email?.toLowerCase();

      if (!userEmail || !sessionToken) {
        await syncBackendSession(null, { scope: "local", reason: "logout" }).catch(() => {});
        if (mounted) {
          router.replace(`/login?reason=expired&next=${encodeURIComponent(pathname)}`);
        }
        return;
      }

      let appUser: (SessionPayload & { account_type: AccountType }) | null = null;
      let error: unknown = null;
      try {
        await syncBackendSession(sessionToken);
        const session = await backendClient<SessionPayload>("/session/");
        if (session.account_type) appUser = { ...session, account_type: session.account_type };
      } catch (failure) {
        error = failure;
      }

      if (!mounted) return;

      if (error || !appUser) {
        await syncBackendSession(null, { scope: "local", reason: "logout" }).catch(() => {});
        setMessage("Tu sesion vencio o tu usuario aun no tiene perfil en LoyLoop.");
        setStatus("denied");
        return;
      }

      if (appUser.mfa_required && !appUser.mfa_satisfied) {
        router.replace(`/login?step=mfa&next=${encodeURIComponent(pathname)}`);
        return;
      }

      if (!appUser.active) {
        setMessage("Tu usuario esta inactivo. Contacta al comercio para reactivarlo.");
        setStatus("denied");
        return;
      }

      if (!allow.includes(appUser.account_type)) {
        router.replace(appUser.account_type === "business" ? "/dashboard" : "/c");
        return;
      }

      if (appUser.account_type === "business" && pathname.startsWith("/dashboard") && !canAccessDashboard(pathname, appUser.business_role)) {
        setMessage("Tu rol no tiene permiso para entrar a este apartado.");
        setStatus("denied");
        return;
      }

      setStatus("allowed");
    }

    function checkAccess() {
      if (!checkingRef.current) {
        checkingRef.current = runCheck().finally(() => {
          checkingRef.current = null;
        });
      }
      return checkingRef.current;
    }

    void checkAccess();

    const { data: listener } = supabase.auth.onAuthStateChange((event) => {
      if (event === "SIGNED_OUT") {
        void syncBackendSession(null, { scope: "local", reason: "logout" }).catch(() => {});
        if (mounted) {
          setStatus("checking");
          router.replace(`/login?next=${encodeURIComponent(pathname)}`);
        }
        return;
      }
      void checkAccess();
    });

    return () => {
      mounted = false;
      listener.subscription.unsubscribe();
    };
  }, [allowKey, pathname, router]);

  if (status === "checking") {
    return (
      <main className="grid min-h-screen place-items-center bg-cloud px-4">
        <div role="status" aria-live="polite" className="rounded-[20px] border border-line bg-white p-5 text-sm font-bold text-muted shadow-soft">
          {message}
        </div>
      </main>
    );
  }

  if (status === "denied") {
    return (
      <main className="grid min-h-screen place-items-center bg-cloud px-4">
        <div className="max-w-md rounded-[20px] border border-line bg-white p-6 text-center shadow-soft">
          <ShieldAlert className="mx-auto h-8 w-8 text-amber-600" />
          <h1 className="mt-3 text-xl font-black text-ink">Acceso restringido</h1>
          <p className="mt-2 text-sm leading-6 text-muted">{message}</p>
          <button className="btn-primary mt-5 w-full" onClick={() => router.push("/login")}>
            Volver al login
          </button>
        </div>
      </main>
    );
  }

  return <>{children}</>;
}
