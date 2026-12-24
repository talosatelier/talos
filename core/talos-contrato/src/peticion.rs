//! Petición que recibe `talos submit` (`talos-request/1`) y lo que el núcleo deja al trabajador
//! (`talos-job/1`). Ninguna de las dos está todavía en `contracts/`: ver `core/README.md`.

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::estricto;
use crate::recibo::{Entrada, Umbral};

pub const FORMATO_PETICION: &str = "talos-request/1";
pub const FORMATO_TRABAJO: &str = "talos-job/1";
pub const FORMATO_PROGRESO: &str = "talos-progress/1";

/// Una entrada tal y como la pide quien lanza: el núcleo calcula su huella.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EntradaPedida {
    #[serde(rename = "role")]
    pub papel: String,
    #[serde(rename = "path")]
    pub ruta: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Peticion {
    #[serde(rename = "format")]
    pub formato: String,
    #[serde(rename = "command")]
    pub orden: String,
    #[serde(default)]
    #[serde(rename = "inputs")]
    pub entradas: Vec<EntradaPedida>,
    #[serde(default)]
    #[serde(rename = "thresholds")]
    pub umbrales: BTreeMap<String, Umbral>,
    #[serde(default)]
    #[serde(rename = "parameters")]
    pub parametros: Map<String, Value>,
}

/// Lo que el trabajador lee: la petición con las entradas ya resueltas (huella y tamaño) y la carpeta base.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Trabajo {
    #[serde(rename = "format")]
    pub formato: String,
    #[serde(rename = "job_id")]
    pub id_trabajo: String,
    /// Carpeta absoluta desde la que se lanzó: las rutas de `entradas` son relativas a ella.
    #[serde(rename = "base_folder")]
    pub carpeta_base: String,
    #[serde(rename = "command")]
    pub orden: String,
    #[serde(rename = "command_version")]
    pub version_orden: String,
    #[serde(rename = "inputs")]
    pub entradas: Vec<Entrada>,
    #[serde(rename = "thresholds")]
    pub umbrales: BTreeMap<String, Umbral>,
    #[serde(rename = "parameters")]
    pub parametros: Map<String, Value>,
}

/// Una línea de progreso del trabajador. El núcleo le añade la hora (`t`) al copiarla.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Progreso {
    #[serde(rename = "stage")]
    pub etapa: u64,
    #[serde(rename = "total")]
    pub de: u64,
    #[serde(rename = "text")]
    pub texto: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    #[serde(rename = "time")]
    pub t: Option<String>,
}

/// `^[a-z][a-z0-9_]*$`, el patrón de `orden` y `codigo` en el esquema del recibo.
pub fn es_nombre_valido(nombre: &str) -> bool {
    let mut letras = nombre.chars();
    matches!(letras.next(), Some('a'..='z'))
        && letras.all(|c| matches!(c, 'a'..='z' | '0'..='9' | '_'))
}

/// `^(?!/)(?![A-Za-z]:)`, el patrón de `entradas[].ruta`: ni `/…` ni `C:…`.
pub fn es_ruta_relativa(ruta: &str) -> bool {
    let b = ruta.as_bytes();
    !(b.first() == Some(&b'/') || (b.len() >= 2 && b[0].is_ascii_alphabetic() && b[1] == b':'))
}

/// El patrón de `entradas[].ruta` del esquema del recibo (D-023): relativa y dentro de la carpeta base. Ni barra
/// inicial, ni `~`, ni unidad o esquema (`C:`, `file:`), ni barras invertidas, ni componentes `..`. Los enlaces
/// simbólicos que salen de la carpeta base los mira el núcleo al resolver la ruta.
pub fn es_ruta_de_entrada(ruta: &str) -> bool {
    let con_esquema = {
        let mut c = ruta.chars();
        matches!(c.next(), Some(l) if l.is_ascii_alphabetic())
            && c.take_while(|&x| x != ':')
                .all(|x| x.is_ascii_alphanumeric() || matches!(x, '+' | '.' | '-'))
            && ruta.contains(':')
    };
    !ruta.is_empty()
        && !ruta.starts_with('/')
        && !ruta.starts_with('~')
        && !con_esquema
        && !ruta.contains('\\')
        && !ruta.split('/').any(|c| c == "..")
}

