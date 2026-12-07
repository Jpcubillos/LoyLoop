export type BusinessRole = "owner" | "manager" | "cashier";

const businessAccess: Record<BusinessRole, string[]> = {
  owner: ["/dashboard"],
  manager: [
    "/dashboard",
    "/dashboard/clientes",
    "/dashboard/plan",
    "/dashboard/movimientos",
    "/dashboard/recompensas",
    "/dashboard/misiones",
    "/dashboard/campanas",
    "/dashboard/validar",
    "/dashboard/qr",
    "/dashboard/analiticas"
  ],
  cashier: ["/dashboard", "/dashboard/validar", "/dashboard/qr"]
};

export function canAccessDashboard(pathname: string, role: BusinessRole | null) {
  if (!role) return false;
  if (role === "owner") return true;
  const allowedPaths = businessAccess[role] ?? [];
  return allowedPaths.some((path) => pathname === path || (path !== "/dashboard" && pathname.startsWith(`${path}/`)));
}

export const PLATFORM_APPROVALS = "/dashboard/solicitudes";
export const PLATFORM_RECORDS = "/dashboard/cuentas";

export function isPlatformWorkspace(pathname: string) {
  return [PLATFORM_APPROVALS, PLATFORM_RECORDS].some((route) => pathname === route || pathname.startsWith(route + "/"));
}

export type WorkspaceSession = {
  active: boolean;
  account_type: "business" | "customer" | null;
  business_role: BusinessRole | null;
  is_platform_admin?: boolean;
  mfa_required?: boolean;
  mfa_satisfied?: boolean;
};

export function workspaceHome(session: WorkspaceSession) {
  if (session.account_type === "business" && session.business_role) return "/dashboard";
  return session.is_platform_admin ? PLATFORM_APPROVALS : "/c";
}

export function canAccessWorkspace(pathname: string, session: WorkspaceSession) {
  if (!session.active || (session.mfa_required && !session.mfa_satisfied)) return false;
  if (isPlatformWorkspace(pathname)) {
    return session.is_platform_admin === true && session.mfa_satisfied === true;
  }
  if (pathname === "/dashboard" || pathname.startsWith("/dashboard/")) {
    return session.account_type === "business" && canAccessDashboard(pathname, session.business_role);
  }
  return (pathname === "/c" || pathname.startsWith("/c/")) && session.account_type === "customer";
}

export function sanitizeNextPath(nextPath: string | null | undefined, fallback = "/c"): string {
  if (!nextPath || typeof nextPath !== "string") return fallback;
  const trimmed = nextPath.trim();
  if (!trimmed.startsWith("/") || trimmed.startsWith("//") || trimmed.startsWith("/\\")) {
    return fallback;
  }
  if (/[\r\n\0]/.test(trimmed) || /^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(trimmed)) {
    return fallback;
  }
  return trimmed;
}
