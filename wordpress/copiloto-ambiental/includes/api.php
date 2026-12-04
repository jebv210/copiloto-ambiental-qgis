<?php
/**
 * Cliente de la API del agente.
 *
 * Es el unico archivo del plugin que sabe la direccion y la clave. Todo lo
 * demas pide por aqui, de modo que no hay forma de que una ruta nueva se
 * salte el tiempo de espera o la cabecera de autenticacion por descuido.
 */

if (!defined('ABSPATH')) {
    exit;
}


/**
 * Llama a la API del agente.
 *
 * @param string $ruta   Ruta del endpoint, empezando por barra.
 * @param array  $cuerpo Datos a enviar. Si va vacio, la llamada es un GET.
 *
 * @return array|WP_Error Respuesta ya descodificada, o el motivo del fallo.
 */
function copiloto_llamar($ruta, $cuerpo = []) {
    $falta = copiloto_que_falta();
    if ($falta) {
        return new WP_Error('copiloto_sin_configurar', $falta, ['status' => 503]);
    }

    $destino = rtrim(copiloto_ajuste('url'), '/') . $ruta;
    $comunes = [
        'timeout' => (int) copiloto_ajuste('espera'),
        'headers' => [
            'Content-Type'     => 'application/json',
            'Accept'           => 'application/json',
            'X-Clave-Copiloto' => copiloto_ajuste('clave'),
        ],
    ];

    if ($cuerpo) {
        $respuesta = wp_remote_post($destino, $comunes + ['body' => wp_json_encode($cuerpo)]);
    } else {
        $respuesta = wp_remote_get($destino, $comunes);
    }

    if (is_wp_error($respuesta)) {
        return new WP_Error(
            'copiloto_incomunicado',
            sprintf(
                /* translators: %s: motivo tecnico del fallo de red. */
                __('No se pudo hablar con el agente: %s', 'copiloto-ambiental'),
                $respuesta->get_error_message()
            ),
            ['status' => 502]
        );
    }

    $codigo = (int) wp_remote_retrieve_response_code($respuesta);
    $datos  = json_decode(wp_remote_retrieve_body($respuesta), true);

    // CADA CODIGO DICE UNA COSA DISTINTA, Y CONVIENE NO MEZCLARLOS
    // ------------------------------------------------------------
    // Un 401 es un problema de configuracion del sitio y lo arregla quien lo
    // administra; un 502 es que el agente esta caido y no hay nada que el
    // visitante pueda hacer. Darle el mismo mensaje a los dos deja al
    // administrador buscando en el sitio equivocado.
    if ($codigo === 401) {
        return new WP_Error(
            'copiloto_clave',
            __('El agente rechazó la clave compartida. Revísala en los ajustes del plugin.', 'copiloto-ambiental'),
            ['status' => 500]
        );
    }
    if ($codigo === 404) {
        return new WP_Error(
            'copiloto_ruta',
            __('La API respondió 404: la dirección apunta a un sitio que no es el agente, o el proxy no publica esa ruta.', 'copiloto-ambiental'),
            ['status' => 502]
        );
    }
    if ($codigo !== 200 || !is_array($datos)) {
        $detalle = is_array($datos) && !empty($datos['detail']) ? $datos['detail'] : '';
        return new WP_Error(
            'copiloto_mala_respuesta',
            trim(sprintf(
                /* translators: 1: codigo HTTP, 2: detalle que devolvio la API. */
                __('El agente respondió con un error (HTTP %1$d). %2$s', 'copiloto-ambiental'),
                $codigo,
                is_string($detalle) ? $detalle : ''
            )),
            ['status' => 502]
        );
    }

    return $datos;
}


/**
 * Pregunta al agente.
 *
 * @param string $pregunta Texto del visitante.
 * @param string $sesion   Identificador de la conversacion.
 *
 * @return array|WP_Error Respuesta del agente o el motivo del fallo.
 */
function copiloto_preguntar($pregunta, $sesion) {
    return copiloto_llamar('/agente/chat', [
        'pregunta'        => $pregunta,
        'session_id'      => $sesion,
        'guardar_memoria' => true,
        // La web no tiene portapapeles de imagenes: se apaga para que el
        // agente no vaya a buscar un buzon que no existe.
        'con_imagenes'    => false,
    ]);
}


/**
 * Pregunta a la API si esta viva.
 *
 * Usa la raiz, que es la unica ruta que el agente deja abierta sin clave; asi
 * la prueba distingue "no responde" de "responde pero rechaza la clave".
 *
 * @return array Con `vive`, `clave_ok` y `mensaje`.
 */
function copiloto_estado() {
    $url = copiloto_ajuste('url');
    if (!$url) {
        return [
            'vive' => false,
            'clave_ok' => false,
            'mensaje' => __('Todavía no has puesto la dirección de la API.', 'copiloto-ambiental'),
        ];
    }

    $raiz = wp_remote_get(rtrim($url, '/') . '/', ['timeout' => 15]);
    if (is_wp_error($raiz)) {
        return [
            'vive' => false,
            'clave_ok' => false,
            'mensaje' => sprintf(
                /* translators: %s: motivo tecnico. */
                __('El servidor no responde: %s', 'copiloto-ambiental'),
                $raiz->get_error_message()
            ),
        ];
    }
    if ((int) wp_remote_retrieve_response_code($raiz) !== 200) {
        return [
            'vive' => false,
            'clave_ok' => false,
            'mensaje' => sprintf(
                /* translators: %d: codigo HTTP. */
                __('El servidor contesta HTTP %d en la raíz: esa dirección no parece la del agente.', 'copiloto-ambiental'),
                (int) wp_remote_retrieve_response_code($raiz)
            ),
        ];
    }

    $estado = copiloto_llamar('/corpus/estado');
    if (is_wp_error($estado)) {
        return [
            'vive' => true,
            'clave_ok' => false,
            'mensaje' => $estado->get_error_message(),
        ];
    }

    $fichas = isset($estado['vectorial']['fichas']) ? (int) $estado['vectorial']['fichas'] : 0;
    $fuente = isset($estado['fuente']['listo']) && $estado['fuente']['listo'];

    return [
        'vive' => true,
        'clave_ok' => true,
        'mensaje' => sprintf(
            /* translators: 1: numero de fichas indexadas, 2: estado de la fuente. */
            __('Conectado. %1$s fichas indexadas. Fuente documental: %2$s.', 'copiloto-ambiental'),
            number_format_i18n($fichas),
            $fuente ? __('accesible', 'copiloto-ambiental') : __('no accesible ahora mismo', 'copiloto-ambiental')
        ),
    ];
}
