"use client";

import { useEffect, useRef, useState } from "react";
import { CheckCircle2, Copy, QrCode, X } from "lucide-react";
import { QRCodeCanvas } from "qrcode.react";

type ClaimQrProps = {
  action: "stamp_add" | "stamp_redeem" | "discount_redeem" | "points_boost";
  businessName?: string;
  businessSlug: string;
  label: string;
  description: string;
  disabled?: boolean;
  disabledMessage?: string;
  payload?: Record<string, unknown>;
  children: React.ReactNode;
  className?: string;
};

const actionLabels = {
  stamp_add: "Sumar sello",
  stamp_redeem: "Redimir tarjeta",
  discount_redeem: "Aplicar beneficio",
  points_boost: "Activar puntos dobles"
};

export function ClaimQr({
  action,
  businessName = "LoyLoop",
  businessSlug,
  label,
  description,
  disabled,
  disabledMessage,
  payload = {},
  children,
  className
}: ClaimQrProps) {
  const [open, setOpen] = useState(false);
  const [claimCode, setClaimCode] = useState("");
  const [manualCode, setManualCode] = useState("");
  const [expiresAt, setExpiresAt] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("pending");
  const attemptKey = useRef("");
  const requesting = useRef(false);

  async function openClaim(newRequest = true) {
    if (requesting.current) return;
    requesting.current = true;
    if (newRequest || !attemptKey.current) {
      attemptKey.current = crypto.randomUUID();
    }
    setOpen(true);
    setError("");
    setClaimCode("");
    setManualCode("");
    setExpiresAt("");
    setStatus("pending");
    setLoading(true);

    try {
      const response = await fetch("/api/claim-requests", {
        method: "POST",
        headers: { "Content-Type": "application/json", "Idempotency-Key": attemptKey.current },
        body: JSON.stringify({ actionType: action, businessSlug, payload }),
      });
      const result = await response.json();
      if (!response.ok || !result.ok) {
        throw new Error(result.message ?? "No se pudo generar el QR.");
      }
      setClaimCode(result.code);
      setManualCode(result.manualCode || "");
      setExpiresAt(result.expiresAt);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "No se pudo generar el QR.");
    } finally {
      requesting.current = false;
      setLoading(false);
    }
  }

  useEffect(() => {
    if (!open || !claimCode || status !== "pending") return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        const response = await fetch(`/api/backend/claim-requests/${encodeURIComponent(claimCode)}/`, { cache: "no-store" });
        if (response.ok) {
          const result = await response.json();
          if (active && ["approved", "expired", "rejected"].includes(result.status)) {
            setStatus(result.status);
            return;
          }
        }
      } catch {
        // Keep the code visible while a transient read is retried.
      }
      if (active) timer = setTimeout(poll, 3500);
    };
    void poll();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [open, claimCode, status]);

  if (disabled) {
    return (
      <button type="button" className={className} disabled title={disabledMessage}>
        {children}
      </button>
    );
  }

  return (
    <>
      <button type="button" className={className} onClick={() => openClaim()}>
        {children}
      </button>

      {open && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-ink/55 px-4">
          <div className="w-full max-w-sm rounded-lg bg-white p-5 shadow-soft">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-xs font-bold uppercase text-brand-600">{businessName}</p>
                <h3 className="mt-1 text-xl font-black text-ink">{label}</h3>
                <p className="mt-1 text-sm leading-6 text-muted">{description}</p>
              </div>
              <button
                className="grid h-9 w-9 place-items-center rounded-lg bg-slate-100 text-muted"
                onClick={() => setOpen(false)}
                aria-label="Cerrar"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="mt-5 rounded-lg border border-line bg-brand-50 p-5">
              <div className="grid aspect-square place-items-center rounded-lg bg-white p-4 text-brand-700">
                {loading ? (
                  <div className="text-center">
                    <QrCode className="mx-auto h-16 w-16 animate-pulse" />
                    <p className="mt-3 text-sm font-bold text-muted">Generando QR...</p>
                  </div>
                ) : error ? (
                  <p className="text-center text-sm font-bold text-red-600">{error}</p>
                ) : status === "approved" ? (
                  <p role="status" className="text-center font-bold text-emerald-700">Validación confirmada por el comercio</p>
                ) : status !== "pending" ? (
                  <p role="status" className="text-center font-bold text-red-600">
                    {status === "expired" ? "El código ha expirado." : "El comercio rechazó el canje."}
                  </p>
                ) : (
                  <QRCodeCanvas value={claimCode} size={190} level="M" includeMargin />
                )}
              </div>
              {claimCode && status === "pending" && <div className="mt-4 rounded-lg bg-white p-3 text-center">
                <p className="text-xs font-bold uppercase text-muted">Código para ingresar manualmente</p>
                <p
                  className="mt-1 font-mono font-black tracking-widest text-lg text-ink"
                  aria-label={`Código para ingresar manualmente: ${manualCode || claimCode}`}
                >
                  {manualCode ? manualCode.match(/.{1,4}/g)?.join(" ") : claimCode || "..."}
                </p>
              </div>}
            </div>

            <div className="mt-4 rounded-lg border border-emerald-100 bg-emerald-50 p-3">
              <div className="flex gap-2">
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-700" />
                <p className="text-sm leading-6 text-emerald-800">
                  Muéstrale este QR o el código manual al comercio. Al confirmarlo desde su panel se valida la acción y se actualizan tus beneficios.
                </p>
              </div>
            </div>

            <div className="mt-4 grid grid-cols-2 gap-2">
              <button
                className="btn-secondary text-xs"
                onClick={() => navigator.clipboard?.writeText(manualCode || claimCode)}
                disabled={!claimCode || status !== "pending"}
              >
                <Copy className="h-4 w-4" />
                Copiar código
              </button>
              {error || status === "expired" ? (
                <button className="btn-primary text-xs" onClick={() => openClaim(!error)}>
                  {error ? "Reintentar" : "Generar otro QR"}
                </button>
              ) : (
                <button className="btn-primary text-xs" onClick={() => setOpen(false)}>Listo</button>
              )}
            </div>

            <p className="mt-3 text-center text-[11px] font-bold text-muted">
              Tipo: {actionLabels[action]} · {expiresAt && status === "pending" ? `Expira a las ${new Date(expiresAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}` : ""}
            </p>
          </div>
        </div>
      )}
    </>
  );
}
