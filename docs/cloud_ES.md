# Fase 3 — arquitectura Azure privada

**Estado: preparada y probada localmente, todavía sin despliegue en Azure.** Las peticiones REST también se han comprobado mediante dobles de prueba; no hay una prueba contra Azure real ni PBIX ejecutado.

- GitHub Actions ejecuta Python de forma manual, sin servidores permanentes.
- Azure Blob Storage (Standard LRS, Hot) conserva dos bases SQLite comprimidas en el contenedor privado `fdp-state`. No se suben los JSON originales.
- `fdp-bi` contiene las dimensiones, tablas analíticas y manifiestos privados para Power BI. No se suprime el control de acceso para incrustar datos en Framer.
- El manifiesto `current.json` cambia una sola vez al terminar correctamente. SHA-256, ETags, generaciones inmutables y restauración previa evitan publicar resultados incompletos o sobrescribir la versión de otro proceso.
- Identidad administrada y OIDC, con acceso limitado a los dos contenedores; sin claves de almacenamiento ni contraseñas. El endpoint de red es público pero exige autenticación Entra.

## Próximo paso: cuenta personal y presupuesto

1. Confirmar suscripción **personal** de Azure y revisar condiciones de StatsBomb para este uso educativo privado. No usar credenciales, suscripciones ni datos del Sevilla FC.
2. Revisar la [calculadora de Azure](https://azure.microsoft.com/pricing/calculator/) para Storage Accounts — Hot / LRS / West Europe. Crear alerta de coste; no limita automáticamente el gasto. No hay un coste mensual garantizado ni infraestructura creada.
3. Instalar Azure CLI y Bicep, ejecutar la vista previa `what-if` y desplegar el archivo [infra/main.bicep](../infra/main.bicep) tras confirmar coste y suscripción.
4. Guardar identificadores de cliente e inquilino en Actions Secrets (`AZURE_CLIENT_ID`, `AZURE_TENANT_ID`); nombre de cuenta en Actions Variables (`FDP_STORAGE_ACCOUNT`). Activar `FDP_AZURE_ENABLED=true` solo cuando esté todo autorizado.
5. Actions → Azure private warehouse refresh → Run workflow, main, marcando la confirmación. Validar la primera carga y segunda ejecución sin cambios. No programar recargas repetitivas de un histórico fijo.
6. Conectar Power BI Desktop mediante cuenta organizativa Entra con permiso de lectura **solo** en `fdp-bi`. Consultar [guía Power BI](../powerbi/README.md#phase-3-private-azure-cloud-source). La generación se fija como parámetro en todas las consultas.

[Guía técnica completa y comandos de despliegue](cloud.md) · [Pruebas locales](../snapshot/phase3/local_validation.json).

El histórico de ejecuciones exitosas se conserva en las generaciones. Un fallo sin publicar queda en los logs de Actions, no modifica el manifiesto vigente. La restauración y verificación de una generación anterior están implementadas, no la promoción/rollback automático. Mantener la generación actual, cualquier generación que esté leyendo Power BI y una anterior validada; revisar manualmente el resto para controlar costes. No borrar automáticamente todos los archivos antiguos, ya que el histórico vigente podría ser uno de ellos.
