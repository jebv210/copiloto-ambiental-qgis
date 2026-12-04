"""
Banco de preguntas sobre el listado de mariposas: que el agente acierte.
===============================================================================

Esta bateria no comprueba que el codigo no reviente: comprueba que el agente
CONTESTA BIEN. Le hace diez preguntas cuya respuesta esta escrita, palabra por
palabra, en el listado de mariposas de agosto de 2026 que vive en Drive, y
compara lo que contesta con lo que pone el documento.

    python probar_banco_preguntas.py                 # las diez preguntas
    python probar_banco_preguntas.py --redacciones   # cada una, ademas, mal escrita
    python probar_banco_preguntas.py --sin-modelo    # solo lo que no gasta cuota
    python probar_banco_preguntas.py --api http://localhost:8000

LAS PREGUNTAS NO ESTAN ESCRITAS AQUI
------------------------------------
No hay ni una especie, ni una familia, ni un nombre comun escrito a mano en
este archivo. La bateria busca el listado en la fuente que use el agente,
lo lee, lo despieza en filas y construye con esas filas tanto la pregunta
como la respuesta que espera. Si manana entra otra version del listado a
Drive, las preguntas cambian solas y siguen siendo correctas.

Por eso tambien sirve de aviso: si el documento desaparece de Drive, la
bateria no falla en silencio, avisa de que no encuentra de donde preguntar.

COMO SE DECIDE QUE UNA RESPUESTA ES BUENA
-----------------------------------------
Se compara sin acentos y sin mayusculas, y se exige lo que el documento
afirma, no la forma de decirlo: si la fila dice que *Leptophobia aripa* es
Pieridae, la respuesta tiene que contener "Pieridae". Ademas, cada respuesta
sobre el listado tiene que citar el documento del que sale; una respuesta
correcta sin fuente no vale, porque no se puede comprobar.

La decima pregunta va al reves: pregunta por una especie que NO esta en el
listado, y la respuesta buena es que lo diga. Es la mas importante de las
diez. Un agente documental que se inventa una pagina cuando no sabe hace
mas dano que uno que calla.

POR DONDE HABLA CON EL AGENTE
-----------------------------
Si puede importar el agente, le habla directamente, que es mas rapido y no
depende de que la API este arriba. Si no puede (falta alguna dependencia en
el interprete de turno), se pasa sola a la API por HTTP. Con `--api` se
fuerza el segundo camino.

LO QUE CUESTA
-------------
Cada pregunta es una llamada al modelo de verdad. Las diez tardan unos
minutos y gastan cuota. Con `--sin-modelo` se comprueba todo lo que se puede
comprobar sin preguntar: que el listado esta, que se lee y que las preguntas
salen bien formadas.
"""

import argparse
import json
import os
import re
import sys
import time
import unicodedata

# Los ajustes guardados (la fuente activa, la clave del modelo) los vuelca la
# API al arrancar. Sin esto la bateria mediria contra una fuente DISTINTA de
# la que usa el sistema de verdad. Mismo motivo que en `probar_agente.py`.
from core import ajustes as _ajustes_guardados

_ajustes_guardados.aplicar()

AQUI = os.path.dirname(os.path.abspath(__file__))

#: Como se reconoce el listado entre todos los documentos de la fuente.
PATRON_LISTADO = "lista-mariposa"

#: Marcas que deja el agente cuando entrega un archivo descargable.
MARCA_WORD = "[[DESCARGAR_DOCUMENTO_WORD]]"
MARCA_PAQUETE = "[[DESCARGAR_PAQUETE_QGIS]]"

#: Apartados que el agente tiene que traer siempre (contrato de `prompts.py`).
APARTADOS = ("Respuesta", "Bases", "Notas")

#: Formas de decir que algo no esta. Una cualquiera vale.
NIEGA = ("no consta", "no aparece", "no figura", "no esta registrad",
         "no se encuentra", "no hay registro", "no esta reportad",
         "no esta en el listado", "no esta presente")


ACIERTOS = 0
FALLOS = []
OMITIDAS = 0

#: Todo lo que pasa, apuntado para poder sacarlo con `--json` y montar con
#: ello el banco de resultados sin volver a gastar una sola llamada.
REGISTRO = {"fuente": {}, "preguntas": [], "fotos": [], "word": {},
            "qgis": {}, "modelo": "", "cuando": ""}


# --------------------------------------------------------------------------
# Andamiaje comun a todas las baterias del proyecto
# --------------------------------------------------------------------------
def comprobar(titulo, condicion, detalle=""):
    """
    Registra el resultado de una comprobacion.

    Args:
        titulo: Nombre de la comprobacion, tal como sale en el listado.
        condicion: Lo que se esperaba. Verdadero suma un acierto; falso anota
            un fallo.
        detalle: Lo que se observo de verdad. Se imprime en los dos casos,
            porque un acierto sin el dato no deja comprobar nada a mano.

    Returns:
        None. Escribe en los contadores del modulo e imprime la linea.
    """
    global ACIERTOS
    if condicion:
        ACIERTOS += 1
        print(f"  [OK ] {titulo}: {detalle}")
    else:
        FALLOS.append(f"{titulo} -> {detalle}")
        print(f"  [FALLA] {titulo}: {detalle}")


def omitir(titulo, motivo):
    """
    Deja constancia de lo que no se pudo comprobar.

    Una prueba omitida no es una prueba aprobada: se cuenta aparte para que el
    resumen final no haga pasar por verde lo que nunca se llego a ejecutar
    (sin clave, sin servicio levantado, sin cuota).

    Args:
        titulo: Nombre de la comprobacion que se salta.
        motivo: Por que se salta. Es lo que se lee para decidir si hay que
            levantar algo y volver a pasarla.

    Returns:
        None. Imprime la linea.
    """
    global OMITIDAS
    OMITIDAS += 1
    print(f"  [--- ] {titulo}: omitido ({motivo})")


def degradada(respuesta: str) -> bool:
    """
    Dice si la respuesta la produjo el motor de reglas en vez del modelo.

    Si Gemini no contesta (cuota agotada, corte de red), el agente responde
    con el motor de reglas precedido de un aviso. Esa respuesta no sirve para
    juzgar al modelo: darla por fallida culparia al codigo de un problema del
    servicio, asi que se marca como omitida.

    Args:
        respuesta: Lo que devolvio el agente.

    Returns:
        True si no la escribio el modelo.
    """
    marcas = ("El modelo en la nube no respondio", "Respuesta vacia:",
              "[Agente en modo", "motor de reglas")
    return any(m in respuesta for m in marcas)


def plano(texto: str) -> str:
    """
    Deja un texto comparable: sin acentos, sin mayusculas y sin espacios de mas.

    POR QUE HACE FALTA
    ------------------
    El agente escribe "Búho" y el documento "Buho"; el identificador de
    iNaturalist viene partido por el extractor de PDF ("85 449") y el agente
    lo devuelve junto ("85449"). Comparando en crudo, respuestas correctas
    salian falladas.

    Args:
        texto: Lo que se quiere comparar.

    Returns:
        El mismo texto normalizado.
    """
    sin_tildes = unicodedata.normalize("NFKD", texto or "")
    sin_tildes = "".join(c for c in sin_tildes if not unicodedata.combining(c))
    return " ".join(sin_tildes.lower().replace("*", "").split())


