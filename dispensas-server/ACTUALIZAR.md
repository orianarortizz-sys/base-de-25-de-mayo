# Actualizar la app de Dispensas (conexión con el portal web)

Con esta versión, la app manda la lista de dispensas pendientes al portal de Farmacia 25 de Mayo,
para que los pacientes consulten con su nombre y apellido si ya llegó la suya.

En la PC con Linux Mint, abrí una terminal y pegá estos comandos:

```
cd /home/tys/Escritorio/dispensas-server
cp dispensas.db ~/dispensas-backup-$(date +%F).db
unzip -o ~/Descargas/dispensas-actualizacion.zip -d ..
./venv/bin/pip install pypdf
nano .env
```

En `nano`, agregá al final estas dos líneas (el token es el mismo que `DISPENSAS_SYNC_TOKEN` en Vercel):

```
PORTAL_SYNC_URL=https://farmacia-25-de-mayo-llky.vercel.app/api/dispensas/sync
PORTAL_SYNC_TOKEN=el-token-largo
```

Guardá con Ctrl+O, Enter, y salí con Ctrl+X. Después:

```
sudo systemctl restart dispensas
journalctl -u dispensas -n 5
```

Tiene que aparecer "Portal: sincronizando con https://…". Si después aparece
"Portal: no se pudo sincronizar", revisá el token.
