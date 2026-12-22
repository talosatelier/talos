// Lo que se ha medido de Claude Code y de lo que depende que el tope de gasto se cumpla (§2.5). Es el único sitio donde
// se escribe qué versión se midió: el resto del lanzador lo cita como «medido». Se midió con el programa de verdad contra
// una API falsa local que cobra como la de verdad, sin gastar (U5a-arreglos-3, 19-12-2026, sondas b01 a b18). Con otra
// versión hay que volver a medir; con una anterior no se lanza.
//
//  1. Presupuesto. `--max-budget-usd` es por proceso y desde 0, también con `--resume`. Se mira antes de cada llamada del
//     hilo principal: se pasa, como mucho, la llamada en curso. No para a un subagente ni a un hook `agent`.
//  2. Total. `total_cost_usd` es de la sesión: al retomar sigue desde lo guardado. Incluye las respuestas cortadas (también
//     lo pensado, si la API manda su estimación). Se guarda siempre que `claude` sale por su pie (0, 1, o SIGTERM en
//     reposo); muerto con SIGKILL, o con SIGTERM a mitad de una respuesta, no se guarda nada de ese proceso.
//  3. Avisos de estado, con `CLAUDE_CODE_EMIT_SESSION_STATE_EVENTS=1`: `session_state_changed: running` sale antes de
//     cualquier llamada (10–15 ms), también cuando `claude` empieza solo; `idle`, solo con la cola vacía: entre dos
//     respuestas seguidas no sale. `background_tasks_changed` trae las órdenes en segundo plano vivas, y al acabar una
//     `claude` contesta solo, con su propio `result`.
//  4. Acuse. Cada mensaje escrito con su `uuid` vuelve en `command_lifecycle`: `queued`, `started`, `completed`, o `cancelled`
//     si se interrumpe antes. Una nota que llega durante una herramienta entra en la respuesta en curso (un solo `result`
//     para los dos mensajes); las que llegan mientras escribe, todas juntas en la siguiente.
//  5. Interrumpir (SIGINT). Antes de `init` no ha llamado a nadie ni existe la conversación (`--resume` no la encuentra; se
//     sigue con `--session-id`). Después, siempre hay `result` (`aborted_streaming` o `aborted_tools`) con el gasto, no
//     empieza nada más y sale con 0 en menos de 1 s; lo que había en cola se pierde. Si nadie lee su salida (la aplicación
//     congelada), la tubería se llena: espera 2 s y sale con 0 sin haber podido decir el `result`.
//  6. Órdenes. Un mensaje cuya primera letra es `/` y cuya primera palabra es una orden conocida no es un mensaje: `/clear`
//     pone el total a 0. Una ruta (`/home/…`) pasa tal cual.
//  7. Subagentes. Una skill con `context: fork` abre uno y su cabecera `hooks:` corre sin que nadie la elija. Lo que gasta no
//     sale en USD hasta el `result`, y sigue llamando después de agotado el presupuesto.
//  8. Salida por respuesta: `CLAUDE_CODE_MAX_OUTPUT_TOKENS` baja el `max_tokens` de cada llamada (128 000 si no).
//  9. `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB=1`: lo que lanza el agente no hereda la clave de su cuenta ni ve su sesión: otro
//     `claude` desde su terminal no la gasta. Pide `bubblewrap` (sin él, `claude` sale con 1 sin decir nada en el flujo) y
//     `socat` (sin él arranca, pero toda orden de terminal falla). Muerto `claude` con SIGKILL, queda un `socat` suyo en su grupo.
// 10. Permisos (2.1.314): `permissions.blockWritesOutsideWorkingDirectories`.
// 11. Ficheros (U5a-arreglos-4, sondas b01 a b06). Con 9, `claude` crea vacíos los ficheros de configuración que faltan en el
//     proyecto, en su `.git` y en la carpeta personal, a unos 50 ms de arrancar y antes de la primera línea del flujo (~250 ms),
//     y con la primera orden alguna carpeta más; añade un bloque a `.git/info/exclude` (los nombres que faltan o están
//     vacíos, siempre en el mismo orden: b05), y no quita nada. Ningún ajuste lo evita. Muerto a mitad de una orden, deja además
//     huecos vacíos de solo lectura (0444) donde tapaba. En su `TMPDIR` queda a veces `claude-<uid>/fswatch-probe-*/probe` (1 byte)
//     y, si lo matan, la salida de la orden. Sin 9 no crea nada (`--version`, `auth status`). Con `TMPDIR` de más de unos 70
//     caracteres la caja no arranca. Las listas, en `sitios.ts`.
//     Escribe dos con contenido (U5a-arreglos-5, b11): `.git/commondir`, «.», al arrancar; y con la primera orden,
//     `~/.config/git/ignore`, «**/.claude/.cc-writes/» y un salto de línea. Si ya están, el primero no lo toca y al segundo (o al que
//     nombre `core.excludesfile`) le añade esa línea. Al retomar los vuelve a poner todos; en cada orden, no.
// 12. Quitarlos antes de que acabe baja la protección (U5a-arreglos-5, b09 y b10, escribiendo desde dentro en 105 rutas). Sin
//     ellos, cada orden pone sus propios huecos y los quita al acabar, y borrar un fichero tapado deja sin tapa a toda orden que lo
//     tuviera. Un agente y una orden: se niega lo mismo. Dos agentes con órdenes a la vez: al acabar una, la otra escribe de verdad en
//     42 rutas (`package.json`, `.npmrc`, `.env`, `.git/config.worktree`…); con los ficheros puestos, en 18. Borrarlos con una
//     orden en marcha, del mismo agente o de otro: en 46 y 45, por 5. De esas 18, 13 (`.mcp.json`, `.bashrc`, `.vscode`,
//     `.git/config.lock`…) son de la caja de Claude Code y pasan hoy: son huecos de una orden que otro agente también usa.

/** La primera versión de Claude Code con la que todo lo de arriba se ha medido. */
export const VERSION_MINIMA = [2, 1, 353] as const

/** Tope de salida por respuesta: 32 000 tokens, lo que puede costar de más la llamada en curso al llegar al tope. */
export const SALIDA_MAX_TOKENS = 32_000
