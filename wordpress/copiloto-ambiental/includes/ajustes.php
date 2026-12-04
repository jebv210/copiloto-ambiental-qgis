<?php
/**
 * Pagina de ajustes, en Ajustes > Copiloto Ambiental.
 *
 * Todo se configura desde aqui y nada queda escrito en el codigo: la
 * direccion de la API y la clave compartida cambian cuando cambie el
 * servidor, sin tocar un archivo del plugin.
 */

if (!defined('ABSPATH')) {
    exit;
}


/**
 * Anade la pagina al menu de ajustes.
 */
function copiloto_menu() {
    add_options_page(
        __('Copiloto Ambiental', 'copiloto-ambiental'),
        __('Copiloto Ambiental', 'copiloto-ambiental'),
        'manage_options',
        'copiloto-ambiental',
        'copiloto_pagina_de_ajustes'
    );
}
add_action('admin_menu', 'copiloto_menu');


/**
 * Declara la opcion y los campos.
 */
function copiloto_registrar_ajustes() {
    register_setting('copiloto_grupo', COPILOTO_OPCION, [
        'type'              => 'array',
        'sanitize_callback' => 'copiloto_sanear',
        'default'           => copiloto_por_defecto(),
    ]);

    add_settings_section(
        'copiloto_conexion',
        __('Conexión con el agente', 'copiloto-ambiental'),
        function () {
            echo '<p>' . esc_html__('Estos dos datos no salen nunca del servidor: la pregunta del visitante llega a WordPress y WordPress la reenvía al agente. En el navegador no queda ni la dirección ni la clave.', 'copiloto-ambiental') . '</p>';
        },
        'copiloto-ambiental'
    );

    add_settings_field(
        'url',
        __('Dirección de la API', 'copiloto-ambiental'),
        'copiloto_campo_url',
        'copiloto-ambiental',
        'copiloto_conexion'
    );

    add_settings_field(
        'clave',
        __('Clave compartida', 'copiloto-ambiental'),
        'copiloto_campo_clave',
        'copiloto-ambiental',
        'copiloto_conexion'
    );

    add_settings_section(
        'copiloto_frenos',
        __('Frenos de uso', 'copiloto-ambiental'),
        function () {
            echo '<p>' . esc_html__('El modelo tiene una cuota diaria. Sin un tope, una sola tarde de visitas la agota y el chat queda mudo el resto del día sin que nada lo explique.', 'copiloto-ambiental') . '</p>';
        },
        'copiloto-ambiental'
    );

    add_settings_field(
        'limite_hora',
        __('Preguntas por visitante y hora', 'copiloto-ambiental'),
        'copiloto_campo_limite_hora',
        'copiloto-ambiental',
        'copiloto_frenos'
    );

    add_settings_field(
        'limite_dia',
        __('Preguntas del sitio por día', 'copiloto-ambiental'),
        'copiloto_campo_limite_dia',
        'copiloto-ambiental',
        'copiloto_frenos'
    );

    add_settings_field(
        'espera',
        __('Espera máxima', 'copiloto-ambiental'),
        'copiloto_campo_espera',
        'copiloto-ambiental',
        'copiloto_frenos'
    );

    add_settings_section(
        'copiloto_aspecto',
        __('Lo que ve el visitante', 'copiloto-ambiental'),
        '__return_false',
        'copiloto-ambiental'
    );

    add_settings_field(
        'titulo',
        __('Título del chat', 'copiloto-ambiental'),
        'copiloto_campo_titulo',
        'copiloto-ambiental',
        'copiloto_aspecto'
    );

    add_settings_field(
        'bienvenida',
        __('Texto de bienvenida', 'copiloto-ambiental'),
        'copiloto_campo_bienvenida',
        'copiloto-ambiental',
        'copiloto_aspecto'
    );

    add_settings_field(
        'mostrar_bases',
        __('Mostrar las bases citadas', 'copiloto-ambiental'),
        'copiloto_campo_bases',
        'copiloto-ambiental',
        'copiloto_aspecto'
    );
}
add_action('admin_init', 'copiloto_registrar_ajustes');


/**
 * Limpia lo que llega del formulario antes de guardarlo.
 *
 * @param mixed $entrada Lo que manda el formulario.
 *
 * @return array Configuracion lista para guardar.
 */
