"use client";

import { useState } from "react";
import { QRCodeSVG } from "qrcode.react";
import { backendClient } from "@/lib/backend/client";

export function MerchantJoinQr({ business, locations }: {
  business: {id: string; name: string; slug: string};
  locations: {id: string; name: string}[];
}) {
  const [location, setLocation] = useState("");
  const [url, setUrl] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function generate() {
    if (!location || busy) return;
    setError("");
    setBusy(true);
    try {
      const {slug, joinCode} = await backendClient<{slug: string; joinCode: string}>(
        `/v1/businesses/${business.id}/membership-qr/`, "POST", {locationId: location},
      );
      const link = new URL(`https://loyloop.app/comercio/${encodeURIComponent(slug)}`);
      link.searchParams.set("join", joinCode);
      setUrl(link.toString());
    } catch { setError("No pudimos generar el QR. Verifica que el comercio y la sede estén activos."); }
    finally { setBusy(false); }
  }

  return <section className="max-w-lg space-y-4 rounded-lg border border-line bg-white p-5">
    <h1 className="text-2xl font-black">QR de {business.name}</h1>
    <label className="grid gap-1">Sede
      <select className="rounded-lg border border-line p-2" value={location} disabled={busy}
        onChange={(event) => { setLocation(event.target.value); setUrl(""); setError(""); }}>
        <option value="">Selecciona una sede activa</option>
        {locations.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select>
    </label>
    <button className="btn-primary" disabled={!location || busy} onClick={generate}>{busy ? "Generando…" : "Generar QR"}</button>
    {error && <p role="alert">{error}</p>}
    {url && <div className="space-y-3">
      <QRCodeSVG value={url} size={240} marginSize={4} title="QR para unirse al comercio" />
      <button className="btn-secondary" onClick={() => window.print()}>Imprimir QR</button>
    </div>}
  </section>;
}
