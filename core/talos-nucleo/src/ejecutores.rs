//! Fichero de ejecutores (`talos-executors/1`): cómo corre el núcleo cada orden.
//!
//! ```json
//! { "format": "talos-executors/1", "slots": 2, "allow_without_limit": false,
//!   "commands": { "operacion_falsa": { "version": "0.1.0", "argv": ["python3", "/ruta/operacion_falsa.py"],
//!                                     "max_memory_mb": 512, "max_time_s": 600 } } }
//! ```
//! Un fichero que no cumple esto no arranca nada.

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};

use talos_contrato::{es_nombre_valido, es_version_valida};

pub const FORMATO_EJECUTORES: &str = "talos-executors/1";
pub const TURNOS_MAX: u32 = 64;
/// Versión que se usa para el id cuando la orden no está en el fichero. Ninguna orden puede declararla.
pub const VERSION_DESCONOCIDA: &str = "0.0.0";

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Ejecutor {
    pub version: String,
    /// El trabajador se lanza con `argv + [ruta de request.json, carpeta de salida]`.
    pub argv: Vec<String>,
    #[serde(rename = "max_memory_mb")]
    pub memoria_max_mb: u64,
    #[serde(rename = "max_time_s")]
    pub tiempo_max_s: u64,
    /// Variables de entorno que el trabajador recibe además de las mínimas (PATH, HOME, LANG, LC_*, TZ).
    #[serde(default)]
    #[serde(rename = "env")]
    pub entorno: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Ejecutores {
    #[serde(rename = "format")]
    pub formato: String,
    #[serde(default = "un_turno")]
    #[serde(rename = "slots")]
    pub turnos: u32,
    /// Solo con `true` corre un trabajo si no se puede poner el tope de memoria.
    #[serde(default)]
    #[serde(rename = "allow_without_limit")]
    pub permitir_sin_tope: bool,
    /// Tope de la suma de las entradas de una petición, en MiB (D-034). Pasarse: `input_not_allowed`.
    #[serde(default = "entrada_max_por_defecto")]
    #[serde(rename = "max_input_mb")]
    pub entrada_max_mb: u64,
    /// Tope de la salida del trabajador que se guarda en `log.txt`, en MiB. Al pasarse se guardan el
    /// principio y el final y se anota cuánto se cortó.
    #[serde(default = "registro_max_por_defecto")]
    #[serde(rename = "max_log_mb")]
    pub registro_max_mb: u64,
    #[serde(rename = "commands")]
    pub ordenes: BTreeMap<String, Ejecutor>,
}

fn un_turno() -> u32 {
    1
}

fn entrada_max_por_defecto() -> u64 {
    512
}

fn registro_max_por_defecto() -> u64 {
    64
}

impl Ejecutores {
    /// Lee el fichero de bytes cualesquiera. Nunca entra en pánico.
    pub fn leer(bytes: &[u8]) -> Result<Ejecutores, String> {
        let texto = std::str::from_utf8(bytes).map_err(|_| "it is not UTF-8 text".to_string())?;
        let e: Ejecutores = serde_json::from_str(texto)
            .map_err(|err| format!("it is not valid {FORMATO_EJECUTORES} JSON: {err}"))?;
        if e.formato != FORMATO_EJECUTORES {
            return Err(format!(
                "unknown format “{}”: “{FORMATO_EJECUTORES}” was expected",
                e.formato
            ));
        }
        if e.turnos == 0 || e.turnos > TURNOS_MAX {
            return Err(format!(
                "slots must be between 1 and {TURNOS_MAX}; it is {}",
                e.turnos
            ));
        }
        if e.entrada_max_mb == 0 || e.registro_max_mb == 0 {
            return Err("max_input_mb and max_log_mb must be at least 1".into());
        }
        for (nombre, ej) in &e.ordenes {
            if !es_nombre_valido(nombre) {
                return Err(format!(
                    "the command name “{nombre}” does not match ^[a-z][a-z0-9_]*$"
                ));
            }
            if !es_version_valida(&ej.version) || ej.version == VERSION_DESCONOCIDA {
                return Err(format!(
                    "the version “{}” of `{nombre}` is not x.y.z (nor can it be 0.0.0)",
                    ej.version
                ));
            }
            if ej.argv.is_empty()
                || ej.argv[0].is_empty()
                || ej.argv.iter().any(|a| a.contains('\0'))
            {
                return Err(format!("the argv of `{nombre}` is empty or has null bytes"));
            }
            if ej
                .entorno
                .iter()
                .any(|v| v.is_empty() || v.contains('=') || v.contains('\0'))
            {
                return Err(format!(
                    "env of `{nombre}`: each variable is a name without “=” or null bytes"
                ));
            }
            if ej.memoria_max_mb == 0 {
                return Err(format!("max_memory_mb of `{nombre}` must be at least 1"));
            }
            if ej.tiempo_max_s == 0 {
                return Err(format!("max_time_s of `{nombre}` must be at least 1"));
            }
        }
        Ok(e)
    }
}

#[cfg(test)]
mod pruebas {
    use super::*;

    const BUENO: &str = r#"{"format":"talos-executors/1","slots":2,
        "commands":{"operacion_falsa":{"version":"0.1.0","argv":["python3","x.py"],"max_memory_mb":64,"max_time_s":5}}}"#;

    #[test]
    fn un_fichero_bueno_se_lee_y_por_defecto_no_permite_correr_sin_tope() {
        let e = Ejecutores::leer(BUENO.as_bytes()).unwrap();
        assert_eq!(e.turnos, 2);
        assert!(!e.permitir_sin_tope);
        assert_eq!(e.entrada_max_mb, 512);
        assert_eq!(e.ordenes["operacion_falsa"].memoria_max_mb, 64);
    }

    #[test]
    fn ficheros_malos_dan_error_sin_panico() {
        let malos = [
            String::new(),
            "\u{0}\u{7f}".to_string(),
            BUENO[..BUENO.len() / 2].to_string(),
            BUENO.replace("talos-executors/1", "talos-executors/2"),
            BUENO.replace(r#""slots":2"#, r#""slots":0"#),
            BUENO.replace(r#""slots":2"#, r#""slots":65"#),
            BUENO.replace(r#""slots":2"#, r#""slots":-1"#),
            BUENO.replace(r#"["python3","x.py"]"#, "[]"),
            BUENO.replace(r#"["python3","x.py"]"#, r#"[""]"#),
            BUENO.replace(r#""max_memory_mb":64"#, r#""max_memory_mb":0"#),
            BUENO.replace(r#""max_time_s":5"#, r#""max_time_s":0"#),
            BUENO.replace(r#""max_time_s":5"#, r#""max_time_s":5,"excess":1"#),
            BUENO.replace("0.1.0", "0.0.0"),
            BUENO.replace("0.1.0", "1.0"),
            BUENO.replace("operacion_falsa", "Operacion-Falsa"),
            BUENO.replace(r#""max_memory_mb":64,"#, ""),
            BUENO.replace(r#""slots":2"#, r#""slots":2,"max_input_mb":0"#),
            BUENO.replace(r#""slots":2"#, r#""slots":2,"max_log_mb":0"#),
            BUENO.replace(r#""max_time_s":5"#, r#""max_time_s":5,"env":["A=1"]"#),
        ];
        for malo in &malos {
            assert!(Ejecutores::leer(malo.as_bytes()).is_err(), "aceptó {malo}");
        }
        assert!(Ejecutores::leer(&[0xff, 0xfe, 0x00]).is_err());
    }
}
