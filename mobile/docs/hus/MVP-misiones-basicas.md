# MVP — Misiones básicas por visitas y compras confirmadas + Verificación LL-22

Fecha de implementación: 2026-12-03.
Rama: `feature/mvp-basic-missions` (base: `feature/LL-126-commercial-benefits` @ `62faee3`).
Estado: `PENDIENTE DE VALIDACIÓN MANUAL` (implementado y verificado en pruebas automatizadas aisladas; pendiente validación física de cámara QR/código manual y definición comercial final de metas/periodos por comercio).

## 1. Alcance MVP y decisiones registradas

- **Dos plantillas fijas MVP (`mission_scope = 'basic_mvp'`):**
  1. `confirmed_visits` — incremento exclusivo por actividades confirmadas con `activity_type = 'visit'`.
  2. `confirmed_purchases` — incremento exclusivo por actividades confirmadas con `activity_type = 'purchase'`.
  - No se mezclan ni se infieren compras a partir de visitas o viceversa.
  - Los puntos locales nunca se debitan ni actúan como precio al completar misiones.
- **Fuente de verdad transaccional:** `ActivityReceipt` + `record_confirmed_activity()` y `reverse_confirmed_activity()`. Ninguna lectura de QR, preview ni intento fallido incrementa progreso.
- **Definiciones comerciales pendientes de refinamiento:** la activación operativa por defecto de plantillas y montos de meta/recompensa por comercio sigue dependiendo de aprobación comercial; la migración no asigna valores arbitrarios a comercios existentes (los fixtures solo se usan en pruebas).

## 2. Cambios implementados

- **Backend (`backend/loyalty/`):**
  - Migraciones aditivas [`0016_basic_missions_mvp.py`](../../backend/loyalty/migrations/0016_basic_missions_mvp.py) y [`0017_mission_foreign_keys.py`](../../backend/loyalty/migrations/0017_mission_foreign_keys.py) (+ actualización de `provision_backend_role.py`):
    - `activity_receipts`: columnas `activity_type` (`purchase`/`visit`) y `status` (`confirmed`/`reversed`), restricción `activity_nonzero_grant_ck` ampliada para permitir visitas sin puntos/sellos obligatorios.
    - `missions`: `mission_scope` (`basic_mvp`/`v1_custom`), `template_code`, `rule_version`, `redemption_limit` y unicidad parcial activa por plantilla y comercio (`missions_basic_active_tpl_uk`).
    - `customer_missions`: `frozen_goal`, `frozen_rule_version`, `frozen_rule_snapshot`, `status` (`pending`/`completed`).
    - Nuevas tablas con RLS activo, acceso público/cliente revocado, `GRANT` a `loyloop_backend` y `ON DELETE CASCADE` real en PostgreSQL:
      - `mission_contributions` (`MissionContribution`, `unique(customer_mission, activity_receipt)`).
      - `mission_completions` (`MissionCompletion`, `OneToOne(customer_mission)` para resultado único).
  - [`mission_services.py`](../../backend/loyalty/mission_services.py) integrado dentro de la misma transacción atómica de `record_confirmed_activity` y `reverse_confirmed_activity`:
    - Idempotencia exacta ante reintentos y carreras (`select_for_update` + `unique(customer_mission, activity_receipt)` + `OneToOne` en `MissionCompletion`).
    - Reverso autorizado ajusta `MissionContribution.reversed_at` y recalcula progreso/estado sin borrar historial de `MissionCompletion`, de modo que volver a alcanzar la meta posteriormente nunca duplica puntos o resultados de completitud.
  - `v1_api.py`, `discovery_api.py`, `v1_urls.py`:
    - `POST /api/v1/businesses/<id>/activities/` acepta `activityType: 'purchase' | 'visit'` (incluido en el fingerprint de `Idempotency-Key`, devolviendo `409` ante cambio de tipo).
    - `GET /api/v1/me/missions/` (`MyMissionsView`) devuelve misiones básicas filtradas estrictamente por cliente autenticado y opcionalmente comercio.
    - `DiscoveryView` expone `basic_missions` sin N+1 queries y aplica el gating server-side `LOYLOOP_V1_MISSIONS_ENABLED` sobre `missions` V1 (ignorando `?phase=v1` cuando está apagado en servidor).
- **Verificación LL-22 & UI MVP (Web + Móvil):**
  - [`components/claim-validator.tsx`](../../components/claim-validator.tsx): preview sin consumo previo, confirmación explícita con `businessSlug` resuelto dinámicamente desde `/api/backend/session/` y panel rápido autorizado para registrar compra/visita confirmada o reversar la última actividad confirmada (`owner`/`manager`).
  - [`components/commerce-profile-view.tsx`](../../components/commerce-profile-view.tsx), [`lib/data/customer.ts`](../../lib/data/customer.ts), [`mobile/src/lib/loyloop-data.ts`](../src/lib/loyloop-data.ts) y [`mobile/src/app/comercio/[slug].tsx`](../src/app/comercio/[slug].tsx): muestran misiones básicas con plantilla, barra de progreso `actual/meta`, estado `Pendiente`/`Completada` y leyenda explícita `"Solo actividades confirmadas"`, sin habilitar tabs V1.

## 3. Comprobaciones realizadas

- Backend (`manage.py check` y `makemigrations --check --dry-run` en `local` y `postgres_ci`): sin errores ni migraciones pendientes.
- PostgreSQL 18 aislado (`127.0.0.1:55435`, `test_postgres.py`, `test_api.py`, `test_domain_api.py`): **ALL PASS**, cubriendo `0016` + `0017` apply/reverse/reapply/teardown `migrate zero`, cascada real en `delete_loyloop_account()`, y escenarios `MIS-01`..`MIS-11` (separación visitas vs compras, replay `200` / conflicto `409` por `activityType`, concurrencia meta exacta sin doble `MissionCompletion`, reverso autorizado con cruce de meta y re-completitud sin doble premio, aislamiento de clientes/tenants y `?phase=v1` bloqueado cuando flag = `False`).
- Web (`npm run test:backend-boundary` **20/20 PASS**, `npx tsc --noEmit` PASS, `npm run build` PASS en 27 rutas).
- Móvil (`npm run typecheck` PASS, `npm test` **32/32 PASS**).

## 4. Pendientes para cierre manual

1. Validación física presencial con cámara QR y código manual entre dispositivo cliente (`escanear.tsx` / `/c/escanear`) y operador en `/dashboard/validar` (`MIS-12`).
2. Confirmación comercial de metas numéricas iniciales y activación operativa de plantillas MVP por comercio.
