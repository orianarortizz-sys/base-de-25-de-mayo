# Actualizar Dispensas: Nº de receta

Agrega el número de receta a cada dispensa (se carga al leer el remito o con "Editar"),
lo muestra en la lista, lo busca, lo exporta en el Excel y marca en rojo las de IOMA o PAMI
que todavía no lo tienen. El número NO se manda al portal de pacientes.

En la PC con Linux Mint, abrí una terminal y pegá estas líneas:

```
cd ~/Descargas
wget -O dispensas-receta.zip https://github.com/orianarortizz-sys/base-de-25-de-mayo/raw/main/dispensas-receta.zip
unzip -o dispensas-receta.zip
bash dispensas-receta/actualizar.sh
```

El script hace una copia de seguridad (carpeta `respaldo-…` dentro de la app), solo instala
si la versión actual es la del 27/11, reinicia el servicio y, si no arranca, vuelve solo
a la versión anterior.
