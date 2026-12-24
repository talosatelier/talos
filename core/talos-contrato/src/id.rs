//! Identificador de trabajo: SHA-256 de una forma canónica de
//! {orden, versión de la orden, huellas de las entradas, umbrales, parámetros}.
//!
//! Forma canónica: JSON sin espacios, claves de cada objeto ordenadas por sus bytes UTF-8, y los números con parte
//! decimal nula escritos como enteros (`1.0` y `1` dan el mismo id). El orden de las listas sí cuenta. La ruta de una
//! entrada no entra: solo su papel y su huella.

use std::collections::BTreeMap;

use serde_json::{Map, Value};
use sha2::{Digest, Sha256};

use crate::recibo::Umbral;

/// Lo que fija el identificador de un trabajo.
#[derive(Debug, Clone)]
pub struct Componentes<'a> {
    pub orden: &'a str,
    pub version_orden: &'a str,
    /// (papel, sha256) de cada entrada, en el orden de la petición.
    pub entradas: Vec<(&'a str, &'a str)>,
    pub umbrales: &'a BTreeMap<String, Umbral>,
    pub parametros: &'a Map<String, Value>,
}

pub fn id_trabajo(c: &Componentes<'_>) -> String {
    let entradas: Vec<Value> = c
        .entradas
        .iter()
        .map(|(papel, sha256)| serde_json::json!({ "papel": papel, "sha256": sha256 }))
        .collect();
    let todo = serde_json::json!({
        "orden": c.orden,
        "version_orden": c.version_orden,
        "entradas": entradas,
        "umbrales": serde_json::to_value(c.umbrales).expect("the thresholds always convert to JSON"),
        "parametros": Value::Object(c.parametros.clone()),
    });
    let digest = Sha256::digest(forma_canonica(&todo).as_bytes());
    hex(&digest)
}

pub fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

/// Huella SHA-256 en hexadecimal, la de `entradas[].sha256` del recibo.
pub fn sha256_hex(bytes: &[u8]) -> String {
    hex(&Sha256::digest(bytes))
}

/// `^[0-9a-f]{64}$`: lo que devuelve [`id_trabajo`]. Sirve también para rechazar rutas raras en `estado <id>`.
pub fn es_id_valido(id: &str) -> bool {
    id.len() == 64 && id.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'))
}

pub fn forma_canonica(valor: &Value) -> String {
    let mut salida = String::new();
    escribir(valor, &mut salida);
    salida
}

fn escribir(valor: &Value, salida: &mut String) {
    match valor {
        Value::Null | Value::Bool(_) | Value::String(_) => salida
            .push_str(&serde_json::to_string(valor).expect("a simple value can always be written")),
        Value::Number(n) => match n.as_f64() {
            Some(f) if n.is_f64() && f.fract() == 0.0 && f.abs() < 9_007_199_254_740_992.0 => {
                salida.push_str(&format!("{}", f as i64))
            }
            _ => salida.push_str(&n.to_string()),
        },
        Value::Array(lista) => {
            salida.push('[');
            for (i, v) in lista.iter().enumerate() {
                if i > 0 {
                    salida.push(',');
                }
                escribir(v, salida);
            }
            salida.push(']');
        }
        Value::Object(mapa) => {
            let mut claves: Vec<&String> = mapa.keys().collect();
            claves.sort_by(|a, b| a.as_bytes().cmp(b.as_bytes()));
            salida.push('{');
            for (i, clave) in claves.iter().enumerate() {
                if i > 0 {
                    salida.push(',');
                }
                salida
                    .push_str(&serde_json::to_string(clave).expect("a key can always be written"));
                salida.push(':');
                escribir(&mapa[*clave], salida);
            }
            salida.push('}');
        }
    }
}

#[cfg(test)]
mod pruebas {
    use super::*;
    use crate::peticion::Peticion;

    fn id_de(texto: &str) -> String {
        let p = Peticion::leer(texto.as_bytes()).unwrap();
        id_trabajo(&Componentes {
            orden: &p.orden,
            version_orden: "0.1.0",
            entradas: vec![(
                "pieza",
                "9b74c9897bac770ffc029102a200c5de9b74c9897bac770ffc029102a200c5de",
            )],
            umbrales: &p.umbrales,
            parametros: &p.parametros,
        })
    }

