# Índices espectrales con Streamlit y Google Earth Engine

Proyecto de Tecnologías de la Información Geográfica, Grado en Tecnologías Interactivas (EPSG, UPV).
Autoras: Júlia Beltrán y Pelin Kaynak.

La app calcula NDVI, SAVI, NBR, FAI, NDTI y NDAVI con imágenes de Sentinel-2, Landsat 8 y Landsat 9, en una zona de 10 x 10 km. Permite comparar dos índices y exportar el resultado en GeoTIFF a Google Drive.

## Cómo ejecutarla

1. Crea un proyecto en la [página de registro de Earth Engine](https://console.cloud.google.com/earth-engine) y regístralo como uso no comercial.
2. Al lado de `app.py`, crea un archivo `proyecto_gee.txt` que contenga solo el ID de tu proyecto. Git lo ignora, así que cada una tiene el suyo.
3. En una terminal, dentro de la carpeta:

```
pip install -r requirements.txt
earthengine authenticate
streamlit run app.py
```

Los GeoTIFF aparecen en tu Google Drive, en la carpeta `Proyecto_TIG`.
