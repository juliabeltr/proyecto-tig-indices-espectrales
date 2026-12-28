"""
Proyecto GTI - Tecnologías de la Información Geográfica
Análisis de índices espectrales con Streamlit y Google Earth Engine

Autoras: Júlia Beltrán y Pelin Kaynak

Para ejecutarlo:
    pip install -r requirements.txt
    earthengine authenticate
    streamlit run app.py
"""

import datetime as dt
import re
from math import cos, radians
from pathlib import Path

import ee
import folium
import streamlit as st
from folium import plugins
from streamlit_folium import st_folium

# ---------------------------------------------------------------
# 1. CONFIGURACIÓN
# ---------------------------------------------------------------

# El ID del proyecto de Google Cloud va en proyecto_gee.txt, al lado de app.py.
# Ese archivo no se sube a GitHub, así cada una usa el suyo.
ARCHIVO_ID = Path(__file__).with_name("proyecto_gee.txt")
PROYECTO_GEE = ARCHIVO_ID.read_text(encoding="utf-8-sig").strip() if ARCHIVO_ID.exists() else ""

LADO_KM = 10  # lado del cuadrado de estudio, lo fija el enunciado

# Cada sensor tiene su colección y llama a las bandas de una forma.
# Con "bandas" las renombramos para que las fórmulas sirvan para los tres.
BANDAS_LANDSAT = {
    "azul": "SR_B2", "verde": "SR_B3", "rojo": "SR_B4",
    "nir": "SR_B5", "swir1": "SR_B6", "swir2": "SR_B7",
}
ONDAS_LANDSAT = {"rojo": 655, "nir": 865, "swir1": 1609}

SENSORES = {
    "Sentinel-2": {
        "coleccion": "COPERNICUS/S2_SR_HARMONIZED",
        "bandas": {
            "azul": "B2", "verde": "B3", "rojo": "B4",
            "nir": "B8", "swir1": "B11", "swir2": "B12",
        },
        "ondas": {"rojo": 665, "nir": 834, "swir1": 1612},  # nm, para el FAI
        "factor": 0.0001, "suma": 0.0,
        "resolucion": {"swir1": 20, "swir2": 20},  # el resto, a 10 m
        "resolucion_base": 10,
        "inicio": dt.date(2017, 3, 28),
    },
    "Landsat 8": {
        "coleccion": "LANDSAT/LC08/C02/T1_L2",
        "bandas": BANDAS_LANDSAT, "ondas": ONDAS_LANDSAT,
        "factor": 0.0000275, "suma": -0.2,
        "resolucion": {}, "resolucion_base": 30,
        "inicio": dt.date(2013, 3, 18),
    },
    "Landsat 9": {
        "coleccion": "LANDSAT/LC09/C02/T1_L2",
        "bandas": BANDAS_LANDSAT, "ondas": ONDAS_LANDSAT,
        "factor": 0.0000275, "suma": -0.2,
        "resolucion": {}, "resolucion_base": 30,
        "inicio": dt.date(2021, 10, 31),
    },
}

VERDES = ["#a50026", "#f46d43", "#fee08b", "#a6d96a", "#1a9850", "#006837"]
TURBIDEZ = ["#08306b", "#2171b5", "#9ecae1", "#f7e6b5", "#c98b3c", "#7f3b08"]
ALGAS = ["#08306b", "#2b8cbe", "#a8ddb5", "#ffffb2", "#fd8d3c", "#bd0026"]

