# Publicar el agente en un WordPress propio

WordPress no puede alojar el agente: WordPress es PHP y el agente son cuatro
contenedores con Python, un índice vectorial y 11.688 fichas. Lo que se hace es
dejar el agente corriendo en un servidor y que WordPress **hable con él**.

```
  Visitante  ──▶  WordPress (PHP)  ──▶  API del agente  ──▶  Qdrant + Gemini
               el plugin de esta      en un VPS, detrás
               carpeta, mismo         de HTTPS y de una
               origen, sin CORS       clave compartida
```

El navegador del visitante **nunca** habla con el agente. Si lo hiciera, la
dirección de la API quedaría escrita en el HTML y con ella la puerta a
`/corpus/sincronizar`, que lanza una reindexación completa.

---

## Dónde queda cada pieza

Ni Qdrant ni n8n entran en WordPress, y el plugin **no sabe que existen**. Se
quedan donde están hoy: en el `docker compose` del VPS, escuchando solo en
`127.0.0.1`. La única pieza que sale a internet es la API.

```
   internet                         VPS, red interna de compose
  ----------                       -----------------------------

  WordPress  ──HTTPS──▶  API (8000)  ──▶  Qdrant (6333)   vectores del acervo
   el plugin              FastAPI      │                   y memoria del chat
                                       └──▶  Gemini        redacta y vectoriza
                                       ▲
                          n8n (5678) ──┘   reloj: sincroniza el acervo
                                           de madrugada, nadie lo llama
                                           desde fuera
```

**Qdrant.** El plugin nunca le habla. Cuando un visitante pregunta, el plugin
llama a `/agente/chat` con `guardar_memoria: true`, y es la propia API la que
busca los fragmentos del acervo en Qdrant y escribe el intercambio en la
memoria. Por eso al plugin le basta **una sola dirección**.

**n8n.** Los dos flujos de `n8n/flujos/` siguen haciendo lo mismo que antes,
sin enterarse de que hay un WordPress delante:

- `01-sincronizar-corpus.json` es un reloj. A las 2:00 llama a
  `/corpus/sincronizar`, espera, consulta `/corpus/sincronizacion` hasta que
  termina y resume con `/corpus/estado`. Mantiene el índice al día mientras
  nadie mira. Su webhook `/sincronizar-ahora` sirve para dispararlo a mano.
- `03-chat-agente.json` es una **segunda puerta al chat**: webhook
  `/copiloto-chat`, llamada a `/agente/chat` con `guardar_memoria: false`, y
  después él mismo escribe en Qdrant con `/agente/memoria`. Hace lo mismo que
  la llamada directa; la diferencia es que ahí el paso de memoria se ve
  dibujado en el flujo.

El plugin usa la puerta directa, no la de n8n: un salto menos, y n8n puede
seguir cerrado a internet. Si algún día quisieras pasar por n8n, no basta con
cambiar la dirección en los ajustes: el plugin concatena `/agente/chat` a lo
que pongas, y el webhook de n8n es `/webhook/copiloto-chat`.

---

## Lo que hace falta antes de empezar

- Un **VPS** con Docker. Qdrant y la API piden **4 GB de RAM**; con 2 GB el
  índice no arranca. Entre 5 y 12 USD al mes en cualquier proveedor.
- Un **subdominio** apuntando al VPS, por ejemplo `agente.tudominio.com`.
- WordPress **autoalojado**, con acceso a `wp-config.php` y a los plugins.
- Una **clave del modelo de pago**. La capa gratuita de Gemini son 20
  peticiones al día: un chat público la agota con el tercer visitante.

---

## Publicar sin VPS: el agente desde tu propio equipo

Si todavia no hay servidor, el agente puede salir a internet desde el equipo
donde corre, con un tunel. **Es una solucion para ensenar el sistema y para
trabajar, no un despliegue.** Conviene saber por que antes de montarlo:

- La direccion publica **cambia cada vez que el tunel arranca**, asi que hay
  que volver a ponerla en los ajustes del plugin.
- Mientras el equipo este apagado, suspendido o sin Docker, el chat del sitio
  no responde.
- La capa gratuita de Gemini son veinte peticiones al dia. Con un sitio
  publico, eso es un visitante curioso.

Se levanta sin tocar `docker-compose.yml`, con un archivo que se suma a el:

```bash
docker compose -f docker-compose.yml -f wordpress/docker-compose.publicar.yml up -d api portero tunel
```

