"use client";

import { useState, type FormEvent } from "react";
import { backendClient } from "@/lib/backend/client";

type Policy = {version: number; requiredStamps: number; rewardName: string};

export function StampProgramSettings({businessId, initial}: {businessId: string; initial: Policy}) {
  const [policy, setPolicy] = useState(initial);
  const [requiredStamps, setRequiredStamps] = useState(String(initial.requiredStamps));
  const [rewardName, setRewardName] = useState(initial.rewardName);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const route = `/v1/businesses/${businessId}/stamp-program/`;

  function apply(next: Policy) {
    setPolicy(next);
    setRequiredStamps(String(next.requiredStamps));
    setRewardName(next.rewardName);
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setMessage("");
    try {
      apply(await backendClient<Policy>(route, "PUT", {
        expectedVersion: policy.version, requiredStamps: Number(requiredStamps), rewardName: rewardName.trim(),
      }));
      setMessage("Regla guardada. Los ciclos en curso conservan su meta y recompensa.");
    } catch {
      setMessage("No se guardó la regla. Si cambió en otra sesión, vuelve a cargar la versión vigente.");
    } finally { setBusy(false); }
  }

  async function reload() {
    try { apply(await backendClient<Policy>(route)); setMessage("Versión vigente cargada."); }
    catch { setMessage("No pudimos cargar la regla."); }
  }

  return <div className="space-y-3 rounded-lg border border-line bg-white p-5">
    <h2 className="font-black">Programa de sellos</h2>
    <p className="text-sm text-muted">Versión {policy.version}. Los cambios aplican al próximo ciclo. Cada recompensa confirmada reinicia los sellos.</p>
    <form onSubmit={save} className="grid gap-3 sm:grid-cols-2">
      <label className="grid gap-1 text-sm font-bold">Sellos requeridos
        <input type="number" min={1} max={100} required value={requiredStamps}
          onChange={(e) => setRequiredStamps(e.target.value)} className="rounded-lg border border-line p-2" />
      </label>
      <label className="grid gap-1 text-sm font-bold">Recompensa
        <input required minLength={2} maxLength={160} value={rewardName}
          onChange={(e) => setRewardName(e.target.value)} className="rounded-lg border border-line p-2" />
      </label>
      <button type="submit" disabled={busy} className="btn-primary">Guardar regla de sellos</button>
      <button type="button" disabled={busy} onClick={reload} className="btn-secondary">Recargar regla vigente</button>
    </form>
    {message && <p role="status" className="text-sm">{message}</p>}
  </div>;
}
