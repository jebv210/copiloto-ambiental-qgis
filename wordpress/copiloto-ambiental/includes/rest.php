<?php
/**
 * Rutas que el chat de la pagina llama.
 *
 * Son tres: una da un testigo nuevo, otra atiende la pregunta y la tercera
 * cuenta como esta el agente y solo la puede usar quien administra el sitio.
 */

if (!defined('ABSPATH')) {
    exit;
}


/**
 * Devuelve el identificador de conversacion de este visitante.
 *
 * La API exige un identificador sin espacios ni simbolos: letras, numeros,
 * guion y guion bajo, de 3 a 120 caracteres. Por eso se genera en hexadecimal
 * y no con un titulo, que es justo el error que la propia API documenta.
 *
 * @param bool $renovar Si se fuerza una conversacion nueva.
 *
 * @return string Identificador valido.
 */
function copiloto_sesion($renovar = false) {
    $galleta = 'copiloto_sesion';
    if (!$renovar
        && !empty($_COOKIE[$galleta])
        && preg_match('/^[A-Za-z0-9_-]{3,120}$/', $_COOKIE[$galleta])) {
        return $_COOKIE[$galleta];
    }

    $nueva = 'web_' . bin2hex(random_bytes(8));
    // Sin HttpOnly a proposito: el guion de la pagina la lee para saber a que
    // conversacion pertenece el hilo que guarda en el navegador.
    setcookie($galleta, $nueva, [
        'expires'  => time() + 30 * DAY_IN_SECONDS,
        'path'     => COOKIEPATH ? COOKIEPATH : '/',
        'domain'   => COOKIE_DOMAIN,
        'secure'   => is_ssl(),
        'samesite' => 'Lax',
    ]);
    $_COOKIE[$galleta] = $nueva;
    return $nueva;
}


/**
 * Direccion del visitante, para el freno por persona.
 *
 * Detras de un proxy o de una CDN, REMOTE_ADDR es el proxy y no el visitante.
 * Se mira la cabecera reenviada SOLO si el sitio declara que confia en ella,
 * porque es una cabecera que cualquiera puede escribir: dar por buena sin mas
 * convierte el freno en un adorno.
 *
 * @return string Direccion, o una etiqueta si no se puede saber.
 */
function copiloto_quien_pregunta() {
    if (defined('COPILOTO_CONFIAR_EN_PROXY') && COPILOTO_CONFIAR_EN_PROXY
        && !empty($_SERVER['HTTP_X_FORWARDED_FOR'])) {
        $cadena = explode(',', wp_unslash($_SERVER['HTTP_X_FORWARDED_FOR']));
        $primera = trim($cadena[0]);
        if (filter_var($primera, FILTER_VALIDATE_IP)) {
            return $primera;
        }
    }
    return isset($_SERVER['REMOTE_ADDR'])
        ? sanitize_text_field(wp_unslash($_SERVER['REMOTE_ADDR']))
        : 'desconocido';
}


/**
 * Comprueba los dos frenos: el del visitante y el del sitio entero.
 *
 * El primero evita que una sola persona agote la cuota. El segundo protege la
 * cuota diaria del modelo, que en la capa gratuita son veinte peticiones: sin
 * el, el sitio se queda mudo el resto del dia y nadie sabe por que.
 *
 * @return true|WP_Error True si puede preguntar; el motivo si no.
 */
function copiloto_frenos() {
    $por_hora = (int) copiloto_ajuste('limite_hora');
    $por_dia  = (int) copiloto_ajuste('limite_dia');

    if ($por_hora > 0) {
        $clave = 'copiloto_freno_' . md5(copiloto_quien_pregunta());
        $vistas = (int) get_transient($clave);
        if ($vistas >= $por_hora) {
            return new WP_Error(
                'copiloto_demasiadas',
                __('Has hecho varias preguntas seguidas. Prueba de nuevo dentro de un rato.', 'copiloto-ambiental'),
                ['status' => 429]
            );
        }
        set_transient($clave, $vistas + 1, HOUR_IN_SECONDS);
    }

    if ($por_dia > 0) {
        $hoy = 'copiloto_dia_' . gmdate('Ymd');
        $usadas = (int) get_transient($hoy);
        if ($usadas >= $por_dia) {
            return new WP_Error(
                'copiloto_cuota',
                __('El asistente ha alcanzado su límite de consultas de hoy. Vuelve mañana.', 'copiloto-ambiental'),
                ['status' => 429]
            );
        }
        set_transient($hoy, $usadas + 1, DAY_IN_SECONDS);
    }

    return true;
}


/**
 * Registra las rutas del plugin.
 */
