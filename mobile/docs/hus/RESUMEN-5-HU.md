# Reporte Consolidado de Implementación Integral — 5 Historias de Usuario (LoyLoop)

> **Estado transversal (Definition of Done Sección 15):**  
> **“Implementación realizada según el alcance comprobado. Pendiente de validación/condiciones indicadas. HU NO finalizada.”**  
> Todas las HUs cuentan con código integrado, migraciones probadas en PostgreSQL 18 aislado y suites automatizadas en verde; ninguna debe marcarse como `Listo` en Jira hasta ejecutar las corridas remotas de CI, verificación Supabase live (MFA/RLS) y validación manual/física en dispositivo (cámara/QR/mapa).

---

## 14.1 Resumen ejecutivo

- **Fecha:** 2026-12-03
- **Entorno local comprobado:** Windows (`git 2.52.0.windows.1`), Node `v25.2.1`, npm `11.6.2`, Python `3.11.9` (`backend/.venv` + `scratch/sec-venv`), `Django==5.2.19`, `djangorestframework==3.18.2`, `Next.js 15.5.29`, PostgreSQL `18.1` aislado local en `127.0.0.1:55435` (`loyloop_ll235`).
- **Estrategia de ramas apiladas y motivo:** Se partió de `feature/client-qr-merchant-validation` (`b067ca0d1cfa140ca31234e04733c22a8693c29f`, rama con el último cambio MVP de QR/loyalty que no estaba aún en `develop`) para heredar el núcleo QR/discovery/RLS sin tocar esa rama ni hacer merge a `develop`/`main`. Cada HU se aisló en una rama apilada y verificada en secuencia técnica: Auth/Seguridad (`LL-96`) -> Comercio/Sedes (`LL-129`) -> Beneficios comerciales (`LL-126`) -> Misiones básicas MVP (`MVP`) -> Misiones V1 bajo gating (`V1`) -> Release Security (`LL-99`).

