"use client";

import { useEffect, useRef, useState } from "react";
import { Camera, CheckCircle2, Clock, Loader2, QrCode, ShieldAlert, Sparkles, User, X, XCircle } from "lucide-react";

type PreviewData = {
  claimId: string;
  code: string;
  customerName: string;
  customerId: string;
  actionType: string;
  benefitTitle: string;
  detail: string;
  expiresAt: string;
  status: string;
  canConfirm: boolean;
};

export function ClaimValidator() {
  const [code, setCode] = useState("");
  const [message, setMessage] = useState("");
  const [ok, setOk] = useState<boolean | null>(null);
  const [loading, setLoading] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [scanMode, setScanMode] = useState<"claim" | "identity">("claim");
  const [scannedIdentity,setScannedIdentity] = useState<{code:string;scan:number}|null>(null);
  const [preview, setPreview] = useState<PreviewData | null>(null);
  const [businessSlug, setBusinessSlug] = useState("cafe-central");
  const [businessId, setBusinessId] = useState<string | null>(null);
  const [businessRole, setBusinessRole] = useState<string | null>(null);
  const scannerRef = useRef<any>(null);
  const [claimLocations,setClaimLocations] = useState<{id:string;name:string;active:boolean}[]|null>(null);
  const [claimLocation,setClaimLocation] = useState("");
  useEffect(()=>{
    if(!businessId) return;
    const controller=new AbortController();
    fetch(`/api/backend/v1/businesses/${businessId}/locations/`,{cache:"no-store",signal:controller.signal}).then(async response=>{
      if(!response.ok) throw new Error("No pudimos consultar las sedes.");
      const rows=(await response.json() as {id:string;name:string;active:boolean}[]).filter(x=>x.active);
      if(!controller.signal.aborted){setClaimLocations(rows);setClaimLocation(rows.length===1?rows[0].id:"");}
    }).catch(()=>{if(!controller.signal.aborted)setClaimLocations(null);});
    return ()=>controller.abort();
  },[businessId]);

  useEffect(() => {
    let active = true;
    fetch("/api/backend/session/", { cache: "no-store" })
      .then((res) => (res.ok ? res.json() : null))
      .then((session) => {
        if (!active || !session?.business_id) return;
        setBusinessId(session.business_id);
        setBusinessRole(session.business_role ?? null);
        const match = (session.businesses || []).find((b: any) => b.id === session.business_id);
        if (match?.slug) setBusinessSlug(match.slug);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  // Paso 1: Inspeccionar / Previsualizar el código sin consumirlo
  async function inspectCode(targetCode = code) {
    const cleanCode = targetCode.trim();
    if (!cleanCode || !claimLocation) {setMessage("Selecciona una sede activa antes de validar.");return;}

    setLoading(true);
    setMessage("");
    setOk(null);
    setPreview(null);

    try {
      const response = await fetch("/api/claim-requests/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code: cleanCode, locationId: claimLocation })
      });

      const result = await response.json().catch(() => ({
        ok: false,
        message: "El servidor respondio con un formato inesperado."
      }));

      if (!response.ok || !result.ok) {
        setOk(false);
        setMessage(result.message ?? "No se pudo validar el código.");
        return;
      }

      setPreview(result as PreviewData);
      setCode(cleanCode);
    } catch (error) {
      setOk(false);
      setMessage(error instanceof Error ? error.message : "Error de conexión al consultar el código.");
    } finally {
      setLoading(false);
    }
  }

  // Paso 2: Confirmación explícita atómica del comercio
  async function confirmOperation() {
    if (!preview) return;

    setConfirming(true);
    setMessage("");

    try {
      const response = await fetch("/api/claim-requests/validate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          code: preview.code,
          businessSlug, locationId: claimLocation
        })
      });

      const result = await response.json().catch(() => ({
        ok: false,
        message: "El servidor respondio con un formato inesperado."
      }));

      if (!response.ok || !result.ok) {
        setOk(false);
        setMessage(result.message ?? "No se pudo confirmar la operación.");
        return;
      }

      setOk(true);
      setMessage(result.message ?? "Operación confirmada y beneficio otorgado con éxito.");
      setPreview(null);
      setCode("");
    } catch (error) {
      setOk(false);
      setMessage(error instanceof Error ? error.message : "No se pudo conectar con el servidor para confirmar.");
    } finally {
      setConfirming(false);
    }
  }

  function cancelPreview() {
    setPreview(null);
    setMessage("");
    setOk(null);
  }

  useEffect(() => {
    let cancelled = false;

    async function startScanner() {
      if (!scanning) return;

      const { Html5Qrcode } = await import("html5-qrcode");
      if (cancelled) return;

      const scanner = new Html5Qrcode("claim-qr-reader");
      let handled=false;
      scannerRef.current = scanner;

      try {
        await scanner.start(
          { facingMode: "environment" },
          { fps: 10, qrbox: { width: 240, height: 240 } },
          async (decodedText: string) => {
            if(handled || cancelled) return;
            handled=true;
            setScanning(false);
            await scanner.stop().catch(() => {});
            if (scanMode === "identity") {
              setScannedIdentity({code:decodedText,scan:Date.now()});
            } else {
              setCode(decodedText);
              await inspectCode(decodedText);
            }
          },
          () => {}
        );
      } catch (error) {
        setScanning(false);
        setOk(false);
        setMessage(error instanceof Error ? error.message : "No se pudo abrir la camara.");
      }
    }

    startScanner();

    return () => {
      cancelled = true;
      if (scannerRef.current?.isScanning) {
        scannerRef.current.stop().catch(() => {});
      }
    };
  }, [scanning, scanMode]);

  return (
    <div className="rounded-lg border border-line bg-white p-5">
      <div className="flex items-center justify-between">
        <h2 className="font-black">Escáner del comercio</h2>
        {preview && (
          <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-bold text-amber-700">
            <Clock className="h-3 w-3" /> Pendiente de confirmación
          </span>
        )}
      </div>

      <label className="mt-3 grid gap-1 text-sm font-bold">Sede de validación
        <select className="rounded-lg border border-line p-2" value={claimLocation} disabled={!!preview || confirming} onChange={e=>setClaimLocation(e.target.value)}>
          <option value="">Selecciona una sede activa</option>{claimLocations?.map(l=><option key={l.id} value={l.id}>{l.name}</option>)}
        </select>
      </label>
      {!claimLocations?.length && <p className="mt-2 text-xs text-muted">No hay sedes activas autorizadas disponibles para validar.</p>}
      {!preview && (
        <div className="mt-5 grid aspect-square place-items-center rounded-lg border-2 border-dashed border-brand-200 bg-brand-50 p-4">
          {scanning ? (
            <div id="claim-qr-reader" className="w-full overflow-hidden rounded-lg bg-white" />
          ) : (
            <div className="text-center">
              <QrCode className="mx-auto h-28 w-28 text-brand-700" />
              <p className="mt-4 font-black">Apunta al QR del cliente</p>
              <p className="mt-2 max-w-xs text-sm leading-6 text-muted">
                También puedes pegar el código QR o el código manual de 16 dígitos.
              </p>
            </div>
          )}
        </div>
      )}

      {/* Vista previa de confirmación explícita (LL-22) */}
      {preview && (
        <div className="mt-5 rounded-lg border-2 border-brand-500 bg-brand-50/50 p-5">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-3">
              <span className="grid h-10 w-10 place-items-center rounded-full bg-brand-100 text-brand-700 font-bold">
                <User className="h-5 w-5" />
              </span>
              <div>
                <p className="text-xs font-bold uppercase text-muted">Cliente verificado</p>
                <p className="font-black text-lg text-ink">{preview.customerName}</p>
              </div>
            </div>
            <button
              onClick={cancelPreview}
              className="text-slate-400 hover:text-slate-600 p-1"
              title="Cancelar previsualización"
            >
              <X className="h-5 w-5" />
            </button>
          </div>

          <div className="mt-4 space-y-2 rounded-lg bg-white p-4 border border-line">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold text-muted uppercase">Operación</span>
              <span className="inline-flex items-center gap-1 rounded-full bg-brand-50 px-2 py-0.5 text-xs font-bold text-brand-700">
                <Sparkles className="h-3.5 w-3.5" /> {preview.benefitTitle}
              </span>
            </div>
            <p className="text-sm font-semibold text-ink">{preview.detail}</p>
            <div className="border-t border-line pt-2 text-xs text-muted flex justify-between">
              <span>Código: <strong className="font-mono text-ink">{preview.code}</strong></span>
              <span>Expira: <strong>{new Date(preview.expiresAt).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</strong></span>
            </div>
          </div>

          <div className="mt-5 grid grid-cols-2 gap-3">
            <button
              className="btn-secondary"
              onClick={cancelPreview}
              disabled={confirming}
            >
              Cancelar
            </button>
            <button
              className="btn-primary"
              onClick={confirmOperation}
              disabled={confirming}
            >
              {confirming ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" /> Confirmando...
                </>
              ) : (
                <>
                  <CheckCircle2 className="h-4 w-4" /> Confirmar canje
                </>
              )}
            </button>
          </div>
        </div>
      )}

      {/* Controles de entrada de código */}
      {!preview && (
        <div className="mt-4 grid gap-2">
          <input
            value={code}
            onChange={(event) => setCode(event.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") void inspectCode();
            }}
            className="rounded-lg border border-line bg-slate-50 px-3 py-2 text-sm font-bold tracking-wide outline-none focus:border-brand-500"
            placeholder="Pega el QR o código manual (ej. 16 dígitos)"
            aria-label="Código de validación del cliente"
          />
          <div className="grid grid-cols-2 gap-2">
            <button className="btn-secondary" onClick={() => {setScanMode("claim");setScanning((value) => !value);}}>
              <Camera className="h-4 w-4" />
              {scanning ? "Cerrar cámara" : "Escanear canje"}
            </button>
            <button className="btn-primary" onClick={() => inspectCode()} disabled={loading || !code.trim() || !claimLocation}>
              {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <CheckCircle2 className="h-4 w-4" />}
              Inspeccionar
            </button>
          </div>
        </div>
      )}

      {message && (
        <div className={`mt-4 rounded-lg p-3 ${ok ? "bg-emerald-50 text-emerald-800 border border-emerald-200" : "bg-red-50 text-red-700 border border-red-200"}`}>
          <div className="flex gap-2">
            {ok ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" /> : <XCircle className="mt-0.5 h-4 w-4 shrink-0" />}
            <div>
              <p className="text-sm font-bold leading-6">{message}</p>
              {ok && (
                <button
                  onClick={() => {
                    setMessage("");
                    setOk(null);
                  }}
                  className="mt-2 text-xs font-bold underline text-emerald-900"
                >
                  Escanear siguiente cliente
                </button>
              )}
            </div>
          </div>
        </div>
      )}

      {businessId && (
        <OperatorActivityQuickPanel
          businessId={businessId}
          canReverse={businessRole === "owner" || businessRole === "manager"}
          scannedIdentity={scannedIdentity}
          onScanIdentity={() => {setPreview(null);setMessage("");setScanMode("identity");setScanning(true);}}
        />
      )}
    </div>
  );
}

function OperatorActivityQuickPanel({
  businessId,
  canReverse,
  scannedIdentity,
  onScanIdentity,
}: {
  businessId: string;
  canReverse: boolean;
  scannedIdentity:{code:string;scan:number}|null;
  onScanIdentity:()=>void;
}) {
  const [open, setOpen] = useState(false);
  const [identityCode, setIdentityCode] = useState("");
  const [activityType, setActivityType] = useState<"purchase" | "visit">("purchase");
  const [reason, setReason] = useState("Compra confirmada en caja");
  const [busy, setBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [lastReceiptId, setLastReceiptId] = useState<string | null>(null);

  const [locations, setLocations] = useState<{ id: string; name: string; active: boolean }[] | null>(null);
  const [locationsFailed, setLocationsFailed] = useState(false);
  const [locationId, setLocationId] = useState("");
  const [purchasePesos, setPurchasePesos] = useState("");
  const pendingActivity = useRef<{ fingerprint: string; key: string; membershipId: string } | null>(null);
  useEffect(()=>{if(scannedIdentity){setIdentityCode(scannedIdentity.code);setOpen(true);setStatusMsg(null);}},[scannedIdentity]);

  useEffect(() => {
    if (!open) return;
    const request = new AbortController();
    setLocations(null);
    setLocationsFailed(false);
    fetch(`/api/backend/v1/businesses/${businessId}/locations/`, { signal: request.signal, cache: "no-store" })
      .then(async (response) => {
        if (!response.ok) throw new Error("No pudimos cargar las sedes.");
        const rows = (await response.json() as { id: string; name: string; active: boolean }[]).filter((row) => row.active);
        if (request.signal.aborted) return;
        setLocations(rows);
        setLocationId((selected) => rows.some((row) => row.id === selected) ? selected : rows.length === 1 ? rows[0].id : "");
      })
      .catch(() => {
        if (!request.signal.aborted) setLocationsFailed(true);
      });
    return () => request.abort();
  }, [businessId, open]);

  async function recordActivity(e: React.FormEvent) {
    e.preventDefault();
    const code = identityCode.trim();
    const purchaseCents = Number(purchasePesos) * 100;
    if (!code || !locationId || !locations?.some((row) => row.id === locationId)) return;
    if (activityType === "purchase" && (!purchasePesos || !Number.isSafeInteger(purchaseCents) || purchaseCents < 1 || purchaseCents > 2147483647)) {
      setStatusMsg("Ingresa el valor de la compra en pesos.");
      return;
    }
    const details = {
      locationId,
      activityType,
      reason: reason.trim() || (activityType === "visit" ? "Visita confirmada" : "Compra confirmada"),
      ...(activityType === "visit" ? { pointsAwarded: 0, stampsAdded: 0 } : { purchaseCents }),
    };
    const fingerprint = JSON.stringify([businessId, code, details]);
    setBusy(true);
    setStatusMsg(null);
    try {
      let pending = pendingActivity.current;
      if (!pending || pending.fingerprint !== fingerprint) {
        const idRes = await fetch(`/api/backend/v1/businesses/${businessId}/identify/`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ code, locationId }),
        });
        const idData = await idRes.json().catch(() => null);
        if (!idRes.ok || !idData?.membershipId) {
          throw new Error("No pudimos verificar el código de identificación del cliente.");
        }
        pending = { fingerprint, membershipId: idData.membershipId, key: `act-${crypto.randomUUID()}` };
        pendingActivity.current = pending;
      }
      const actRes = await fetch(`/api/backend/v1/businesses/${businessId}/activities/`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "Idempotency-Key": pending.key },
        body: JSON.stringify({ ...details, membershipId: pending.membershipId }),
      });
      const actData = await actRes.json().catch(() => null);
      if (!actRes.ok || !actData?.id) {
        if (actRes.status === 400 || actRes.status === 404) {
          pendingActivity.current = null;
          throw new Error("Revisa el valor de la compra y la sede. Genera un nuevo código después de corregirlos.");
        }
        throw new Error("No pudimos confirmar el registro. Reintenta con los mismos datos.");
      }
      pendingActivity.current = null;
      setLastReceiptId(actData.id);
      setIdentityCode("");
      setPurchasePesos("");
      setStatusMsg(activityType === "visit" ? "Visita confirmada y contabilizada." : "Compra confirmada y acreditada.");
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Error al registrar actividad.");
    } finally {
      setBusy(false);
    }
  }

  async function reverseLast() {
    if (!lastReceiptId || !window.confirm("¿Reversar la última actividad registrada? Se ajustará el progreso de misiones asociadas.")) {
      return;
    }
    setBusy(true);
    try {
      const res = await fetch(`/api/backend/v1/businesses/${businessId}/activities/${lastReceiptId}/reverse/`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reason: "Reverso autorizado desde validador" }),
      });
      if (!res.ok) throw new Error("No fue posible reversar la actividad.");
      setStatusMsg("Actividad reversada y auditoría registrada.");
      setLastReceiptId(null);
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Error al reversar.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mt-5 border-t border-line pt-4">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="text-xs font-bold text-brand-600 hover:underline"
      >
        {open ? "Ocultar registro rápido de compra/visita" : "Registrar compra o visita confirmada"}
      </button>
      {open && (
        <form onSubmit={recordActivity} className="mt-3 grid gap-2.5 rounded-lg border border-line bg-slate-50 p-3">
          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => {
                setActivityType("purchase");
                setReason("Compra confirmada en caja");
              }}
              className={`rounded-lg px-3 py-1.5 text-xs font-bold ${
                activityType === "purchase" ? "bg-brand-500 text-white" : "bg-white text-ink border border-line"
              }`}
            >
              Compra confirmada
            </button>
            <button
              type="button"
              onClick={() => {
                setActivityType("visit");
                setReason("Visita confirmada en sede");
              }}
              className={`rounded-lg px-3 py-1.5 text-xs font-bold ${
                activityType === "visit" ? "bg-brand-500 text-white" : "bg-white text-ink border border-line"
              }`}
            >
              Visita confirmada
            </button>
          </div>
          <label className="grid gap-1 text-xs font-bold">
            Sede
            <select required value={locationId} onChange={(event) => setLocationId(event.target.value)}
              disabled={busy || !locations?.length} className="rounded-lg border border-line p-2 font-normal">
              <option value="">Selecciona una sede</option>
              {locations?.map((location) => <option key={location.id} value={location.id}>{location.name}</option>)}
            </select>
          </label>
          {locationsFailed && <p role="alert" className="text-xs text-rose-700">No pudimos cargar las sedes. Cierra y vuelve a abrir el formulario.</p>}
          {locations?.length === 0 && <p className="text-xs text-muted">Configura una sede activa para registrar la actividad.</p>}
          {activityType === "purchase" && (
            <label className="grid gap-1 text-xs font-bold">
              Valor de la compra (COP)
              <input required type="number" min="1" step="1" inputMode="numeric" value={purchasePesos}
                disabled={busy} onChange={(event) => setPurchasePesos(event.target.value)}
                className="rounded-lg border border-line p-2 font-normal" />
            </label>
          )}
          <button type="button" className="btn-secondary" disabled={busy} onClick={onScanIdentity}><Camera className="h-4 w-4"/>Escanear QR de identificación</button>
          <input
            aria-label="Código de identificación temporal"
            value={identityCode}
            onChange={(e) => setIdentityCode(e.target.value)}
            placeholder="Código de identificación temporal del cliente"
            className="rounded-lg border border-line bg-white px-3 py-1.5 text-xs"
            required
          />
          <input
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="Motivo (5-200 caracteres)"
            className="rounded-lg border border-line bg-white px-3 py-1.5 text-xs"
            required
          />
          <button type="submit" disabled={busy || !locationId || !locations?.length} className="btn-primary text-xs">
            {busy ? "Procesando..." : "Confirmar actividad"}
          </button>
          {canReverse && lastReceiptId && (
            <button
              type="button"
              disabled={busy}
              onClick={() => void reverseLast()}
              className="btn-secondary text-xs text-rose-700"
            >
              Reversar última actividad ({lastReceiptId.slice(0, 8)})
            </button>
          )}
          {statusMsg && <p className="text-xs font-semibold text-slate-700">{statusMsg}</p>}
        </form>
      )}
    </div>
  );
}