Eso arranca dos servicios mas:

| Servicio | Qué hace |
|---|---|
| `portero` | Caddy. Solo deja pasar `/`, `/agente/chat` y `/corpus/estado`; lo demás responde 404 sin llegar a la API. |
| `tunel` | cloudflared. Da una dirección `https` pública al portero, sin abrir puertos del router ni contratar nada. |

La direccion publica aparece en el registro del tunel:

```bash
docker logs copiloto-tunel 2>&1 | grep trycloudflare
```

`api` se vuelve a crear en ese mismo comando porque necesita leer `CLAVE_API`
del `.env`, que es lo que hace que la API deje de estar abierta. Para ver la
clave que hay que copiar en los ajustes del plugin:

```bash
grep CLAVE_API .env
```

Comprobacion desde fuera, antes de tocar WordPress (sustituye la direccion):

```bash
curl -s -o /dev/null -w "%{http_code}
" https://XXXX.trycloudflare.com/                    # 200
curl -s -o /dev/null -w "%{http_code}
" https://XXXX.trycloudflare.com/corpus/sincronizar  # 404
curl -s -o /dev/null -w "%{http_code}
" https://XXXX.trycloudflare.com/corpus/estado       # 401 sin clave
```

Si el primero no da 200 o el segundo no da 404, no sigas: el portero no esta
filtrando y estarias publicando la API entera.

Para apagarlo y dejar el equipo como estaba:

```bash
docker compose -f docker-compose.yml -f wordpress/docker-compose.publicar.yml down portero tunel
```

---

## 1. Levantar el agente en el VPS

```bash
git clone <tu repositorio> copiloto
cd copiloto
cp .env.example .env     # y poner dentro GEMINI_API_KEY
docker compose up -d
```

**Cierra los puertos que no deben salir a internet.** En `docker-compose.yml`,
deja que Qdrant, n8n y Streamlit escuchen solo en la propia máquina:

```yaml
    ports:
      - "127.0.0.1:6333:6333"    # qdrant
      - "127.0.0.1:5678:5678"    # n8n
      - "127.0.0.1:8501:8501"    # streamlit
      - "127.0.0.1:8000:8000"    # api
```

Para entrar a la interfaz de administración desde tu equipo, un túnel por SSH:

```bash
ssh -L 8501:127.0.0.1:8501 -L 5678:127.0.0.1:5678 usuario@tu-vps
```

y abres `http://localhost:8501` como siempre. La pestaña de ajustes y la de
sincronización **no se publican nunca**.

## 2. Poner la clave compartida

En el `.env` del VPS:

```
CLAVE_API=una-cadena-larga-que-nadie-adivine
```

Sin esa variable la API funciona como siempre, sin pedir nada: es justo lo que
permite seguir trabajando en local sin cambiar nada. Con ella, toda petición
debe traer la cabecera `X-Clave-Copiloto`, salvo la raíz `/`, que se deja
abierta para que un vigilante externo pueda comprobar si el servicio vive.

## 3. HTTPS y, de paso, una segunda puerta

Con Caddy, que saca el certificado solo. `/etc/caddy/Caddyfile`:

```
agente.tudominio.com {
    @abiertas path / /agente/chat /corpus/estado
    handle @abiertas {
        reverse_proxy 127.0.0.1:8000
    }
    handle {
        respond "No disponible" 404
    }
}
```

Son **las tres únicas rutas que el plugin usa**, y conviene saber para qué es
cada una, porque dejar fuera cualquiera de ellas rompe algo:

| Ruta | Quién la llama | Si falta |
|---|---|---|
| `/` | La prueba de conexión de los ajustes | «El servidor contesta HTTP 404 en la raíz» |
| `/agente/chat` | Cada pregunta del visitante | El chat no responde nunca |
| `/corpus/estado` | La misma prueba de conexión | «La API respondió 404» al pulsar *Probar ahora* |

Así, aunque alguien averiguara la clave, desde fuera solo existen esas tres.
Las demás —`/corpus/sincronizar` la primera— ni siquiera llegan a la API.

## 4. Instalar el plugin

Sube `copiloto-ambiental.zip` en **Plugins → Añadir nuevo → Subir plugin** y
actívalo. Después, en **Ajustes → Copiloto Ambiental**:

