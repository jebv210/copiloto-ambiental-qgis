<?php
/**
 * Plugin Name:       Copiloto Ambiental
 * Plugin URI:        https://github.com/jebv210
 * Description:       Pone el chat del Copiloto Ambiental en cualquier pagina con el atajo [copiloto_ambiental]. La pregunta viaja del navegador a WordPress y de WordPress al agente, nunca al reves.
 * Version:           2.0.0
 * Requires at least: 6.0
 * Requires PHP:      7.4
 * Author:            Juan Esteban Baldion Velasquez
 * License:           GPL-2.0-or-later
 * Text Domain:       copiloto-ambiental
 */

/*
 * POR QUE UN INTERMEDIARIO Y NO UNA LLAMADA DIRECTA
 * -------------------------------------------------
 * Lo facil seria que el navegador del visitante llamara a la API del agente.
 * No se hace, por tres razones:
 *
 *   1. La direccion del agente quedaria escrita en el HTML, a la vista de
 *      cualquiera, y con ella la puerta a los demas endpoints: uno de ellos
 *      lanza una reindexacion completa del corpus.
 *   2. La clave compartida tendria que viajar al navegador para poder usarse,
 *      con lo que dejaria de ser una clave.
 *   3. Habria que abrir CORS en la API al dominio del sitio. Haciendolo aqui
 *      no hace falta: para el navegador todo ocurre en el mismo origen.
 *
 * Asi que el navegador habla con WordPress y WordPress habla con el agente.
 * De todos los endpoints del agente, este plugin solo sabe llamar a dos: el
 * chat y el estado. Ningun otro es alcanzable desde la web.
 */

if (!defined('ABSPATH')) {
    exit;
}

define('COPILOTO_VERSION', '2.0.0');
define('COPILOTO_ARCHIVO', __FILE__);
define('COPILOTO_RUTA', plugin_dir_path(__FILE__));
define('COPILOTO_URL', plugin_dir_url(__FILE__));

//: Nombre de la opcion donde vive toda la configuracion, en un solo array.
define('COPILOTO_OPCION', 'copiloto_ajustes');

require_once COPILOTO_RUTA . 'includes/ajustes.php';
require_once COPILOTO_RUTA . 'includes/api.php';
require_once COPILOTO_RUTA . 'includes/rest.php';
require_once COPILOTO_RUTA . 'includes/chat.php';


/**
 * Valores con los que arranca el plugin la primera vez.
 *
 * @return array Configuracion por defecto.
 */
function copiloto_por_defecto() {
    return [
        'url'          => '',
        'clave'        => '',
        'limite_hora'  => 10,
        'limite_dia'   => 20,
        'espera'       => 60,
        'titulo'       => __('Pregúntale al Copiloto Ambiental', 'copiloto-ambiental'),
        'bienvenida'   => __('Puedes preguntar por especies de mariposas del área de estudio, sus plantas hospederas o su estado de conservación. Las respuestas salen de los documentos del proyecto y citan el archivo del que proceden.', 'copiloto-ambiental'),
        'mostrar_bases' => 1,
    ];
}


/**
 * Lee la configuracion, completando lo que falte con los valores por defecto.
 *
 * @param string|null $clave Ajuste concreto que se quiere, o null para todos.
 *
 * @return mixed El ajuste pedido, o el array completo.
 */
function copiloto_ajuste($clave = null) {
    $guardado = get_option(COPILOTO_OPCION, []);
    $todo = wp_parse_args(is_array($guardado) ? $guardado : [], copiloto_por_defecto());
    if ($clave === null) {
        return $todo;
    }
    return isset($todo[$clave]) ? $todo[$clave] : null;
}


/**
 * Dice que le falta al plugin para poder funcionar.
 *
 * @return string Cadena vacia si esta listo; el motivo si no lo esta.
 */
function copiloto_que_falta() {
    if (!copiloto_ajuste('url')) {
        return __('Falta la dirección de la API del agente.', 'copiloto-ambiental');
    }
    if (!copiloto_ajuste('clave')) {
        return __('Falta la clave compartida de la API.', 'copiloto-ambiental');
    }
    return '';
}


/**
 * Deja la configuracion inicial al activar el plugin.
 */
function copiloto_al_activar() {
    if (get_option(COPILOTO_OPCION) === false) {
        add_option(COPILOTO_OPCION, copiloto_por_defecto());
    }
}
register_activation_hook(__FILE__, 'copiloto_al_activar');


/**
 * Avisa en el escritorio cuando el plugin esta activo pero sin configurar.
 *
 * Un plugin que no funciona y no lo dice es peor que uno que falla: por eso
 * el aviso lleva el enlace directo a la pagina de ajustes.
 */
function copiloto_aviso_de_configuracion() {
    $falta = copiloto_que_falta();
    if (!$falta || !current_user_can('manage_options')) {
        return;
    }
    printf(
        '<div class="notice notice-warning"><p><strong>%s</strong> %s <a href="%s">%s</a></p></div>',
        esc_html__('Copiloto Ambiental:', 'copiloto-ambiental'),
        esc_html($falta),
        esc_url(admin_url('options-general.php?page=copiloto-ambiental')),
        esc_html__('Configurar ahora', 'copiloto-ambiental')
    );
}
add_action('admin_notices', 'copiloto_aviso_de_configuracion');


/**
 * Pone un enlace a los ajustes en la lista de plugins.
 *
 * @param array $enlaces Enlaces que ya trae la fila del plugin.
 *
 * @return array Los mismos, con el de ajustes delante.
 */
function copiloto_enlace_de_ajustes($enlaces) {
    $ajustes = sprintf(
        '<a href="%s">%s</a>',
        esc_url(admin_url('options-general.php?page=copiloto-ambiental')),
        esc_html__('Ajustes', 'copiloto-ambiental')
    );
    array_unshift($enlaces, $ajustes);
    return $enlaces;
}
add_filter('plugin_action_links_' . plugin_basename(__FILE__), 'copiloto_enlace_de_ajustes');