# min y max son los valores entre los que se reparte la rampa de color
INDICES = {
    "NDVI": {
        "tipo": "Tierra", "nombre": "Vegetación de diferencia normalizada",
        "bandas": ["nir", "rojo"], "min": -0.2, "max": 0.9, "paleta": VERDES,
        "formula": r"NDVI = \frac{NIR - Rojo}{NIR + Rojo}",
    },
    "SAVI": {
        "tipo": "Tierra", "nombre": "Vegetación ajustada al suelo",
        "bandas": ["nir", "rojo"], "min": -0.2, "max": 0.8, "paleta": VERDES,
        "formula": r"SAVI = \frac{(NIR - Rojo)(1 + L)}{NIR + Rojo + L},\ L = 0.5",
    },
    "NBR": {
        "tipo": "Tierra", "nombre": "Área quemada normalizada",
        "bandas": ["nir", "swir2"], "min": -0.5, "max": 0.8, "paleta": VERDES,
        "formula": r"NBR = \frac{NIR - SWIR2}{NIR + SWIR2}",
    },
    "FAI": {
        "tipo": "Agua", "nombre": "Algas flotantes",
        "bandas": ["rojo", "nir", "swir1"], "min": -0.05, "max": 0.2, "paleta": ALGAS,
        "formula": r"\begin{aligned} FAI &= NIR - NIR' \\ "
                   r"NIR' &= Rojo + (SWIR1 - Rojo)\,k \\ "
                   r"k &= \frac{\lambda_{NIR} - \lambda_{Rojo}}"
                   r"{\lambda_{SWIR1} - \lambda_{Rojo}} \end{aligned}",
    },
    "NDTI": {
        "tipo": "Agua", "nombre": "Turbidez de diferencia normalizada",
        "bandas": ["rojo", "verde"], "min": -0.4, "max": 0.3, "paleta": TURBIDEZ,
        "formula": r"NDTI = \frac{Rojo - Verde}{Rojo + Verde}",
    },
    "NDAVI": {
        "tipo": "Agua", "nombre": "Vegetación acuática de diferencia normalizada",
        "bandas": ["nir", "azul"], "min": -0.5, "max": 0.9, "paleta": VERDES,
        "formula": r"NDAVI = \frac{NIR - Azul}{NIR + Azul}",
    },
}

# Centro aproximado de cada masa de agua (latitud, longitud)
LOCALIZACIONES = {
    "Chapala (México)": (20.2500, -103.0000),
    "Rukwa (Tanzania)": (-7.8100, 32.0000),
    "Tous (España)": (39.1450, -0.6700),
    "Biwa (Japón)": (35.2500, 136.0800),
    "Trasimeno (Italia)": (43.1350, 12.1000),
    "Bizerte (Túnez)": (37.1967, 9.8563),
    "Argyle (Australia)": (-16.3100, 128.7000),
    "Uvs (Mongolia)": (50.3300, 92.7500),
    "Mar Chiquita (Argentina)": (-30.6500, -62.5500),
}


# ---------------------------------------------------------------
# 2. PROCESAMIENTO EN EARTH ENGINE
# ---------------------------------------------------------------

@st.cache_resource(show_spinner="Conectando con Earth Engine...")
def conectar(proyecto):
    ee.Initialize(project=proyecto)
    return True


def crear_region(lat, lon):
    """Cuadrado de 10 x 10 km con el punto en el centro."""
    # Círculo de 5 km de radio y, después, el rectángulo que lo encierra
    return ee.Geometry.Point([lon, lat]).buffer(LADO_KM * 1000 / 2).bounds()


def quitar_nubes_sentinel(imagen):
    """La banda SCL clasifica cada píxel. Quitamos nubes, sombras y nieve."""
    scl = imagen.select("SCL")
    # 0 sin datos, 1 defectuoso, 3 sombra, 8 y 9 nube, 10 cirros, 11 nieve
    malos = ee.List([0, 1, 3, 8, 9, 10, 11])
    mascara = scl.remap(malos, ee.List.repeat(0, malos.size()), 1)
    return imagen.updateMask(mascara)


def quitar_nubes_landsat(imagen):
    """QA_PIXEL guarda un aviso en cada bit. Nos quedamos con los que valen 0."""
    # bits 0 a 5: relleno, nube dilatada, cirros, nube, sombra y nieve
    mascara = imagen.select("QA_PIXEL").bitwiseAnd(0b111111).eq(0)
    return imagen.updateMask(mascara)


def crear_coleccion(sensor, region, inicio, fin):
    """Imágenes del sensor que tocan la zona dentro del periodo."""
    # filterDate no incluye el último día, por eso sumamos uno
    fin_incluido = fin + dt.timedelta(days=1)
    return (
        ee.ImageCollection(SENSORES[sensor]["coleccion"])
        .filterBounds(region)
        .filterDate(inicio.isoformat(), fin_incluido.isoformat())
    )


