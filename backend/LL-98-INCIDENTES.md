# LL-98 — Operación, seguridad y recuperación

## Activación (requiere aprobación del equipo)

- Asignar responsable de guardia, suplente, responsable de infraestructura y responsable de comunicación. No asumir que esos cargos están cubiertos.
- Validar retención, RPO/RTO, horario y destino externo con el equipo. Propuesta inicial: respaldo diario, retención 30 días, RPO 24 h y RTO 4 h; no son SLA aprobados ni tiempos medidos.
- El proceso de backup requiere Docker, acceso TLS verificado al origen autorizado, `backend/.env`, certificado CA, y una clave de cifrado AES-256 de 32 bytes codificada en base64, suministrada por gestor de secretos mediante `LOYLOOP_BACKUP_KEY`. No guardar la clave junto al backup, en Git, en comandos compartidos ni en Jira. Registrar su recuperación/rotación en el gestor de secretos. Restringir ACL del directorio `.docker/backups` al operador; chmod en Windows no sustituye ACL.
- Desde `backend`, con la clave inyectada en el proceso y el origen de staging revisado, ejecutar:

```bash
./.venv/Scripts/python.exe scripts/backup_restore.py --restore-isolated --encrypted --retention-days 30
```

La restauración usa un contenedor nuevo, sin red; compara conteos y huellas de contenido. La exportación cifrada no crea dump plano en disco. El límite de restauración autenticada en memoria es 512 MiB por archivo; revisar otro procedimiento antes de excederlo. La copia lógica abarca public/auth/storage (metadatos); no contiene binarios Storage, configuración de proyecto, otros esquemas ni roles/privilegios globales. Los diagnósticos y evidencias son privados. No subir dumps, identificadores o logs sensibles a Jira.

Automatizar con el programador del host autorizado: acción = Python del venv con argumentos anteriores, directorio de trabajo = backend, ejecución diaria y sin solapamientos, cuenta de servicio dedicada, secretos inyectados desde vault. Fallo o ausencia de evidencia reciente exige aviso y escalamiento; configurar el monitor externo del programador. No se habilita ninguna tarea programada ni se ejecuta un backup remoto desde este parche. Enviar copia cifrada a almacenamiento privado externo con retención y protección contra borrado; probar recuperación de clave aparte. Conservar evidencias de restauración y validar periódicamente recuperación de binarios y configuración según procedimiento separado.

## Alertas y auditoría

- Desplegar Prometheus, Alertmanager y receptor existentes; comprobar reglas nuevas `LoyLoopSecurityDenials` y `LoyLoopAuditStorageFailure`. Validar reglas con `promtool test rules alerts.test.yaml` desde su directorio (promtool compatible). Simular 401/403/429 en staging con identidades sintéticas; esperar notificación de prueba, comprobar que no contiene tokens, contraseñas, cuerpos o códigos QR. No generar tráfico artificial en producción.
- La auditoría persistente de solicitudes críticas autenticadas incluye ruta lógica, resultado, actor, tenant cuando fue identificado, traza y hora UTC. El rol runtime solo puede insertar/leer; no modificar ni borrar. Los eventos anónimos se cuentan/registran en telemetría, no se escriben al ledger para evitar una escritura por solicitud anónima. Una caída del sink genera métrica de fallo y alerta; no falsifica el resultado de una operación ya confirmada. Para inmutabilidad frente a administradores de BD, exportar de manera controlada a un colector externo con retención WORM aprobada. Sin esa infraestructura, no afirmar inmutabilidad absoluta.

## Respuesta a incidentes

1. **Detectar y clasificar:** SEV1 exposición de datos, acceso cruzado, corrupción o indisponibilidad general; SEV2 degradación relevante, repetición de fallos de autorización, pérdida del respaldo o audit sink; SEV3 problema acotado. Abrir incidente con hora UTC, alcance, síntoma, responsable y próxima revisión. No incluir secretos.
2. **Contener:** confirmar alertas y trazas, limitar acceso o revocar sesión/credencial comprometida mediante procedimiento aprobado, preservar evidencia. Evitar borrar logs, aplicar cambios destructivos o restaurar sobre producción durante investigación.
3. **Investigar:** correlacionar actor/tenant/traza, comprobar eventos y reglas, identificar origen y ventana temporal, conservar evidencia protegida y hashes. Revisar autorización, RLS y cambios recientes.
4. **Recuperar:** restaurar primero en entorno aislado, comparar conteos y fingerprints, revisar permisos y conciliación de movimientos, validar aplicación y obtener autorización antes de reabrir tráfico o recuperar producción. Rotar credenciales expuestas y revisar acceso.
5. **Comunicar:** responsable de incidente mantiene al equipo informado; responsables de privacidad/legal valoran notificación a afectados y autoridades según obligación aplicable. Documentar hechos, no especular.
6. **Cerrar:** confirmar resolución con métricas, pruebas, hora, causa, acciones correctivas con responsables y fechas; realizar retrospectiva sin culpabilización.

## Ejercicio verificable (pendiente de ejecutar con el equipo)

Caso de prueba: alertas repetidas de 403 para un operador sintético que intenta acceder a otro comercio; en paralelo restaurar un backup sintético cifrado. Registrar hora de detección/aviso, rechazo correcto, confirmación del actor/tenant cuando corresponda, contención, conteos/huellas, duración real, participantes y mejoras. Adjuntar evidencia redactada. El test de normalización del receptor y el test AES-GCM de este lote son pruebas locales, no evidencia de la ejecución del simulacro o del respaldo real.