function copiloto_registrar_rutas() {
    // UN TESTIGO QUE SE PIDE APARTE, Y POR QUE
    // ----------------------------------------
    // El testigo de WordPress caduca y, si la pagina esta en cache, el que
    // viene escrito en el HTML puede llevar horas muerto: el chat fallaria
    // para todo el mundo sin que nada lo explique. Pidiendolo al cargar, el
    // testigo siempre es fresco aunque la pagina venga de la cache.
    register_rest_route('copiloto/v1', '/testigo', [
        'methods'             => 'GET',
        'permission_callback' => '__return_true',
        'callback'            => function () {
            return rest_ensure_response([
                'testigo' => wp_create_nonce('wp_rest'),
                'sesion'  => copiloto_sesion(),
            ]);
        },
    ]);

    register_rest_route('copiloto/v1', '/chat', [
        'methods'             => 'POST',
        'permission_callback' => '__return_true',
        'callback'            => 'copiloto_atender',
        'args'                => [
            'pregunta' => [
                'required'          => true,
                'type'              => 'string',
                'sanitize_callback' => 'sanitize_textarea_field',
            ],
        ],
    ]);

    // EMPEZAR DE CERO NO DEBE COSTAR UNA PREGUNTA
    // -------------------------------------------
    // Renovar la conversacion con una llamada al chat gastaria cuota del
    // modelo y una de las preguntas del freno, por no hacer nada. Aqui solo
    // se cambia la galleta y se devuelve el identificador nuevo.
    register_rest_route('copiloto/v1', '/nueva', [
        'methods'             => 'POST',
        'permission_callback' => '__return_true',
        'callback'            => function ($peticion) {
            $testigo = $peticion->get_header('X-WP-Nonce');
            if (!$testigo || !wp_verify_nonce($testigo, 'wp_rest')) {
                return new WP_Error(
                    'copiloto_testigo',
                    __('La página lleva demasiado tiempo abierta. Recárgala y vuelve a preguntar.', 'copiloto-ambiental'),
                    ['status' => 403]
                );
            }
            return rest_ensure_response(['sesion' => copiloto_sesion(true)]);
        },
    ]);

    register_rest_route('copiloto/v1', '/estado', [
        'methods'             => 'GET',
        'permission_callback' => function () {
            return current_user_can('manage_options');
        },
        'callback'            => function () {
            return rest_ensure_response(copiloto_estado());
        },
    ]);
}
add_action('rest_api_init', 'copiloto_registrar_rutas');


/**
 * Atiende una pregunta del chat.
 *
 * @param WP_REST_Request $peticion Peticion con la pregunta del visitante.
 *
 * @return WP_REST_Response|WP_Error Respuesta del agente o el motivo del fallo.
 */
function copiloto_atender($peticion) {
    $testigo = $peticion->get_header('X-WP-Nonce');
    if (!$testigo || !wp_verify_nonce($testigo, 'wp_rest')) {
        return new WP_Error(
            'copiloto_testigo',
            __('La página lleva demasiado tiempo abierta. Recárgala y vuelve a preguntar.', 'copiloto-ambiental'),
            ['status' => 403]
        );
    }

    $pregunta = trim($peticion->get_param('pregunta'));
    if ($pregunta === '') {
        return new WP_Error('copiloto_vacia', __('No hay pregunta que enviar.', 'copiloto-ambiental'), ['status' => 400]);
    }
    if (mb_strlen($pregunta) > 1000) {
        return new WP_Error(
            'copiloto_larga',
            __('La pregunta es demasiado larga. Resúmela en menos de mil caracteres.', 'copiloto-ambiental'),
            ['status' => 400]
        );
    }

    $freno = copiloto_frenos();
    if (is_wp_error($freno)) {
        return $freno;
    }

    $sesion = copiloto_sesion();
    $datos  = copiloto_preguntar($pregunta, $sesion);
    if (is_wp_error($datos)) {
        return $datos;
    }

    $respuesta = isset($datos['respuesta']) ? (string) $datos['respuesta'] : '';

    return rest_ensure_response([
        'respuesta' => copiloto_limpiar_respuesta($respuesta),
        'degradada' => copiloto_es_degradada($respuesta),
        'sesion'    => $sesion,
    ]);
}


/**
 * Quita de la respuesta lo que solo tiene sentido dentro de la interfaz interna.
 *
 * El agente marca con etiquetas entre corchetes dobles los sitios donde la
 * aplicacion de escritorio pinta un boton de descarga. En la web no hay tal
 * boton, asi que la etiqueta se sustituye por una frase; dejarla tal cual
 * ensenaria al visitante una marca interna sin ningun sentido.
 *
 * @param string $texto Respuesta tal como llega del agente.
 *
 * @return string Respuesta lista para mostrar.
 */
function copiloto_limpiar_respuesta($texto) {
    $marcas = [
        '[[DESCARGAR_PAQUETE_QGIS]]'   => __('(El paquete cartográfico se descarga desde la aplicación interna del proyecto.)', 'copiloto-ambiental'),
        '[[DESCARGAR_SCRIPT_QGIS]]'    => __('(El procedimiento de QGIS se descarga desde la aplicación interna del proyecto.)', 'copiloto-ambiental'),
        '[[DESCARGAR_DOCUMENTO_WORD]]' => __('(El informe en Word se descarga desde la aplicación interna del proyecto.)', 'copiloto-ambiental'),
    ];
    $texto = str_replace(array_keys($marcas), array_values($marcas), $texto);
    // Cualquier otra marca del mismo estilo que se anada en el futuro.
    $texto = preg_replace('/\[\[[A-Z_]+\]\]/', '', $texto);
    return trim($texto);
}


/**
 * Dice si la respuesta la escribio el motor de reglas y no el modelo.
 *
 * El agente antepone un aviso cuando el modelo no contesto. Ese aviso existe
 * para que nadie confunda un respaldo con un analisis, y el chat lo marca en
 * pantalla en vez de dejarlo pasar como una respuesta mas.
 *
 * @param string $texto Respuesta del agente.
 *
 * @return bool True si viene degradada.
 */
function copiloto_es_degradada($texto) {
    return (bool) preg_match('/el modelo en la nube no respondi/iu', $texto);
}
