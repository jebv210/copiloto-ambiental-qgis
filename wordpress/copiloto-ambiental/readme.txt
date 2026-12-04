=== Copiloto Ambiental ===
Contributors: jebv210
Tags: chat, asistente, biodiversidad, lepidoptera, qgis
Requires at least: 6.0
Tested up to: 6.7
Requires PHP: 7.4
Stable tag: 2.0.0
License: GPLv2 or later
License URI: https://www.gnu.org/licenses/gpl-2.0.html

Pone el chat del Copiloto Ambiental en cualquier pagina del sitio. Las respuestas salen de los documentos del proyecto y citan el archivo del que proceden.

== Description ==

Este plugin es la cara publica de un agente que responde sobre mariposas
(Lepidoptera) del area de estudio a partir de los documentos cargados en el
corpus del proyecto. El agente corre aparte, en su propio servidor; el plugin
solo lleva y trae.

Como viaja una pregunta:

1. El visitante escribe en la pagina y el navegador llama a WordPress.
2. WordPress comprueba el testigo, aplica los frenos de uso y reenvia la
   pregunta al agente con la clave compartida.
3. La respuesta vuelve por el mismo camino.

La direccion del agente y la clave no llegan nunca al navegador. De todos los
endpoints que tiene la API, el plugin solo sabe llamar a dos: el chat y el
estado; ninguno de los demas (entre ellos el que reindexa el corpus entero) es
alcanzable desde la web.

El chat no guarda las preguntas en la base de datos del sitio. Lo unico que se
guarda del visitante es una galleta con un identificador aleatorio de
conversacion, para que el agente recuerde el hilo, y un contador por direccion
IP para los frenos.

== Installation ==

1. Subir el plugin desde Plugins > Anadir nuevo > Subir plugin, o descomprimir
   la carpeta en wp-content/plugins.
2. Activarlo.
3. Ir a Ajustes > Copiloto Ambiental y poner la direccion de la API y la clave
   compartida (la misma que CLAVE_API en el .env del agente).
4. Pulsar "Probar ahora" para confirmar que responde y acepta la clave.
5. Pegar el atajo [copiloto_ambiental] en la pagina donde deba salir el chat.

== Frequently Asked Questions ==

= Que atributos acepta el atajo? =

titulo, bienvenida y alto. Por ejemplo:
[copiloto_ambiental titulo="Consulta el catalogo" alto="520px"]

= Por que hay un tope de preguntas al dia? =

Porque el modelo tiene cuota diaria. Pasado ese numero las respuestas dejan de
consultar la bibliografia, y es mejor decir que hoy no hay mas consultas que
contestar sin respaldo.

= Se pueden subir fotografias de mariposas? =

No por la web. El reconocimiento de imagenes solo esta en la aplicacion
interna del proyecto.

= El sitio esta detras de Cloudflare o de un proxy =

Entonces todas las visitas comparten la misma direccion IP a ojos de
WordPress y el freno por visitante no distingue a nadie. Para que lo haga, en
wp-config.php:

define('COPILOTO_CONFIAR_EN_PROXY', true);

No se activa por su cuenta porque esa cabecera la puede escribir cualquiera:
darla por buena sin que el sitio lo declare convertiria el freno en un adorno.

== Changelog ==

= 2.0.0 =
* Pagina de ajustes propia: la direccion y la clave ya no se escriben en
  wp-config.php.
* Prueba de conexion que distingue "no responde" de "rechaza la clave".
* Freno doble: por visitante y hora, y por sitio y dia, para proteger la cuota
  del modelo.
* Testigo pedido al cargar la pagina, para que el chat siga funcionando con
  cache de pagina activa.
* Respuesta partida en Respuesta, Bases y Notas, con las citas plegadas.
* Hilo guardado en el navegador y atado al identificador de conversacion.
* Las marcas internas de descarga se sustituyen por una frase en vez de
  ensenarse tal cual.
* Las respuestas de respaldo se marcan en pantalla.

= 1.0.0 =
* Primera version: atajo y llamada al chat.
