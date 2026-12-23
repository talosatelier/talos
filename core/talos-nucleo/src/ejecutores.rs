//! Fichero de ejecutores (`talos-ejecutores/1`): cómo corre el núcleo cada orden.
//!
//! ```json
//! { "formato": "talos-ejecutores/1", "turnos": 2, "permitir_sin_tope": false,
//!   "ordenes": { "operacion_falsa": { "version": "0.1.0", "argv": ["python3", "/ruta/operacion_falsa.py"],
//!                                     "memoria_max_mb": 512, "tiempo_max_s": 600 } } }
//! ```
//! Un fichero que no cumple esto no arranca nada.

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};

use talos_contrato::{es_nombre_valido, es_version_valida};

pub const FORMATO_EJECUTORES: &str = "talos-ejecutores/1";
pub const TURNOS_MAX: u32 = 64;
/// Versión que se usa para el id cuando la orden no está en el fichero. Ninguna orden puede declararla.
pub const VERSION_DESCONOCIDA: &str = "0.0.0";

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Ejecutor {
    pub version: String,
    /// El trabajador se lanza con `argv + [ruta de peticion.json, carpeta de salida]`.
    pub argv: Vec<String>,
    pub memoria_max_mb: u64,
    pub tiempo_max_s: u64,
    /// Variables de entorno que el trabajador recibe además de las mínimas (PATH, HOME, LANG, LC_*, TZ).
    #[serde(default)]
    pub entorno: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Ejecutores {
    pub formato: String,
    #[serde(default = "un_turno")]
    pub turnos: u32,
    /// Solo con `true` corre un trabajo si no se puede poner el tope de memoria.
    #[serde(default)]
    pub permitir_sin_tope: bool,
    /// Tope de la suma de las entradas de una petición, en MiB (D-034). Pasarse: `entrada_no_admitida`.
    #[serde(default = "entrada_max_por_defecto")]
    pub entrada_max_mb: u64,
    /// Tope de la salida del trabajador que se guarda en `registro.log`, en MiB. Al pasarse se guardan el
    /// principio y el final y se anota cuánto se cortó.
    #[serde(default = "registro_max_por_defecto")]
    pub registro_max_mb: u64,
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
                "turnos must be between 1 and {TURNOS_MAX}; it is {}",
                e.turnos
            ));
        }
        if e.entrada_max_mb == 0 || e.registro_max_mb == 0 {
            return Err("entrada_max_mb and registro_max_mb must be at least 1".into());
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
                    "entorno of `{nombre}`: each variable is a name without “=” or null bytes"
                ));
            }
            if ej.memoria_max_mb == 0 {
                return Err(format!("memoria_max_mb of `{nombre}` must be at least 1"));
            }
            if ej.tiempo_max_s == 0 {
                return Err(format!("tiempo_max_s of `{nombre}` must be at least 1"));
            }
        }
        Ok(e)
    }
}

#[cfg(test)]
mod pruebas {
    use super::*;

    const BUENO: &str = r#"{"formato":"talos-ejecutores/1","turnos":2,
        "ordenes":{"operacion_falsa":{"version":"0.1.0","argv":["python3","x.py"],"memoria_max_mb":64,"tiempo_max_s":5}}}"#;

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
            BUENO.replace("talos-ejecutores/1", "talos-ejecutores/2"),
            BUENO.replace(r#""turnos":2"#, r#""turnos":0"#),
            BUENO.replace(r#""turnos":2"#, r#""turnos":65"#),
            BUENO.replace(r#""turnos":2"#, r#""turnos":-1"#),
            BUENO.replace(r#"["python3","x.py"]"#, "[]"),
            BUENO.replace(r#"["python3","x.py"]"#, r#"[""]"#),
            BUENO.replace(r#""memoria_max_mb":64"#, r#""memoria_max_mb":0"#),
            BUENO.replace(r#""tiempo_max_s":5"#, r#""tiempo_max_s":0"#),
            BUENO.replace(r#""tiempo_max_s":5"#, r#""tiempo_max_s":5,"sobra":1"#),
            BUENO.replace("0.1.0", "0.0.0"),
            BUENO.replace("0.1.0", "1.0"),
            BUENO.replace("operacion_falsa", "Operacion-Falsa"),
            BUENO.replace(r#""memoria_max_mb":64,"#, ""),
            BUENO.replace(r#""turnos":2"#, r#""turnos":2,"entrada_max_mb":0"#),
            BUENO.replace(r#""turnos":2"#, r#""turnos":2,"registro_max_mb":0"#),
            BUENO.replace(
                r#""tiempo_max_s":5"#,
                r#""tiempo_max_s":5,"entorno":["A=1"]"#,
            ),
        ];
        for malo in &malos {
            assert!(Ejecutores::leer(malo.as_bytes()).is_err(), "aceptó {malo}");
        }
        assert!(Ejecutores::leer(&[0xff, 0xfe, 0x00]).is_err());
    }
}
