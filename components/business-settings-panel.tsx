"use client";

import { useState } from "react";
import { Eye, Globe, Image as ImageIcon, MapPin, PauseCircle, PlayCircle, Plus, Save, Store } from "lucide-react";
import { backendClient } from "@/lib/backend/client";
import type { BusinessLocationItem, OpeningHoursMap } from "@/lib/data/dashboard";

const DEFAULT_CATEGORIES = [
  "Cafetería",
  "Restaurante",
  "Barbería",
  "Heladería",
  "Lavado de autos",
  "Gimnasio",
  "Panadería",
  "Tienda",
  "Salud y bienestar",
  "Otros",
];

const DAYS: Array<{ key: string; label: string }> = [
  { key: "mon", label: "Lunes" },
  { key: "tue", label: "Martes" },
  { key: "wed", label: "Miércoles" },
  { key: "thu", label: "Jueves" },
  { key: "fri", label: "Viernes" },
  { key: "sat", label: "Sábado" },
  { key: "sun", label: "Domingo" },
];

type PreviewResult = {
  previewOnly: boolean;
  isPublished: boolean;
  business: {
    name: string;
    category: string;
    description: string;
    address: string;
    city: string;
    logo_url?: string | null;
    maps_url?: string | null;
    sedes: Array<{ id: string; name: string; address: string; city?: string; maps_url?: string | null }>;
  };
};

type Props = {
  business: {
    id: string;
    name: string;
    category: string;
    address: string | null;
    city: string | null;
    description: string | null;
    logo_url?: string | null;
    is_published?: boolean;
    timezone?: string;
    opening_hours?: OpeningHoursMap;
    available_categories?: string[];
    locations?: BusinessLocationItem[];
  };
};