def crear_composicion(coleccion, sensor, region):
    """Una sola imagen del periodo: la mediana de los píxeles sin nubes."""
    info = SENSORES[sensor]
    quitar_nubes = quitar_nubes_sentinel if sensor == "Sentinel-2" else quitar_nubes_landsat

    def preparar(imagen):
        limpia = quitar_nubes(imagen)
        # Cambiamos los nombres de banda y pasamos los valores a reflectancia
        bandas = limpia.select(list(info["bandas"].values()), list(info["bandas"].keys()))
        reflectancia = bandas.multiply(info["factor"]).add(info["suma"])
        # En agua muy oscura salen negativos por la corrección atmosférica y
        # romperían los cocientes, así que ponemos un mínimo casi cero
        return reflectancia.max(0.0001)

    return coleccion.map(preparar).median().clip(region)


def calcular_indice(imagen, indice, sensor):
    """Aplica la fórmula del índice y devuelve una imagen de una banda."""
    banda = {nombre: imagen.select(nombre) for nombre in SENSORES[sensor]["bandas"]}

    def diferencia_normalizada(a, b):
        return banda[a].subtract(banda[b]).divide(banda[a].add(banda[b]))

    if indice == "NDVI":
        resultado = diferencia_normalizada("nir", "rojo")
    elif indice == "NBR":
        resultado = diferencia_normalizada("nir", "swir2")
    elif indice == "NDTI":
        resultado = diferencia_normalizada("rojo", "verde")
    elif indice == "NDAVI":
        resultado = diferencia_normalizada("nir", "azul")
    elif indice == "SAVI":
        suelo = 0.5
        resultado = (
            banda["nir"].subtract(banda["rojo"]).multiply(1 + suelo)
            .divide(banda["nir"].add(banda["rojo"]).add(suelo))
        )
    elif indice == "FAI":
        # Recta entre el rojo y el SWIR1: el NIR que habría sin algas
        onda = SENSORES[sensor]["ondas"]
        peso = (onda["nir"] - onda["rojo"]) / (onda["swir1"] - onda["rojo"])
        recta = banda["rojo"].add(banda["swir1"].subtract(banda["rojo"]).multiply(peso))
        resultado = banda["nir"].subtract(recta)
    else:
        raise ValueError(f"Índice desconocido: {indice}")

    return resultado.rename(indice).toFloat()


def resolucion_indice(indice, sensor):
    """Manda la banda menos detallada de las que usa el índice."""
    info = SENSORES[sensor]
    return max(info["resolucion"].get(b, info["resolucion_base"]) for b in INDICES[indice]["bandas"])


def epsg_utm(lat, lon):
    """Código EPSG de la zona UTM, para exportar en metros."""
    zona = min(int((lon + 180) / 6) + 1, 60)
    return f"EPSG:{326 if lat >= 0 else 327}{zona:02d}"


@st.cache_data(ttl=3600, show_spinner=False)
def contar_imagenes(sensor, lat, lon, inicio, fin):
    return crear_coleccion(sensor, crear_region(lat, lon), inicio, fin).size().getInfo()


def imagen_indice(indice, sensor, lat, lon, inicio, fin):
    """Todo el proceso seguido: región, colección, composición e índice."""
    region = crear_region(lat, lon)
    coleccion = crear_coleccion(sensor, region, inicio, fin)
    return calcular_indice(crear_composicion(coleccion, sensor, region), indice, sensor)


@st.cache_data(ttl=3600, show_spinner=False)
def url_teselas(indice, sensor, lat, lon, inicio, fin):
    """Earth Engine calcula el mapa y nos da la dirección de sus teselas."""
    info = INDICES[indice]
    imagen = imagen_indice(indice, sensor, lat, lon, inicio, fin)
    mapa = imagen.getMapId({"min": info["min"], "max": info["max"], "palette": info["paleta"]})
    return mapa["tile_fetcher"].url_format


