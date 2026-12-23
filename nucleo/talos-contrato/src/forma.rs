//! La forma corta de un fichero de contrato (D-123): sus campos con su tipo, sin el resto del esquema. Es lo que da
//! `explicar` con `detalle` «conjunto» a quien tiene que escribir uno sin el repositorio delante. Sale del esquema: no hay
//! una segunda copia que se quede vieja.

use serde_json::{Map, Value};

/// El esquema del conjunto (`talos-conjunto/1`).
const ESQUEMA_CONJUNTO: &str = include_str!("../../../contratos/conjunto.schema.json");

/// Los campos de un conjunto.
pub fn conjunto() -> Value {
    forma(
        &serde_json::from_str(ESQUEMA_CONJUNTO)
            .expect("contratos/conjunto.schema.json is not JSON"),
    )
}

/// `esquema` como un ejemplo hueco: un objeto con sus campos (los que no hacen falta, con «?»), una lista con cómo es
/// cada elemento y, en cada dato, su tipo y qué es.
pub fn forma(esquema: &Value) -> Value {
    de(esquema, &esquema["$defs"])
}

fn seguir<'a>(s: &'a Value, defs: &'a Value) -> &'a Value {
    match s["$ref"].as_str().and_then(|r| r.strip_prefix("#/$defs/")) {
        Some(nombre) => seguir(&defs[nombre], defs),
        None => s,
    }
}

fn de(s: &Value, defs: &Value) -> Value {
    let e = seguir(s, defs);
    if let Some(campos) = e["properties"].as_object() {
        let obligatorios = e["required"].as_array();
        let hace_falta = |k: &str| obligatorios.is_some_and(|o| o.iter().any(|x| x == k));
        let mut o = Map::new();
        for (k, v) in campos {
            let nombre = if hace_falta(k) {
                k.clone()
            } else {
                format!("{k}?")
            };
            // Donde se pone el `id` se dice cómo es uno; donde se nombra, basta con que es uno.
            let propia = k == "id" && v["description"].is_null();
            let v = if propia { &defs["id"] } else { v };
            o.insert(nombre, de(v, defs));
        }
        return Value::Object(o);
    }
    if e["type"] == "array" && seguir(&e["items"], defs)["properties"].is_object() {
        return Value::Array(vec![de(&e["items"], defs)]);
    }
    let tipo = dato(s, e, defs);
    Value::String(match s["description"].as_str() {
        Some(d) => format!("{tipo}: {}", lo_justo(d)),
        None => tipo,
    })
}

/// Una descripción corta, entera; de una larga, su primera frase («p. ej. …» no la acaba).
fn lo_justo(d: &str) -> &str {
    const CORTA: usize = 120;
    if d.chars().count() <= CORTA {
        return d;
    }
    let fin = d
        .match_indices(". ")
        .find(|(i, _)| d[i + 2..].starts_with(|c: char| c.is_uppercase() || c == '`'));
    fin.map_or(d, |(i, _)| &d[..=i])
}

/// El tipo de un dato suelto, como se escribe.
fn dato(s: &Value, e: &Value, defs: &Value) -> String {
    if let Some(fijo) = e["const"].as_str() {
        return fijo.into();
    }
    if let Some(uno) = e["enum"].as_array() {
        let uno: Vec<&str> = uno.iter().filter_map(Value::as_str).collect();
        return uno.join(" | ");
    }
    if s["$ref"] == "#/$defs/vec3" {
        return "[x, y, z]".into();
    }
    if e["type"] == "array" {
        let cada = dato(&e["items"], seguir(&e["items"], defs), defs);
        let (min, max) = (e["minItems"].as_u64(), e["maxItems"].as_u64());
        return match (min, max) {
            (Some(n), Some(m)) if n == m => format!("[{}]", vec![cada; n as usize].join(", ")),
            _ => format!("[{cada}, …]"),
        };
    }
    match (s["$ref"].as_str(), e["type"].as_str()) {
        (Some("#/$defs/ruta"), _) => "path".into(),
        (_, Some("string")) if *e == defs["id"] => "id".into(),
        (_, Some("number")) => "number".into(),
        (_, Some("string")) => "text".into(),
        (_, otro) => otro.unwrap_or("?").into(),
    }
}

#[cfg(test)]
mod pruebas {
    use super::*;
    use serde_json::json;

    /// Que `dato` solo lleva campos de la forma y no le falta ninguno de los que hacen falta.
    fn casa(dato: &Value, forma: &Value, ruta: &str) {
        match (dato, forma) {
            (Value::Object(d), Value::Object(f)) => {
                for (k, v) in d {
                    let suya = f.get(k).or_else(|| f.get(&format!("{k}?")));
                    casa(
                        v,
                        suya.unwrap_or_else(|| panic!("{ruta}.{k} no está en la forma")),
                        &format!("{ruta}.{k}"),
                    );
                }
                for k in f.keys().filter(|k| !k.ends_with('?')) {
                    assert!(d.contains_key(k), "a {ruta} le falta {k}");
                }
            }
            (Value::Array(l), Value::Array(f)) => l.iter().for_each(|x| casa(x, &f[0], ruta)),
            (Value::Array(_) | Value::String(_) | Value::Number(_), Value::String(_)) => {}
            _ => panic!("{ruta}: {dato} no es como {forma}"),
        }
    }

    #[test]
    fn el_ejemplo_del_contrato_tiene_la_forma_que_se_da() {
        let ejemplo = include_str!("../../../contratos/ejemplos/conjunto_rodilla.json");
        casa(
            &serde_json::from_str(ejemplo).unwrap(),
            &conjunto(),
            "conjunto",
        );
    }

    #[test]
    fn dice_que_hace_falta_que_es_cada_dato_y_cabe_en_una_pantalla() {
        let f = conjunto();
        assert_eq!(f["formato"], "talos-conjunto/1");
        assert_eq!(
            f["uniones?"][0]["posicion_mm"],
            "[x, y, z]: Point under the head."
        );
        assert_eq!(
            f["uniones?"][0]["tornillo"]["rosca_en"],
            "plastico | metal | inserto | tuerca"
        );
        assert_eq!(f["juntas?"][0]["padre"], "id");
        assert_eq!(f["holguras?"][0]["entre"], "[id, id]");
        assert!(f["piezas"][0]["colocacion"]["giro?"].is_object());
        assert_eq!(
            f["uniones?"][0]["tornillo"]["designacion"],
            "text: Metric size by length under the head, e.g. «M2x8»."
        );
        assert!(f["gravedad?"].as_str().unwrap().contains("[0, 0, -1]"));
        assert!(f["piezas"][0]["id"]
            .as_str()
            .unwrap()
            .contains("lowercase"));
        let largo = f.to_string().chars().count();
        assert!(largo < 3500, "{largo} caracteres: {f}");
        assert!(!f.to_string().contains("\"?\""), "{f}");
    }

    #[test]
    fn una_lista_de_numeros_se_dice_por_sus_topes() {
        let l = |min: u64, max: Value| json!({ "type": "array", "items": { "type": "number" }, "minItems": min, "maxItems": max });
        assert_eq!(forma(&l(2, json!(2))), "[number, number]");
        assert_eq!(forma(&l(1, Value::Null)), "[number, …]");
    }
}
