//! `talos-mcp`: adaptador MCP de TALOS por stdio (D-007, D-025). Adaptador fino, sin reglas: las herramientas salen
//! de las declaraciones de `contratos/ordenes/` y cada llamada pasa por `talos_nucleo::ordenes`, igual que la orden
//! de terminal.
//!
//! ```text
//! talos-mcp [--ejecutores <ruta>] [--raiz <carpeta>]…
//! ```
//! `--raiz`, repetible: las carpetas dentro de las que puede quedar `carpeta_base` (D-029); sin ninguna, la carpeta en
//! la que arranca. Variables: `TALOS_EJECUTORES` (si no se da `--ejecutores`; en el
//! paquete, sin ninguno, el que generó `talos preparar`, D-146), `TALOS_ESTADO`, `TALOS_ORDENES_EXTRA`. A stdout solo
//! va protocolo. Si la configuración no vale, el error (`talos-estado/1`) va a stderr y sale con 3 sin servir nada.
//! `talos-mcp supervisar …` y `talos-mcp guardia …` son internas: el propio binario hace de supervisor de los
//! trabajos que lanza.

mod servidor;

use std::ffi::OsString;

use talos_nucleo::supervisor::orden_interna;

fn main() {
    let args: Vec<OsString> = std::env::args_os().skip(1).collect();
    if let Some(codigo) = orden_interna(&args) {
        std::process::exit(codigo);
    }
    talos_instalacion::serie::pasar_a_lo_instalado("talos-mcp");
    let config = match servidor::Config::cargar(&args) {
        Ok(c) => c,
        Err(r) => {
            let texto =
                serde_json::to_string(&r.a_json()).expect("la respuesta siempre se pasa a JSON");
            eprintln!("{texto}");
            std::process::exit(r.codigo_salida());
        }
    };
    eprintln!(
        "talos-mcp {}: herramientas {}",
        env!("CARGO_PKG_VERSION"),
        config.nombres().join(", ")
    );
    let tiempo = match tokio::runtime::Builder::new_multi_thread()
        .enable_all()
        .build()
    {
        Ok(t) => t,
        Err(e) => {
            eprintln!("talos-mcp: no arranca el entorno asíncrono: {e}");
            std::process::exit(1);
        }
    };
    let codigo = tiempo.block_on(servidor::servir(config));
    // Sin esperar a que se apague tokio: una lectura de stdin pendiente lo retendría. Los trabajos siguen: viven
    // en su propio ámbito, no en este proceso (D-008).
    std::process::exit(codigo);
}
