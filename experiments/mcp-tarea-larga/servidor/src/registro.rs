//! Registro de evidencias: JSONL, una línea por hecho, con hora y `pid`.
//!
//! Cada línea se escribe con una sola llamada `write` sobre un fichero abierto
//! con `O_APPEND` y se vacía en el momento: si matan al proceso justo después,
//! la línea ya está en el núcleo y no se pierde.

use std::fs::{File, OpenOptions};
use std::io::{self, Write};
use std::path::Path;
use std::sync::{Arc, Mutex};

use serde_json::{Map, Value};

#[derive(Clone, Default)]
pub struct Registro {
    fichero: Option<Arc<Mutex<File>>>,
}

impl Registro {
    /// Sin ruta no se anota nada.
    pub fn abrir(ruta: Option<&Path>) -> io::Result<Self> {
        let Some(ruta) = ruta else {
            return Ok(Self::default());
        };
        let fichero = OpenOptions::new().create(true).append(true).open(ruta)?;
        Ok(Self {
            fichero: Some(Arc::new(Mutex::new(fichero))),
        })
    }

    /// Anota `hecho` con los campos de `datos` (un objeto JSON).
    pub fn anotar(&self, hecho: &str, datos: Value) {
        let Some(fichero) = &self.fichero else {
            return;
        };
        let mut linea = Map::new();
        linea.insert("hora".into(), Value::String(hora()));
        linea.insert("pid".into(), Value::from(std::process::id()));
        linea.insert("hecho".into(), Value::String(hecho.into()));
        if let Value::Object(campos) = datos {
            linea.extend(campos);
        }
        let mut texto = Value::Object(linea).to_string();
        texto.push('\n');
        let mut fichero = match fichero.lock() {
            Ok(guarda) => guarda,
            Err(envenenado) => envenenado.into_inner(),
        };
        if let Err(e) = fichero.write_all(texto.as_bytes()).and_then(|()| fichero.flush()) {
            eprintln!("tarea-larga: no se pudo anotar «{hecho}» en el registro: {e}");
        }
    }
}

/// Hora RFC 3339 en UTC con su zona (`+00:00`), la misma que usa `rmcp` en las tareas.
pub fn hora() -> String {
    rmcp::task_manager::current_timestamp()
}
