"use client";

import { useEffect, useState, type FormEvent } from "react";
import { backendClient } from "@/lib/backend/client";

type Kind = "business" | "account";
type RecordRow = { id: string; name: string; active: boolean; email?: string; published?: boolean };

export default function PlatformRecordsPage() {
  const [criteria, setCriteria] = useState({ kind: "business" as Kind, q: "", state: "" });
  const [rows, setRows] = useState<RecordRow[]>([]);
  const [selection, setSelection] = useState<RecordRow | null>(null);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState("");
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    let current = true;
    setLoading(true);
    setRows([]);
    const query = new URLSearchParams({ kind: criteria.kind, q: criteria.q });
    if (criteria.state) query.set("state", criteria.state);
    backendClient<RecordRow[]>(`/v1/platform/records/?${query}`)
      .then((result) => { if (current) setRows(result); })
      .catch(() => { if (current) setMessage("No pudimos consultar los registros. Verifica tu acceso e intenta otra vez."); })
      .finally(() => { if (current) setLoading(false); });
    return () => { current = false; };
  }, [criteria, revision]);

  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    setSelection(null);
    setMessage("");
    setCriteria({ kind: data.get("kind") === "account" ? "account" : "business",
      q: String(data.get("q") ?? "").trim(), state: String(data.get("state") ?? "") });
  }

  async function changeAccess(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selection || busy) return;
    const reason = String(new FormData(event.currentTarget).get("reason"));
    setBusy(true);
    setMessage("");
    try {
      await backendClient(`/v1/platform/records/${criteria.kind}/${selection.id}/`, "PATCH",
        { active: !selection.active, reason });
      setSelection(null);
      setMessage("El estado se actualizó.");
      setRevision((value) => value + 1);
    } catch {
      setMessage("No pudimos actualizar el estado. Verifica tus permisos e intenta nuevamente.");
    } finally { setBusy(false); }
  }

  return <div className="space-y-5">
    <h1 className="text-2xl font-black">Comercios y usuarios</h1>
    <form onSubmit={search} className="flex flex-wrap items-end gap-3">
      <label className="grid gap-1">Registros
        <select name="kind" className="rounded-lg border border-line p-2"><option value="business">Comercios</option><option value="account">Usuarios</option></select>
      </label>
      <label className="grid gap-1">Nombre, correo o comercio
        <input name="q" maxLength={100} className="rounded-lg border border-line p-2" />
      </label>
      <label className="grid gap-1">Estado
        <select name="state" className="rounded-lg border border-line p-2"><option value="">Todos</option><option value="active">Activo</option><option value="suspended">Suspendido</option></select>
      </label>
      <button disabled={busy} className="btn-primary">Buscar</button>
    </form>
    {message && <p role="status">{message}</p>}
    {loading && <p role="status">Cargando registros…</p>}
    {!loading && !message && !rows.length && <p className="text-muted">No encontramos registros.</p>}
    {rows.map((row) => <div key={row.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line bg-white p-4">
      <div><p className="font-bold">{row.name}</p><p className="text-sm text-muted">{row.email} {row.active ? "Activo" : "Suspendido"}{row.published === false ? " · Sin publicar" : ""}</p></div>
      <button disabled={busy} className="btn-secondary" onClick={() => setSelection(row)}>{row.active ? "Suspender" : "Reactivar"}</button>
    </div>)}
    {selection && <form key={selection.id} onSubmit={changeAccess} className="space-y-3 rounded-lg border border-line bg-white p-4">
      <h2 className="text-lg font-bold">{selection.active ? "Suspender" : "Reactivar"} {selection.name}</h2>
      <label className="grid gap-1">Motivo
        <select name="reason" required defaultValue="" className="rounded-lg border border-line p-2">
          <option value="" disabled>Selecciona un motivo</option><option value="security">Seguridad</option>
          <option value="support">Caso de soporte</option><option value="policy">Políticas de uso</option><option value="resolved">Incidencia resuelta</option>
        </select>
      </label>
      <div className="flex gap-2">
        <button className="btn-primary" disabled={busy}>Confirmar</button>
        <button type="button" className="btn-secondary" disabled={busy} onClick={() => setSelection(null)}>Cancelar</button>
      </div>
    </form>}
  </div>;
}