| HU / Subtema | Estado implementación | Pruebas automáticas | CI remoto | Validación manual / física | Rama / Commit (`HEAD`) | Dependencias | Bloqueos / Pendientes | PR base propuesta |
|---|---|---|---|---|---|---|---|---|
| **LL-96** `[MVP] Reforzar autenticación y seguridad de sesiones` (3 subtareas) | `IMPLEMENTADA Y VERIFICADA AUTOMÁTICAMENTE` | PASS (`unittest` 38/38, `test_domain_api.py`, `tests/backend-boundary.test.cjs` 20/20, `mobile/scripts/test.cjs` 32/32) | Pendiente corrida remota | **PENDIENTE** (TOTP MFA real en Supabase y prueba física móvil) | `origin/feature/LL-96-auth-session-security` @ `ef42329026cfbbf2443ae7b3ee7827ccbebc982` | Épica LL-95 | Validación manual con proveedor Supabase live / TOTP | `feature/client-qr-merchant-validation` (o `develop` tras merge de PR #4) |
| **LL-129** `[MVP] Panel comercial: configuración y sedes` (3 subtareas) | `IMPLEMENTADA Y VERIFICADA AUTOMÁTICAMENTE` | PASS (`0014`, `test_domain_api.py` `129-*`, web boundary 20/20, `next build` 27 rutas, móvil 32/32) | Pendiente corrida remota | **PENDIENTE** (mapa nativo en dispositivo y Figma Desktop live) | `origin/feature/LL-129-business-settings-locations` @ `6f65acb3c253d99147c9aca0c1bcae6ee7415608` | LL-14, LL-96 | Navegación física externa a Google Maps / inspección visual Figma | `feature/LL-96-auth-session-security` |
| **LL-126** `[MVP] Panel comercial: campañas, promociones y recompensas` (3 subtareas) | `IMPLEMENTADA Y VERIFICADA AUTOMÁTICAMENTE` | PASS (`0015`, `test_domain_api.py` `126-*` + race `ThreadPoolExecutor`, web/móvil PASS) | Pendiente corrida remota | **PENDIENTE** (flujo completo panel + app real) | `origin/feature/LL-126-commercial-benefits` @ `62faee3ce18ab7882f6d8b8596c843a6fd4648d8` | LL-24, LL-129 | Gating explícito en MVP (`LOYLOOP_V1_MISSIONS_ENABLED=False`) | `feature/LL-129-business-settings-locations` |
| **Misiones MVP + LL-22** `[MVP] Misiones básicas` + Escaneo/validación | `IMPLEMENTADA Y VERIFICADA AUTOMÁTICAMENTE` | PASS (`0016`, `0017`, `test_domain_api.py` `MIS-01..11`, CASCADE delete, web/móvil PASS) | Pendiente corrida remota | **PENDIENTE** (escaneo físico QR con cámara) | `origin/feature/mvp-basic-missions` @ `9b1fb913dcdc033fe32ee896d3ac39e160cf09ac` | LL-96, LL-129, LL-126, LL-22 | Cámara QR física en Android/iOS + Web | `feature/LL-126-commercial-benefits` |
| **Misiones V1 (LL-30 + visibles)** `[V1] Configurar` + `[V1] Misiones visibles` | `IMPLEMENTADA Y VERIFICADA AUTOMÁTICAMENTE` (apagada por defecto en MVP) | PASS (`LOYLOOP_V1_MISSIONS_ENABLED` False/True en PG, `rule_version`/snapshot congelado, vencidas/historial) | Pendiente corrida remota | **PENDIENTE** (activación post-MVP y refinamiento comercial) | `origin/feature/v1-missions-gated` @ `16e7210c809ac1fbf2aa1914c262b925ee820702` | Misiones MVP, LL-30, LL-31, LL-123, LL-115, LL-120 | Apagada intencionalmente hasta autorización V1 | `feature/mvp-basic-missions` |
| **LL-99** `[MVP] Ejecutar verificación de seguridad previa al lanzamiento` (3 subtareas) | `IMPLEMENTADA Y VERIFICADA AUTOMÁTICAMENTE` | PASS en PG/SAST/pip-audit (`test_ll99_security.py`, `pip-audit` `0`, `bandit prod` `0`, `test_security_controls.py`) | Pendiente corrida remota (`security-scans` + `gitleaks`) | **PENDIENTE** (pentest externo + revisión manual + upgrade `expo-router`/`next`) | `feature/LL-99-release-security` (push al cierre de este reporte; base `16e7210`) | LL-96 y las 4 HUs funcionales | **NO-GO producción** por CVEs High breaking-major en `mobile/` (`expo-router`) y web (`next`/`postcss`), CI remoto y pentest | `feature/v1-missions-gated` |

---

## 14.2 Detalle técnico y trazabilidad por HU y subtarea

### HU 1 — LL-96 `[MVP] Reforzar autenticación y seguridad de sesiones`

1. **Identificación y subtareas:** Contexto transversal Épica LL-95 (responsable **Santiago Flórez**). Subtareas: (1.1) Configurar MFA y políticas por rol; (1.2) Endurecer sesiones, acceso y recuperación de cuenta; (1.3) Probar abuso de autenticación y enumeración de cuentas.
2. **Diagnóstico inicial:** `config/jwt_verification.py` y `config/authentication.py` validaban firma RS256/ES256, `exp` e identidad Supabase, pero carecían de verificación servidor de `aal2` para aprobadores/comercios con MFA requerido, no existía tabla de revocación inmediata (`revoked_sessions` / `user_session_cutoffs`), `/api/backend-session` no validaba `next` contra open-redirect ni aplicaba rate limit anti-enumeración en endpoints auth web.
3. **Solución técnica:**
   - Migración `backend/loyalty/migrations/0013_auth_session_security.py`: `Business.mfa_required`, `RevokedSession`, `UserSessionCutoff` + políticas RLS y privilegios `loyloop_backend` (`provision_backend_role.py`).
   - Backend (`config/jwt_verification.py`, `config/authentication.py`, `loyalty/access.py`, `loyalty/auth_api.py`, `loyalty/throttles.py`, `loyalty/admin_api.py`, `loyalty/api.py`, `loyalty/urls.py`, `loyalty/v1_urls.py`): validación `aal2` para `PlatformBusinessApprover` y comercios con `mfa_required=True`; `POST /api/v1/session/revoke/` (`single` / `global` + `cutoff_at`); `GET/PATCH /api/v1/businesses/<id>/security/` (solo `owner` con `aal2`); `POST /api/v1/auth/guard/` con `AuthGuardThrottle`.
   - Web/Móvil (`app/api/auth-guard/route.ts`, `app/api/backend-session/route.ts`, `lib/auth-access.ts` `sanitizeNextPath`, `lib/auth-rate-limit.ts`, `components/auth-form.tsx`, `components/auth-gate.tsx`, `mobile/src/lib/auth-service.ts`, `mobile/src/components/SessionLifecycle.tsx`): revocación al cerrar sesión/recuperación, reto MFA TOTP y respuestas neutrales anti-enumeración.
4. **Matriz de trazabilidad:**

| Criterio LL-96 | Subtarea | Implementación | Prueba / Evidencia | Estado |
|---|---|---|---|---|
| Accesos administrativos requieren segundo factor (`aal2`) y MFA configurable por comercio | 1.1 Configurar MFA y políticas | `loyalty/access.py`, `loyalty/auth_api.py` (`BusinessSecurityView`), `config/jwt_verification.py` | `test_jwks.py` (`test_aal_and_nbf_claims_enforced`), `test_domain_api.py`, `test_ll99_security.py` (`99-AUTH`: `403` `aal1` -> `200` `aal2`) | **PASS** (API/mock JWT); **PENDIENTE** (TOTP live Supabase) |
| Intentos repetidos activan límites sin enumeración | 1.2 / 1.3 Abuso y enumeración | `app/api/auth-guard/route.ts`, `lib/auth-rate-limit.ts`, `loyalty/auth_api.py` (`PublicAuthGuardView`), `loyalty/throttles.py` | `tests/backend-boundary.test.cjs` (`LL-96: auth guard`), `mobile/scripts/auth.test.cjs` (respuestas neutrales) | **PASS** |
| Cerrar sesión o cambiar credenciales invalida sesiones (`single`/`global`) | 1.2 Sesiones y revocación | `RevokedSession`, `UserSessionCutoff`, `config/authentication.py`, `app/api/backend-session/route.ts` | `test_authentication.py` (`test_revoked_session_fails_closed_even_when_provider_returns_user`), `mobile/scripts/auth.test.cjs` | **PASS** |
| Tokens de recuperación un solo uso y expiración; sin open redirect | 1.2 / 1.3 Recuperación y redirects | `mobile/src/lib/auth-service.ts`, `lib/auth-access.ts` (`sanitizeNextPath`), Supabase Auth PKCE/OTP | `mobile/scripts/auth.test.cjs` (código expirado y cierre global tras cambio de clave), `tests/backend-boundary.test.cjs` | **PASS** (simulado); **PENDIENTE** (Supabase live) |

5. **Pruebas y documentación:** Ver [LL-96.md](file:///C:/Users/ASUS/Desktop/Global/lolilu/LoyLoop/mobile/docs/hus/LL-96.md); re-verificado tras todo el lote en `unittest` (`38/38 OK`), `test_domain_api.py` PASS, `test_ll99_security.py` PASS, `tests/backend-boundary.test.cjs` (`20/20`) y `mobile/scripts/test.cjs` (`32/32`).
6. **Diseño y plataformas:** Sin desvío visual respecto a los tokens LoyLoop en `components/auth-form.tsx` y `components/auth-gate.tsx`; acceso directo a Figma Desktop no disponible en sesión.
7. **Migraciones y configuración:** `0013_auth_session_security`; probar TOTP real en Supabase Auth (enrolamiento y rate limit servidor en dashboard Supabase). Rollback compatible con `migrate loyalty 0012` en entorno aislado.
8. **Git:** Rama `origin/feature/LL-96-auth-session-security` @ `ef42329026cfbbf2443ae7b3ee7827ccbebc982` (`38` archivos, `+1395/-131`).
9. **Guion manual:** Levantar Django + Next; iniciar sesión como aprobador sin MFA -> verificar bloqueo `403` y reto TOTP; enrolar MFA -> `200`; fallar login 6 veces -> rate limit sin revelar existencia de correo; cerrar sesión -> token previo responde `401`.
10. **Cierre LL-96:** **IMPLEMENTADA Y VERIFICADA AUTOMÁTICAMENTE** — pendiente validación manual TOTP en Supabase real.

---

### HU 2 — LL-129 `[MVP] Panel comercial: configuración y sedes`

1. **Identificación y subtareas:** MVP (depende de LL-14; habilita LL-122/LL-120). Subtareas: Frontend (`LL-129`), Backend (`LL-129`), Pruebas (`LL-129`).
2. **Diagnóstico inicial:** `app/dashboard/configuracion/page.tsx` solo mostraba formulario básico sin gestión de sedes, `Business` carecía de `is_published`, `timezone`, `opening_hours` ni `BusinessLocation` contaba con validaciones de coordenadas, bloqueo optimista ni snapshot histórico inmutable en `ActivityReceipt`.
3. **Solución técnica:**
   - Migración `0014_business_settings_locations.py` (`Business` + `BusinessLocation` + `ActivityReceipt.location`/`location_snapshot`) y módulo `backend/loyalty/location_validators.py` (`MAX_LOGO_BYTES`, magic bytes PNG/JPEG/WEBP, rechazo SVG XSS/SSRF, validación coordenadas/horarios/Google Maps URL segura).
   - Endpoints en `v1_api.py`: `GET/PATCH /api/v1/businesses/<id>/`, `GET/POST/PATCH /api/v1/businesses/<id>/locations/(<loc_id>/)` con conflicto `409` por versión obsoleta, `POST /api/v1/businesses/<id>/logo/`, `POST /api/v1/businesses/<id>/preview/` (`previewOnly: True`), y `DiscoveryView` ocultando comercios/sedes pausadas y exponiendo `available_categories`.
   - Frontend Web (`components/business-settings-panel.tsx` en `app/dashboard/configuracion/page.tsx`, `app/c/comercios/page.tsx`, `components/commerce-profile-view.tsx`, `lib/data/customer.ts`, `lib/data/dashboard.ts`) y Móvil (`CommerceControls.tsx`, `discovery-types.ts`, `loyloop-data.ts`).
4. **Matriz de trazabilidad:**

| Criterio LL-129 | Subtarea | Implementación | Prueba / Evidencia | Estado |
|---|---|---|---|---|
| Solo rol autorizado (`owner`) edita datos públicos y sedes; cajero/otro tenant `403` | Backend / Seguridad | `v1_api.py` (`require_business_role(..., {'owner'})`), `test_ll99_security.py` | `test_domain_api.py` (`129-P1`: owner `200`, cashier/other `403`), `tests/backend-boundary.test.cjs` | **PASS** |
| Se validan dirección, horarios, coordenadas, categoría, logo/SSRF y concurrencia `409` | Backend / Frontend | `location_validators.py`, `BusinessSettingsPanel` | `test_domain_api.py` (`129-L1..L4`: coords fuera rango `400`, bloqueo optimista `409`, SSRF/SVG `400`, PNG `200`) | **PASS** |
| Publicar/pausar actualiza catálogo y mapa externo; transacciones conservan sede histórica | Backend / Frontend | `discovery_api.py`, `ActivityReceipt.location_snapshot`, `commerce-profile-view.tsx` | `test_domain_api.py` (`129-M1`: comercio/sede pausada oculta en discovery y snapshot preservado), `129-V1` preview | **PASS** |
| Estados de carga, vacío, error y reflejo en web y móvil sin demo fallback | Frontend / Pruebas | `components/business-settings-panel.tsx`, `mobile/src/lib/loyloop-data.ts` | `tests/backend-boundary.test.cjs` (`LL-129`), `next build` (27/27), `mobile/scripts/test.cjs` (`32/32`) | **PASS** |

5. **Pruebas y documentación:** Ver [LL-129.md](file:///C:/Users/ASUS/Desktop/Global/lolilu/LoyLoop/mobile/docs/hus/LL-129.md).
6. **Diseño y plataformas:** Panel implementado con paleta neutra/azul LoyLoop y componentes de `dashboard-shell.tsx`; revisión en navegador móvil físico pendiente.
7. **Migraciones:** `0014_business_settings_locations` (probada ida y vuelta en PostgreSQL 18). Sin nuevas env vars obligatorias.
8. **Git:** `origin/feature/LL-129-business-settings-locations` @ `6f65acb3c253d99147c9aca0c1bcae6ee7415608` (`23` archivos, `+1664/-160`).
9. **Guion manual:** Iniciar como `owner` -> `/dashboard/configuracion` -> editar horario/logo/sede -> pausar sede con actividad previa -> comprobar en `/c/comercios` y `/c/[slug]` que desaparece de sedes activas mientras el recibo previo conserva `locationSnapshot`, y abrir enlace de mapa externo.
10. **Cierre LL-129:** **IMPLEMENTADA Y VERIFICADA AUTOMÁTICAMENTE** — pendiente apertura física de mapa externo y revisión visual contra Figma Desktop.

---

### HU 3 — LL-126 `[MVP] Panel comercial: campañas, promociones y recompensas`

1. **Identificación y subtareas:** MVP (depende LL-24; segmentación LL-26 y misiones LL-30 diferidas a V1). Subtareas: Frontend (`LL-126`), Backend (`LL-126`), Pruebas (`LL-126`).
2. **Diagnóstico inicial:** `app/dashboard/recompensas/page.tsx` y `campanas/page.tsx` estaban desacopladas y leían parcialmente de cliente directo sin panel unificado ni preview servidor; `Reward` carecía de vigencia (`starts_at`/`ends_at`) e `idempotency_key`; faltaba protección `409` al eliminar ofertas con redenciones confirmadas y no existía gating explícito contra configuraciones V1 en MVP.
3. **Solución técnica:**
   - `config/settings/base.py`: `LOYLOOP_V1_MISSIONS_ENABLED = env_bool("LOYLOOP_V1_MISSIONS_ENABLED", False)`.
   - Migración `0015_commercial_benefits_mvp.py`: `Reward.starts_at`/`ends_at`/`idempotency_key`/`idempotency_fingerprint`, `Campaign.idempotency_key`/`idempotency_fingerprint`, checks de ventana válida y constraints únicas parciales.
   - Backend (`loyalty/api.py`, `loyalty/domain_services.py`, `loyalty/discovery_api.py`, `urls.py`, `v1_urls.py`): `OffersView` con `Idempotency-Key` (`200` idéntico / `409` conflicto), bloqueo `400` al bajar cupo por debajo de redenciones confirmadas, bloqueo `409` en `DELETE` si hay redenciones, rechazo de segmentación/crédito en MVP, `POST /api/v1/businesses/<id>/offers/preview/` (`evaluate_offer_preview`, `pointsDebited: 0`), y `claim_action` tipado en discovery filtrando ofertas vencidas/no iniciadas.
   - Web/Móvil (`components/commercial-offer-manager.tsx`, `app/dashboard/recompensas/page.tsx`, `app/dashboard/campanas/page.tsx`, `app/api/backend/[...path]/route.ts`, `lib/backend/client.ts`, `lib/data/dashboard.ts`, `app/c/recompensas/page.tsx`, `lib/data/customer.ts`, `mobile/src/lib/discovery-types.ts`, `mobile/src/lib/loyloop-data.ts`).
4. **Matriz de trazabilidad:**

| Criterio LL-126 | Subtarea | Implementación | Prueba / Evidencia | Estado |
|---|---|---|---|---|
| Comercio autorizado crea, edita, pausa y publica beneficios con vigencia y cupo válidos; idempotencia | Backend / Frontend | `OffersView`, `CommercialOfferManager`, `0015` | `test_domain_api.py` (`126-C1..H1` incluyendo carrera `ThreadPoolExecutor` en último cupo, `Idempotency-Key` `200`/`409`, `409` DELETE con redenciones) | **PASS** |
| Vista previa coincide con elegibilidad del servidor sin deducir puntos (`pointsDebited: 0`) | Backend / Frontend | `OfferEligibilityPreviewView`, `evaluate_offer_preview` | `test_domain_api.py` (preview puntos/vigencia/cupo), `mobile/scripts/loyalty.test.cjs` (`LL-126`), `tests/backend-boundary.test.cjs` (`LL-126`) | **PASS** |
| No existe costo/débito en puntos; misiones y segmentación quedan bloqueadas en MVP | Backend / Frontend | `api.py` (`OffersView`), `CommercialOfferManager`, `discovery_api.py` | `test_domain_api.py` (`400` al intentar segmentación/crédito en MVP), `test_ll99_security.py` | **PASS** |

5. **Pruebas y documentación:** Ver [LL-126.md](file:///C:/Users/ASUS/Desktop/Global/lolilu/LoyLoop/mobile/docs/hus/LL-126.md).
6. **Diseño y plataformas:** `CommercialOfferManager` mantiene botones primarios, pills de estado y alertas Inline sin puntos-moneda; pendiente captura visual live.
7. **Migraciones y variables:** `0015_commercial_benefits_mvp`; nueva variable opcional `LOYLOOP_V1_MISSIONS_ENABLED=False` (default seguro).
8. **Git:** `origin/feature/LL-126-commercial-benefits` @ `62faee3ce18ab7882f6d8b8596c843a6fd4648d8` (`23` archivos, `+1373/-440`).
9. **Guion manual:** `/dashboard/recompensas` y `/campanas` como `owner` -> crear beneficio con vigencia y cupo `1` -> probar preview con miembro elegible y no elegible (`pointsDebited: 0`) -> emitir QR en `/c/recompensas` -> confirmar en `/dashboard/validar` -> intentar 2.º canje o bajar cupo -> error controlado.
10. **Cierre LL-126:** **IMPLEMENTADA Y VERIFICADA AUTOMÁTICAMENTE** — pendiente validación manual E2E en navegador/móvil.

---

### HU 4 — Misiones MVP (`[MVP] Misiones básicas` + LL-22) y Subtareas V1 (`LL-30` + Misiones Visibles)

1. **Identificación y subtareas:** Compuesta por alcance **MVP** (`Misiones básicas por visitas y compras confirmadas` + `[MVP] Escaneo y validación de transacción (LL-22)`) y alcance **V1 bajo gating** (`LL-30 [V1] Configurar misiones por comercio` + `[V1] Misiones visibles en Inicio, Beneficios y ficha de comercio`).
2. **Diagnóstico inicial:** No existía seguimiento atómico de progreso de misiones ligado a actividades confirmadas ni reversos (`MissionContribution`, `MissionCompletion`), `ActivityReceipt` no distinguía visitas sin puntos (`activity_type='visit'`), `components/claim-validator.tsx` usaba slug fijo y no ofrecía registro de visitas/compras con reverso, y las misiones V1 no tenían bloqueo servidor ni snapshot de reglas congeladas LL-30.
3. **Solución técnica:**
   - **Fase 4A (MVP):** Migraciones `0016_basic_missions_mvp.py` y `0017_mission_foreign_keys.py` + `provision_backend_role.py` (`ActivityReceipt.activity_type`/`status`, widened `activity_nonzero_grant_ck`, `Mission.mission_scope`/`template_code`/`rule_version`/`redemption_limit`, `CustomerMission.frozen_*`, nuevas tablas `MissionContribution` y `MissionCompletion` con RLS y `ON DELETE CASCADE`). Servicio `backend/loyalty/mission_services.py` acoplado dentro de `record_confirmed_activity` y `reverse_confirmed_activity`; endpoint `GET /api/v1/me/missions/`; `discovery_api.py` exponiendo `basic_missions` y bloqueando `?phase=v1` cuando `LOYLOOP_V1_MISSIONS_ENABLED=False`. UI en `components/claim-validator.tsx` (slug dinámico + registro rápido visita/compra + reverso), `components/commerce-profile-view.tsx` y `mobile/src/app/comercio/[slug].tsx`.
   - **Fase 4B (V1 gated):** `OffersView` bloquea `missions` con `403` si `LOYLOOP_V1_MISSIONS_ENABLED=False` y al habilitarse incrementa `Mission.rule_version` conservando `CustomerMission.frozen_goal`/`frozen_rule_version`/`frozen_rule_snapshot` (incluyendo `frozen_reward_points` y `frozen_limit` al completar). `DiscoveryView` excluye misiones vencidas/no iniciadas/cupo agotado de `missions` activas y expone `mission_history`. UI en `app/dashboard/misiones/page.tsx` (aviso MVP cerrado por defecto / formulario V1 con `NEXT_PUBLIC_LOYLOOP_V1_MISSIONS_ENABLED=true`), `app/c/page.tsx` y `mobile/src/app/index.tsx`.
4. **Matriz de trazabilidad:**

| Criterio (MVP + LL-22 + V1 LL-30/Visibles) | Alcance / Subtarea | Implementación | Prueba / Evidencia | Estado |
|---|---|---|---|---|
| Solo actividades confirmadas por operador LL-22 avanzan misiones; duplicados/fallos/otro comercio no cuentan | MVP + LL-22 | `mission_services.py`, `domain_services.py`, `MerchantPointsView`, `UniqueConstraint` en `mission_contributions` | `test_domain_api.py` (`MIS-01..MIS-06`: idempotencia, fallo `400`, reverso `200`/`409`, aislamiento) | **PASS** |
| Progreso y estado pendiente/completada visibles sin gastar puntos; premio 1 sola vez (`OneToOne`) | MVP | `MyMissionsView`, `DiscoveryView.basic_missions`, `commerce-profile-view.tsx`, `comercio/[slug].tsx` | `test_domain_api.py` (`MIS-07..MIS-11`: exactamente una `MissionCompletion`, `points_balance` nunca negativo) | **PASS** |
| LL-22: operador autorizado, validación cliente/comercio, confirmación explícita, idempotencia y error recuperable | LL-22 MVP | `components/claim-validator.tsx`, `ValidateClaimView`, `PreviewClaimView` | `test_domain_api.py` + `tests/backend-boundary.test.cjs` | **PASS** (API/web); **PENDIENTE** (cámara QR física) |
| Configurador V1 LL-30 (objetivo, periodo, límite, premio, pausa) y reglas congeladas para progreso iniciado | V1 LL-30 | `api.py` (`OffersView` + `rule_version`), `mission_services.py` (`frozen_rule_snapshot`), `app/dashboard/misiones/page.tsx` | `test_domain_api.py` (LL-30: `403` en MVP, con flag V1 incrementa `rule_version` pero cliente completa con meta/puntos congelados) | **PASS** (flag False/True en PG) |
| Misiones V1 visibles en Inicio/Beneficios/Ficha solo vigentes; vencidas/historial sin duplicados; apagado en MVP | V1 Visibles | `discovery_api.py`, `app/c/page.tsx`, `mobile/src/app/index.tsx` | `test_domain_api.py`, `tests/backend-boundary.test.cjs` (`MVP basic missions`) | **PASS** |
| Eliminación de cuenta en cascada incluye contribuciones y logros nuevos | Transversal SQL | `0017_mission_foreign_keys.py` (`ON DELETE CASCADE`) | `test_domain_api.py` (`DELETE /api/v1/me/account/` -> `204` + conteos `0`) | **PASS** |

5. **Pruebas y documentación:** Ver [MVP-misiones-basicas.md](file:///C:/Users/ASUS/Desktop/Global/lolilu/LoyLoop/mobile/docs/hus/MVP-misiones-basicas.md), [LL-30.md](file:///C:/Users/ASUS/Desktop/Global/lolilu/LoyLoop/mobile/docs/hus/LL-30.md) y [V1-misiones-visibles.md](file:///C:/Users/ASUS/Desktop/Global/lolilu/LoyLoop/mobile/docs/hus/V1-misiones-visibles.md).
6. **Diseño y plataformas:** Corregido contraste de texto en `app/c/page.tsx` (`text-blue-100` -> `text-white/90`); `claim-validator.tsx`, ficha cliente web y móvil alineados visualmente; pendiente validación física cámara QR.
7. **Migraciones y flags:** `0016_basic_missions_mvp`, `0017_mission_foreign_keys`. Flag V1 `LOYLOOP_V1_MISSIONS_ENABLED=False` y `NEXT_PUBLIC_LOYLOOP_V1_MISSIONS_ENABLED=false` por defecto (verificación V1 apagada en MVP comprobada en servidor y clientes).
8. **Git:** MVP @ `9b1fb913dcdc033fe32ee896d3ac39e160cf09ac` (`19` archivos, `+1272/-29`); V1 gated @ `16e7210c809ac1fbf2aa1914c262b925ee820702` (`12` archivos, `+326/-36`).
9. **Guion manual:** En modo MVP: confirmar que `/dashboard/misiones` bloquea creación V1 y discovery oculta `missions`; desde `/dashboard/validar` registrar visita/compra confirmada y reversar -> validar progreso `basic_missions` en `/c/[slug]`.
10. **Cierre HU 4:** **IMPLEMENTADA Y VERIFICADA AUTOMÁTICAMENTE** — MVP pendiente de cámara QR física; V1 apagada por alcance hasta aprobación de refinamiento.

---

### HU 5 — LL-99 `[MVP] Ejecutar verificación de seguridad previa al lanzamiento`

1. **Identificación y subtareas:** Control transversal de lanzamiento Épica LL-95 (responsable **Santiago Flórez**). Subtareas: (5.1) Integrar escaneos de seguridad en CI; (5.2) Automatizar pruebas de permisos, tenant y abuso; (5.3) Realizar revisión OWASP y cerrar hallazgos de lanzamiento.
2. **Diagnóstico inicial:** `.github/workflows/django-backend.yml` no tenía job `security-scans`, faltaba `.gitleaks.toml`, no existía suite unificada de abuso/concurrencia/RLS LL-99 (`test_ll99_security.py`) ni autoprueba negativa/positiva de escáneres (`test_security_controls.py`), `requirements.txt` tenía `djangorestframework==3.17.2` con 3 CVEs, `adopt_business_schema.py` disparaba Bandit `B608`, y `package-lock.json` raíz y móvil tenían vulnerabilidades Critical/High.
3. **Solución técnica:**
   - `.gitleaks.toml` + job `security-scans` + paso `test_ll99_security.py` en `.github/workflows/django-backend.yml`.
   - `backend/scripts/test_security_controls.py` (verifica `check_client_secrets.py`, fixture temporal de secreto y fixture positiva/negativa de Bandit).
   - `backend/scripts/test_ll99_security.py` (RLS/privilegios `anon`/`authenticated`/`public` vs `loyloop_backend` en 15 tablas sensibles, `aal2` approver, aislamiento cross-tenant BOLA, RBAC `cashier`, mass assignment `business_id`, bloqueo V1 servidor, SSRF/SVG en logo, race de último cupo `ThreadPoolExecutor(2)`, QR cruzado y misiones básicas).
   - Remediaciones reales: `djangorestframework==3.18.2` (`pip-audit` `0` CVEs), `adopt_business_schema.py` migrado a `psycopg.sql.Identifier` (`bandit` app `0` Medium/High), `npm audit fix` sin `--force` en web (`17 -> 2` vulns, `0` críticas, `next@15.5.29`) y móvil (`22 -> 8` vulns, `0` críticas).
4. **Matriz de trazabilidad:**

| Criterio LL-99 | Subtarea | Implementación | Prueba / Evidencia | Estado |
|---|---|---|---|---|
| Controles se ejecutan en integración continua | 5.1 Escaneos en CI | `.github/workflows/django-backend.yml` (`security-scans`, `test_ll99_security.py`), `.gitleaks.toml` | Archivo CI validado; ejecución local de equivalentes (`pip-audit`, `bandit`, `npm audit`, `test_security_controls.py`, `test_ll99_security.py`) | **IMPLEMENTADO** (pendiente corrida remota en GitHub Actions) |
| No se publica con secretos detectados ni vulnerabilidades críticas/altas abiertas | 5.1 / 5.3 Escaneos | `check_client_secrets.py`, `test_security_controls.py`, `requirements.txt`, `npm audit fix` | Secretos: `0` (`check_client_secrets`); Python: `0` (`pip-audit`, `bandit` prod); Web/Móvil: **CVEs High abiertos breaking-major** (`postcss`/`next@16.5.0`, `decode-uri-component`/`expo-router@58.0.34`) | **FAIL / BLOQUEANTE PROD** (`NO-GO` documentado en `LL-99.md`) |
| Escenarios de aislamiento, roles y abuso tienen evidencia reproducible | 5.2 Pruebas automatizadas | `backend/scripts/test_ll99_security.py`, `test_domain_api.py`, `backend/tests/` | Suite `test_ll99_security.py` + `unittest` 38/38 + PG suites PASS con exit `0` | **PASS** |
| Revisión OWASP y hallazgos con severidad, responsable y fecha objetivo; pentest/revisión manual previa a prod | 5.3 OWASP y cierre | [LL-99.md](file:///C:/Users/ASUS/Desktop/Global/lolilu/LoyLoop/mobile/docs/hus/LL-99.md) (Top 10:2021, API:2023, ASVS, MASVS, `LL99-F01..F07`) | Registro completo; pentest externo y validación física marcados pendientes | **PENDIENTE MANUAL / PENTEST** |

5. **Pruebas, diseño, migraciones, Git, guion:** Ver [LL-99.md](file:///C:/Users/ASUS/Desktop/Global/lolilu/LoyLoop/mobile/docs/hus/LL-99.md). Sin nuevas migraciones DB; rama `feature/LL-99-release-security` apilada sobre `16e7210`.

---

## 14.3 Cierre transversal y lanzamiento

- **Estado final comprobado sobre `feature/LL-99-release-security`:**
  - Backend Django: `manage.py check` (`0 issues`), `makemigrations --check --dry-run` (`local` y `postgres_ci`: `No changes detected`), `check_client_secrets.py` (exit `0`), `test_security_controls.py` (exit `0`), `unittest discover -s tests -v` (**38/38 OK**), `test_postgres.py` (PASS), `test_api.py` (PASS), `test_domain_api.py` (PASS), `test_ll99_security.py` (**PASS**, exit `0`).
  - SAST / Dependencias Python: `pip-audit -r requirements.txt --no-deps --disable-pip` -> `No known vulnerabilities found` (exit `0`); `bandit -r config loyalty -ll -ii -x loyalty/migrations` -> `0` issues (exit `0`); `bandit -r scripts -lll -ii` -> `0` High (exit `0`; `22` Medium preexistentes documentados en `LL-99.md`).
  - Web (root): `npm run test:backend-boundary` (**20/20 PASS**), `npx tsc --noEmit` (PASS), `npm run build` (`next build`, **27/27 rutas**, Next `15.5.29` PASS); `npm run lint` no automatizable sin `.eslintrc` interactivo preexistente (`next lint`). `npm audit --audit-level=high` -> `2` vulns (`1 moderate`, `1 high` en `postcss` de `next`, exit `1`).
  - Móvil (`mobile/`): `npm run typecheck` (`tsc --noEmit` PASS), `npm test` (**32/32 PASS**). `npm audit --audit-level=high` -> `8` vulns (`5 moderate`, `3 high` en `expo-router`, exit `1`).
- **Verificación V1 apagada en MVP:** Confirmada en `config/settings/base.py` (`LOYLOOP_V1_MISSIONS_ENABLED=False`), rechazo `403` en creación V1 y bloqueo de `?phase=v1` en `DiscoveryView`, ocultamiento de filtros/bloques V1 en `app/c/`, `app/dashboard/misiones/` y `mobile/src/app/index.tsx`.
- **Decisión de lanzamiento (GO / NO-GO):** **NO-GO PARA PRODUCCIÓN** hasta resolver `LL99-F01` (`expo-router`), `LL99-F02` (`next`/`postcss`), ejecutar `security-scans` + `gitleaks` en CI remoto (`LL99-F06`) y completar pentest/validación física (`LL99-F07`).
- **Orden sugerido de revisión e integración de PRs (cuando el equipo lo autorice):**
  1. Integrar PR base existente #4 (`feature/client-qr-merchant-validation`).
  2. `feature/LL-96-auth-session-security` (`ef42329`)
  3. `feature/LL-129-business-settings-locations` (`6f65acb`)
  4. `feature/LL-126-commercial-benefits` (`62faee3`)
  5. `feature/mvp-basic-missions` (`9b1fb91`)
  6. `feature/v1-missions-gated` (`16e7210`) — mantener flags V1 en `false` en despliegue MVP
  7. `feature/LL-99-release-security` — tras integrar, re-ejecutar workflow completo CI en remoto y repetir pruebas de migraciones/smoke en staging.
- **Checklist manual consolidado pendiente para operador:**
  - [ ] Ejecutar GitHub Actions completo (incluyendo `security-scans` con `gitleaks/gitleaks-action@v2` y `mobile-auth` Playwright).
  - [ ] Verificar en proyecto Supabase live: enrolamiento/login MFA `aal2` para aprobador y comercio, expiración/revocación de refresh/access token y RLS efectiva contra rol `anon`/`authenticated`.
  - [ ] Probar en dispositivo móvil físico (iOS/Android) + web en vivo: cámara QR real (`claim-qr` / `claim-validator`), apertura de mapa externo con sedes activas/pausadas y vista visual contra Figma Desktop.
  - [ ] Planificar en ventana controlada upgrade de `expo-router` (`mobile`) y `next@16.5.0` (web) para cerrar `LL99-F01`/`LL99-F02` sin ruptura, más revisión/pentest manual externo (`LL99-F07`).
- **Confirmaciones obligatorias:** No se realizó `git merge` a `develop` ni `main`; no se modificó `feature/client-qr-merchant-validation`; no se modificó producción ni Supabase remoto; no se aplicaron migraciones remotas; no se cambió el estado de historias en Jira; no se compartieron datos reales ni secretos; `LoyLoop_Gemini_5_HU_Implementacion_Integral.md`, `.env` y archivos temporales permanecieron fuera de Git.