def exportar_a_drive(indice, sensor, lat, lon, inicio, fin):
    """Lanza la tarea que guarda el GeoTIFF en Google Drive."""
    nombre = f"{indice}_{sensor}_{inicio}_{fin}_{lat:.3f}_{lon:.3f}"
    nombre = re.sub(r"[^A-Za-z0-9._-]", "_", nombre)
    tarea = ee.batch.Export.image.toDrive(
        image=imagen_indice(indice, sensor, lat, lon, inicio, fin),
        description=nombre,
        folder="Proyecto_TIG",
        fileNamePrefix=nombre,
        region=crear_region(lat, lon),
        scale=resolucion_indice(indice, sensor),
        crs=epsg_utm(lat, lon),
        maxPixels=1e9,
        fileFormat="GeoTIFF",
    )
    tarea.start()
    return tarea.id, nombre


# ---------------------------------------------------------------
# 3. MAPAS
# ---------------------------------------------------------------

def limites(lat, lon):
    """Esquinas aproximadas del cuadrado, para dibujar su borde."""
    alto = LADO_KM / 2 / 111.2
    ancho = alto / cos(radians(lat))
    return [[lat - alto, lon - ancho], [lat + alto, lon + ancho]]


def poner_capas(mapa, indice, url, lat, lon):
    folium.TileLayer(
        tiles=url, attr="Google Earth Engine", name=indice, overlay=True, max_zoom=20,
    ).add_to(mapa)
    folium.Rectangle(limites(lat, lon), color="#222222", weight=2, fill=False).add_to(mapa)


def mapa_simple(indice, url, lat, lon):
    mapa = folium.Map(location=(lat, lon), zoom_start=12, tiles="OpenStreetMap")
    poner_capas(mapa, indice, url, lat, lon)
    plugins.Fullscreen().add_to(mapa)
    folium.LayerControl().add_to(mapa)
    return mapa


def mapa_doble(indice_a, url_a, indice_b, url_b, lat, lon):
    """Dos mapas sincronizados: al mover uno se mueve el otro."""
    doble = plugins.DualMap(location=(lat, lon), zoom_start=12, tiles="OpenStreetMap")
    poner_capas(doble.m1, indice_a, url_a, lat, lon)
    poner_capas(doble.m2, indice_b, url_b, lat, lon)
    return doble


def leyenda(indice):
    info = INDICES[indice]
    st.markdown(
        f"""<div style="font-size:0.9rem">{indice}: {info['nombre']}</div>
        <div style="height:12px;border-radius:3px;
             background:linear-gradient(to right,{','.join(info['paleta'])})"></div>
        <div style="display:flex;justify-content:space-between;font-size:0.8rem">
        <span>{info['min']}</span><span>{info['max']}</span></div>""",
        unsafe_allow_html=True,
    )


def ficha(indice, sensor):
    """Fórmula, bandas y resolución, para poder explicar el resultado."""
    info = INDICES[indice]
    bandas = ", ".join(f"{b} = {SENSORES[sensor]['bandas'][b]}" for b in info["bandas"])
    st.latex(info["formula"])
    st.caption(f"Bandas en {sensor}: {bandas}. Resolución: {resolucion_indice(indice, sensor)} m.")


# ---------------------------------------------------------------
# 4. INTERFAZ
# ---------------------------------------------------------------

def barra_lateral():
    """Dibuja el sidebar y devuelve lo que ha elegido la usuaria."""
    lado = st.sidebar
    lado.header("Parámetros del estudio")

    sensor = lado.selectbox("Sensor", list(SENSORES))
    primera = SENSORES[sensor]["inicio"]
    hoy = dt.date.today()
    inicio = lado.date_input("Fecha inicial", dt.date(2025, 6, 1), primera, hoy, format="DD/MM/YYYY")
    fin = lado.date_input("Fecha final", dt.date(2025, 8, 31), primera, hoy, format="DD/MM/YYYY")

    tipo = lado.radio("Tipo de índice", ["Tierra", "Agua"], horizontal=True)
    opciones = [i for i in INDICES if INDICES[i]["tipo"] == tipo]
    indice = lado.selectbox("Índice espectral", opciones,
                            format_func=lambda i: f"{i} · {INDICES[i]['nombre']}")

    lugar = "Coordenadas propias"
    if tipo == "Agua":
        lugar = lado.selectbox("Localización", list(LOCALIZACIONES) + ["Coordenadas propias"])

    if lugar == "Coordenadas propias":
        lat = lado.number_input("Latitud", -80.0, 80.0, 39.0, 0.01, format="%.4f")
        lon = lado.number_input("Longitud", -180.0, 180.0, -0.25, 0.01, format="%.4f")
    else:
        lat, lon = LOCALIZACIONES[lugar]
        lado.caption(f"Centro: {lat:.4f}, {lon:.4f}")

    # Botón que activa y desactiva la comparación
    st.session_state.setdefault("comparar", False)
    texto = "Desactivar comparación" if st.session_state.comparar else "Comparar con otro índice"
    if lado.button(texto, width="stretch"):
        st.session_state.comparar = not st.session_state.comparar
        st.rerun()

    segundo = None
    if st.session_state.comparar:
        segundo = lado.selectbox("Segundo índice", [i for i in INDICES if i != indice])

    return sensor, inicio, fin, indice, segundo, lat, lon


