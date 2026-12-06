import { UserRound } from "lucide-react";
import { CustomerBottomNav } from "@/components/customer-bottom-nav";
import { pageRequest } from "@/lib/backend/server";
import { CustomerProfileActions } from "@/components/customer-profile-actions";

export default async function PerfilClientePage() {
  const [profile, xp] = await Promise.all([pageRequest<{fullName:string;email:string}>("/v1/me/profile/"), pageRequest<{xp:number;level:string;nextLevel:string;nextXp:number;atMaxLevel:boolean}>("/v1/me/xp/")]);
  return (
    <main className="min-h-screen bg-slate-100">
      <div className="mx-auto flex min-h-screen max-w-md flex-col bg-slate-50 shadow-soft">
        <header className="bg-white px-5 pb-5 pt-8">
          <div className="flex items-center gap-3">
            <div className="grid h-14 w-14 place-items-center rounded-full bg-brand-50 text-brand-700">
              <UserRound className="h-7 w-7" />
            </div>
            <div>
              <h1 className="text-2xl font-black">{profile.fullName}</h1>
              <p className="text-sm text-muted">{profile.email}</p>
            </div>
          </div>
        </header>
        <section className="flex flex-1 flex-col gap-4 p-4 pb-24">
          <div className="rounded-lg border border-line bg-white p-4">
            <p className="text-sm font-bold text-muted">LoyLevel global</p>
            <p className="mt-2 text-2xl font-black">{xp.level} · {xp.xp.toLocaleString("es-CO")} XP</p>
            <progress className="mt-3 w-full" aria-label="Progreso de nivel global" value={xp.atMaxLevel ? 1 : Math.min(1, xp.xp / Math.max(1, xp.nextXp))} max={1} />
            <p className="text-xs text-muted">{xp.atMaxLevel ? "Nivel máximo alcanzado" : `${Math.max(0, xp.nextXp-xp.xp)} XP para ${xp.nextLevel}`}. Independiente de tus puntos por comercio.</p>
          </div>
          <CustomerProfileActions />
        </section>
        <CustomerBottomNav active="Perfil" />
      </div>
    </main>
  );
}