/// `^[0-9]+\.[0-9]+\.[0-9]+$`, el patrón de `version_orden`.
pub fn es_version_valida(version: &str) -> bool {
    let partes: Vec<&str> = version.split('.').collect();
    partes.len() == 3
        && partes
            .iter()
            .all(|p| !p.is_empty() && p.bytes().all(|b| b.is_ascii_digit()))
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PeticionInvalida(pub String);

impl std::fmt::Display for PeticionInvalida {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(&self.0)
    }
}

impl Peticion {
    /// Lee una petición de bytes cualesquiera. Nunca entra en pánico: bytes basura o JSON truncado dan error.
    pub fn leer(bytes: &[u8]) -> Result<Peticion, PeticionInvalida> {
        let texto = std::str::from_utf8(bytes).map_err(|e| {
            PeticionInvalida(format!(
                "the request is not UTF-8 text (byte {})",
                e.valid_up_to()
            ))
        })?;
        let mut peticion: Peticion = serde_json::from_str(texto).map_err(|e| {
            PeticionInvalida(format!(
                "the request is not valid talos-request/1 JSON: {e}"
            ))
        })?;
        // B6: sin claves repetidas en ningún nivel ni números con pérdida; `1`, `1.0` y `1e0` llegan como `1`.
        estricto::comprobar(texto).map_err(|e| PeticionInvalida(format!("in the request, {e}")))?;
        for u in peticion.umbrales.values_mut() {
            estricto::normalizar_numeros(&mut u.valor);
        }
        for v in peticion.parametros.values_mut() {
            estricto::normalizar_numeros(v);
        }
        if peticion.formato != FORMATO_PETICION {
            return Err(PeticionInvalida(format!(
                "unknown format “{}”: “{FORMATO_PETICION}” was expected",
                peticion.formato
            )));
        }
        if !es_nombre_valido(&peticion.orden) {
            return Err(PeticionInvalida(format!(
                "the command name “{}” does not match ^[a-z][a-z0-9_]*$",
                peticion.orden
            )));
        }
        for entrada in &peticion.entradas {
            if entrada.papel.is_empty() || entrada.ruta.is_empty() {
                return Err(PeticionInvalida(
                    "an input has an empty role or path".into(),
                ));
            }
            if !es_ruta_de_entrada(&entrada.ruta) {
                return Err(PeticionInvalida(format!(
                    "the path “{}” is not valid: the paths of the inputs are relative to the folder it is launched \
                     from and cannot leave it (no leading slash, `~`, `C:`, `\\` or `..`)",
                    entrada.ruta
                )));
            }
        }
        if let Some(k) = peticion.umbrales.keys().find(|k| k.starts_with("core_")) {
            return Err(PeticionInvalida(format!(
                "the threshold `{k}` starts with `core_`: that prefix is for the limits the core sets"
            )));
        }
        Ok(peticion)
    }
}

#[cfg(test)]
mod pruebas {
    use super::*;

