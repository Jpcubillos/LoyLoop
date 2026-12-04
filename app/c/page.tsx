import Link from "next/link";
import { Coffee, Search, Sparkles, Store, UserRound, Waves, Scissors } from "lucide-react";
import { CustomerBottomNav } from "@/components/customer-bottom-nav";
import { getCustomerBusinesses } from "@/lib/data/memberships";

import { getCustomerBenefits, getExploreCatalog } from "@/lib/data/customer";

export default async function CustomerHubPage() {
  const v1 = process.env.NEXT_PUBLIC_LOYLOOP_PHASE === "v1";
  const [memberships, explore, benefits] = await Promise.all([
    getCustomerBusinesses(),
    getExploreCatalog(),
    v1 ? getCustomerBenefits("v1") : null,
  ]);
  const missions = benefits?.items.filter((item) => item.kind === "mission").slice(0, 3) ?? [];
  const businesses = memberships.map((business, index) => ({
    ...business,
    icon: [Coffee, Scissors, Waves][index] ?? Store,
  }));

  return (
    <main className="min-h-screen bg-slate-100">
      <div className="mx-auto flex min-h-screen max-w-md flex-col bg-slate-50 shadow-soft">
        <header className="bg-white px-5 pb-5 pt-8">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm font-bold text-muted">LoyLoop</p>
              <h1 className="mt-1 text-2xl font-black">Tus comercios</h1>
            </div>
            <div className="grid h-11 w-11 place-items-center rounded-full bg-brand-50 text-brand-700">
              <UserRound className="h-5 w-5" />
            </div>
          </div>
          <div className="mt-5 flex items-center gap-2 rounded-lg border border-line bg-slate-50 px-3 py-2">
            <Search className="h-4 w-4 text-muted" />
            <span className="text-sm text-muted">Buscar beneficios o comercios</span>
          </div>
        </header>

        <section className="flex flex-1 flex-col gap-5 p-4 pb-24">
          <div className="rounded-lg bg-brand-500 p-4 text-white">
            <div className="flex items-center gap-2">
              <Sparkles className="h-5 w-5" />
              <p className="font-black">Escanea un QR para unirte a un nuevo comercio</p>
            </div>
            <p className="mt-2 text-sm text-white/90">Cada negocio tiene sus propias recompensas, misiones y creditos.</p>
          </div>

          <section>
            <h2 className="mb-3 text-sm font-black">Comercios donde ya estas registrado</h2>
            <div className="space-y-3">
              {!businesses.length && <p className="text-sm text-muted">Todavia no perteneces a un comercio.</p>}
              {businesses.map((business) => (
                <Link key={business.id} href={business.href} className="block rounded-lg border border-line bg-white p-4">
                  <div className="flex items-center gap-3">
                    <span className="grid h-12 w-12 place-items-center rounded-lg bg-brand-50 text-brand-600">
                      <business.icon className="h-6 w-6" />
                    </span>
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-black">{business.name}</p>
                      <p className="text-sm text-muted">{business.category}</p>
                    </div>
                    <div className="text-right">
                      <p className="font-black text-brand-700">{business.points} pts</p>
                      <p className="text-xs text-emerald-700">{business.credit}</p>
                    </div>
                  </div>
                </Link>
              ))}
            </div>
          </section>

          {missions.length > 0 && (
            <section>
              <h2 className="mb-3 text-sm font-black">Tus misiones</h2>
              <div className="grid gap-3">
                {missions.map((mission) => (
                  <Link key={mission.id} href={`/c/${mission.businessSlug}?phase=v1`} className="rounded-lg border border-line bg-white p-4">
                    <p className="font-black">{mission.title}</p>
                    <p className="text-sm text-muted">{mission.condition}</p>
                  </Link>
                ))}
              </div>
            </section>
          )}

          <section>
            <h2 className="mb-3 text-sm font-black">Descubre cerca de ti</h2>
            <div className="grid gap-3">
              {explore.items.filter((business) => !business.isMember).slice(0, 3).map(({ name, category, slug }) => (
                <Link key={slug} href={`/c/${slug}`} className="rounded-lg border border-line bg-white p-4">
                  <p className="font-black">{name}</p>
                  <p className="text-sm text-muted">{category}</p>
                </Link>
              ))}
            </div>
          </section>
        </section>

        <CustomerBottomNav active="Inicio" />
      </div>
    </main>
  );
}