function copiloto_sanear($entrada) {
    $antes = copiloto_ajuste();
    $entrada = is_array($entrada) ? $entrada : [];
    $nuevo = $antes;

    if (isset($entrada['url'])) {
        $url = trim($entrada['url']);
        $nuevo['url'] = $url ? esc_url_raw(untrailingslashit($url)) : '';
        if ($url && !$nuevo['url']) {
            add_settings_error(
                COPILOTO_OPCION,
                'copiloto_url',
                __('La dirección de la API no parece una URL válida; se ha dejado la anterior.', 'copiloto-ambiental')
            );
            $nuevo['url'] = $antes['url'];
        }
    }

    // UN CAMPO DE CLAVE QUE NO ENSENA LA CLAVE
    // ----------------------------------------
    // La clave no se vuelve a pintar en el formulario: si se dejara escrita,
    // viajaria al navegador de quien administra en cada visita a la pagina y
    // quedaria en el HTML guardado. Dejarlo en blanco conserva la que hay;
    // para quitarla se escribe la palabra "borrar".
    if (isset($entrada['clave'])) {
        $clave = trim($entrada['clave']);
        if ($clave === 'borrar') {
            $nuevo['clave'] = '';
        } elseif ($clave !== '') {
            $nuevo['clave'] = sanitize_text_field($clave);
        }
    }

    $nuevo['limite_hora'] = isset($entrada['limite_hora']) ? max(0, (int) $entrada['limite_hora']) : $antes['limite_hora'];
    $nuevo['limite_dia']  = isset($entrada['limite_dia']) ? max(0, (int) $entrada['limite_dia']) : $antes['limite_dia'];
    $nuevo['espera']      = isset($entrada['espera']) ? min(300, max(5, (int) $entrada['espera'])) : $antes['espera'];

    if (isset($entrada['titulo'])) {
        $nuevo['titulo'] = sanitize_text_field($entrada['titulo']);
    }
    if (isset($entrada['bienvenida'])) {
        $nuevo['bienvenida'] = sanitize_textarea_field($entrada['bienvenida']);
    }
    $nuevo['mostrar_bases'] = empty($entrada['mostrar_bases']) ? 0 : 1;

    return $nuevo;
}


/** Nombre con el que un campo viaja en el formulario. */
function copiloto_nombre($clave) {
    return COPILOTO_OPCION . '[' . $clave . ']';
}

function copiloto_campo_url() {
    printf(
        '<input type="url" class="regular-text code" name="%s" value="%s" placeholder="https://agente.midominio.org">',
        esc_attr(copiloto_nombre('url')),
        esc_attr(copiloto_ajuste('url'))
    );
    echo '<p class="description">' . esc_html__('Sin barra final y sin ruta: el plugin añade /agente/chat por su cuenta. Debe ser https si el sitio es https.', 'copiloto-ambiental') . '</p>';
}

function copiloto_campo_clave() {
    $puesta = (bool) copiloto_ajuste('clave');
    printf(
        '<input type="password" class="regular-text code" name="%s" value="" autocomplete="new-password" placeholder="%s">',
        esc_attr(copiloto_nombre('clave')),
        esc_attr($puesta
            ? __('guardada: déjalo en blanco para no cambiarla', 'copiloto-ambiental')
            : __('pega aquí el valor de CLAVE_API', 'copiloto-ambiental'))
    );
    echo '<p class="description">';
    echo esc_html__('Es el mismo valor que la variable CLAVE_API del archivo .env del agente. En blanco se conserva la que ya está guardada; escribe borrar para dejarla vacía.', 'copiloto-ambiental');
    echo '</p>';
}

function copiloto_campo_limite_hora() {
    printf(
        '<input type="number" min="0" max="500" class="small-text" name="%s" value="%d"> %s',
        esc_attr(copiloto_nombre('limite_hora')),
        (int) copiloto_ajuste('limite_hora'),
        esc_html__('por hora y dirección IP (0 = sin tope)', 'copiloto-ambiental')
    );
}

function copiloto_campo_limite_dia() {
    printf(
        '<input type="number" min="0" max="5000" class="small-text" name="%s" value="%d"> %s',
        esc_attr(copiloto_nombre('limite_dia')),
        (int) copiloto_ajuste('limite_dia'),
        esc_html__('en todo el sitio (0 = sin tope)', 'copiloto-ambiental')
    );
    echo '<p class="description">' . esc_html__('Con la capa gratuita del modelo, veinte al día es el máximo real; pasado ese número las respuestas dejan de consultar la bibliografía.', 'copiloto-ambiental') . '</p>';
}

function copiloto_campo_espera() {
    printf(
        '<input type="number" min="5" max="300" class="small-text" name="%s" value="%d"> %s',
        esc_attr(copiloto_nombre('espera')),
        (int) copiloto_ajuste('espera'),
        esc_html__('segundos', 'copiloto-ambiental')
    );
    echo '<p class="description">' . esc_html__('Una respuesta con búsqueda en la bibliografía tarda entre tres y veinte segundos; menos de treinta cortaría respuestas buenas.', 'copiloto-ambiental') . '</p>';
}

function copiloto_campo_titulo() {
    printf(
        '<input type="text" class="regular-text" name="%s" value="%s">',
        esc_attr(copiloto_nombre('titulo')),
        esc_attr(copiloto_ajuste('titulo'))
    );
}

