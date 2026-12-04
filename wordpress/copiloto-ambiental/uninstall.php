<?php
/**
 * Lo que se borra al desinstalar el plugin.
 *
 * Desactivar no borra nada: quien apaga el chat un rato encuentra sus ajustes
 * donde los dejo. Borrar el plugin si limpia, porque dejar la clave
 * compartida guardada en la base de datos de un sitio que ya no la usa es
 * dejar una credencial suelta.
 */

if (!defined('WP_UNINSTALL_PLUGIN')) {
    exit;
}

delete_option('copiloto_ajustes');

// Los frenos viven en transitorios con nombre variable (uno por IP y uno por
// dia), asi que no se pueden borrar por nombre: se barren de la tabla. Con
// cache de objetos persistente los transitorios no estan aqui, pero en ese
// caso caducan solos en menos de un dia.
global $wpdb;
$wpdb->query(
    "DELETE FROM {$wpdb->options}
      WHERE option_name LIKE '\_transient\_copiloto\_%'
         OR option_name LIKE '\_transient\_timeout\_copiloto\_%'"
);
