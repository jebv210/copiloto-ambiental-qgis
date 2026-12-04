<?php
/**
 * El chat que se ve en la pagina: atajo, bloque y carga de recursos.
 */

if (!defined('ABSPATH')) {
    exit;
}


/**
 * Registra el guion y la hoja de estilos, sin cargarlos todavia.
 *
 * Se registran siempre y se encolan solo cuando el atajo aparece de verdad en
 * la pagina, para no sumar dos peticiones a todas las demas del sitio.
 */
function copiloto_registrar_recursos() {
    wp_register_style(
        'copiloto',
        COPILOTO_URL . 'assets/copiloto.css',
        [],
        COPILOTO_VERSION
    );
    wp_register_script(
        'copiloto',
        COPILOTO_URL . 'assets/copiloto.js',
        [],
        COPILOTO_VERSION,
        true
    );
}
// EN INIT, Y NO EN WP_ENQUEUE_SCRIPTS
// ----------------------------------
// Con un tema de bloques -- el que traen WordPress 6 y la mayoria de los
// sitios nuevos -- el contenido de la pagina se compone ANTES de wp_head, y
// por tanto antes de que wp_enqueue_scripts haya pasado. Registrando ahi, el
// atajo corria cuando el identificador 'copiloto' todavia no existia:
// wp_localize_script no tenia donde colgar la configuracion y se perdia sin
// decir nada. El guion se cargaba igual y luego pedia el testigo a la
// direccion 'undefined'. Comprobado en WordPress 6.7 con Twenty Twenty-Five.
// En init los dos identificadores existen antes de que se componga nada.
add_action('init', 'copiloto_registrar_recursos');


/**
 * Pinta el chat donde se escriba el atajo [copiloto_ambiental].
 *
 * @param array $atributos Atributos del atajo.
 *
 * @return string HTML del chat.
 */
function copiloto_atajo($atributos = []) {
    $a = shortcode_atts([
        'titulo'     => copiloto_ajuste('titulo'),
        'alto'       => '420px',
        'bienvenida' => copiloto_ajuste('bienvenida'),
    ], $atributos, 'copiloto_ambiental');

    $falta = copiloto_que_falta();
    if ($falta) {
        // Al visitante no se le cuenta que el sitio esta a medio configurar;
        // a quien administra, si, porque es quien puede arreglarlo.
        if (!current_user_can('manage_options')) {
            return '';
        }
        return sprintf(
            '<div class="copiloto copiloto-aviso"><p>%s %s</p></div>',
            esc_html__('Copiloto Ambiental sin configurar:', 'copiloto-ambiental'),
            esc_html($falta)
        );
    }

    wp_enqueue_style('copiloto');
    wp_enqueue_script('copiloto');
    wp_localize_script('copiloto', 'copilotoDatos', [
        'chat'    => esc_url_raw(rest_url('copiloto/v1/chat')),
        'testigo' => esc_url_raw(rest_url('copiloto/v1/testigo')),
        'nueva'   => esc_url_raw(rest_url('copiloto/v1/nueva')),
        'bases'   => (bool) copiloto_ajuste('mostrar_bases'),
        'textos'  => [
            'pensando'  => __('Consultando los documentos…', 'copiloto-ambiental'),
            'tu'        => __('Tú', 'copiloto-ambiental'),
            'agente'    => __('Copiloto', 'copiloto-ambiental'),
            'fallo'     => __('No se pudo contactar con el servidor. Inténtalo de nuevo.', 'copiloto-ambiental'),
            'sin_texto' => __('El agente no devolvió texto.', 'copiloto-ambiental'),
            'degradada' => __('Esta respuesta no la escribió el modelo: la generó el motor de reglas y no consulta la bibliografía.', 'copiloto-ambiental'),
            'bases'     => __('Bases', 'copiloto-ambiental'),
            'notas'     => __('Notas', 'copiloto-ambiental'),
        ],
    ]);

    $id = 'copiloto-' . wp_rand(1000, 9999);

    ob_start();
    ?>
    <div class="copiloto" id="<?php echo esc_attr($id); ?>" data-alto="<?php echo esc_attr($a['alto']); ?>">
      <div class="copiloto-cabecera">
        <h3 class="copiloto-titulo"><?php echo esc_html($a['titulo']); ?></h3>
        <button type="button" class="copiloto-nueva" title="<?php esc_attr_e('Empezar una conversación nueva', 'copiloto-ambiental'); ?>">
          <?php esc_html_e('Nueva conversación', 'copiloto-ambiental'); ?>
        </button>
      </div>

      <?php if ($a['bienvenida']) : ?>
        <p class="copiloto-bienvenida"><?php echo esc_html($a['bienvenida']); ?></p>
      <?php endif; ?>

      <div class="copiloto-hilo" style="height: <?php echo esc_attr($a['alto']); ?>"
           role="log" aria-live="polite" aria-label="<?php esc_attr_e('Conversación con el Copiloto Ambiental', 'copiloto-ambiental'); ?>"></div>

      <form class="copiloto-form">
        <label class="copiloto-oculto" for="<?php echo esc_attr($id); ?>-texto">
          <?php esc_html_e('Escribe tu pregunta', 'copiloto-ambiental'); ?>
        </label>
        <input type="text" id="<?php echo esc_attr($id); ?>-texto" class="copiloto-texto" maxlength="1000"
               placeholder="<?php esc_attr_e('¿Qué plantas hospederas reporta el catálogo para Papilionidae?', 'copiloto-ambiental'); ?>"
               autocomplete="off">
        <button type="submit" class="copiloto-enviar"><?php esc_html_e('Preguntar', 'copiloto-ambiental'); ?></button>
      </form>

      <p class="copiloto-pie">
        <?php esc_html_e('Las respuestas salen de los documentos cargados en el proyecto y citan el archivo del que proceden. Si el acervo no lo recoge, el agente lo dice en vez de completarlo.', 'copiloto-ambiental'); ?>
      </p>
    </div>
    <?php
    return ob_get_clean();
}
add_shortcode('copiloto_ambiental', 'copiloto_atajo');
