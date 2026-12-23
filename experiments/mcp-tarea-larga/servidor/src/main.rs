//! `tarea-larga`: servidor MCP por stdio del experimento B3 (D-008).
//!
//! Uso:
//!   tarea-larga [--estado DIR] [--registro FICHERO]       servidor MCP por stdio
//!   tarea-larga soltar   --estado DIR --id ID --segundos N --paso-s P   (interna)
//!   tarea-larga trabajar --estado DIR --id ID --segundos N --paso-s P   (interna)
//!
//! A stdout solo va protocolo; los avisos van a stderr y las evidencias al registro.

mod diagnostico;
mod registro;
mod servidor;
mod trabajo;
mod transporte;

use std::path::PathBuf;
use std::process::ExitCode;

use rmcp::ServiceExt;
use rmcp::transport::async_rw::AsyncRwTransport;
use rmcp::transport::stdio_pipes;
use serde_json::json;

use registro::Registro;
use servidor::TareaLarga;
use transporte::TransporteRegistrado;

const VERSION_RMCP: &str = "3.12.0";

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match args.first().map(String::as_str) {
        Some("soltar") => trabajo::soltar(&args[1..]),
        Some("trabajar") => trabajo::trabajar(&args[1..]),
        _ => servir(&args),
    }
}

struct OpcionesServidor {
    estado: Option<PathBuf>,
    registro: Option<PathBuf>,
}

fn leer_opciones(args: &[String]) -> Result<OpcionesServidor, String> {
    let mut opciones = OpcionesServidor {
        estado: None,
        registro: None,
    };
    let mut resto = args.iter();
    while let Some(clave) = resto.next() {
        let valor = resto.next().ok_or_else(|| format!("the value of {clave} is missing"))?;
        let ruta = std::path::absolute(valor).map_err(|e| format!("{clave} {valor}: {e}"))?;
        match clave.as_str() {
            "--estado" => opciones.estado = Some(ruta),
            "--registro" => opciones.registro = Some(ruta),
            otra => return Err(format!("unknown argument {otra}")),
        }
    }
    Ok(opciones)
}

fn servir(args: &[String]) -> ExitCode {
    let opciones = match leer_opciones(args) {
        Ok(o) => o,
        Err(e) => {
            eprintln!("tarea-larga: {e}\nusage: tarea-larga [--estado DIR] [--registro FILE]");
            return ExitCode::from(2);
        }
    };
    let registro = match Registro::abrir(opciones.registro.as_deref()) {
        Ok(r) => r,
        Err(e) => {
            eprintln!("tarea-larga: cannot open the log: {e}");
            return ExitCode::from(2);
        }
    };
    registro.anotar(
        "arranque",
        json!({
            "version": env!("CARGO_PKG_VERSION"),
            "rmcp": VERSION_RMCP,
            "argumentos": std::env::args().collect::<Vec<_>>(),
            "estado": opciones.estado,
        }),
    );
    let tiempo_de_ejecucion = match tokio::runtime::Builder::new_multi_thread().enable_all().build() {
        Ok(t) => t,
        Err(e) => {
            registro.anotar("salida", json!({ "motivo": "no tokio", "error": e.to_string(), "codigo": 1 }));
            return ExitCode::FAILURE;
        }
    };
    let (codigo, motivo) = tiempo_de_ejecucion.block_on(atender(opciones.estado, registro.clone()));
    registro.anotar("salida", json!({ "motivo": motivo, "codigo": codigo }));
    // Sin esperar a que se apague tokio: una lectura de stdin pendiente podría retenerlo.
    std::process::exit(codigo)
}

async fn atender(estado: Option<PathBuf>, registro: Registro) -> (i32, String) {
    if let Err(e) = vigilar_senales(&registro) {
        return (1, format!("cannot watch the signals: {e}"));
    }
    let (entrada, salida) = stdio_pipes();
    let transporte = TransporteRegistrado::new(AsyncRwTransport::new_server(entrada, salida), registro.clone());
    match TareaLarga::new(estado, registro).serve(transporte).await {
        Ok(servicio) => match servicio.waiting().await {
            Ok(motivo) => (0, format!("{motivo:?}")),
            Err(e) => (1, format!("the service ended badly: {e}")),
        },
        Err(e) => (1, format!("the handshake failed: {e}")),
    }
}

/// SIGINT, SIGTERM y SIGHUP: se anotan y el proceso muere por esa misma señal.
fn vigilar_senales(registro: &Registro) -> std::io::Result<()> {
    use tokio::signal::unix::{SignalKind, signal};
    let senales = [
        ("SIGINT", SignalKind::interrupt(), libc::SIGINT),
        ("SIGTERM", SignalKind::terminate(), libc::SIGTERM),
        ("SIGHUP", SignalKind::hangup(), libc::SIGHUP),
    ];
    for (nombre, tipo, numero) in senales {
        let mut flujo = signal(tipo)?;
        let registro = registro.clone();
        tokio::spawn(async move {
            if flujo.recv().await.is_some() {
                registro.anotar("senal", json!({ "senal": nombre }));
                registro.anotar("salida", json!({ "motivo": format!("signal {nombre}"), "codigo": null }));
                morir_por(numero);
            }
        });
    }
    Ok(())
}

/// Sale como habría salido sin manejador: muerto por la señal, no con un código.
fn morir_por(numero: libc::c_int) -> ! {
    // SAFETY: inevitable para morir por la misma señal: std no deja devolver una
    // señal a su acción por defecto ni lanzarla. signal(2) con SIG_DFL solo
    // cambia la acción de esa señal en el proceso y raise(3) la envía a este
    // hilo; ninguna de las dos toca memoria de Rust.
    unsafe {
        libc::signal(numero, libc::SIG_DFL);
        libc::raise(numero);
    }
    std::process::exit(128 + numero)
}