export function BusinessSettingsPanel({ business }: Props) {
  const categories = business.available_categories?.length ? business.available_categories : DEFAULT_CATEGORIES;
  const [name, setName] = useState(business.name);
  const [category, setCategory] = useState(business.category || categories[0]);
  const [address, setAddress] = useState(business.address ?? "");
  const [city, setCity] = useState(business.city ?? "");
  const [description, setDescription] = useState(business.description ?? "");
  const [logoUrl, setLogoUrl] = useState(business.logo_url ?? "");
  const [timezone, setTimezone] = useState(business.timezone || "America/Bogota");
  const [isPublished, setIsPublished] = useState(business.is_published ?? true);
  const [hours, setHours] = useState<OpeningHoursMap>(business.opening_hours ?? {});
  const [locations, setLocations] = useState<BusinessLocationItem[]>(business.locations ?? []);

  const [newLocName, setNewLocName] = useState("");
  const [newLocAddress, setNewLocAddress] = useState("");
  const [newLocCity, setNewLocCity] = useState("");
  const [newLocLat, setNewLocLat] = useState("");
  const [newLocLon, setNewLocLon] = useState("");

  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<{ tone: "ok" | "err"; text: string } | null>(null);
  const [preview, setPreview] = useState<PreviewResult | null>(null);

  function setDayHour(dayKey: string, field: "closed" | "open" | "close", value: boolean | string) {
    setDirty(true);
    setHours((prev) => {
      const current = prev[dayKey] ?? { closed: false, ranges: [{ open: "08:00", close: "18:00" }] };
      if (field === "closed") {
        return {
          ...prev,
          [dayKey]: value
            ? { closed: true, ranges: [] }
            : { closed: false, ranges: current.ranges?.length ? current.ranges : [{ open: "08:00", close: "18:00" }] },
        };
      }
      const base = current.ranges?.[0] ?? { open: "08:00", close: "18:00" };
      const nextRange = { ...base, [field]: String(value) };
      return { ...prev, [dayKey]: { closed: false, ranges: [nextRange] } };
    });
  }

  async function uploadLogo(file: File) {
    if (file.size > 2 * 1024 * 1024) {
      setFeedback({ tone: "err", text: "Selecciona una imagen de hasta 2 MB." });
      return;
    }
    setSaving(true);
    try {
      const dataBase64 = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result).split(",", 2)[1] ?? "");
        reader.onerror = () => reject(new Error("No se pudo leer la imagen."));
        reader.readAsDataURL(file);
      });
      const { url } = await backendClient<{ url: string }>(
        `/v1/businesses/${business.id}/logo/upload/`,
        "POST",
        { filename: file.name, contentType: file.type, dataBase64 },
      );
      setLogoUrl(url);
      setFeedback({ tone: "ok", text: "Logo actualizado." });
    } catch (error) {
      setFeedback({ tone: "err", text: error instanceof Error ? error.message : "No se pudo guardar el logo." });
    } finally {
      setSaving(false);
    }
  }

  async function savePublicProfile(e: React.FormEvent) {
    e.preventDefault();
    if (saving) return;
    if (!name.trim()) {
      setFeedback({ tone: "err", text: "El nombre del comercio es obligatorio." });
      return;
    }
    setSaving(true);
    setFeedback(null);
    try {
      const updated = await backendClient<typeof business>(`/businesses/${business.id}/`, "PATCH", {
        name: name.trim(),
        category,
        address: address.trim() || null,
        city: city.trim() || null,
        description: description.trim() || null,
        logo_url: logoUrl.trim() || null,
        timezone: timezone.trim(),
        opening_hours: hours,
      });
      if (updated.locations) setLocations(updated.locations);
      setDirty(false);
      setFeedback({ tone: "ok", text: "Configuración pública guardada correctamente." });
    } catch (err) {
      setFeedback({ tone: "err", text: err instanceof Error ? err.message : "No se pudieron guardar los cambios." });
    } finally {
      setSaving(false);
    }
  }

  async function togglePublication() {
    if (saving) return;
    const nextState = !isPublished;
    if (!nextState && typeof window !== "undefined") {
      const ok = window.confirm("Al pausar el comercio dejará de aparecer en el catálogo público sin borrar historial ni miembros. ¿Deseas continuar?");
      if (!ok) return;
    }
    setSaving(true);
    setFeedback(null);
    try {
      await backendClient(`/businesses/${business.id}/`, "PATCH", { is_published: nextState });
      setIsPublished(nextState);
      setFeedback({
        tone: "ok",
        text: nextState ? "Comercio publicado en el catálogo." : "Comercio pausado del catálogo público.",
      });
    } catch (err) {
      setFeedback({ tone: "err", text: err instanceof Error ? err.message : "No se pudo cambiar el estado de publicación." });
    } finally {
      setSaving(false);
    }
  }

  async function loadPreview() {
    if (saving) return;
    setSaving(true);
    setFeedback(null);
    try {
      const result = await backendClient<PreviewResult>(`/businesses/${business.id}/preview/`, "POST", {
        name: name.trim(),
        category,
        address: address.trim(),
        city: city.trim(),
        description: description.trim(),
        logo_url: logoUrl.trim() || null,
        timezone: timezone.trim(),
        opening_hours: hours,
      });
      setPreview(result);
    } catch (err) {
      setFeedback({ tone: "err", text: err instanceof Error ? err.message : "No se pudo generar la vista previa." });
    } finally {
      setSaving(false);
    }
  }

  async function addLocation(e: React.FormEvent) {
    e.preventDefault();
    if (saving) return;
    if (!newLocName.trim() || !newLocAddress.trim()) {
      setFeedback({ tone: "err", text: "Nombre y dirección de la sede son obligatorios." });
      return;
    }
    if ((newLocLat.trim() && !newLocLon.trim()) || (!newLocLat.trim() && newLocLon.trim())) {
      setFeedback({ tone: "err", text: "Indica tanto la latitud como la longitud de la sede." });
      return;
    }
    setSaving(true);
    setFeedback(null);
    try {
      const created = await backendClient<BusinessLocationItem>(`/businesses/${business.id}/locations/`, "POST", {
        name: newLocName.trim(),
        address: newLocAddress.trim(),
        city: newLocCity.trim(),
        latitude: newLocLat.trim() ? Number(newLocLat.trim()) : null,
        longitude: newLocLon.trim() ? Number(newLocLon.trim()) : null,
        timezone: timezone.trim(),
      });
      setLocations((prev) => [...prev, created]);
      setNewLocName("");
      setNewLocAddress("");
      setNewLocCity("");
      setNewLocLat("");
      setNewLocLon("");
      setFeedback({ tone: "ok", text: `Sede "${created.name}" agregada.` });
    } catch (err) {
      setFeedback({ tone: "err", text: err instanceof Error ? err.message : "No se pudo agregar la sede." });
    } finally {
      setSaving(false);
    }
  }

  async function toggleLocationActive(loc: BusinessLocationItem) {
    if (saving) return;
    setSaving(true);
    setFeedback(null);
    try {
      const updated = await backendClient<BusinessLocationItem>(`/businesses/${business.id}/locations/${loc.id}/`, "PATCH", {
        active: !loc.active,
        expected_updated_at: loc.updated_at ?? undefined,
      });
      setLocations((prev) => prev.map((item) => (item.id === loc.id ? updated : item)));
      setFeedback({
        tone: "ok",
        text: updated.active ? `Sede "${updated.name}" reactivada.` : `Sede "${updated.name}" pausada (historial conservado).`,
      });
    } catch (err) {
      setFeedback({ tone: "err", text: err instanceof Error ? err.message : "No se pudo actualizar la sede." });
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="grid gap-6">
      {feedback && (
        <div
          role="status"
          aria-live="polite"
          className={`rounded-xl px-4 py-3 text-sm font-semibold ${
            feedback.tone === "ok" ? "bg-emerald-50 text-emerald-800" : "bg-brand-50 text-brand-700"
          }`}
        >
          {feedback.text}
        </div>
      )}

      <form onSubmit={savePublicProfile} className="rounded-lg border border-line bg-white p-5">
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <Store className="h-5 w-5 text-brand-500" />
            <div>
              <h2 className="font-black">Datos públicos, imagen y horarios</h2>
              {dirty && <p className="text-xs font-semibold text-amber-700">Tienes cambios sin guardar</p>}
            </div>
          </div>
          <div className="flex items-center gap-2">
            <span
              className={`rounded-full px-2.5 py-1 text-xs font-bold ${
                isPublished ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-600"
              }`}
            >
              {isPublished ? "Publicado" : "Pausado"}
            </span>
            <button
              type="button"
              onClick={togglePublication}
              disabled={saving}
              className="btn-secondary h-9 px-3 text-xs"
            >
              {isPublished ? <PauseCircle className="h-4 w-4" /> : <PlayCircle className="h-4 w-4" />}
              {isPublished ? "Pausar catálogo" : "Publicar"}
            </button>
          </div>
        </div>

        <div className="grid gap-4 md:grid-cols-2">
          <label className="grid gap-1 text-sm font-bold">
            Nombre del comercio
            <input
              value={name}
              onChange={(e) => { setName(e.target.value); setDirty(true); }}
              className="rounded-lg border border-line bg-slate-50 px-3 py-2 font-normal"
              required
            />
          </label>
          <label className="grid gap-1 text-sm font-bold">
            Categoría del catálogo
            <select
              value={category}
              onChange={(e) => { setCategory(e.target.value); setDirty(true); }}
              className="rounded-lg border border-line bg-slate-50 px-3 py-2 font-normal"
            >
              {categories.map((cat) => (
                <option key={cat} value={cat}>{cat}</option>
              ))}
            </select>
          </label>
          <label className="grid gap-1 text-sm font-bold">
            Dirección principal
            <input
              value={address}
              onChange={(e) => { setAddress(e.target.value); setDirty(true); }}
              className="rounded-lg border border-line bg-slate-50 px-3 py-2 font-normal"
            />
          </label>
          <label className="grid gap-1 text-sm font-bold">
            Ciudad
            <input
              value={city}
              onChange={(e) => { setCity(e.target.value); setDirty(true); }}
              className="rounded-lg border border-line bg-slate-50 px-3 py-2 font-normal"
            />
          </label>
          <label className="grid gap-1 text-sm font-bold">
            <span className="flex items-center gap-1.5"><ImageIcon className="h-4 w-4 text-brand-500" /> URL de logo (HTTPS Storage)</span>
            <input
              value={logoUrl}
              onChange={(e) => { setLogoUrl(e.target.value); setDirty(true); }}
              placeholder="https://.../storage/v1/object/public/..."
              className="rounded-lg border border-line bg-slate-50 px-3 py-2 font-normal"
            />
          </label>
          <label className="grid gap-1 text-sm font-bold">
            Cargar logo
            <input
              type="file"
              accept="image/png,image/jpeg,image/webp"
              disabled={saving}
              onChange={(event) => {
                const file = event.target.files?.[0];
                event.target.value = "";
                if (file) void uploadLogo(file);
              }}
              className="rounded-lg border border-line bg-slate-50 px-3 py-2 font-normal"
            />
          </label>
          <label className="grid gap-1 text-sm font-bold">
            <span className="flex items-center gap-1.5"><Globe className="h-4 w-4 text-brand-500" /> Zona horaria</span>
            <input
              value={timezone}
              onChange={(e) => { setTimezone(e.target.value); setDirty(true); }}
              className="rounded-lg border border-line bg-slate-50 px-3 py-2 font-normal"
            />
          </label>
        </div>

        <label className="mt-4 grid gap-1 text-sm font-bold">
          Descripción del programa de fidelización
          <textarea
            value={description}
            onChange={(e) => { setDescription(e.target.value); setDirty(true); }}
            rows={3}
            className="rounded-lg border border-line bg-slate-50 px-3 py-2 text-sm font-normal"
          />
        </label>

        <div className="mt-5 rounded-xl border border-line bg-slate-50/70 p-4">
          <p className="mb-3 text-sm font-bold">Horarios semanales (hora local {timezone})</p>
          <div className="grid gap-2">
            {DAYS.map((day) => {
              const entry = hours[day.key];
              const isClosed = Boolean(entry?.closed);
              const range = entry?.ranges?.[0] ?? { open: "08:00", close: "18:00" };
              return (
                <div key={day.key} className="grid grid-cols-[100px_auto_1fr_1fr] items-center gap-2 text-xs">
                  <span className="font-bold text-ink">{day.label}</span>
                  <label className="flex items-center gap-1 text-muted">
                    <input
                      type="checkbox"
                      checked={isClosed}
                      onChange={(e) => setDayHour(day.key, "closed", e.target.checked)}
                    />
                    Cerrado
                  </label>
                  <input
                    type="time"
                    disabled={isClosed}
                    value={range.open}
                    aria-label={`Apertura ${day.label}`}
                    onChange={(e) => setDayHour(day.key, "open", e.target.value)}
                    className="rounded-lg border border-line bg-white px-2 py-1 disabled:opacity-40"
                  />
                  <input
                    type="time"
                    disabled={isClosed}
                    value={range.close}
                    aria-label={`Cierre ${day.label}`}
                    onChange={(e) => setDayHour(day.key, "close", e.target.value)}
                    className="rounded-lg border border-line bg-white px-2 py-1 disabled:opacity-40"
                  />
                </div>
              );
            })}
          </div>
        </div>

        <div className="mt-4 flex flex-wrap justify-end gap-2">
          <button type="button" onClick={loadPreview} disabled={saving} className="btn-secondary">
            <Eye className="h-4 w-4" /> Vista previa
          </button>
          <button type="submit" disabled={saving} className="btn-primary">
            <Save className="h-4 w-4" /> {saving ? "Guardando..." : "Guardar datos del comercio"}
          </button>
        </div>
      </form>

      {preview && (
        <div className="rounded-xl border border-brand-100 bg-brand-50/40 p-5">
          <div className="mb-2 flex items-center justify-between">
            <span className="rounded-full bg-amber-50 px-2.5 py-1 text-xs font-bold text-amber-800">
              Vista previa (borrador sin publicar)
            </span>
            <button type="button" onClick={() => setPreview(null)} className="text-xs font-bold text-muted hover:text-ink">
              Cerrar
            </button>
          </div>
          <h3 className="text-lg font-black text-ink">{preview.business.name}</h3>
          <p className="text-xs font-semibold text-brand-700">{preview.business.category}</p>
          <p className="mt-1 text-sm text-muted">{preview.business.description}</p>
          <p className="mt-2 text-xs text-ink">
            {preview.business.sedes.length} {preview.business.sedes.length === 1 ? "sede activa" : "sedes activas"}
          </p>
        </div>
      )}

      <div className="rounded-lg border border-line bg-white p-5">
        <div className="mb-4 flex items-center gap-3">
          <MapPin className="h-5 w-5 text-brand-500" />
          <h2 className="font-black">Sedes del comercio</h2>
        </div>

        <form onSubmit={addLocation} className="mb-5 grid gap-3 rounded-lg border border-dashed border-brand-100 bg-brand-50/40 p-4 md:grid-cols-2">
          <input
            value={newLocName}
            onChange={(e) => setNewLocName(e.target.value)}
            placeholder="Nombre de sede (ej. Sede Norte)"
            aria-label="Nombre de nueva sede"
            className="rounded-lg border border-line bg-white px-3 py-2 text-sm"
          />
          <input
            value={newLocAddress}
            onChange={(e) => setNewLocAddress(e.target.value)}
            placeholder="Dirección física"
            aria-label="Dirección de nueva sede"
            className="rounded-lg border border-line bg-white px-3 py-2 text-sm"
          />
          <input
            value={newLocCity}
            onChange={(e) => setNewLocCity(e.target.value)}
            placeholder="Ciudad"
            aria-label="Ciudad de nueva sede"
            className="rounded-lg border border-line bg-white px-3 py-2 text-sm"
          />
          <div className="grid grid-cols-2 gap-2">
            <input
              value={newLocLat}
              onChange={(e) => setNewLocLat(e.target.value)}
              placeholder="Latitud (ej. 4.65)"
              aria-label="Latitud de nueva sede"
              className="rounded-lg border border-line bg-white px-3 py-2 text-sm"
            />
            <input
              value={newLocLon}
              onChange={(e) => setNewLocLon(e.target.value)}
              placeholder="Longitud (ej. -74.06)"
              aria-label="Longitud de nueva sede"
              className="rounded-lg border border-line bg-white px-3 py-2 text-sm"
            />
          </div>
          <div className="md:col-span-2 flex justify-end">
            <button type="submit" disabled={saving} className="btn-primary h-10 text-xs">
              <Plus className="h-4 w-4" /> Agregar sede
            </button>
          </div>
        </form>

        <div className="grid gap-3">
          {locations.length === 0 ? (
            <p className="text-sm text-muted">Aún no hay sedes adicionales registradas.</p>
          ) : (
            locations.map((loc) => (
              <div key={loc.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line p-4">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <p className="font-bold text-ink">{loc.name}</p>
                    <span className={`rounded-full px-2 py-0.5 text-xs font-bold ${loc.active ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-600"}`}>
                      {loc.active ? "Activa" : "Pausada"}
                    </span>
                  </div>
                  <p className="text-xs text-muted">{loc.address}{loc.city ? `, ${loc.city}` : ""}</p>
                  {loc.latitude != null && loc.longitude != null && (
                    <p className="text-[11px] text-muted">Coords: {loc.latitude}, {loc.longitude}</p>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => toggleLocationActive(loc)}
                  disabled={saving}
                  className="btn-secondary h-9 px-3 text-xs"
                >
                  {loc.active ? "Pausar sede" : "Reactivar"}
                </button>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
