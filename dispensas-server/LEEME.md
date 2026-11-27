# Dispensas: lista compartida de dispensas de droguería

Esta app corre en la red de la farmacia y se abre desde cualquier PC o celular conectado a esa red. Lee los remitos de las fotos, de los PDF y de los listados exportados en Excel o CSV.

## Lo que necesitás

- La Raspberry Pi (u otra PC con Linux) conectada a la red de la farmacia y prendida todo el día.
- Una clave de la API de Anthropic. Se saca en https://console.anthropic.com: cargás saldo en "Billing" y creás la clave en "API Keys". La clave empieza con `sk-ant-`.

## Instalación (una sola vez)

1. Copiá esta carpeta a la Raspberry, por ejemplo a `/home/pi/dispensas`.
2. Abrí una terminal en la Raspberry y escribí:
   ```
   cd ~/dispensas
   ./instalar.sh
   ```
3. Te va a pedir dos cosas: la contraseña que vas a usar para entrar y la clave de Anthropic.
4. Al terminar te muestra la dirección, por ejemplo `http://192.168.0.50:8090`.

Para que esa dirección no cambie, reservale una IP fija a la Raspberry en el router: en el ER605 o en el MikroTik, según la farmacia.

## Uso diario

- Abrí la dirección en el celular o la PC e ingresá la contraseña. La sesión queda guardada por 3 meses.
- En el celular podés agregar la página a la pantalla de inicio: en Chrome está en el menú ⋮ como "Agregar a pantalla de inicio", y en Safari en Compartir, "Agregar a inicio".
- Lo que se carga en un equipo aparece en los demás en unos segundos.

## Comandos útiles

| Para qué | Comando |
|---|---|
| Ver si está andando | `sudo systemctl status dispensas` |
| Reiniciarla | `sudo systemctl restart dispensas` |
| Ver errores | `journalctl -u dispensas -n 50` |
| Cambiar la contraseña o la clave | editá el archivo `.env` y reiniciá |

## Copia de seguridad

Toda la lista se guarda en el archivo `dispensas.db`. Copialo cada tanto a un pendrive o a Drive.

## Usarla desde las otras farmacias

Si la Raspberry está en Mitre 2, desde las otras farmacias se entra igual que a T&Sweb: con la IP pública (o el DynDNS) y el puerto 8090. Para eso hay que abrir ese puerto en el router de Mitre 2 hacia la Raspberry.
