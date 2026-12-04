# Frontera de API autenticada — avance de LL-235

La API está activada en Docker y el esquema de pruebas existente ya fue adoptado. Los clientes de negocio usan Django; las escrituras/RPC directas de clientes están revocadas. Estado y evidencia vigentes en [LL-235](../mobile/docs/hus/LL-235.md).

## Identidad y permisos

Las peticiones usan Bearer JWT de Supabase Auth. LL-238 valida primero firma asimétrica ES256/RS256 con JWKS del issuer configurado, emisor exacto, audience authenticated, exp/iat, nbf (si presente), UUID sub/session_id, claim aal (`aal1`/`aal2`) y role authenticated. Rechaza HS256/none, tokens de servicio/anónimos y cabeceras que intentan suministrar claves/URLs. No existe fallback al secreto JWT legacy. Después consulta /auth/v1/user por HTTPS sin redirecciones, exige correo confirmado y UUID igual al sub firmado, y comprueba revocación local (`revoked_sessions`) y global (`user_session_cutoffs`) en PostgreSQL. Metadata editable solo aporta nombre visible; roles y comercio se resuelven desde PostgreSQL.

Configurar SUPABASE_AUTH_URL=https://<proyecto>.supabase.co/auth/v1 y SUPABASE_PUBLISHABLE_KEY del mismo proyecto; no se requiere clave privada, secreto JWT ni service_role. JWKS deriva de esa URL y usa TLS validado, tamaño/tiempo limitados y caché local de 60 segundos sin stale-on-error. Unknown kid se rechaza y puede requerir esperar el TTL tras rotación; no fuerza descargas por cada kid aleatorio. Fallo del proveedor: 503; token inválido/revocado: 401; rol/tenant/MFA denegado: 403 o 404 según contrato de recurso.

**Política de revocación y MFA (LL-96):**
- `POST /api/session/revoke/` y `/api/v1/session/revoke/` registran revocación local por `session_id` (`logout`) o corte global por `auth_user_id` (`recovery`/`password_change`), invalidando JWTs emitidos previamente de forma inmediata en Django y el BFF.
- Administradores de plataforma (`PlatformBusinessApprover`) exigen `aal='aal2'` en todas las operaciones privilegiadas.
- Comercios pueden exigir MFA a su equipo mediante `GET/PATCH /api/v1/businesses/<id>/security/` (`mfaRequired`); desactivar MFA requiere sesión `aal2`.
- `POST /api/auth/guard/` aplica limitación de tasa con respuestas neutrales sin enumeración de cuentas.

Antes de desplegar: comprobar que el proyecto emite JWT ES256/RS256 y publica sus claves JWKS. El proyecto actual publica ES256; no se rotaron claves remotas. Sesiones legacy HS256 deben renovar/reautenticarse. El arranque de código no aplica nuevas migraciones ni amplía grants.

`AppUser.auth_user_id` vincula permisos a UUID Auth estable. Los registros heredados de equipo sin vincular no conceden permisos por coincidencia de correo. Una migracion de datos vincula solo coincidencias inequivocas con Auth confirmado y se detiene ante ambiguedades. No cambia roles, membresias ni saldos. Las cuentas inactivas no obtienen acceso. Los roles se leen del servidor y se aplican al comercio solicitado.

## Rutas preparadas

- `GET /api/session/`: identidad y perfil propio; no crea privilegios.
- `POST /api/customer-identity/`, cuerpo vacio: crea o adopta el perfil propio y conserva su ID/saldos; serializa peticiones concurrentes con locks transaccionales.
- `GET/POST /api/businesses/<uuid>/{rewards,missions,campaigns}/`.
- `GET/PATCH/DELETE /api/businesses/<uuid>/{rewards,missions,campaigns}/<uuid>/`.

Gestionar ofertas exige owner/manager del comercio. Cashier no puede administrarlas. Una peticion no puede cambiar el comercio, ID o columnas no admitidas de un registro; los accesos a IDs de otro comercio se rechazan. La auditoria de una escritura exitosa se emite despues del commit, con UUID de actor y tenant, sin token ni contenido del formulario.

## Rutas adicionales y evidencia

También están implementados equipo, configuración del comercio, solicitudes/aprobación autorizada, membresías, perfil propio, preparación/borrado de cuenta y QR/códigos de reclamos. Los permisos se verifican en servidor, y los reclamos se validan transaccionalmente una sola vez. Los puntos acumulan progreso y no se gastan al reclamar.

24 pruebas unitarias y suites PostgreSQL/API aisladas correctas; Auth se simula solamente en estas suites. La comprobación operativa separada usó Supabase Auth real y CRUD de oferta inactiva por HTTPS local, con denegación REST directa comprobada. Ver LL-235 para comandos, alcance y límites. Un recorrido nativo o admin publicado requiere despliegue propio y no se acredita con el bundle.

## HTTPS publico de pruebas

`python scripts/public_tunnel.py up` publica el origen Docker en una URL temporal `trycloudflare.com`, verificando tambien el certificado TLS local. `url` muestra la direccion; `down` detiene solo el tunel. No aplica migraciones, no activa la API ni modifica las variables del movil/admin. La URL puede cambiar al reiniciar y requiere mantener encendidos el PC, Docker y el tunel. Es para pruebas; una direccion estable requiere configurar un tunel persistente/dominio. No interpretar health200 como readiness: el script informa por separado si siguen pendientes las migraciones.
