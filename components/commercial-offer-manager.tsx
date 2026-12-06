"use client";

import { useEffect, useState } from "react";
import { Calendar, CheckCircle2, Eye, Gift, Megaphone, PauseCircle, Pencil, PlayCircle, Plus, Save, Sparkles, X } from "lucide-react";
import { backendClient } from "@/lib/backend/client";
import type { DashboardCampaign, DashboardReward } from "@/lib/data/dashboard";

type OfferPreviewResult = {
  previewOnly: boolean;
  eligible: boolean;
  reasons: string[];
  remainingQuota: number | null;
  redemptionsCount: number;
  pointsRequired: number;
  pointsDebited: number;
  claimAction?: string | null;
};

type Props =
  | { kind: "reward"; businessId: string; initialItems: DashboardReward[] }
  | { kind: "campaign"; businessId: string; initialItems: DashboardCampaign[] };

function newIdemKey(prefix: string) {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `${prefix}-${crypto.randomUUID()}`;
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

function toIsoOrNull(localDt: string) {
  if (!localDt.trim()) return null;
  const parsed = new Date(localDt);
  return Number.isNaN(parsed.getTime()) ? null : parsed.toISOString();
}

export function CommercialOfferManager(props: Props) {
  const isReward = props.kind === "reward";
  const [items, setItems] = useState<Array<DashboardReward | DashboardCampaign>>(props.initialItems);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [idemKey, setIdemKey] = useState(() => newIdemKey(isReward ? "rw" : "cp"));

  // Shared fields
  const [name, setName] = useState("");
  const [type, setType] = useState(isReward ? "product" : "discount_redeem");
  const [description, setDescription] = useState("");
  const [startsAt, setStartsAt] = useState("");
  const [endsAt, setEndsAt] = useState("");
  const [redemptionLimit, setRedemptionLimit] = useState("");
  const [minimumTier, setMinimumTier] = useState("Miembro");
  const [minimumStamps, setMinimumStamps] = useState("0");
  const [locationScope, setLocationScope] = useState<string[]>([]);
  const [locations, setLocations] = useState<{id:string;name:string;active:boolean}[]|null>(null);
  useEffect(()=>{let live=true;backendClient<{id:string;name:string;active:boolean}[]>(`/v1/businesses/${props.businessId}/locations/`).then(rows=>{if(live)setLocations(rows)}).catch(()=>{});return()=>{live=false}},[props.businessId]);
  const [simStamps,setSimStamps] = useState("0");
  // Reward-specific
  const [pointsRequired, setPointsRequired] = useState("");
  // Campaign-specific
  const [discountPercent, setDiscountPercent] = useState("15");
  const [rewardPoints, setRewardPoints] = useState("20");
  const [durationType, setDurationType] = useState("indefinite");

  // Preview + feedback
  const [simPoints, setSimPoints] = useState("200");
  const [memberships, setMemberships] = useState<{ id: string; customerName: string }[] | null>(null);
  const [membershipId, setMembershipId] = useState("");

  async function loadMemberships() {
    try {
      setMemberships(await backendClient<{ id: string; customerName: string }[]>(
        `/v1/businesses/${props.businessId}/memberships/`,
      ));
    } catch (error) {
      setFeedback({ tone: "err", text: error instanceof Error ? error.message : "No pudimos cargar las membresías." });
    }
  }
  const [preview, setPreview] = useState<OfferPreviewResult | null>(null);
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<{ tone: "ok" | "err"; text: string } | null>(null);

  function resetForm() {
    setEditingId(null);
    setName("");
    setType(isReward ? "product" : "discount_redeem");
    setDescription("");
    setStartsAt("");
    setEndsAt("");
    setRedemptionLimit("");
    setPointsRequired("");
    setMinimumTier("Miembro");setMinimumStamps("0");setLocationScope([]);
    setDiscountPercent("15");
    setRewardPoints("20");
    setDurationType("indefinite");
    setPreview(null);
    setIdemKey(newIdemKey(isReward ? "rw" : "cp"));
  }

  function startEdit(item: DashboardReward | DashboardCampaign) {
    setEditingId(item.id);
    setFeedback(null);
    setPreview(null);
    setName(item.name);
    setDescription(item.description || "");
    setMinimumTier(item.minimumTier??"Miembro");setMinimumStamps(String(item.minimumStamps??0));setLocationScope(item.locationScope??[]);
    setRedemptionLimit(item.redemptionLimit != null ? String(item.redemptionLimit) : "");
    setStartsAt(item.startsAtInput || "");
    setEndsAt(item.endsAtInput || "");
    if (isReward) {
      const r = item as DashboardReward;
      setType(r.typeValue === "discount" ? "discount" : "product");
      setPointsRequired(r.pointsRequired > 0 ? String(r.pointsRequired) : "");
    } else {
      const c = item as DashboardCampaign;
      setType(c.typeValue || "discount_redeem");
      setDiscountPercent(c.discountPercent > 0 ? String(c.discountPercent) : "");
      setRewardPoints(c.rewardPoints > 0 ? String(c.rewardPoints) : "");
      setDurationType(c.durationType || "indefinite");
    }
  }

  function buildPayload(activeState = true) {
    const cleanName = name.trim();
    if (!cleanName) throw new Error("El nombre es obligatorio.");
    const parsedLimit = redemptionLimit.trim() ? Number(redemptionLimit.trim()) : null;
    if (parsedLimit !== null && (!Number.isInteger(parsedLimit) || parsedLimit < 1)) {
      throw new Error("El cupo máximo debe ser un entero mayor o igual a 1.");
    }
    const stamps=Number(minimumStamps);
    if(!Number.isInteger(stamps)||stamps<0||stamps>1000)throw new Error("Los sellos requeridos deben ser enteros entre 0 y 1000.");
    const conditions={minimum_tier:minimumTier,minimum_stamps:stamps,location_scope:locationScope};
    const isoStart = toIsoOrNull(startsAt);
    const isoEnd = toIsoOrNull(endsAt);
    if (isoStart && isoEnd && new Date(isoEnd).getTime() <= new Date(isoStart).getTime()) {
      throw new Error("La fecha de fin debe ser posterior a la fecha de inicio.");
    }

    if (isReward) {
      const pts = pointsRequired.trim() ? Number(pointsRequired.trim()) : 0;
      if (!Number.isInteger(pts) || pts < 0) {
        throw new Error("Los puntos acumulados requeridos deben ser un entero mayor o igual a 0.");
      }
      return {
        name: cleanName,
        type,
        description: description.trim() || null,
        points_required: pts > 0 ? pts : null,
        redemption_limit: parsedLimit,
        starts_at: isoStart,
        ends_at: isoEnd,
        audience_segment: "active",
        ...conditions,
        ...(editingId ? {} : { active: activeState }),
      };
    }

    const disc = discountPercent.trim() ? Number(discountPercent.trim()) : null;
    const rPts = rewardPoints.trim() ? Number(rewardPoints.trim()) : 0;
    if (type === "discount_redeem" && (disc === null || !Number.isInteger(disc) || disc < 1 || disc > 100)) {
      throw new Error("El porcentaje de descuento debe estar entre 1 y 100%.");
    }
    if (type === "points_boost" && (!Number.isInteger(rPts) || rPts < 1)) {
      throw new Error("La promoción de puntos debe entregar al menos 1 punto.");
    }
    const computedDuration = isoStart || isoEnd ? "custom" : durationType;
    const isScheduled = isoStart && new Date(isoStart).getTime() > Date.now();
    return {
      name: cleanName,
      type,
      description: description.trim() || null,
      discount_percent: type === "discount_redeem" ? disc : null,
      reward_points: type === "points_boost" ? rPts : 0,
      redemption_limit: parsedLimit,
      duration_type: computedDuration,
      starts_at: isoStart,
      ends_at: isoEnd,
      status: isScheduled ? "scheduled" : "active",
      audience_segment: "active",
      ...conditions,
      ...(editingId ? {} : { active: activeState }),
    };
  }

  async function refreshList() {
    const endpoint = isReward ? "rewards" : "campaigns";
    const rows = await backendClient<any[]>(`/businesses/${props.businessId}/${endpoint}/`, "GET");
    if (isReward) {
      setItems(
        (rows ?? []).map((r): DashboardReward => ({
          id: r.id,
          businessId: props.businessId,
          name: r.name,
          type: r.type === "product" ? "Producto gratis" : r.type === "discount" ? "Descuento" : r.type,
          typeValue: r.type,
          claimAction: r.claim_action ?? null,
          minimumTier:r.minimum_tier,minimumStamps:r.minimum_stamps,locationScope:r.location_scope,offerVersion:r.offer_version,
          description: r.description ?? "",
          requirement: r.points_required ? `${r.points_required} puntos acumulados (no se gastan)` : "Disponible para miembros",
          audience: "Activo",
          audienceSegment: r.audience_segment ?? "active",
          pointsRequired: r.points_required ?? 0,
          creditAmountCents: r.credit_amount_cents ?? 0,
          redemptionLimit: r.redemption_limit ?? null,
          redemptionsCount: r.redemptions_count ?? 0,
          remainingQuota: r.remaining_quota ?? null,
          startsAtInput: r.starts_at ? new Date(r.starts_at).toISOString().slice(0, 16) : "",
          endsAtInput: r.ends_at ? new Date(r.ends_at).toISOString().slice(0, 16) : "",
          redeemed: r.redemptions_count ?? 0,
          active: Boolean(r.active),
        })),
      );
    } else {
      setItems(
        (rows ?? []).map((c): DashboardCampaign => ({
          id: c.id,
          businessId: props.businessId,
          name: c.name,
          type: c.type === "points_boost" ? "Puntos" : "Descuento",
          typeValue: c.type,
          claimAction: c.claim_action ?? c.type,
          minimumTier:c.minimum_tier,minimumStamps:c.minimum_stamps,locationScope:c.location_scope,offerVersion:c.offer_version,
          description: c.description ?? "",
          audience: "Activo",
          audienceSegment: c.audience_segment ?? "active",
          schedule: c.starts_at || c.ends_at ? "Vigencia definida" : "Tiempo indefinido",
          durationType: c.duration_type ?? "indefinite",
          startsAtInput: c.starts_at ? new Date(c.starts_at).toISOString().slice(0, 16) : "",
          endsAtInput: c.ends_at ? new Date(c.ends_at).toISOString().slice(0, 16) : "",
          discountPercent: c.discount_percent ?? 0,
          rewardPoints: c.reward_points ?? 0,
          redemptionLimit: c.redemption_limit ?? null,
          redemptionsCount: c.redemptions_count ?? 0,
          remainingQuota: c.remaining_quota ?? null,
          status: !c.active ? "Pausada" : c.status === "active" ? "Activa" : c.status === "scheduled" ? "Programada" : "Finalizada",
          statusValue: c.status,
          active: Boolean(c.active),
          tone: !c.active ? "slate" : c.status === "active" ? "green" : c.status === "scheduled" ? "blue" : "slate",
          reach: "-",
          redemptions: String(c.redemptions_count ?? 0),
        })),
      );
    }
  }

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setFeedback(null);
    try {
      const payload = buildPayload(true);
      const collection = isReward ? "rewards" : "campaigns";
      if (editingId) {
        await backendClient(`/businesses/${props.businessId}/${collection}/${editingId}/`, "PATCH", payload);
      } else {
        await backendClient(`/businesses/${props.businessId}/${collection}/`, "POST", payload, {
          "Idempotency-Key": idemKey,
        });
      }
      await refreshList();
      resetForm();
      setFeedback({ tone: "ok", text: editingId ? "Cambios guardados en el catálogo." : "Beneficio publicado con idempotencia." });
    } catch (err) {
      setFeedback({ tone: "err", text: err instanceof Error ? err.message : "No se pudo guardar el beneficio." });
    } finally {
      setSaving(false);
    }
  }

  async function runPreview() {
    setFeedback(null);
    try {
      const draft = buildPayload(true);
      const pts = Number(simPoints || 0);
      const res = await backendClient<OfferPreviewResult>(`/businesses/${props.businessId}/offers/preview/`, "POST", {
        kind: isReward ? "reward" : "campaign",
        ...(editingId ? { offerId: editingId } : {}),
        draft,
        ...(membershipId
          ? { membershipId }
          : { simulatedPoints: Number.isInteger(pts) && pts >= 0 ? pts : 0, simulatedStamps:Math.max(0,Number(simStamps)||0) }),
      });
      setPreview(res);
    } catch (err) {
      setFeedback({ tone: "err", text: err instanceof Error ? err.message : "No se pudo generar la vista previa." });
    }
  }

  async function toggleActive(item: DashboardReward | DashboardCampaign, nextActive: boolean) {
    if (!window.confirm(nextActive ? `¿Publicar "${item.name}" en el catálogo de clientes?` : `¿Pausar "${item.name}"? Los canjes históricos se conservarán intactos.`)) {
      return;
    }
    setSaving(true);
    setFeedback(null);
    try {
      const collection = isReward ? "rewards" : "campaigns";
      await backendClient(`/businesses/${props.businessId}/${collection}/${item.id}/`, "PATCH", { active: nextActive });
      await refreshList();
      setFeedback({ tone: "ok", text: nextActive ? "Beneficio activado." : "Beneficio pausado sin afectar historial." });
    } catch (err) {
      setFeedback({ tone: "err", text: err instanceof Error ? err.message : "No se pudo actualizar el estado." });
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-black">{isReward ? "Recompensas" : "Campañas"}</h1>
          <p className="mt-1 text-muted">
            {isReward
              ? "Diseña recompensas por puntos acumulados (tus clientes no pierden puntos al canjear)"
              : "Promociones con vigencia y cupos validados en servidor"}
          </p>
        </div>
        <button type="button" onClick={resetForm} className="btn-primary">
          <Plus className="h-4 w-4" /> {isReward ? "Nueva recompensa" : "Nueva campaña"}
        </button>
      </div>

      {feedback && (
        <div
          role="status"
          aria-live="polite"
          className={`mb-5 rounded-xl px-4 py-3 text-sm font-semibold ${
            feedback.tone === "ok" ? "bg-emerald-50 text-emerald-800" : "bg-rose-50 text-rose-800"
          }`}
        >
          {feedback.text}
        </div>
      )}

      <div className="grid gap-6 xl:grid-cols-[410px_1fr]">
        <form onSubmit={handleSave} className="rounded-lg border border-line bg-white p-5">
          <div className="flex items-center justify-between gap-2">
            <h2 className="font-black">
              {editingId ? (isReward ? "Editar recompensa" : "Editar campaña") : isReward ? "Nueva recompensa" : "Campaña rápida"}
            </h2>
            {editingId && (
              <button type="button" onClick={resetForm} className="text-xs font-bold text-muted hover:text-ink">
                <X className="inline h-3.5 w-3.5" /> Cancelar edición
              </button>
            )}
          </div>

          <div className="mt-5 grid gap-4">
            <label className="grid gap-1 text-sm font-bold">
              Nombre
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="rounded-lg border border-line bg-slate-50 px-3 py-2 font-normal outline-none focus:border-brand-500"
                placeholder={isReward ? "Ej. Café gratis" : "Ej. 15% de descuento"}
                required
              />
            </label>

            <label className="grid gap-1 text-sm font-bold">
              Tipo
              <select
                value={type}
                onChange={(e) => setType(e.target.value)}
                className="rounded-lg border border-line bg-slate-50 px-3 py-2 font-normal outline-none focus:border-brand-500"
              >
                {isReward ? (
                  <>
                    <option value="product">Producto gratis</option>
                    <option value="discount">Descuento por fidelidad</option>
                  </>
                ) : (
                  <>
                    <option value="discount_redeem">Descuento redimible</option>
                    <option value="points_boost">Puntos extra por visita</option>
                  </>
                )}
              </select>
            </label>

            <label className="grid gap-1 text-sm font-bold">Nivel local mínimo<select className="rounded-lg border border-line bg-slate-50 p-2" value={minimumTier} onChange={e=>setMinimumTier(e.target.value)}>{["Miembro","Frecuente","Distinguido","VIP"].map(t=><option key={t}>{t}</option>)}</select></label>
            <label className="grid gap-1 text-sm font-bold">Sellos acumulados requeridos (no se consumen)<input className="rounded-lg border border-line bg-slate-50 p-2" value={minimumStamps} onChange={e=>setMinimumStamps(e.target.value)} type="number" min="0" max="1000" required /></label>
            <fieldset className="grid gap-1 text-sm font-bold"><legend>Sedes participantes (ninguna = todas)</legend>{locations===null?<p className="text-xs text-muted">Sedes no disponibles. No se cambiarán las selecciones existentes.</p>:locations.filter(l=>l.active||locationScope.includes(l.id)).map(l=><label key={l.id} className="flex gap-2 font-normal"><input type="checkbox" checked={locationScope.includes(l.id)} onChange={e=>setLocationScope(old=>e.target.checked?[...old,l.id]:old.filter(id=>id!==l.id))}/>{l.name}{!l.active?" (pausada)":""}</label>)}</fieldset>
            {isReward ? (
              <label className="grid gap-1 text-sm font-bold">
                Puntos acumulados requeridos (no se gastan)
                <input
                  value={pointsRequired}
                  onChange={(e) => setPointsRequired(e.target.value)}
                  type="number"
                  min="0"
                  step="1"
                  className="rounded-lg border border-line bg-slate-50 px-3 py-2 font-normal outline-none focus:border-brand-500"
                  placeholder="Ej. 200 (0 o vacío = sin mínimo)"
                />
                <span className="text-xs font-normal text-muted">
                  Umbral mínimo de nivel en tu comercio; el canje nunca debita puntos.
                </span>
              </label>
            ) : type === "discount_redeem" ? (
              <label className="grid gap-1 text-sm font-bold">
                Porcentaje de descuento (1–100%)
                <input
                  value={discountPercent}
                  onChange={(e) => setDiscountPercent(e.target.value)}
                  type="number"
                  min="1"
                  max="100"
                  step="1"
                  className="rounded-lg border border-line bg-slate-50 px-3 py-2 font-normal outline-none focus:border-brand-500"
                />
              </label>
            ) : (
              <label className="grid gap-1 text-sm font-bold">
                Puntos extra otorgados al validar
                <input
                  value={rewardPoints}
                  onChange={(e) => setRewardPoints(e.target.value)}
                  type="number"
                  min="1"
                  step="1"
                  className="rounded-lg border border-line bg-slate-50 px-3 py-2 font-normal outline-none focus:border-brand-500"
                />
              </label>
            )}

            <label className="grid gap-1 text-sm font-bold">
              Cupo máximo de canjes (vacío = ilimitado)
              <input
                value={redemptionLimit}
                onChange={(e) => setRedemptionLimit(e.target.value)}
                type="number"
                min="1"
                step="1"
                className="rounded-lg border border-line bg-slate-50 px-3 py-2 font-normal outline-none focus:border-brand-500"
                placeholder="Ilimitado"
              />
            </label>

            <div className="grid grid-cols-2 gap-3">
              <label className="grid gap-1 text-sm font-bold">
                Vigencia desde
                <input
                  value={startsAt}
                  onChange={(e) => setStartsAt(e.target.value)}
                  type="datetime-local"
                  className="rounded-lg border border-line bg-slate-50 px-2.5 py-2 text-xs font-normal outline-none focus:border-brand-500"
                />
              </label>
              <label className="grid gap-1 text-sm font-bold">
                Vigencia hasta
                <input
                  value={endsAt}
                  onChange={(e) => setEndsAt(e.target.value)}
                  type="datetime-local"
                  className="rounded-lg border border-line bg-slate-50 px-2.5 py-2 text-xs font-normal outline-none focus:border-brand-500"
                />
              </label>
            </div>

            <label className="grid gap-1 text-sm font-bold">
              Condiciones y descripción
              <textarea
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                className="min-h-20 rounded-lg border border-line bg-slate-50 px-3 py-2 font-normal outline-none focus:border-brand-500"
                placeholder="Detalle visible en la app del cliente"
              />
            </label>

            <div className="rounded-lg border border-line bg-slate-50 p-3">
              <p className="text-xs font-bold text-slate-700">Simulador de elegibilidad en servidor (solo lectura)</p>
              {memberships === null ? (
                <button type="button" onClick={loadMemberships} className="mt-2 text-xs font-bold text-brand-600">
                  Cargar miembros del comercio
                </button>
              ) : (
                <label className="mt-2 grid gap-1 text-xs">
                  Cuenta de prueba para la vista previa
                  <select className="rounded-lg border border-line bg-white p-2" value={membershipId}
                    onChange={(event) => { setMembershipId(event.target.value); setPreview(null); }}>
                    <option value="">Simular puntos sin una cuenta</option>
                    {memberships.map((member) => <option key={member.id} value={member.id}>{member.customerName}</option>)}
                  </select>
                </label>
              )}
              <div className="mt-2 flex items-center gap-2">
                <input
                  disabled={Boolean(membershipId)}
                  value={simPoints}
                  onChange={(e) => setSimPoints(e.target.value)}
                  type="number"
                  min="0"
                  aria-label="Puntos simulados"
                  className="w-28 rounded-lg border border-line bg-white px-2.5 py-1.5 text-xs"
                  placeholder="Pts cliente"
                />
                <input disabled={Boolean(membershipId)} value={simStamps} onChange={e=>setSimStamps(e.target.value)} type="number" min="0" step="1" aria-label="Sellos simulados" className="w-24 rounded-lg border border-line bg-white p-1.5 text-xs" placeholder="Sellos"/>
                <button type="button" onClick={runPreview} className="btn-secondary flex-1 text-xs">
                  <Eye className="h-3.5 w-3.5" /> Probar elegibilidad
                </button>
              </div>
              {preview && (
                <div className="mt-3 rounded-lg border border-brand-100 bg-white p-3 text-xs">
                  <div className="flex items-center justify-between font-bold">
                    <span className={preview.eligible ? "text-emerald-700" : "text-rose-700"}>
                      {preview.eligible ? "Elegible según servidor" : "Bloqueado según servidor"}
                    </span>
                    <span className="text-muted">Puntos debitados: {preview.pointsDebited}</span>
                  </div>
                  {preview.reasons.length > 0 && (
                    <ul className="mt-1.5 list-disc pl-4 text-rose-700">
                      {preview.reasons.map((r) => (
                        <li key={r}>{r}</li>
                      ))}
                    </ul>
                  )}
                  <p className="mt-1.5 text-[11px] text-muted">
                    Solo vista previa — no crea redenciones ni modifica cupos.
                  </p>
                </div>
              )}
            </div>

            <button type="submit" disabled={saving} className="btn-primary">
              <Save className="h-4 w-4" /> {saving ? "Guardando..." : editingId ? "Guardar cambios" : "Publicar beneficio"}
            </button>
          </div>
        </form>

        <div className="grid gap-4 md:grid-cols-2">
          {items.length === 0 ? (
            <p className="rounded-xl border border-dashed border-line bg-white p-6 text-sm text-muted">
              Aún no hay registros en esta sección. Crea el primero desde el formulario.
            </p>
          ) : (
            items.map((item) => {
              const isActive = isReward ? (item as DashboardReward).active : Boolean((item as DashboardCampaign).active ?? true);
              const used = item.redemptionsCount ?? 0;
              const limit = item.redemptionLimit;
              return (
                <div key={item.id} className="rounded-lg border border-line bg-white p-5">
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex min-w-0 items-start gap-3">
                      <span className="grid h-11 w-11 shrink-0 place-items-center rounded-lg bg-brand-50 text-brand-600">
                        {isReward ? <Gift className="h-5 w-5" /> : <Megaphone className="h-5 w-5" />}
                      </span>
                      <div className="min-w-0">
                        <h3 className="truncate text-lg font-black">{item.name}</h3>
                        <p className="mt-1 text-xs font-bold uppercase text-muted">{item.type}</p>
                      </div>
                    </div>
                    <span
                      className={`rounded-full px-2.5 py-1 text-xs font-bold ${
                        isActive ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-600"
                      }`}
                    >
                      {isActive ? "Activa" : "Pausada"}
                    </span>
                  </div>

                  {item.description && <p className="mt-3 text-sm text-muted">{item.description}</p>}

                  <div className="mt-4 flex flex-wrap gap-2 text-xs font-semibold">
                    {isReward ? (
                      <span className="rounded-full bg-brand-50 px-2.5 py-1 text-brand-700">
                        <Sparkles className="mr-1 inline h-3 w-3" />
                        {(item as DashboardReward).pointsRequired > 0
                          ? `Umbral: ${(item as DashboardReward).pointsRequired} pts (no se gastan)`
                          : "Disponible para miembros"}
                      </span>
                    ) : (
                      <span className="rounded-full bg-brand-50 px-2.5 py-1 text-brand-700">
                        {(item as DashboardCampaign).discountPercent > 0
                          ? `${(item as DashboardCampaign).discountPercent}% de descuento`
                          : `+${(item as DashboardCampaign).rewardPoints} pts por visita`}
                      </span>
                    )}
                    <span className="rounded-full bg-slate-100 px-2.5 py-1 text-slate-700">
                      <CheckCircle2 className="mr-1 inline h-3 w-3 text-emerald-600" />
                      {limit != null ? `Cupo: ${used}/${limit}` : `Canjes: ${used} (ilimitado)`}
                    </span>
                    {(item.startsAtInput || item.endsAtInput) && (
                      <span className="rounded-full bg-amber-50 px-2.5 py-1 text-amber-800">
                        <Calendar className="mr-1 inline h-3 w-3" />
                        Vigencia programada
                      </span>
                    )}
                  </div>

                  <div className="mt-4 flex flex-wrap gap-2 border-t border-line pt-3">
                    <button
                      type="button"
                      onClick={() => startEdit(item)}
                      className="btn-secondary flex-1 text-xs"
                    >
                      <Pencil className="h-3.5 w-3.5" /> Editar
                    </button>
                    <button
                      type="button"
                      onClick={() => void toggleActive(item, !isActive)}
                      className="btn-secondary flex-1 text-xs"
                    >
                      {isActive ? (
                        <>
                          <PauseCircle className="h-3.5 w-3.5" /> Pausar
                        </>
                      ) : (
                        <>
                          <PlayCircle className="h-3.5 w-3.5" /> Publicar
                        </>
                      )}
                    </button>
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>
    </>
  );
}