function copiloto_campo_bienvenida() {
    printf(
        '<textarea class="large-text" rows="3" name="%s">%s</textarea>',
        esc_attr(copiloto_nombre('bienvenida')),
        esc_textarea(copiloto_ajuste('bienvenida'))
    );
    echo '<p class="description">' . esc_html__('Sale encima del chat. Déjalo en blanco para no mostrar nada.', 'copiloto-ambiental') . '</p>';
}

function copiloto_campo_bases() {
    printf(
        '<label><input type="checkbox" name="%s" value="1" %s> %s</label>',
        esc_attr(copiloto_nombre('mostrar_bases')),
        checked(copiloto_ajuste('mostrar_bases'), 1, false),
        esc_html__('Mostrar los apartados «Bases» y «Notas» de cada respuesta, plegados', 'copiloto-ambiental')
    );
    echo '<p class="description">' . esc_html__('Son las citas de los documentos. Apagarlas deja la respuesta sin su respaldo a la vista, así que conviene dejarlas encendidas.', 'copiloto-ambiental') . '</p>';
}


/**
 * Pinta la pagina.
 */
function copiloto_pagina_de_ajustes() {
    if (!current_user_can('manage_options')) {
        return;
    }

    wp_register_script('copiloto-admin', false, [], COPILOTO_VERSION, true);
    wp_enqueue_script('copiloto-admin');
    wp_add_inline_script('copiloto-admin', sprintf(
        'document.addEventListener("click",function(e){' .
        'if(!e.target.matches("#copiloto-probar")){return;}' .
        'var s=document.getElementById("copiloto-resultado");' .
        'e.target.disabled=true;s.textContent=%s;' .
        'fetch(%s,{credentials:"same-origin",headers:{"X-WP-Nonce":%s}})' .
        '.then(function(r){return r.json();})' .
        '.then(function(d){s.textContent=(d.mensaje||"");' .
        's.className=(d.vive&&d.clave_ok)?"copiloto-ok":"copiloto-mal";})' .
        '.catch(function(){s.textContent=%s;s.className="copiloto-mal";})' .
        '.finally(function(){e.target.disabled=false;});});',
        wp_json_encode(__('Probando…', 'copiloto-ambiental')),
        wp_json_encode(rest_url('copiloto/v1/estado')),
        wp_json_encode(wp_create_nonce('wp_rest')),
        wp_json_encode(__('No se pudo completar la prueba desde el navegador.', 'copiloto-ambiental'))
    ));
    ?>
    <div class="wrap">
      <h1><?php echo esc_html__('Copiloto Ambiental', 'copiloto-ambiental'); ?></h1>

      <?php settings_errors(COPILOTO_OPCION); ?>

      <p>
        <?php esc_html_e('Para poner el chat en una página, pega este atajo en el contenido:', 'copiloto-ambiental'); ?>
        <code>[copiloto_ambiental]</code>
      </p>
      <p class="description">
        <?php esc_html_e('Acepta tres atributos: titulo, bienvenida y alto. Por ejemplo:', 'copiloto-ambiental'); ?>
        <code>[copiloto_ambiental titulo="Consulta el catálogo" alto="520px"]</code>
      </p>

      <form action="options.php" method="post">
        <?php
        settings_fields('copiloto_grupo');
        do_settings_sections('copiloto-ambiental');
        submit_button();
        ?>
      </form>

      <h2><?php esc_html_e('Probar la conexión', 'copiloto-ambiental'); ?></h2>
      <p><?php esc_html_e('Comprueba tres cosas de una vez: que el servidor responde, que acepta la clave y cuántas fichas tiene indexadas el acervo.', 'copiloto-ambiental'); ?></p>
      <p>
        <button type="button" class="button" id="copiloto-probar"><?php esc_html_e('Probar ahora', 'copiloto-ambiental'); ?></button>
        <span id="copiloto-resultado"></span>
      </p>

      <h2><?php esc_html_e('Lo que el plugin no hace', 'copiloto-ambiental'); ?></h2>
      <ul class="ul-disc">
        <li><?php esc_html_e('No guarda las preguntas de los visitantes en la base de datos del sitio: solo cuenta cuántas van, para los frenos.', 'copiloto-ambiental'); ?></li>
        <li><?php esc_html_e('No admite imágenes: el reconocimiento de fotografías solo está en la aplicación interna del proyecto.', 'copiloto-ambiental'); ?></li>
        <li><?php esc_html_e('No alcanza ningún otro endpoint del agente: de todos los que tiene, este plugin solo sabe llamar al chat y al estado.', 'copiloto-ambiental'); ?></li>
      </ul>
    </div>
    <style>
      #copiloto-resultado { margin-left: .6em; font-weight: 600; }
      #copiloto-resultado.copiloto-ok { color: #1f7a3d; }
      #copiloto-resultado.copiloto-mal { color: #a32020; }
    </style>
    <?php
}
