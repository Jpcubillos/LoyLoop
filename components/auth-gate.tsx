"use client";
import { syncBackendSession, backendClient } from "@/lib/backend/client";

import { useEffect, useRef, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { ShieldAlert } from "lucide-react";
import { supabase } from "@/lib/supabase/client";
import { canAccessWorkspace, workspaceHome, type WorkspaceSession } from "@/lib/auth-access";

export function AuthGate({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  return <WorkspaceGate key={pathname} pathname={pathname}>{children}</WorkspaceGate>;
}

function WorkspaceGate({ pathname, children }: { pathname: string; children: React.ReactNode }) {
  const router = useRouter();
  const [status, setStatus] = useState<"checking" | "allowed" | "denied">("checking");
  const [message, setMessage] = useState("Validando sesion...");
  const checkingRef = useRef<Promise<void> | null>(null);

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

      let appUser: WorkspaceSession | null = null;
      let error: unknown = null;
      try {
        await syncBackendSession(sessionToken);
        appUser = await backendClient<WorkspaceSession>("/session/");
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

      if (!canAccessWorkspace(pathname, appUser)) {
        const home = workspaceHome(appUser);
        if (pathname === "/dashboard" || pathname === "/c") {
          if (home !== pathname && canAccessWorkspace(home, appUser)) {
            router.replace(home);
            return;
          }
        }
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
  }, [pathname, router]);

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