def main():
    st.set_page_config(page_title="Índices espectrales", page_icon="🛰️", layout="wide")
    st.title("Análisis de índices espectrales")

    sensor, inicio, fin, indice, segundo, lat, lon = barra_lateral()

    if inicio > fin:
        st.error("La fecha inicial tiene que ser anterior a la final.")
        st.stop()

    if not PROYECTO_GEE:
        st.error("Falta el archivo proyecto_gee.txt con el ID de tu proyecto de Google Cloud.")
        st.stop()

    try:
        conectar(PROYECTO_GEE)
    except Exception as error:
        st.error("No se ha podido conectar con Earth Engine. Revisa que proyecto_gee.txt tenga "
                 "el ID de tu proyecto y que hayas ejecutado: earthengine authenticate")
        st.caption(str(error))
        st.stop()

    zona = (sensor, lat, lon, inicio, fin)
    try:
        with st.spinner("Buscando imágenes y calculando el índice..."):
            total = contar_imagenes(*zona)
            if total == 0:
                st.warning("No hay imágenes de ese sensor en la zona y las fechas elegidas. "
                           "Prueba con un periodo más largo.")
                st.stop()
            url = url_teselas(indice, *zona)
            url_segundo = url_teselas(segundo, *zona) if segundo else None
    except ee.EEException as error:
        st.error(f"Earth Engine ha devuelto un error: {error}")
        st.stop()

    st.caption(f"{sensor}, del {inicio:%d/%m/%Y} al {fin:%d/%m/%Y}. "
               f"Mediana de {total} imágenes, zona de {LADO_KM} x {LADO_KM} km.")

    pestana_1, pestana_2 = st.tabs(["Visualización del índice", "Comparación de índices"])

    with pestana_1:
        st_folium(mapa_simple(indice, url, lat, lon), height=520, use_container_width=True,
                  returned_objects=[], key=f"simple_{indice}_{zona}")
        leyenda(indice)
        ficha(indice, sensor)

        if st.button("Exportar GeoTIFF a Google Drive", type="primary"):
            try:
                tarea, nombre = exportar_a_drive(indice, *zona)
                st.session_state.tarea = tarea
                st.success(f"Exportación iniciada: {nombre}.tif, en la carpeta Proyecto_TIG.")
            except ee.EEException as error:
                st.error(f"No se ha podido exportar: {error}")

        if "tarea" in st.session_state and st.button("Consultar estado de la exportación"):
            estado = ee.data.getTaskStatus(st.session_state.tarea)[0]
            st.info(f"Estado: {estado['state']}. {estado.get('error_message', '')}")

    with pestana_2:
        if segundo is None:
            st.info("Pulsa «Comparar con otro índice» en la barra lateral para activar el mapa doble.")
        else:
            st_folium(mapa_doble(indice, url, segundo, url_segundo, lat, lon), height=520,
                      use_container_width=True, returned_objects=[],
                      key=f"doble_{indice}_{segundo}_{zona}")
            izquierda, derecha = st.columns(2)
            with izquierda:
                leyenda(indice)
                ficha(indice, sensor)
            with derecha:
                leyenda(segundo)
                ficha(segundo, sensor)


if __name__ == "__main__":
    main()