| Campo | Qué poner |
|---|---|
| Dirección de la API | `https://agente.tudominio.com`, sin barra final y sin ruta |
| Clave compartida | el mismo valor de `CLAVE_API` en el `.env` del VPS |
| Preguntas por visitante y hora | 10 |
| Preguntas del sitio por día | 20 con la capa gratuita; más alto solo con clave de pago |
| Espera máxima | 45 o 60 segundos |
| Título y bienvenida | lo que vea el visitante encima del chat |
| Mostrar las bases citadas | encendido: es lo que separa una respuesta citada de una afirmación suelta |

Ni la dirección ni la clave se escriben en `wp-config.php` ni en ningún
archivo del plugin: viven en la base de datos del sitio y se cambian desde esa
pantalla. La clave no se vuelve a pintar en el formulario; dejarla en blanco
conserva la que hay y escribir `borrar` la deja vacía.

Antes de publicar nada, pulsa **Probar ahora**. Distingue tres situaciones que
de otro modo se confunden:

- *El servidor no responde* → el VPS, el DNS o el proxy.
- *El agente rechazó la clave compartida* → el valor del campo.
- *Conectado. N fichas indexadas* → listo.

Si el sitio está detrás de Cloudflare o de otro proxy, todas las visitas
comparten una sola dirección IP a ojos de WordPress y el freno por visitante
deja de distinguir a nadie. Para que lo haga, en `wp-config.php`:

```php
define('COPILOTO_CONFIAR_EN_PROXY', true);
```

No se activa solo porque esa cabecera la puede escribir cualquiera: darla por
buena sin que el sitio lo declare convertiría el freno en un adorno.

## 5. Poner el chat en una página

Escribe el atajo donde quieras que salga:

```
[copiloto_ambiental]
```

Admite tres atributos, y los tres son opcionales:

```
[copiloto_ambiental titulo="Consulta sobre mariposas de San Carlos" alto="520px" bienvenida="Pregunta por una especie o por su planta hospedera."]
```

Mientras falte la configuración, el atajo **no pinta nada** para el visitante;
a quien administra el sitio le sale el motivo, que es quien puede arreglarlo.

---

## Lo que ya se probó, y cómo

El plugin se montó en un WordPress 6.7 real (Docker) contra un agente
simulado, y se comprobó:

- La página pinta el chat, carga su hoja de estilos y su guion, y **no deja ni
  la dirección del agente ni la clave en el HTML**.
- Una pregunta completa va del navegador a WordPress y de WordPress al agente,
  con tildes y eñes intactas, y vuelve partida en Respuesta, Bases y Notas.
- Sin testigo válido el chat responde 403; con la pregunta vacía, 400; con más
  de mil caracteres, 400.
- Los dos frenos cortan donde deben: al tercer intento con el tope diario en 2,
  y al segundo con el tope por hora en 1.
- `Probar ahora` acierta las tres situaciones de arriba, incluida la clave mal
  puesta y una dirección que responde pero no es el agente.
- El formulario de ajustes guarda sin perder la clave al dejarla en blanco, y
  no deja ni un aviso de PHP en el registro.
- Funciona igual con tema de bloques (Twenty Twenty-Five) y con tema clásico
  (Twenty Twenty-One), y en pantalla de teléfono.

Esa prueba destapó un fallo que no se ve leyendo el código: con un tema de
bloques, el contenido de la página se compone **antes** de `wp_head`, así que
el atajo corría antes de que los recursos estuvieran registrados y el guion se
quedaba sin su configuración. Por eso se registran en `init`.

---

## Lo que conviene vigilar

**La cuota.** El plugin frena a diez preguntas por visitante y hora, pero el
techo real lo pone el plan del modelo. Si el chat va a estar abierto al
público, pon clave de pago o deja el atajo en una página privada.

**La sincronización.** El cron de n8n sigue funcionando dentro del VPS, así que
el corpus se actualiza solo. Lo que no se puede hacer desde la web es forzar
una sincronización: esa ruta no está publicada, y es a propósito.

**La credencial de Drive.** Caduca, y cuando caduca el agente sigue
respondiendo con lo que ya tiene indexado pero deja de ver documentos nuevos.
Conviene mirar `GET /` del VPS de vez en cuando, o montar un aviso en n8n.

**Las respuestas tardan.** Entre 3 y 35 segundos según le toque reintentar al
modelo. El plugin espera hasta 60 y mientras tanto escribe «Consultando los
documentos…», para que no parezca que se ha colgado.