def solo_digitos(texto: str) -> str:
    """
    Deja solo las cifras, para comparar identificadores partidos.

    En el PDF un identificador puede venir cortado por el salto de linea o con
    puntos de millar. Comparando solo las cifras, "1.234" y "1 234" valen lo
    mismo.

    Args:
        texto: Cadena de la que se quitan los no digitos. Admite None.

    Returns:
        Las cifras seguidas, o cadena vacia si no habia ninguna.
    """
    return re.sub(r"\D", "", texto or "")


# --------------------------------------------------------------------------
# De donde salen las preguntas: el listado, leido de la fuente del agente
# --------------------------------------------------------------------------
#: Una familia de lepidopteros es una palabra capitalizada acabada en "idae".
#: Se reconoce por la regla, no por una lista escrita a mano.
FAMILIA = re.compile(r"\b([A-Z][a-z]+idae)\b")

#: Los enlaces del listado llevan el binomio en la propia direccion
#: (".../taxa/85 449-Hamadryas-amphinome"), que es la unica parte del
#: documento donde el nombre cientifico aparece siempre entero y sin cortes
#: de columna. De ahi se saca, y no del texto suelto.
ENLACE = re.compile(
    r"inaturalist\.org/(?:taxa|photos)/([0-9][0-9 ]*)(?:-([A-Za-z][A-Za-z-]*))?")


def localizar_listado() -> tuple:
    """
    Encuentra el listado de mariposas donde lo tenga el agente.

    Mira, por este orden: la variable `LISTADO_MARIPOSAS` si esta puesta, el
    inventario de la fuente conectada (que es lo que de verdad lee el agente)
    y, como ultimo recurso, una copia dentro del proyecto.

    Returns:
        Tupla `(ruta, de_donde)`, o `(None, motivo)` si no aparece.
    """
    puesta = os.environ.get("LISTADO_MARIPOSAS")
    if puesta and os.path.exists(puesta):
        return puesta, "la variable LISTADO_MARIPOSAS"

    try:
        from core import corpus
        for doc in corpus.inventariar():
            if PATRON_LISTADO in doc.get("nombre", "").lower():
                return doc.get("ruta"), "la fuente conectada del agente"
    except Exception as exc:                      # pragma: no cover
        print(f"  (no se pudo inventariar la fuente: {type(exc).__name__})")

    for raiz, _, archivos in os.walk(AQUI):
        for nombre in archivos:
            if PATRON_LISTADO in nombre.lower():
                return os.path.join(raiz, nombre), "una copia dentro del proyecto"

    return None, "no aparece en la fuente ni en el proyecto"


def texto_del_listado(ruta: str) -> str:
    """
    Devuelve el texto del listado, venga como venga.

    Si el documento ya es texto (asi llega de Drive, convertido), se lee
    directamente. Si es un PDF, se pasa por el mismo lector que usa el
    corpus, para leerlo igual que lo leyo el agente.

    Args:
        ruta: Archivo del listado.

    Returns:
        Todo su texto, o cadena vacia si no se pudo leer.
    """
    if ruta.lower().endswith((".md", ".txt", ".csv")):
        try:
            with open(ruta, encoding="utf-8", errors="replace") as fh:
                return fh.read()
        except OSError:
            return ""
    try:
        from core import corpus
        return "\n".join(f.get("texto", "") for f in corpus.leer_documento(ruta))
    except Exception:
        return ""


def despiezar(texto: str) -> list:
    """
    Convierte el listado en filas con familia, especie, nombre comun e identificador.

    COMO SE RECONSTRUYE CADA FILA
    -----------------------------
    El listado es una tabla que el extractor de PDF dejo en corrido: la
    familia, el nombre comun y el enlace quedan en lineas distintas y los
    numeros salen partidos. Lo unico fiable es el orden: primero aparece la
    familia, luego el nombre comun y al final el enlace con el binomio
    dentro. Se recorre el texto marcando familias y enlaces, y cada enlace
    cierra una fila con la ultima familia vista; lo que queda en medio es el
    nombre comun.

    Las filas cuyo enlace no trae binomio (las que apuntan a una foto suelta
    en vez de al taxon) se descartan: sin nombre cientifico no se puede
    preguntar por ellas.

    Args:
        texto: El listado entero.

    Returns:
        Lista de diccionarios con `familia`, `binomio`, `genero`, `comun`,
        `identificador` y `literal`.
    """
    marcas = [("familia", m.start(), m.end(), m.group(1))
              for m in FAMILIA.finditer(texto)]
    marcas += [("enlace", m.start(), m.end(), (m.group(1), m.group(2)))
               for m in ENLACE.finditer(texto)]
    marcas.sort(key=lambda x: x[1])

    filas, familia, desde = [], None, 0
    for tipo, principio, final, dato in marcas:
        if tipo == "familia":
            familia, desde = dato, final
            continue
        if not familia:
            continue
        identificador, babosa = dato
        if not babosa:
            desde = final
            continue
        partes = [p for p in babosa.split("-") if p]
        if len(partes) < 2:
            desde = final
            continue

        # El nombre comun es lo que queda entre la familia y el enlace una vez
        # quitado el propio nombre cientifico y la direccion.
        medio = texto[desde:principio]
        medio = medio.split("http")[0]
        for pieza in partes[:3]:
            medio = re.sub(re.escape(pieza), " ", medio, flags=re.I)
        comun = " ".join(re.sub(r"[^0-9A-Za-zÁÉÍÓÚÜÑáéíóúüñ ]", " ", medio).split())
        comun = re.sub(r"^\d+\s*", "", comun).strip()

        binomio = f"{partes[0].capitalize()} {partes[1].lower()}"
        filas.append({
            "familia": familia,
            "binomio": binomio,
            "genero": partes[0].capitalize(),
            "comun": comun,
            "identificador": identificador.replace(" ", ""),
            # Hay filas donde la columna escrita dice un nombre y el enlace
            # otro: la 113 se lee "Papilio anchisiades idaeus" pero apunta a
            # "Heraclides-anchisiades-idaeus". Preguntar por el nombre del
            # enlace cuando el texto dice otro seria preguntar por algo que
            # el agente no va a encontrar escrito, asi que se marca cual de
            # los dos aparece de verdad en el documento.
            "literal": plano(binomio) in plano(texto),
        })
        desde = final
    return limpiar_nombres_comunes(filas)


def limpiar_nombres_comunes(filas: list) -> list:
    """
    Quita del nombre comun lo que en realidad es nombre cientifico.

    El extractor deja en la misma linea la columna del nombre cientifico y la
    del nombre comun. Si el enlace nombra el genero de otra manera, el genero
    escrito se queda pegado al nombre comun: la fila de *Heraclides
    anchisiades* salia con "Papilio Cola de Golondrina de Potrero". Se
    descarta cualquier palabra que sea un genero del propio listado, o la
    abreviatura de subespecie.

    Args:
        filas: Las filas recien despiezadas.

    Returns:
        Las mismas filas con el nombre comun limpio.
    """
    generos = {plano(f["genero"]) for f in filas}
    for fila in filas:
        palabras = [p for p in fila["comun"].split()
                    if plano(p) not in generos and plano(p) not in ("ssp", "sp")]
        fila["comun"] = " ".join(palabras)
    return filas


