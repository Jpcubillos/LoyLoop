# Subtarea V1 — Misiones visibles en Inicio, Beneficios y ficha de comercio

Fecha de implementación: 2026-12-03.
Rama: `feature/v1-missions-gated` (base: `feature/mvp-basic-missions` @ `9b1fb91`).
Estado: `DESHABILITADA EN MVP / PENDIENTE DE APROBACIÓN V1 Y CONFIRMACIÓN DE ID EN JIRA` (`LOYLOOP_V1_MISSIONS_ENABLED=False`).

## 1. Alcance y reglas aplicadas

- **Control en servidor + cliente:** `DiscoveryView` únicamente entrega misiones avanzadas (`missions` V1 y `mission_history`) cuando `settings.LOYLOOP_V1_MISSIONS_ENABLED=True` en servidor **y** se solicita la fase V1. En MVP, incluso manipular `?phase=v1` o `X-LoyLoop-Phase: v1` devuelve `missions: []`.
- **Diferencia entre descubrimiento activo e historial:**
  - `missions`: incluye únicamente misiones V1 publicadas (`active=True`), vigentes (`starts_at <= now < ends_at`) y con cupo disponible (`MissionCompletion.count() < redemption_limit` si aplica).
  - `mission_history`: conserva progreso e historial de misiones del cliente autenticado (incluyendo vencidas `expired: True` y completadas) sin volver a mostrarlas como ofertas activas nuevas.
- **Superficies cliente (Web y Móvil):**
  - **Inicio** (`mobile/src/app/index.tsx` dentro del mismo `ScrollView` único; web `/c`): muestra bloque de misiones V1 únicamente cuando el flag V1 y la respuesta de servidor traen misiones activas.
  - **Beneficios** (`app/c/recompensas/page.tsx`, `mobile/src/app/recompensas.tsx`): tab `"Misiones"` oculta en MVP y habilitada en V1 sin nuevo navbar ni duplicados.
  - **Ficha de comercio** (`components/commerce-profile-view.tsx`, `mobile/src/app/comercio/[slug].tsx`): misiones V1 filtradas por comercio; en MVP solo se muestran las dos plantillas fijas básicas (`basic_missions`).

## 2. Comprobaciones realizadas

- PostgreSQL 18 aislado (`test_domain_api.py`): verifica que con flag `False` incluso `?phase=v1` retorna `missions=[]`, y con `override_settings(LOYLOOP_V1_MISSIONS_ENABLED=True)` excluye misiones V1 expiradas de `missions` activas mientras las preserva en `mission_history` (`expired=True`).
- Web (`test:backend-boundary` 20/20, `tsc`, `next build` en 27 rutas) y Móvil (`typecheck`, `npm test` 32/32): **ALL PASS**.

## 3. Pendientes

1. Confirmar el ID definitivo en Jira para esta subtarea V1 y completar revisión visual interactiva en los tres tabs (Inicio, Beneficios, ficha de comercio) cuando se active V1 en ambiente de pruebas.