    #[test]
    fn una_peticion_minima_se_lee_con_valores_por_defecto() {
        let p =
            Peticion::leer(br#"{"format":"talos-request/1","command":"operacion_falsa"}"#).unwrap();
        assert!(p.entradas.is_empty() && p.umbrales.is_empty() && p.parametros.is_empty());
    }

    #[test]
    fn bytes_basura_truncados_o_campos_de_mas_dan_error_sin_panico() {
        let casos: &[&[u8]] = &[
            b"",
            b"\x00\x7f\x80\xff",
            br#"{"format":"talos-request/1","command":"operacion_fal"#,
            br#"{"format":"talos-request/1","command":"operacion_falsa","excess":1}"#,
            br#"{"format":"talos-request/2","command":"operacion_falsa"}"#,
            br#"{"format":"talos-request/1","command":"Operacion"}"#,
            br#"{"format":"talos-request/1","command":"x","parameters":[]}"#,
            br#"{"format":"talos-request/1","command":"x","thresholds":{"a":{"value":1,"origin":"intuicion"}}}"#,
            br#"[]"#,
            br#"{"format":"talos-request/1","command":"x","inputs":[{"role":"part","path":"/tmp/a.stl"}]}"#,
            br#"{"format":"talos-request/1","command":"x","inputs":[{"role":"part","path":"C:\\a.stl"}]}"#,
            br#"{"format":"talos-request/1","command":"x","inputs":[{"role":"part","path":"c:/a.stl"}]}"#,
            br#"{"format":"talos-request/1","command":"x","inputs":[{"role":"part","path":"../a.stl"}]}"#,
            br#"{"format":"talos-request/1","command":"x","inputs":[{"role":"part","path":"b/../../a"}]}"#,
            br#"{"format":"talos-request/1","command":"x","inputs":[{"role":"part","path":"~/a.stl"}]}"#,
            br#"{"format":"talos-request/1","command":"x","inputs":[{"role":"part","path":"file:a"}]}"#,
            br#"{"format":"talos-request/1","command":"x","inputs":[{"role":"part","path":"a\\b"}]}"#,
        ];
        for caso in casos {
            assert!(
                Peticion::leer(caso).is_err(),
                "aceptó {:?}",
                String::from_utf8_lossy(caso)
            );
        }
    }

    #[test]
    fn cada_byte_suelto_o_corte_de_una_peticion_valida_da_error_o_peticion_sin_panico() {
        let buena = br#"{"format":"talos-request/1","command":"a","parameters":{"mode":"tarda","seconds":1}}"#;
        for corte in 0..buena.len() {
            let _ = Peticion::leer(&buena[..corte]);
            for byte in [0x00u8, 0x7f, 0x80, 0xff] {
                let mut mala = buena.to_vec();
                mala[corte] = byte;
                let _ = Peticion::leer(&mala);
            }
        }
    }

    #[test]
    fn la_ruta_de_entrada_sigue_el_patron_del_esquema() {
        for buena in [
            "a",
            "probetas/ñ 1.stl",
            "./a",
            "a/./b",
            "..a",
            "a..",
            "x/y:z",
            "a.b/..c",
        ] {
            assert!(es_ruta_de_entrada(buena), "rechazó {buena}");
        }
        for mala in [
            "", "/a", "~/a", "~", "C:a", "file:a", "a+b.c:d", "a\\b", "..", "../a", "a/..",
            "a/../b",
        ] {
            assert!(!es_ruta_de_entrada(mala), "aceptó {mala}");
        }
    }

    #[test]
    fn las_rutas_relativas_de_las_entradas_se_aceptan() {
        let p = Peticion::leer(
            r#"{"format":"talos-request/1","command":"x","inputs":[{"role":"part","path":"probetas/ñ 1.stl"}]}"#
                .as_bytes(),
        )
        .unwrap();
        assert_eq!(p.entradas[0].ruta, "probetas/ñ 1.stl");
    }

    #[test]
    fn nombres_y_versiones_siguen_los_patrones_del_esquema() {
        assert!(es_nombre_valido("prints") && es_nombre_valido("a") && es_nombre_valido("a1_"));
        assert!(
            !es_nombre_valido("")
                && !es_nombre_valido("1a")
                && !es_nombre_valido("a-b")
                && !es_nombre_valido("ñ")
        );
        assert!(es_version_valida("0.1.0") && es_version_valida("10.20.30"));
        assert!(
            !es_version_valida("1.0")
                && !es_version_valida("1..0")
                && !es_version_valida("1.0.0-rc")
        );
    }
}