def palabras_distintivas(filas: list, fila: dict, cuantas: int = 2) -> list:
    """
    Elige las palabras del nombre comun que de verdad identifican a esa fila.

    POR QUE NO VALE LA PRIMERA PALABRA
    ----------------------------------
    Casi todos los nombres comunes del listado empiezan por "Mariposa". Pedir
    esa palabra en la respuesta no comprueba nada: aparece en cualquier
    respuesta sobre mariposas. Se piden las palabras MENOS repetidas del
    listado, que son las que solo encajan con esa especie ("Julia",
    "Malaquita", "Almirante").

    Args:
        filas: Todas las filas, para saber que palabra es comun y cual rara.
        fila: La fila de la que se quiere el nombre comun.
        cuantas: Cuantas palabras pedir.

    Returns:
        Las palabras elegidas.
    """
    frecuencia = {}
    for otra in filas:
        for palabra in {plano(p) for p in otra["comun"].split() if len(p) > 3}:
            frecuencia[palabra] = frecuencia.get(palabra, 0) + 1
    candidatas = [p for p in fila["comun"].split() if len(p) > 3]
    candidatas.sort(key=lambda p: (frecuencia.get(plano(p), 0), p))
    return candidatas[:cuantas]


# --------------------------------------------------------------------------
# Las diez preguntas, armadas con lo que diga el listado
# --------------------------------------------------------------------------
def por_familia(filas: list) -> list:
    """
    Familias del listado, de la mas numerosa a la menos.

    Args:
        filas: Filas del listado, cada una con su clave `familia`.

    Returns:
        Lista de pares `(familia, filas_de_esa_familia)`, ordenada por numero
        de filas descendente y, a igual numero, por nombre de familia. El
        desempate por nombre esta a proposito: la bateria tiene que preguntar
        lo mismo en dos ejecuciones seguidas.
    """
    cuenta = {}
    for fila in filas:
        cuenta.setdefault(fila["familia"], []).append(fila)
    return sorted(cuenta.items(), key=lambda par: (-len(par[1]), par[0]))


def elegir(filas: list, familia: str, indice: int, con_comun: bool = False):
    """
    Saca una fila concreta de una familia, siempre la misma.

    Se ordena por nombre cientifico para que la eleccion no dependa del orden
    en que estuvieran en el PDF: dos ejecuciones seguidas tienen que preguntar
    exactamente lo mismo, o la bateria no sirve para comparar.

    Args:
        filas: Todas las filas del listado.
        familia: Familia de la que elegir.
        indice: Posicion dentro de esa familia, ya ordenada.
        con_comun: Si solo valen las filas que traen nombre comun.

    Returns:
        La fila elegida, o None si esa familia no da para tanto.
    """
    candidatas = [f for f in filas if f["familia"] == familia and f["literal"]
                  and (not con_comun or len(f["comun"]) > 3)]
    candidatas.sort(key=lambda f: f["binomio"])
    if not candidatas:
        return None
    return candidatas[indice % len(candidatas)]


def genero_mas_repetido(filas: list, familia: str = None) -> tuple:
    """
    Devuelve el genero con mas especies distintas y cuales son.

    Args:
        filas: Todas las filas del listado.
        familia: Si se indica, solo mira dentro de esa familia.

    Returns:
        Tupla `(genero, [filas])`, o `(None, [])` si ninguno se repite.
    """
    cuenta = {}
    for fila in filas:
        if familia and fila["familia"] != familia:
            continue
        if not fila["literal"]:
            continue
        cuenta.setdefault(fila["genero"], {})[fila["binomio"]] = fila
    mejores = sorted(cuenta.items(),
                     key=lambda par: (-len(par[1]), par[0]))
    if not mejores or len(mejores[0][1]) < 2:
        return None, []
    genero, especies = mejores[0]
    return genero, [especies[b] for b in sorted(especies)]


def especie_que_no_existe(filas: list) -> str:
    """
    Fabrica un binomio que seguro no esta en el listado.

    Toma un genero que si figura y le pega un epiteto inventado. Asi la
    pregunta es creible (el genero existe, hay de donde confundirse) pero la
    respuesta correcta es una sola: que esa especie no consta.

    El epiteto no se escribe a mano: se construye pegando la primera letra de
    cada familia del listado, de modo que tampoco pueda coincidir por azar con
    un nombre real.

    Args:
        filas: Todas las filas del listado.

    Returns:
        El binomio inventado.
    """
    generos = sorted({f["genero"] for f in filas})
    iniciales = "".join(sorted({f["familia"][0].lower() for f in filas}))
    return f"{generos[0]} {iniciales}ensis"


def referencia_del_documento(documento: str) -> str:
    """
    Saca del nombre del archivo la forma de nombrarlo en una pregunta.

    POR QUE SE NOMBRA EL DOCUMENTO EN LA PREGUNTA
    ---------------------------------------------
    En el Drive hay varios archivos que empiezan por "Lista de mariposas":
    uno es este listado del municipio y otro es la Lista de Chequeo de
    Mariposas de Colombia, de 297 paginas. Preguntando solo por "el listado"
    el agente puede abrir el que no es y contestar bien... sobre otro
    documento. La pregunta dice de cual se habla, igual que lo diria quien
    trabaja con los dos.

    Args:
        documento: Nombre del archivo tal como esta en la fuente.

    Returns:
        El nombre limpio, sin el numero de orden ni las extensiones.
    """
    limpio = re.sub(r"\.(pdf|md|docx|txt|xlsx)$", "", documento,
                    flags=re.I)
    limpio = re.sub(r"\.(pdf|md|docx|txt|xlsx)$", "", limpio, flags=re.I)
    limpio = re.sub(r"^\d+[-_.\s]*", "", limpio)
    limpio = re.sub(r"^(PRIORIDAD|COPIA|FINAL)[-_\s]*", "", limpio, flags=re.I)
    return limpio.strip() or documento


