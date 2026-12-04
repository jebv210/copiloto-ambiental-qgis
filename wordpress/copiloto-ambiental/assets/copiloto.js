/*
 * Chat del Copiloto Ambiental.
 *
 * Tres cosas que conviene saber antes de leerlo:
 *
 *  1. El testigo se pide al cargar, no viene escrito en el HTML. Asi el chat
 *     funciona aunque la pagina venga de una cache y su HTML lleve horas
 *     guardado.
 *  2. El hilo se guarda en el navegador junto al identificador de la
 *     conversacion. Si el identificador cambia, el hilo se tira: ensenar la
 *     conversacion anterior junto a un agente que ya no la recuerda es peor
 *     que empezar de cero.
 *  3. Todo lo que llega del servidor se escribe como TEXTO y despues se le
 *     aplica formato sobre nodos ya creados. En ningun momento se construye
 *     HTML con la respuesta.
 */
(function () {
  'use strict';

  var D = window.copilotoDatos || {};
  var T = D.textos || {};
  var ALMACEN = 'copiloto_hilo';

  /* Respaldos por si la configuracion no llegase: asi un fallo de carga sale
     como un mensaje legible y no como un error en la consola. */
  var RESPALDO = {
    pensando: 'Consultando…', tu: 'Tú', agente: 'Copiloto',
    fallo: 'No se pudo contactar con el servidor.',
    sin_texto: 'Sin respuesta.', degradada: 'Respuesta de respaldo.',
    bases: 'Bases', notas: 'Notas'
  };

  Object.keys(RESPALDO).forEach(function (k) {
    if (!T[k]) { T[k] = RESPALDO[k]; }
  });

  /** Devuelve el hilo guardado si pertenece a esta misma conversacion. */
  function hiloGuardado(sesion) {
    try {
      var crudo = window.localStorage.getItem(ALMACEN);
      if (!crudo) { return []; }
      var datos = JSON.parse(crudo);
      if (!datos || datos.sesion !== sesion || !Array.isArray(datos.turnos)) { return []; }
      return datos.turnos;
    } catch (e) {
      return [];
    }
  }

  /** Guarda el hilo, sin estorbar si el navegador no deja. */
  function guardarHilo(sesion, turnos) {
    try {
      window.localStorage.setItem(ALMACEN, JSON.stringify({
        sesion: sesion,
        turnos: turnos.slice(-20)
      }));
    } catch (e) { /* modo privado o almacenamiento lleno: no pasa nada */ }
  }

  /**
   * Convierte el texto plano del agente en nodos con un poco de formato.
   *
   * Reconoce lo que el agente usa de verdad: negritas con asteriscos dobles,
   * vinetas que empiezan por guion y saltos de parrafo. No es un interprete
   * de Markdown ni pretende serlo.
   */
  function conFormato(destino, texto) {
    texto = (texto === null || texto === undefined) ? '' : String(texto);
    texto.split(/\n{2,}/).forEach(function (bloque) {
      var lineas = bloque.split('\n');
      var sonVinetas = lineas.every(function (l) { return /^\s*[-*•]\s+/.test(l); });

      if (sonVinetas && lineas.length > 1) {
        var ul = document.createElement('ul');
        lineas.forEach(function (l) {
          var li = document.createElement('li');
          negritas(li, l.replace(/^\s*[-*•]\s+/, ''));
          ul.appendChild(li);
        });
        destino.appendChild(ul);
        return;
      }

      var p = document.createElement('p');
      negritas(p, bloque);
      destino.appendChild(p);
    });
  }

  /** Escribe el texto en el nodo, poniendo en negrita lo que va entre **. */
  function negritas(nodo, texto) {
    var trozos = texto.split(/\*\*(.+?)\*\*/g);
    trozos.forEach(function (trozo, i) {
      if (!trozo) { return; }
      if (i % 2 === 1) {
        var b = document.createElement('strong');
        b.textContent = trozo;
        nodo.appendChild(b);
      } else {
        nodo.appendChild(document.createTextNode(trozo));
      }
    });
  }

  /**
   * Parte la respuesta en los tres apartados del protocolo de citacion.
   *
   * El agente contesta siempre con la misma estructura. Separarla permite
   * ensenar la respuesta y dejar las bases y las notas plegadas, que es lo
   * que hace legible un chat en una pagina publica sin perder la cita.
   */
  function apartados(texto) {
    var partes = { respuesta: texto, bases: '', notas: '' };
    var corte = texto.split(/^\s*#{1,6}\s*(Respuesta|Bases|Notas)\s*$/gmi);
    if (corte.length < 3) { return partes; }

    partes.respuesta = '';
    for (var i = 1; i < corte.length; i += 2) {
      var nombre = corte[i].toLowerCase();
      var cuerpo = (corte[i + 1] || '').trim();
      if (nombre === 'respuesta') { partes.respuesta = cuerpo; }
      if (nombre === 'bases') { partes.bases = cuerpo; }
      if (nombre === 'notas') { partes.notas = cuerpo; }
    }
    if (!partes.respuesta) { partes.respuesta = corte[0].trim() || texto; }
    return partes;
  }

  /** Pinta un apartado plegado. */
  function plegable(destino, titulo, texto) {
    if (!texto) { return; }
    var det = document.createElement('details');
    det.className = 'copiloto-apartado';
    var res = document.createElement('summary');
    res.textContent = titulo;
    det.appendChild(res);
    var caja = document.createElement('div');
    conFormato(caja, texto);
    det.appendChild(caja);
    destino.appendChild(det);
  }

  function arrancar(caja) {
    // Sin direcciones no hay nada que arrancar: se avisa una vez y se calla,
    // en vez de pedir el testigo a una direccion inexistente.
    if (!D.testigo || !D.chat) {
      if (window.console && console.warn) {
        console.warn('Copiloto Ambiental: el guion se cargó sin su configuración.');
      }
      return;
    }

    var hilo = caja.querySelector('.copiloto-hilo');
    var form = caja.querySelector('.copiloto-form');
    var texto = caja.querySelector('.copiloto-texto');
    var boton = caja.querySelector('.copiloto-enviar');
    var nueva = caja.querySelector('.copiloto-nueva');

    var testigo = '';
    var sesion = '';
    var turnos = [];

    /** Pinta un turno y devuelve su nodo. */
    function turno(quien, contenido, opciones) {
      opciones = opciones || {};
      var art = document.createElement('article');
      art.className = 'copiloto-turno copiloto-' + (quien === T.tu ? 'persona' : 'agente');
      if (opciones.esperando) { art.className += ' copiloto-esperando'; }

      var b = document.createElement('b');
      b.textContent = quien;
      art.appendChild(b);

      if (opciones.degradada) {
        var aviso = document.createElement('p');
        aviso.className = 'copiloto-degradada';
        aviso.textContent = T.degradada;
        art.appendChild(aviso);
      }

      if (opciones.partir) {
        var partes = apartados(contenido);
        var cuerpo = document.createElement('div');
        conFormato(cuerpo, partes.respuesta);
        art.appendChild(cuerpo);
        if (D.bases) {
          plegable(art, T.bases, partes.bases);
          plegable(art, T.notas, partes.notas);
        }
      } else {
        conFormato(art, contenido);
      }

      hilo.appendChild(art);
      hilo.scrollTop = hilo.scrollHeight;
      return art;
    }

    function recordar(quien, contenido, degradada) {
      turnos.push({ quien: quien, texto: contenido, degradada: !!degradada });
      guardarHilo(sesion, turnos);
    }

    function repintar() {
      hilo.textContent = '';
      turnos.forEach(function (t) {
        turno(t.quien, t.texto, { partir: t.quien !== T.tu, degradada: t.degradada });
      });
    }

    // El testigo y el identificador de conversacion, antes de nada.
    fetch(D.testigo, { credentials: 'same-origin' })
      .then(function (r) {
        if (!r.ok) { throw new Error('testigo ' + r.status); }
        return r.json();
      })
      .then(function (d) {
        testigo = d.testigo;
        sesion = d.sesion;
        turnos = hiloGuardado(sesion);
        repintar();
        form.classList.add('copiloto-listo');
      })
      .catch(function () {
        turno(T.agente, T.fallo);
      });

    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var pregunta = texto.value.trim();
      if (!pregunta || boton.disabled) { return; }

      turno(T.tu, pregunta);
      recordar(T.tu, pregunta);
      texto.value = '';
      boton.disabled = true;
      var esperando = turno(T.agente, T.pensando, { esperando: true });

      fetch(D.chat, {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-WP-Nonce': testigo },
        body: JSON.stringify({ pregunta: pregunta })
      })
        .then(function (r) {
          return r.json().then(function (d) { return { ok: r.ok, d: d }; });
        })
        .then(function (res) {
          esperando.remove();
          if (!res.ok) {
            var motivo = (res.d && res.d.message) ? res.d.message : T.fallo;
            turno(T.agente, motivo);
            recordar(T.agente, motivo);
            return;
          }
          var dicho = res.d.respuesta || T.sin_texto;
          turno(T.agente, dicho, { partir: true, degradada: res.d.degradada });
          recordar(T.agente, dicho, res.d.degradada);
        })
        .catch(function () {
          esperando.remove();
          turno(T.agente, T.fallo);
        })
        .finally(function () {
          boton.disabled = false;
          texto.focus();
        });
    });

    nueva.addEventListener('click', function () {
      boton.disabled = true;
      fetch(D.nueva, {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-WP-Nonce': testigo }
      })
        .then(function (r) { return r.json(); })
        .then(function (d) {
          if (d && d.sesion) { sesion = d.sesion; }
          turnos = [];
          guardarHilo(sesion, turnos);
          repintar();
        })
        .catch(function () { /* si falla, el hilo se queda como estaba */ })
        .finally(function () { boton.disabled = false; texto.focus(); });
    });
  }

  document.addEventListener('DOMContentLoaded', function () {
    Array.prototype.forEach.call(document.querySelectorAll('.copiloto'), function (caja) {
      if (caja.querySelector('.copiloto-form')) { arrancar(caja); }
    });
  });
})();
