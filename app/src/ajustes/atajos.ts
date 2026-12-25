// Los atajos que la ventana hace hoy, sacados del código (no una propuesta): cada uno tiene su comprobación en la
// prueba de inventario de controles (pruebas/navegador/controles.spec.ts, `data-hace` de la tecla); y la prueba
// «atajos» de ese fichero exige que toda tecla que la ventana atiende tenga aquí su fila.
//   Ctrl ,           useHojaAjustes (src/ajustes/HojaAjustes.tsx)
//   Esc en la hoja   HojaAjustes (keydown en window, en captura: tenga el foco quien lo tenga)
//   Esc al exportar  Exportar.tsx (keydown en window, en captura): con su panel abierto, lo cierra y nada más
//   Esc supuestos    PanelVisor.tsx (keydown en document, antes que el de window de App): con los supuestos de la
//                    simulación abiertos, los cierra y no cierra la simulación
//   Esc fuera        App.tsx: cierra la simulación abierta o, si no hay, el resultado abierto o, si no hay, suelta la
//                    pieza elegida
//   Esc machining    App.tsx: with «Mecanizado» open, back to the 3D; in one of its number boxes (machining/fields.tsx), what was there before
//   Ctrl N           App.tsx: una nota en blanco con lo que se está mirando (con los ajustes o las fotos encima, nada)
//   en una nota      PanelNotas.tsx (keydown de su campo): Intro y Esc la acaban, Mayús Intro salta de línea
//   en las fotos     VentanaFotos.tsx (keydown de la ventana de encima): Esc vuelve a todas o cierra, ← → pasan de una a otra
//   deslizadores     PanelVisor.tsx: <input type="range"> del corte y del despiece (teclas del propio control)
//   ratón            visor.ts: OrbitControls (izquierdo gira, rueda acerca, derecho o Mayús desplaza) y alSubir (elegir)

import { t, type ClaveSimple as Clave } from '../idioma/idioma.ts'

export interface Atajo {
  /** El `data-hace` de su tecla en la hoja. */
  hace: string
  /** Qué hace y dónde vale: claves del diccionario (se leen al pintar, en el idioma de ese momento). */
  que: Clave
  /** La tecla: tal cual («Ctrl ,», «Esc») o, si lleva palabras («Intro», «rueda»), su clave del diccionario. */
  tecla: string | { clave: Clave }
  donde: Clave
}

/** La tecla de un atajo, en el idioma de ahora. */
export const textoDeTecla = (x: Atajo['tecla']): string => (typeof x === 'string' ? x : t(x.clave))

export const ATAJOS_TECLADO: readonly Atajo[] = [
  { hace: 'atajo-ajustes', que: 'atajo.ajustes', tecla: 'Ctrl ,', donde: 'atajo.dondeSea' },
  { hace: 'atajo-nota-nueva', que: 'atajo.nota', tecla: 'Ctrl N', donde: 'atajo.nota.donde' },
  { hace: 'atajo-acabar-nota', que: 'atajo.acabarNota', tecla: { clave: 'atajo.acabarNota.tecla' }, donde: 'atajo.acabarNota.donde' },
  { hace: 'atajo-cerrar-hoja', que: 'atajo.cerrarHoja', tecla: 'Esc', donde: 'atajo.cerrarHoja.donde' },
  { hace: 'atajo-cerrar-exportar', que: 'atajo.cerrarExportar', tecla: 'Esc', donde: 'atajo.cerrarExportar.donde' },
  { hace: 'atajo-close-machining', que: 'atajo.closeMachining', tecla: 'Esc', donde: 'atajo.closeMachining.donde' },
  { hace: 'atajo-close-electronics', que: 'atajo.closeElectronics', tecla: 'Esc', donde: 'atajo.closeElectronics.donde' },
  { hace: 'atajo-cerrar-supuestos', que: 'atajo.cerrarSupuestos', tecla: 'Esc', donde: 'atajo.cerrarSupuestos.donde' },
  { hace: 'atajo-cerrar-simulacion', que: 'atajo.cerrarSimulacion', tecla: 'Esc', donde: 'atajo.cerrarSimulacion.donde' },
  { hace: 'atajo-cerrar-resultado', que: 'atajo.cerrarResultado', tecla: 'Esc', donde: 'atajo.cerrarResultado.donde' },
  { hace: 'atajo-soltar-pieza', que: 'atajo.soltarPieza', tecla: 'Esc', donde: 'atajo.soltarPieza.donde' },
  { hace: 'atajo-deslizador', que: 'atajo.deslizador', tecla: { clave: 'atajo.deslizador.tecla' }, donde: 'atajo.deslizador.donde' },
]

/** Los de la caja de escribir y la conversación (MuelleAgentes.tsx): solo con el puente de los agentes. */
export const ATAJOS_AGENTES: readonly Atajo[] = [
  { hace: 'atajo-enviar', que: 'atajo.enviar', tecla: { clave: 'atajo.intro' }, donde: 'atajo.enLaCaja' },
  { hace: 'atajo-salto-de-linea', que: 'atajo.saltoLinea', tecla: { clave: 'atajo.mayusIntro' }, donde: 'atajo.enLaCaja' },
  { hace: 'atajo-pasar-fotos', que: 'atajo.pasarFotos', tecla: '← →', donde: 'atajo.pasarFotos.donde' },
  { hace: 'atajo-cerrar-fotos', que: 'atajo.cerrarFotos', tecla: 'Esc', donde: 'atajo.cerrarFotos.donde' },
  { hace: 'atajo-plegar-conversacion', que: 'atajo.plegar', tecla: 'Esc', donde: 'atajo.plegar.donde' },
]

export const ATAJOS_RATON: readonly Atajo[] = [
  { hace: 'raton-girar', que: 'atajo.girar', tecla: { clave: 'atajo.arrastrar' }, donde: 'atajo.enElVisor' },
  { hace: 'raton-acercar', que: 'atajo.acercar', tecla: { clave: 'atajo.rueda' }, donde: 'atajo.acercar.donde' },
  { hace: 'raton-desplazar', que: 'atajo.desplazar', tecla: { clave: 'atajo.desplazar.tecla' }, donde: 'atajo.enElVisor' },
  { hace: 'raton-elegir', que: 'atajo.elegir', tecla: { clave: 'atajo.pulsar' }, donde: 'atajo.elegir.donde' },
]
