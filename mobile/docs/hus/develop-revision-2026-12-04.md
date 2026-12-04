# Correcciones de las entregas del 3 de diciembre

## Alcance

- LL-96 y LL-11. El cambio de contraseña desde el perfil revoca las sesiones de Django y Supabase. La recuperación usa la sesión temporal del OTP para revocar en Django. El flujo móvil consulta el límite de intentos antes de llamar al proveedor. Verificar también los límites configurados en Supabase y la caché compartida de Django en el entorno desplegado.
- LL-129 y LL-250. Caja registra sede e importe de compra, con reintento idempotente durante el mismo registro. La edición de logo conserva URL de Storage autorizada. La carga de archivos requiere un destino Storage autorizado y persistente. Las plantillas de misiones básicas se habilitan por comercio con metas explícitas.
- LL-126. La vista previa valida el borrador con el serializador de publicación y permite usar la membresía real de un cliente del comercio.
- LL-30 y LL-133. V1 sigue desactivada por defecto. El configurador permite cupo y ofrece compras confirmadas, el tipo conectado al motor. Los nuevos participantes congelan fechas, meta y premio. Las participaciones históricas sin fechas congeladas conservan el comportamiento existente. La ficha muestra historial y estado de recompensa. Las reglas de las demás categorías y la exposición de historial en Inicio y Beneficios requieren trabajo adicional de V1.
- LL-99. La instalación usa lockfiles reproducibles. Se conserva Expo 57 y Next 15 con versiones corregidas de dependencias transitivas. El parche de query-string adapta la exportación ESM del decodificador al consumo CommonJS de Expo Router y falla si no se puede aplicar.

## Cómo reproducir

- Web: desde la raíz, ejecutar `npm ci`, `npm exec tsc -- --noEmit`, `npm run test:backend-boundary` y `npm audit --audit-level=high`.
- Móvil: desde `mobile`, ejecutar `npm ci`, `npm test`, `npm run typecheck` y `npm audit --audit-level=high`. La suite incluye recuperación, cambio de contraseña, límite de intentos y decodificación Unicode.
- Backend: usar `python -m unittest discover -s tests -v`. Para PostgreSQL, ejecutar en el orden del workflow `test_postgres.py`, `test_api.py`, `test_domain_api.py` y `test_ll99_security.py` en una base desechable y aislada. Las pruebas de permisos usan identidades simuladas.
- Para activar misiones en un comercio de prueba, usar `python manage.py setup_basic_missions <slug> --visit-goal <meta> --purchase-goal <meta>`. El comando preserva metas activas existentes y no asigna recompensas comerciales arbitrarias.

## Aceptación en dispositivo con datos de pruebas

1. Inicia sesión y cambia la contraseña desde Perfil. Comprueba que la app vuelve a Acceso y que la sesión de otra ventana o dispositivo pierde acceso. Prueba también MFA y recuperación con una cuenta de prueba.
2. En el panel, guarda una sede y un horario. Publica el comercio y abre la ficha y el enlace del mapa en el iPhone. Pausa la sede y verifica que el comprobante previo conserva sus datos.
3. Publica un beneficio con cupo. Prueba la vista previa para un miembro elegible y otro bloqueado. Reclama desde la app, confirma desde caja y comprueba que el estado y el cupo cambian una sola vez.
4. Registra una visita y luego una compra con sede e importe. Comprueba que cada una avanza su propia misión. Revierte una actividad y confirma que se ajusta el progreso.

La vista de demostración sirve para el recorrido visual. La aceptación de estos casos requiere Django desplegado con las migraciones de develop, Supabase Auth y roles de prueba configurados.