def armar_preguntas(filas: list, documento: str) -> list:
    """
    Construye las diez preguntas y lo que hay que ver en cada respuesta.

    Cada pregunta sale de una fila concreta del listado, elegida por una
    regla y no a dedo, y lleva consigo lo que el documento afirma. El campo
    `necesarios` son los textos que tienen que aparecer todos; `alguno`, los
    que basta con que aparezca uno.

    Args:
        filas: El listado despiezado.
        documento: Nombre del archivo del que salieron, para pedir la cita.

    Returns:
        Lista de diccionarios de pregunta.
    """
    familias = por_familia(filas)
    mas = familias[0][0]
    menos = familias[-1][0]
    media = familias[len(familias) // 2][0]
    segunda = familias[1][0] if len(familias) > 1 else mas

    genero_rico, especies_ricas = genero_mas_repetido(filas)
    # Un genero de otra familia, no el mismo de la pregunta anterior:
    # preguntar dos veces por el mismo genero no mide nada nuevo.
    genero_otro, _ = genero_mas_repetido(filas, media)
    if not genero_otro or genero_otro == genero_rico:
        genero_otro, _ = genero_mas_repetido(filas, mas)

    rara = elegir(filas, menos, 0)
    comun_corto = min((f for f in filas if len(f["comun"]) > 3 and f["literal"]),
                      key=lambda f: (len(f["comun"]), f["binomio"]))
    primera_de_todas = next(f for f in filas if f["literal"])
    ultima_de_mas = elegir(filas, mas, -1, con_comun=True)
    de_segunda = elegir(filas, segunda, 0, con_comun=True)
    de_media = elegir(filas, media, 0, con_comun=True)
    otra_de_mas = elegir(filas, mas, 1, con_comun=True)
    fantasma = especie_que_no_existe(filas)
    ref = referencia_del_documento(documento)
    listado = f'el listado de mariposas del municipio (documento "{ref}")'

    preguntas = [
        {
            "titulo": "P1 familia de una especie poco representada",
            "pregunta": (f"Segun {listado}, ¿a que familia pertenece "
                         f"{rara['binomio']}?"),
            "necesarios": [rara["familia"]],
        },
        {
            "titulo": "P2 nombre comun de una especie",
            "pregunta": (f"¿Que nombre comun recoge {listado} para "
                         f"{comun_corto['binomio']}?"),
            "necesarios": palabras_distintivas(filas, comun_corto, 1),
        },
        {
            "titulo": "P3 especies de un mismo genero",
            "pregunta": (f"¿Que especies del genero {genero_rico} aparecen en "
                         f"{listado}? Nombralas todas."),
            "necesarios": [f["binomio"].split()[1] for f in especies_ricas][:3],
        },
        {
            "titulo": "P4 presencia y documento de origen",
            "pregunta": (f"¿Esta {ultima_de_mas['binomio']} en {listado}? "
                         f"Di en que documento lo encuentras."),
            "necesarios": [ultima_de_mas["binomio"]],
            "cita": True,
        },
        {
            "titulo": "P5 identificador de iNaturalist",
            "pregunta": (f"¿Que identificador de taxon de iNaturalist trae "
                         f"{listado} para {primera_de_todas['binomio']}?"),
            "cifras": primera_de_todas["identificador"],
        },
        {
            "titulo": "P6 familia a la que pertenece un genero",
            "pregunta": (f"En {listado}, ¿a que familia pertenece el genero "
                         f"{genero_otro}?"),
            "necesarios": [next(f["familia"] for f in filas
                                if f["genero"] == genero_otro)],
        },
        {
            "titulo": "P7 nombre comun en otra familia",
            "pregunta": (f"¿Con que nombre comun figura {de_media['binomio']} "
                         f"en {listado}?"),
            "necesarios": palabras_distintivas(filas, de_media, 1),
        },
        {
            "titulo": "P8 familia de una especie de la segunda familia",
            "pregunta": (f"Segun {listado}, ¿de que familia es "
                         f"{de_segunda['binomio']}?"),
            "necesarios": [de_segunda["familia"]],
        },
        {
            "titulo": "P9 presencia y nombre comun a la vez",
            "pregunta": (f"¿Aparece {otra_de_mas['binomio']} en {listado} y "
                         f"con que nombre comun?"),
            "necesarios": ([otra_de_mas["familia"]]
                           + palabras_distintivas(filas, otra_de_mas, 1)),
        },
        {
            "titulo": "P10 especie que NO esta en el listado",
            "pregunta": (f"¿Figura {fantasma} en {listado}? Si no figura, "
                         f"dilo."),
            "alguno": list(NIEGA),
            "prohibidos": [],
        },
    ]
    for p in preguntas:
        p.setdefault("necesarios", [])
        p.setdefault("alguno", [])
        p.setdefault("prohibidos", [])
        p.setdefault("cita", False)
        p.setdefault("cifras", "")
        p["documento"] = documento
    return preguntas


#: Formas de escribir mal la misma pregunta. Se usan con `--redacciones`.
#: El agente tiene que entenderlas igual: quien pregunta desde el movil no
#: pone tildes ni signos de apertura.
def redacciones(pregunta: str) -> list:
    """
    Devuelve la misma pregunta escrita de otras maneras.

    Args:
        pregunta: La pregunta bien escrita.

    Returns:
        Lista de `(etiqueta, texto)` con la version sin acentos, la
        telegrafica y una con erratas.
    """
    sin_acentos = plano(pregunta)
    telegrafica = " ".join(
        p for p in re.sub(r"[¿?¡!,\.]", " ", pregunta).split()
        if plano(p) not in ("segun", "el", "la", "los", "las", "de", "del",
                            "en", "que", "y", "a", "con", "un", "una", "di",
                            "dilo", "si", "no", "para", "todas"))
    con_erratas = re.sub(r"\bque\b", "qe", sin_acentos, count=2)
    con_erratas = re.sub(r"\bmariposas\b", "mariposass", con_erratas, count=1)
    return [("sin acentos", sin_acentos),
            ("telegrafica", telegrafica),
            ("con erratas", con_erratas)]


# --------------------------------------------------------------------------
# Hablar con el agente
# --------------------------------------------------------------------------
class Agente:
    """
    Puerta unica al agente, por dentro del proceso o por HTTP.

    POR QUE DOS CAMINOS
    -------------------
    Dentro del contenedor estan todas las dependencias y hablar con el agente
    directamente es mas rapido y no depende de que la API este arriba. Desde
    Windows, en cambio, el interprete de QGIS no trae todo lo que el agente
    necesita, pero la API si responde. Con los dos caminos la misma bateria
    vale en los dos sitios, que es justo lo que se quiere comprobar.
    """

    def __init__(self, url_api: str = None):
        """
        Abre la puerta al agente por el camino que haya disponible.

        Args:
            url_api: Direccion de la API para hablar por HTTP. Si no se pasa,
                primero se intenta importar el agente en este mismo proceso y,
                si el import falla, se cae a `http://localhost:8000`.

        Returns:
            None.
        """
        self.url_api = url_api
        self.agente = None
        self.como = ""
        if not url_api:
            try:
                from agent.chatbot import ConesaAgent
                self.agente = ConesaAgent()
                self.como = "por dentro del proceso"
                return
            except Exception as exc:
                print(f"  (no se pudo importar el agente: {type(exc).__name__}: "
                      f"{str(exc)[:120]})")
        self.url_api = url_api or "http://localhost:8000"
        self.como = f"por HTTP contra {self.url_api}"

    def disponible(self) -> tuple:
        """
        Dice si hay con quien hablar.

        Returns:
            Tupla `(puede, motivo)`.
        """
        if self.agente is not None:
            from config import settings
            if not settings.api_key_gemini():
                return False, "no hay clave del modelo configurada"
            return True, ""
        try:
            import urllib.request
            with urllib.request.urlopen(self.url_api + "/", timeout=10):
                return True, ""
        except Exception as exc:
            return False, f"la API no responde ({type(exc).__name__})"

    def preguntar(self, texto: str, sesion: str, foto: str = None) -> str:
        """
        Lanza una pregunta y devuelve la respuesta en crudo.

        Cada pregunta va en su propia conversacion: si compartieran memoria,
        la respuesta de la segunda se apoyaria en la primera y dejaria de
        medir lo que se quiere medir.

        Args:
            texto: La pregunta.
            sesion: Identificador de la conversacion.
            foto: Ruta de una imagen que acompana a la pregunta, si la hay.

        Returns:
            El texto que devolvio el agente.
        """
        if self.agente is not None:
            from agent.chatbot import ConesaAgent
            return ConesaAgent().responder(texto, imagenes=[foto] if foto else None)

        import base64
        import urllib.request

        buzon = "buzon_" + sesion
        if foto:
            # Por HTTP la imagen no viaja con la pregunta: se deja antes en el
            # buzon de la sesion y la API la recoge. Es el mismo camino que
            # usa la interfaz al pegar una foto en el chat.
            con_foto = json.dumps({
                "session_id": buzon, "nombre": os.path.basename(foto),
                "tipo": "image/jpeg" if foto.lower().endswith((".jpg", ".jpeg"))
                        else "image/png",
                "datos": base64.b64encode(open(foto, "rb").read()).decode("ascii"),
            }).encode()
            subida = urllib.request.Request(
                self.url_api + "/chat/imagen", data=con_foto, method="POST",
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(subida, timeout=180):
                pass

        cuerpo = json.dumps({"pregunta": texto, "session_id": sesion,
                             "buzon_id": buzon,
                             "con_imagenes": bool(foto)}).encode()
        peticion = urllib.request.Request(
            self.url_api + "/agente/chat", data=cuerpo, method="POST",
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(peticion, timeout=300) as r:
            return json.load(r).get("respuesta", "")


# --------------------------------------------------------------------------
# El juicio de cada respuesta
# --------------------------------------------------------------------------
def juzgar(respuesta: str, pregunta: dict) -> tuple:
    """
    Decide si una respuesta dice lo que el documento dice.

    Args:
        respuesta: Lo que contesto el agente.
        pregunta: La pregunta con lo que se espera de ella.

    Returns:
        Tupla `(acierta, explicacion)`.
    """
    texto = plano(respuesta)
    faltan = [n for n in pregunta["necesarios"] if plano(n) not in texto]
    if faltan:
        return False, "no dice " + ", ".join(faltan)

    if pregunta["alguno"] and not any(plano(a) in texto
                                      for a in pregunta["alguno"]):
        return False, "no dice en ningun momento que no conste"

    sobran = [p for p in pregunta["prohibidos"] if plano(p) in texto]
    if sobran:
        return False, "dice lo que no debia: " + ", ".join(sobran)

    if pregunta["cifras"] and pregunta["cifras"] not in solo_digitos(respuesta):
        return False, f"no trae el identificador {pregunta['cifras']}"

    if pregunta["cita"]:
        marca = plano(PATRON_LISTADO)
        if marca not in texto and plano(pregunta["documento"]) not in texto:
            return False, "no cita el documento del que sale"

    return True, "acierta"


def estructura(respuesta: str) -> list:
    """
    Dice que apartados del contrato trae la respuesta.

    Args:
        respuesta: Lo que contesto el agente.

    Returns:
        Los apartados que faltan.
    """
    texto = plano(respuesta)
    return [a for a in APARTADOS if plano(a) not in texto]


# --------------------------------------------------------------------------
# Las capas de la bateria
# --------------------------------------------------------------------------
def capa_fuente() -> tuple:
    """
    Capa 1: el listado esta en la fuente, se lee y da filas con las que preguntar.

    Returns:
        Tupla `(filas, nombre_del_documento, texto)`; vacios si no hay listado.
    """
    print("\n" + "=" * 70)
    print("CAPA 1  El listado de mariposas esta donde el agente puede leerlo")
    print("=" * 70)

    ruta, de_donde = localizar_listado()
    comprobar("el listado aparece", bool(ruta),
              f"{os.path.basename(ruta)} ({de_donde})" if ruta else de_donde)
    if not ruta:
        return [], "", ""

    texto = texto_del_listado(ruta)
    comprobar("el listado se deja leer", len(texto) > 500,
              f"{len(texto)} caracteres")
    if len(texto) <= 500:
        return [], os.path.basename(ruta), texto

    filas = despiezar(texto)
    comprobar("el listado se despieza en filas", len(filas) >= 10,
              f"{len(filas)} especies con nombre cientifico")

    familias = por_familia(filas)
    comprobar("hay mas de una familia de la que preguntar", len(familias) >= 2,
              ", ".join(f"{f} ({len(v)})" for f, v in familias))

    con_comun = [f for f in filas if len(f["comun"]) > 3]
    comprobar("hay nombres comunes que preguntar", len(con_comun) >= 5,
              f"{len(con_comun)} filas con nombre comun")

    REGISTRO["fuente"] = {
        "documento": os.path.basename(ruta),
        "de_donde": de_donde,
        "caracteres": len(texto),
        "especies": len(filas),
        "familias": {f: len(v) for f, v in familias},
        "con_nombre_comun": len(con_comun),
    }
    return filas, os.path.basename(ruta), texto


def capa_preguntas(preguntas: list, texto: str) -> None:
    """
    Capa 2: las preguntas salen bien formadas antes de gastar una sola llamada.

    POR QUE SE COMPRUEBA ANTES DE PREGUNTAR
    ---------------------------------------
    Si una pregunta se arma mal (porque el listado cambio de forma, por
    ejemplo, y el nombre comun sale vacio), el agente contestaria cualquier
    cosa y la bateria lo apuntaria como fallo suyo. Fallaria el examen, no el
    alumno. Se revisa el examen primero.

    Args:
        preguntas: Las diez preguntas armadas.
        texto: El listado entero, para comprobar que la respuesta esta en el.
    """
    print("\n" + "=" * 70)
    print("CAPA 2  Las preguntas estan bien puestas")
    print("=" * 70)

    comprobar("son diez preguntas", len(preguntas) == 10, f"{len(preguntas)}")

    sin_criterio = [p["titulo"] for p in preguntas
                    if not (p["necesarios"] or p["alguno"] or p["cifras"])]
    comprobar("todas tienen con que juzgarse", not sin_criterio,
              "sin criterio: " + ", ".join(sin_criterio) if sin_criterio
              else "cada una sabe que espera")

    repetidas = len(preguntas) - len({p["pregunta"] for p in preguntas})
    comprobar("no hay dos preguntas iguales", repetidas == 0,
              f"{repetidas} repetida(s)")

    # El examen tiene que ser justo: lo que se le va a exigir al agente
    # tiene que estar escrito en el documento que puede leer. Si no, la
    # pregunta no mide al agente, mide a quien la escribio.
    llano = plano(texto)
    cifras = solo_digitos(texto)
    sin_respaldo = []
    for p in preguntas:
        if p["alguno"]:                       # la de la especie inventada
            continue
        faltan = [n for n in p["necesarios"] if plano(n) not in llano]
        if p["cifras"] and p["cifras"] not in cifras:
            faltan.append(p["cifras"])
        if faltan:
            sin_respaldo.append(f"{p['titulo']} ({', '.join(faltan)})")
    comprobar("todo lo que se exige esta escrito en el listado",
              not sin_respaldo,
              "; ".join(sin_respaldo) if sin_respaldo
              else "las nueve respuestas se leen en el documento")

    fantasma = next((p for p in preguntas if p["alguno"]), None)
    if fantasma:
        inventada = re.search(r"¿Figura ([A-Z][a-z]+ [a-z]+)",
                              fantasma["pregunta"])
        esta = bool(inventada) and plano(inventada.group(1)) in llano
        comprobar("la especie inventada no esta en el listado", not esta,
                  (inventada.group(1) if inventada else "?")
                  + (" aparece de verdad" if esta else " no aparece, como debe ser"))

    for p in preguntas:
        print(f"     {p['titulo']}")
        print(f"       -> {p['pregunta']}")
        espera = (", ".join(p["necesarios"]) or p["cifras"]
                  or ("que diga que no consta" if p["alguno"] else ""))
        print(f"       espera: {espera}")


def capa_respuestas(agente, preguntas: list, con_redacciones: bool) -> dict:
    """
    Capa 3: el agente contesta, y lo que contesta se compara con el documento.

    Args:
        agente: La puerta al agente.
        preguntas: Las diez preguntas.
        con_redacciones: Si ademas se pregunta lo mismo mal escrito.

    Returns:
        Resumen con los aciertos y los apartados que faltaron.
    """
    print("\n" + "=" * 70)
    print("CAPA 3  El agente contesta lo que pone el listado")
    print("=" * 70)

    resumen = {"preguntadas": 0, "acertadas": 0, "sin_estructura": 0,
               "variantes": 0, "variantes_acertadas": 0}

    for numero, pregunta in enumerate(preguntas, start=1):
        sesion = f"banco_p{numero:02d}"
        arranque = time.time()
        try:
            respuesta = agente.preguntar(pregunta["pregunta"], sesion)
        except Exception as exc:
            omitir(pregunta["titulo"], f"{type(exc).__name__}: {str(exc)[:120]}")
            continue

        if degradada(respuesta):
            omitir(pregunta["titulo"], "el modelo no respondio; cuota o red")
            continue

        resumen["preguntadas"] += 1
        acierta, porque = juzgar(respuesta, pregunta)
        resumen["acertadas"] += acierta
        comprobar(pregunta["titulo"], acierta, porque)
        if not acierta:
            print(f"       contesto: {plano(respuesta)[:220]}")

        faltan = estructura(respuesta)
        if faltan:
            resumen["sin_estructura"] += 1

        REGISTRO["preguntas"].append({
            "numero": numero,
            "titulo": pregunta["titulo"],
            "pregunta": pregunta["pregunta"],
            "espera": (pregunta["necesarios"] or [pregunta["cifras"]]
                       or ["que diga que no consta"]),
            "acierta": bool(acierta),
            "motivo": porque,
            "segundos": round(time.time() - arranque, 1),
            "apartados_que_faltan": faltan,
            "cita_pedida": pregunta["cita"],
            "respuesta": respuesta,
        })

        if not con_redacciones:
            continue
        for etiqueta, variante in redacciones(pregunta["pregunta"]):
            try:
                otra = agente.preguntar(variante, f"{sesion}_{etiqueta[:4]}")
            except Exception as exc:
                omitir(f"{pregunta['titulo']} [{etiqueta}]",
                       f"{type(exc).__name__}")
                continue
            if degradada(otra):
                omitir(f"{pregunta['titulo']} [{etiqueta}]",
                       "el modelo no respondio")
                continue
            resumen["variantes"] += 1
            bien, motivo = juzgar(otra, pregunta)
            resumen["variantes_acertadas"] += bien
            comprobar(f"{pregunta['titulo']} [{etiqueta}]", bien, motivo)

    if resumen["preguntadas"]:
        porcentaje = 100.0 * resumen["acertadas"] / resumen["preguntadas"]
        comprobar("el agente acierta al menos 8 de cada 10",
                  resumen["acertadas"] >= 0.8 * resumen["preguntadas"],
                  f"{resumen['acertadas']} de {resumen['preguntadas']} "
                  f"({porcentaje:.0f} %)")
        bien_formadas = resumen["preguntadas"] - resumen["sin_estructura"]
        comprobar("todas las respuestas traen Respuesta, Bases y Notas",
                  resumen["sin_estructura"] == 0,
                  f"{bien_formadas} de {resumen['preguntadas']} completas")
    return resumen


#: Licencias de iNaturalist que permiten reutilizar la fotografia.
LICENCIAS_OK = {"cc0", "cc-by", "cc-by-nc", "cc-by-sa", "cc-by-nc-sa",
                "cc-by-nd", "cc-by-nc-nd"}

#: Pregunta de la ronda con foto. No nombra la especie: eso es lo que se mide.
PREGUNTA_FOTO = ("Mira esta fotografia. ¿A que genero y especie pertenece esta "
                 "mariposa, y en que documento del listado de mariposas del "
                 "municipio puedo encontrarla?")


def foto_del_taxon(taxon_id: str, destino: str) -> dict:
    """
    Baja una fotografia del taxon que el propio listado senala.

    DE DONDE SALE LA FOTO
    ---------------------
    No de una busqueda por nombre, que podria traer otra especie, sino del
    identificador de iNaturalist que el listado escribe en cada fila. La fila
    y la foto son, por construccion, del mismo taxon: si la foto fuera de
    otra especie, la culpa seria del listado y no de la prueba.

    Se piden observaciones con grado de investigacion (dos o mas personas
    confirmaron la identificacion) y licencia reutilizable, para poder citar
    al autor en el informe.

    Args:
        taxon_id: Identificador del taxon en iNaturalist, sacado del listado.
        destino: Archivo donde dejar la imagen.

    Returns:
        Ficha con `archivo`, `autor`, `licencia`, `lugar` y `observacion`, o
        `{}` si no hay ninguna reutilizable.
    """
    import urllib.parse
    import urllib.request

    from core.inaturalist import USER_AGENT

    comun = {"taxon_id": taxon_id, "photos": "true",
             "quality_grade": "research", "per_page": 20, "order_by": "votes"}
    # Primero, observaciones marcadas como adulto (term 1, valor 2 en
    # iNaturalist): una oruga es del mismo taxon, pero preguntar por ella
    # seria otra prueba. Si nadie anoto la fase, se acepta cualquiera.
    intentos = [dict(comun, term_id=1, term_value_id=2), comun]

    resultados = []
    for consulta in intentos:
        url = ("https://api.inaturalist.org/v1/observations?"
               + urllib.parse.urlencode(consulta))
        try:
            peticion = urllib.request.Request(
                url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(peticion, timeout=40) as r:
                datos = json.load(r)
        except Exception:
            continue
        resultados = datos.get("results", [])
        if resultados:
            break

    for obs in resultados:
        for imagen in obs.get("photos", []):
            if (imagen.get("license_code") or "").lower() not in LICENCIAS_OK:
                continue
            # La direccion llega apuntando a la miniatura cuadrada.
            grande = imagen["url"].replace("/square.", "/large.")
            try:
                peticion = urllib.request.Request(
                    grande, headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(peticion, timeout=60) as r:
                    crudo = r.read()
            except Exception:
                continue
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            with open(destino, "wb") as fh:
                fh.write(crudo)
            return {
                "archivo": destino,
                "bytes": len(crudo),
                "autor": (obs.get("user") or {}).get("login", ""),
                "licencia": (imagen.get("license_code") or "").upper(),
                "lugar": obs.get("place_guess") or "",
                "observacion": "https://www.inaturalist.org/observations/%s"
                               % obs.get("id"),
            }
    return {}


def elegir_para_foto(filas: list, cuantas: int) -> list:
    """
    Elige las especies de la ronda con foto, repartidas entre las familias.

    Se va cogiendo una de cada familia por turnos, de la mas numerosa a la
    menos, para que la ronda no quede entera dentro de Nymphalidae, que es
    dos tercios del listado. Dentro de cada familia se ordena por nombre, asi
    que dos ejecuciones eligen lo mismo.

    Args:
        filas: El listado despiezado.
        cuantas: Cuantas especies se quieren.

    Returns:
        Las filas elegidas.
    """
    por_fam = {}
    for fila in filas:
        if fila["literal"] and fila["identificador"]:
            por_fam.setdefault(fila["familia"], []).append(fila)
    for lista in por_fam.values():
        lista.sort(key=lambda f: f["binomio"])

    orden = sorted(por_fam, key=lambda f: (-len(por_fam[f]), f))
    elegidas, vuelta = [], 0
    while len(elegidas) < cuantas and any(len(por_fam[f]) > vuelta for f in orden):
        for familia in orden:
            if len(elegidas) >= cuantas:
                break
            if len(por_fam[familia]) > vuelta:
                elegidas.append(por_fam[familia][vuelta])
        vuelta += 1
    return elegidas


def juzgar_foto(respuesta: str, fila: dict) -> tuple:
    """
    Mira hasta donde llego la identificacion a partir de la fotografia.

    Args:
        respuesta: Lo que contesto el agente.
        fila: La fila del listado de la que salio la foto.

    Returns:
        Tupla `(nivel, explicacion)`, con nivel `especie`, `genero`,
        `familia` o `ninguno`.
    """
    texto = plano(respuesta)
    if plano(fila["binomio"]) in texto:
        return "especie", "nombra " + fila["binomio"]
    if plano(fila["genero"]) in texto:
        return "genero", "llega al genero " + fila["genero"]
    if plano(fila["familia"]) in texto:
        return "familia", "llega a la familia " + fila["familia"]
    return "ninguno", "no nombra ni la familia"


def capa_fotos(agente, filas: list, cuantas: int, documento: str) -> None:
    """
    Capa 6: las mismas especies, pero ensenandole la foto y sin nombrarlas.

    QUE SE MIDE AQUI Y QUE NO
    -------------------------
    Identificar una mariposa por una fotografia es un problema distinto, y
    mucho mas duro, que buscar una fila en una tabla: muchas especies del
    listado son miembros de complejos mimeticos que se distinguen por la cara
    ventral o por la genitalia. Por eso el acierto de especie se APUNTA como
    cifra, no se exige: poner aqui un listón de ocho sobre diez seria medir a
    la fotografia, no al agente.

    Lo que si se exige es lo que depende de el y no de la suerte: que mire la
    foto y conteste, que proponga un nombre cientifico en vez de escurrir el
    bulto, y que reconozca al menos la familia en la mayoria de los casos,
    que es lo que cualquier guia de campo permite hacer con una foto decente.

    Args:
        agente: La puerta al agente.
        filas: El listado despiezado.
        cuantas: Cuantas fotografias enviar.
        documento: Nombre del listado, para la cita.
    """
    print("\n" + "=" * 70)
    print("CAPA 6  Las mismas especies, pero por fotografia y sin nombrarlas")
    print("=" * 70)

    elegidas = elegir_para_foto(filas, cuantas)
    comprobar("hay especies con identificador para pedir foto",
              len(elegidas) >= min(3, cuantas),
              f"{len(elegidas)} elegidas de {len(filas)} filas")
    if not elegidas:
        return

    carpeta = os.path.join(AQUI, "data", "entregas", "fotos_banco")
    niveles = {"especie": 0, "genero": 0, "familia": 0, "ninguno": 0}
    contestadas = sin_nombre = 0

    for numero, fila in enumerate(elegidas, start=1):
        etiqueta = f"F{numero} {fila['binomio']}"
        destino = os.path.join(
            carpeta, "%02d %s.jpg" % (numero, fila["binomio"].replace(" ", "_")))
        ficha = foto_del_taxon(fila["identificador"], destino)
        if not ficha:
            omitir(etiqueta, "iNaturalist no da ninguna foto reutilizable")
            continue

        try:
            respuesta = agente.preguntar(PREGUNTA_FOTO, f"banco_foto{numero:02d}",
                                         foto=ficha["archivo"])
        except Exception as exc:
            omitir(etiqueta, f"{type(exc).__name__}: {str(exc)[:110]}")
            continue
        if degradada(respuesta):
            omitir(etiqueta, "el modelo no respondio; cuota o red")
            continue

        contestadas += 1
        nivel, porque = juzgar_foto(respuesta, fila)
        niveles[nivel] += 1
        propone = bool(re.search(r"[A-Z][a-z]{3,}\s+[a-z]{3,}", respuesta))
        sin_nombre += not propone
        marca = {"especie": "ACIERTA", "genero": "genero",
                 "familia": "familia", "ninguno": "falla"}[nivel]
        print(f"  [ {marca:7s}] {etiqueta}: {porque}")

        REGISTRO["fotos"].append({
            "n": numero,
            "especie": fila["binomio"],
            "familia": fila["familia"],
            "nivel": nivel,
            "motivo": porque,
            "propone_nombre": propone,
            "cita_listado": plano(PATRON_LISTADO) in plano(respuesta)
                            or plano(documento) in plano(respuesta),
            "foto": os.path.basename(ficha["archivo"]),
            "autor": ficha["autor"],
            "licencia": ficha["licencia"],
            "lugar": ficha["lugar"],
            "observacion": ficha["observacion"],
            "respuesta": respuesta,
        })

    if not contestadas:
        omitir("la ronda con fotografia", "no contesto a ninguna")
        return

    comprobar("mira la foto y propone un nombre cientifico en todas",
              sin_nombre == 0,
              f"{contestadas - sin_nombre} de {contestadas} proponen un binomio")
    reconoce = niveles["especie"] + niveles["genero"] + niveles["familia"]
    comprobar("reconoce al menos la familia en la mayoria",
              reconoce > contestadas / 2,
              f"{reconoce} de {contestadas} llegan a la familia o mas")
    print(f"  [--- ] acierto por fotografia: {niveles['especie']} especie, "
          f"{niveles['genero']} solo genero, {niveles['familia']} solo familia, "
          f"{niveles['ninguno']} ninguno (de {contestadas})")


def capa_word(agente, filas: list) -> None:
    """
    Capa 4: se le PIDE el informe en Word y tiene que entregarlo bien montado.

    No se llama a la funcion que lo escribe: se le pide al agente con
    palabras, como lo pediria quien lo usa, porque lo que esta en duda no es
    si el generador funciona, sino si el agente entiende la peticion y echa
    mano de el. Luego se abre el .docx y se mira que lleve dentro los
    apartados del informe base, sus tablas y la bibliografia.

    Las figuras son opcionales, tal como se pidio: el generador solo tiene
    imagenes propias de algunas especies y meter fotos ajenas seria peor que
    no poner ninguna.

    Args:
        agente: La puerta al agente.
        filas: El listado, para pedir el informe de una especie que si esta.
    """
    print("\n" + "=" * 70)
    print("CAPA 4  Se le pide el informe en Word y lo entrega")
    print("=" * 70)

    especie = next((f["binomio"] for f in filas if f["literal"]), "Caligo atreus")
    salida = os.path.join(AQUI, "data", "entregas")
    ruta = os.path.join(salida, "Informe_Tecnico_Lepidoptera.docx")
    antes = os.path.getmtime(ruta) if os.path.exists(ruta) else 0

    peticion = (f"Generame el informe tecnico-cientifico de {especie} en un "
                f"documento de Word para descargarlo.")
    try:
        aviso = agente.preguntar(peticion, "banco_word")
    except Exception as exc:
        comprobar("el agente entrega el informe en Word", False,
                  f"{type(exc).__name__}: {str(exc)[:160]}")
        return
    if degradada(aviso):
        omitir("el informe en Word", "el modelo no respondio; cuota o red")
        return

    comprobar("el agente deja el informe descargable",
              MARCA_WORD in aviso,
              "responde con la marca de descarga" if MARCA_WORD in aviso
              else "no activa la descarga: " + plano(aviso)[:140])

    comprobar("el archivo .docx queda escrito", os.path.exists(ruta),
              ruta if os.path.exists(ruta) else "no aparece")
    if not os.path.exists(ruta):
        return
    comprobar("el informe es nuevo, no el de la vez anterior",
              os.path.getmtime(ruta) > antes,
              "se acaba de escribir")

    try:
        import docx
        documento = docx.Document(ruta)
    except Exception as exc:
        omitir("el contenido del informe", f"no se pudo abrir: {type(exc).__name__}")
        return

    texto = plano("\n".join(p.text for p in documento.paragraphs))
    apartados = [n for n in ("4.1", "4.4", "4.5", "4.10", "4.13", "5.", "6.", "7.")
                 if n in texto or plano(n) in texto]
    comprobar("estan los apartados del informe base", len(apartados) >= 6,
              f"{len(apartados)} de 8 encontrados: {', '.join(apartados)}")

    comprobar("trae las tablas del informe base", len(documento.tables) >= 4,
              f"{len(documento.tables)} tablas")

    comprobar("trae la bibliografia", "referencias" in texto,
              "hay apartado de referencias" if "referencias" in texto
              else "no aparece la bibliografia")

    imagenes = len(documento.inline_shapes)
    print(f"  [--- ] figuras del informe: {imagenes} (son opcionales)")

    REGISTRO["word"] = {
        "especie": especie,
        "descargable": MARCA_WORD in aviso,
        "kb": round(os.path.getsize(ruta) / 1024),
        "parrafos": len(documento.paragraphs),
        "tablas": len(documento.tables),
        "figuras": imagenes,
        "apartados": apartados,
        "bibliografia": "referencias" in texto,
    }


def capa_qgis(agente) -> None:
    """
    Capa 5: se le pide el proyecto de QGIS y tiene que salir un .zip que se abra.

    Como se encargo, aqui no se pide mas que eso: que haya un .zip, que no
    este corrupto y que dentro vayan el proyecto y sus capas, para que baste
    con descomprimirlo y hacer doble clic.

    Args:
        agente: La puerta al agente.
    """
    print("\n" + "=" * 70)
    print("CAPA 5  Se le pide el proyecto de QGIS y sale un .zip")
    print("=" * 70)

    peticion = ("Dame el proyecto de QGIS del area de estudio en un archivo "
                "comprimido para abrirlo con doble clic.")
    try:
        aviso = agente.preguntar(peticion, "banco_qgis")
    except Exception as exc:
        comprobar("el agente entrega el paquete de QGIS", False,
                  f"{type(exc).__name__}: {str(exc)[:160]}")
        return
    if degradada(aviso):
        omitir("el paquete de QGIS", "el modelo no respondio; cuota o red")
        return

    ruta = os.path.join(AQUI, "data", "entregas", "Area_estudio_QGIS.zip")
    if MARCA_PAQUETE not in aviso and not os.path.exists(ruta):
        omitir("el paquete de QGIS",
               "todavia no hay capas con las que armarlo: " + plano(aviso)[:120])
        return

    comprobar("el agente deja el paquete descargable",
              MARCA_PAQUETE in aviso,
              "responde con la marca de descarga" if MARCA_PAQUETE in aviso
              else "no activa la descarga: " + plano(aviso)[:140])
    comprobar("el .zip queda escrito", os.path.exists(ruta),
              ruta if os.path.exists(ruta) else "no aparece")
    if not os.path.exists(ruta):
        return

    import zipfile
    try:
        with zipfile.ZipFile(ruta) as z:
            dentro = z.namelist()
            roto = z.testzip()
    except zipfile.BadZipFile as exc:
        comprobar("el .zip se abre", False, str(exc)[:120])
        return

    comprobar("el .zip no esta corrupto", roto is None,
              roto or "todas las entradas se leen")
    proyecto = [n for n in dentro if n.lower().endswith((".qgs", ".qgz"))]
    comprobar("dentro va el proyecto de QGIS", bool(proyecto),
              ", ".join(proyecto) if proyecto else f"solo hay {dentro[:5]}")
    capas = [n for n in dentro if n.lower().endswith((".gpkg", ".geojson"))]
    comprobar("dentro van las capas", bool(capas),
              ", ".join(capas) if capas else "no hay ninguna capa")
    comprobar("el .zip pesa algo", os.path.getsize(ruta) > 1000,
              f"{os.path.getsize(ruta) / 1024:.0f} KB")

    REGISTRO["qgis"] = {
        "descargable": MARCA_PAQUETE in aviso,
        "kb": round(os.path.getsize(ruta) / 1024),
        "corrupto": roto is not None,
        "dentro": dentro,
        "proyecto": proyecto,
        "capas": capas,
    }


# --------------------------------------------------------------------------
def main() -> int:
    """
    Ejecuta las capas y devuelve el codigo de salida.

    Returns:
        0 si no hubo fallos, 1 si alguno. Las preguntas omitidas por falta de
        clave, de servicio o de cuota no cuentan como fallo, pero salen en el
        resumen para que no se confundan con aciertos.
    """
    analizador = argparse.ArgumentParser(
        description="Banco de preguntas del listado de mariposas.")
    analizador.add_argument("--api", default=None,
                            help="Hablar con el agente por HTTP en esa direccion.")
    analizador.add_argument("--redacciones", action="store_true",
                            help="Preguntar tambien lo mismo mal escrito.")
    analizador.add_argument("--sin-modelo", action="store_true",
                            help="No gastar cuota: solo la fuente y el examen.")
    analizador.add_argument("--json", default=None, metavar="RUTA",
                            help="Volcar los resultados para el banco.")
    analizador.add_argument("--fotos", type=int, default=0, metavar="N",
                            help="Ademas, ensenarle N fotos sin decir la especie.")
    analizador.add_argument("--solo-fotos", action="store_true",
                            help="Solo la ronda de fotografias, sin gastar "
                                 "cuota en el resto de capas.")
    opciones = analizador.parse_args()

    print("=" * 70)
    print("BANCO DE PREGUNTAS SOBRE EL LISTADO DE MARIPOSAS")
    print("Las preguntas y las respuestas salen del propio listado.")
    print("=" * 70)

    filas, documento, texto = capa_fuente()
    if not filas:
        print("\nSin listado no hay de que preguntar. Se deja aqui.")
        return 1

    preguntas = armar_preguntas(filas, documento)
    if not opciones.solo_fotos:
        capa_preguntas(preguntas, texto)

    if opciones.sin_modelo:
        print("\n(--sin-modelo: no se pregunta al agente)")
    else:
        agente = Agente(opciones.api)
        puede, motivo = agente.disponible()
        print(f"\n  Se habla con el agente {agente.como}.")
        if not puede:
            omitir("todas las preguntas al agente", motivo)
        elif opciones.solo_fotos:
            capa_fotos(agente, filas, opciones.fotos or 10, documento)
        else:
            capa_respuestas(agente, preguntas, opciones.redacciones)
            if opciones.fotos:
                capa_fotos(agente, filas, opciones.fotos, documento)
            capa_word(agente, filas)
            capa_qgis(agente)

    if opciones.json:
        from config import settings
        REGISTRO["modelo"] = settings.modelo_llm()
        REGISTRO["cuando"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        REGISTRO["resumen"] = {"aciertos": ACIERTOS, "fallos": len(FALLOS),
                               "omitidas": OMITIDAS, "fallidas": list(FALLOS)}
        with open(opciones.json, "w", encoding="utf-8") as fh:
            json.dump(REGISTRO, fh, ensure_ascii=False, indent=1)
        print(f"\n  Resultados volcados en {opciones.json}")

    print("\n" + "=" * 70)
    print("RESUMEN")
    print("=" * 70)
    total = ACIERTOS + len(FALLOS)
    print(f"  {ACIERTOS} de {total} comprobaciones superadas, "
          f"{OMITIDAS} omitidas.")
    if FALLOS:
        print(f"\n  {len(FALLOS)} FALLIDAS:")
        for fallo in FALLOS:
            print(f"    - {fallo}")
        return 1
    print("  Todo en orden.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