    const BASE: &str = r#"{"formato":"talos-peticion/1","orden":"operacion_falsa",
        "umbrales":{"hueco_min":{"valor":0.4,"unidad":"mm","origen":"regla_de_ale"},"z":{"valor":1,"origen":"peticion"}},
        "parametros":{"modo":"tarda","segundos":2,"anidado":{"b":1,"a":[3,2,1],"ñ":"sí"}}}"#;

    #[test]
    fn el_id_es_sha256_en_hexadecimal() {
        assert!(es_id_valido(&id_de(BASE)));
    }

    #[test]
    fn reordenar_claves_no_cambia_el_id() {
        let reordenado = r#"{"parametros":{"anidado":{"ñ":"sí","a":[3,2,1],"b":1},"segundos":2,"modo":"tarda"},
            "umbrales":{"z":{"origen":"peticion","valor":1},"hueco_min":{"origen":"regla_de_ale","unidad":"mm","valor":0.4}},
            "orden":"operacion_falsa","formato":"talos-peticion/1"}"#;
        assert_eq!(id_de(BASE), id_de(reordenado));
    }

    #[test]
    fn uno_y_uno_coma_cero_dan_el_mismo_id() {
        assert_eq!(
            id_de(BASE),
            id_de(&BASE.replace(r#""segundos":2"#, r#""segundos":2.0"#))
        );
    }

    #[test]
    fn uno_uno_coma_cero_y_uno_e_cero_dan_el_mismo_id_y_el_mismo_valor() {
        let uno = BASE.replace(r#""segundos":2"#, r#""segundos":1"#);
        let mut valores = Vec::new();
        for escrito in ["1", "1.0", "1e0", "10e-1", "0.1e1"] {
            let texto = BASE.replace(r#""segundos":2"#, &format!(r#""segundos":{escrito}"#));
            assert_eq!(id_de(&uno), id_de(&texto), "{escrito}");
            let p = Peticion::leer(texto.as_bytes()).unwrap();
            valores.push(serde_json::to_string(&p.parametros["segundos"]).unwrap());
        }
        assert!(valores.iter().all(|v| v == "1"), "{valores:?}");
        // Lo mismo dentro de un umbral.
        let p =
            Peticion::leer(BASE.replace(r#""valor":1,"#, r#""valor":1.0,"#).as_bytes()).unwrap();
        assert_eq!(serde_json::to_string(&p.umbrales["z"].valor).unwrap(), "1");
    }

    #[test]
    fn claves_repetidas_o_numeros_con_perdida_no_dan_id() {
        for malo in [
            BASE.replace(r#""b":1,"#, r#""b":1,"b":2,"#),
            BASE.replace(r#""segundos":2"#, r#""segundos":2,"segundos":3"#),
            BASE.replace(r#""origen":"peticion""#, r#""origen":"peticion","valor":2"#),
            BASE.replace(r#""segundos":2"#, r#""segundos":18446744073709551616"#),
            BASE.replace(r#""segundos":2"#, r#""segundos":9007199254740993"#),
            BASE.replace("0.4", "0.40000000000000000001"),
        ] {
            assert!(Peticion::leer(malo.as_bytes()).is_err(), "aceptó {malo}");
        }
    }

    #[test]
    fn cambiar_un_umbral_cambia_el_id() {
        assert_ne!(id_de(BASE), id_de(&BASE.replace("0.4", "0.5")));
        assert_ne!(
            id_de(BASE),
            id_de(&BASE.replace("regla_de_ale", "proyecto"))
        );
    }

    #[test]
    fn cambiar_parametros_orden_version_o_entradas_cambia_el_id() {
        let p = Peticion::leer(BASE.as_bytes()).unwrap();
        let base = Componentes {
            orden: &p.orden,
            version_orden: "0.1.0",
            entradas: vec![("pieza", "aa")],
            umbrales: &p.umbrales,
            parametros: &p.parametros,
        };
        let id = id_trabajo(&base);
        let mut otra = base.clone();
        otra.version_orden = "0.1.1";
        assert_ne!(id, id_trabajo(&otra));
        let mut otra = base.clone();
        otra.orden = "otra";
        assert_ne!(id, id_trabajo(&otra));
        let mut otra = base.clone();
        otra.entradas = vec![("pieza", "ab")];
        assert_ne!(id, id_trabajo(&otra));
        let mut otra = base.clone();
        otra.entradas = vec![("proyecto", "aa")];
        assert_ne!(id, id_trabajo(&otra));
        assert_ne!(id, id_de(&BASE.replace(r#""a":[3,2,1]"#, r#""a":[1,2,3]"#)));
    }

    #[test]
    fn la_forma_canonica_ordena_claves_y_no_deja_espacios() {
        let v: Value =
            serde_json::from_str(r#"{ "b": [1, 2.5, {"d": null, "c": true}], "a": "x\"y" }"#)
                .unwrap();
        assert_eq!(
            forma_canonica(&v),
            r#"{"a":"x\"y","b":[1,2.5,{"c":true,"d":null}]}"#
        );
    }

    #[test]
    fn el_id_no_valido_rechaza_rutas_y_mayusculas() {
        assert!(!es_id_valido("../../etc/passwd"));
        assert!(!es_id_valido(&"A".repeat(64)));
        assert!(!es_id_valido(&"a".repeat(63)));
    }
}
