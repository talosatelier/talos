//! Lo que tiene que cumplir todo recibo en corto (D-098), mirado contra el entero **sin leer la declaración**: este
//! módulo no sabe qué manda sacar `corto`, solo lo que nunca puede faltar.
//!
//! 1. Nada se pierde: lo que el corto no lleva igual que el entero está apuntado en `al_detalle`, con sus cuentas.
//! 2. Nada se esconde: todo lo que en `datos` no es «pasa» está entero en el corto.
//! 3. La vara se ve: lo que puso quien pide y no es lo que se comprueba, y la más justa de las filas que no van (D-120).

use std::collections::BTreeSet;

use serde_json::{Map, Value};

/// Listas (u objetos) que son, enteras, algo que mirar.
const LISTAS_QUE_AVISAN: [&str; 23] = [
    "a_mirar",
    "avisos",
    "avisos_3mf",
    "caducados",
    "capas_vacias",
    "caras_sin_tapa",
    "choques",
    "diferencias",
    "empeorados",
    "faltan",
    "fuera_de_montaje",
    "hueco_sin_material",
    "invasiones",
    "no_evaluados",
    "no_sujeta",
    "partes_sobre_soporte",
    "peores",
    "relajadas_sin_aceptar",
    "sin_calcular",
    "sin_capas_macizas",
    "sin_causa",
    "sin_mirar",
    "zonas",
];
/// Preguntas de sí o no: con `false` (no) o `null` (no se sabe) la fila que las lleva es algo que mirar.
const PREGUNTAS: [&str; 10] = [
    "alineada",
    "cabe",
    "cerrada",
    "cerrado",
    "cumple",
    "gramos_cuadran",
    "libre",
    "ok",
    "pasa",
    "sujeta",
];
/// Números que tienen que llegar a un umbral del recibo (a 1 si no lo trae).
const NUMEROS: [(&str, &str); 2] = [
    ("coeficiente", "coeficiente_min"),
    ("margen", "margen_minimo"),
];
/// Sin número, la masa no se sabe.
const MASAS: [&str; 2] = ["masa_g", "valor_g"];
/// Los papeles de lo que se comprueba. Un fichero con otro papel es con qué se comprueba: lo puso quien pide y se dice.
const LO_QUE_SE_COMPRUEBA: [&str; 12] = [
    "cargas",
    "conjunto",
    "extra", // este y «probeta» son de la operación de prueba
    "ficha",
    "impresion",
    "malla",
    "medida",
    "pieza",
    "probeta",
    "proyecto",
    "simulacion",
    "solido",
];
const NO_ES_PASA: [&str; 4] = ["a_mirar", "falla", "no_evaluable", "rechazado"];

fn vacio(v: &Value) -> bool {
    match v {
        Value::Null => true,
        Value::Array(l) => l.is_empty(),
        Value::Object(m) => m.is_empty(),
        _ => false,
    }
}

/// Los fallos del corto de `entero` (vacío = cumple).
pub fn comprobar_corto(entero: &Value, corto: &Value) -> Vec<String> {
    let mut fallos = vec![];
    if corto["formato"] != "talos-recibo-corto/1" {
        return vec![format!("no es un corto: {}", corto["formato"])];
    }
    for campo in [
        "orden",
        "version_orden",
        "id_trabajo",
        "veredicto",
        "codigo",
        "mensaje",
        "que_si_funcionaria",
        "completo",
        "alcance",
        "cambios",
    ] {
        if entero.get(campo) != corto.get(campo) {
            fallos.push(format!("«{campo}» no es el del entero"));
        }
    }
    let ruta_estado = entero["contexto"]["ruta_detalle"].as_str().unwrap_or("?");
    if !corto["recibo"]["ruta"]
        .as_str()
        .is_some_and(|r| r.starts_with(ruta_estado))
    {
        fallos.push(format!("la ruta del recibo no es de {ruta_estado}"));
    }
    let mut usadas = BTreeSet::new();
    for campo in ["contexto", "entradas", "herramientas", "umbrales", "datos"] {
        nada_se_pierde(
            &entero[campo],
            corto.get(campo),
            campo,
            &corto["al_detalle"],
            &mut usadas,
            &mut fallos,
        );
    }
    for parte in corto["al_detalle"].as_object().into_iter().flatten() {
        if !usadas.contains(parte.0) {
            fallos.push(format!(
                "al_detalle apunta «{}» y no falta nada ahí",
                parte.0
            ));
        }
    }
    nada_se_esconde(
        &entero["datos"],
        &corto["datos"],
        "datos",
        &entero["umbrales"],
        &mut fallos,
    );
    // Un umbral que cambió quien pide, o que nombra el mensaje, decidió algo: va.
    let mensaje = entero["mensaje"].as_str().unwrap_or_default();
    let palabras: BTreeSet<&str> = mensaje
        .split(|c: char| !c.is_alphanumeric() && c != '_')
        .collect();
    for (nombre, u) in entero["umbrales"].as_object().into_iter().flatten() {
        let decide = u["origen"] == "peticion" || palabras.contains(nombre.as_str());
        if decide && corto["umbrales"].get(nombre).is_none() {
            fallos.push(format!("el umbral «{nombre}» decidió algo y no va"));
        }
    }
    for e in entero["entradas"].as_array().into_iter().flatten() {
        let papel = e["papel"].as_str().unwrap_or("?");
        let mut dicho = corto["no_de_serie"].as_array().into_iter().flatten();
        if !LO_QUE_SE_COMPRUEBA.contains(&papel)
            && corto["entradas"] != entero["entradas"]
            && !dicho.any(|d| d["valor"] == e["ruta"] && d["de_serie"].is_string())
        {
            fallos.push(format!(
                "{} («{papel}») la puso quien pide y no se dice",
                e["ruta"]
            ));
        }
    }
    fallos
}

/// Donde `corto` no es igual que `entero`, `al_detalle` lo dice y las cuentas salen.
fn nada_se_pierde(
    entero: &Value,
    corto: Option<&Value>,
    ruta: &str,
    al_detalle: &Value,
    usadas: &mut BTreeSet<String>,
    fallos: &mut Vec<String>,
) {
    if corto == Some(entero) {
        return;
    }
    let apunte = &al_detalle[ruta];
    let (faltan, de) = (apunte["faltan"].as_u64(), apunte["de"].as_u64());
    let cuantos = |v: &Value| match v {
        Value::Array(l) => l.len() as u64,
        Value::Object(m) => m.len() as u64,
        _ => 1,
    };
    let Some(corto) = corto else {
        if vacio(entero) && apunte.is_null() {
            return; // no falta nada
        }
        usadas.insert(ruta.into());
        if faltan != Some(cuantos(entero)) || de != faltan {
            fallos.push(format!(
                "«{ruta}» falta entero ({} elementos) y al_detalle dice {apunte}",
                cuantos(entero)
            ));
        }
        return;
    };
    match (entero, corto) {
        (Value::Object(e), Value::Object(c)) => {
            let mut sueltos = 0;
            for (k, v) in e {
                let dentro = format!("{ruta}.{k}");
                if !c.contains_key(k) && al_detalle.get(&dentro).is_none() {
                    sueltos += 1;
                } else {
                    nada_se_pierde(v, c.get(k), &dentro, al_detalle, usadas, fallos);
                }
            }
            for k in c.keys().filter(|k| !e.contains_key(*k)) {
                fallos.push(format!("«{ruta}.{k}» no está en el entero"));
            }
            if sueltos > 0 {
                usadas.insert(ruta.into());
                if faltan != Some(sueltos) || de != Some(e.len() as u64) {
                    fallos.push(format!(
                        "de «{ruta}» faltan {sueltos} de {} y al_detalle dice {apunte}",
                        e.len()
                    ));
                }
            }
        }
        (Value::Array(e), Value::Object(c)) => {
            usadas.insert(ruta.into());
            let filas = c["filas"].as_array().cloned().unwrap_or_default();
            let salen = e.len() - filas.len().min(e.len());
            if filas.iter().any(|f| !e.contains(f)) {
                fallos.push(format!("«{ruta}»: una fila del corto no es del entero"));
            }
            if c["al_detalle"].as_u64() != Some(salen as u64)
                || c["de"].as_u64() != Some(e.len() as u64)
                || faltan != Some(salen as u64)
                || de != Some(e.len() as u64)
            {
                fallos.push(format!(
                    "«{ruta}»: salen {salen} de {}; la lista dice {} de {} y al_detalle {apunte}",
                    e.len(),
                    c["al_detalle"],
                    c["de"]
                ));
            }
            // De lo que no va, el número más justo: en `mas_justa` o en `en_breve`.
            for (campo, _) in NUMEROS {
                let numero = |f: &Value| f[campo].as_f64();
                let salen = e.iter().filter(|f| !filas.contains(f));
                let Some(menor) = salen.filter_map(numero).min_by(f64::total_cmp) else {
                    continue;
                };
                let en_breve = c.get("en_breve").and_then(Value::as_array);
                let dichos = en_breve.into_iter().flatten().chain(c.get("mas_justa"));
                if dichos.filter_map(numero).min_by(f64::total_cmp) != Some(menor) {
                    fallos.push(format!(
                        "«{ruta}»: no se dice cuál va más justa ({campo} {menor})"
                    ));
                }
            }
            for b in c
                .get("en_breve")
                .and_then(Value::as_array)
                .into_iter()
                .flatten()
                .chain(c.get("mas_justa").filter(|j| j.is_object()))
            {
                let es_de = |f: &Value| b.as_object().unwrap().iter().all(|(k, v)| &f[k] == v);
                if !e.iter().any(es_de) {
                    fallos.push(format!(
                        "«{ruta}»: en breve lleva {b}, que no sale del entero"
                    ));
                }
            }
        }
        _ => fallos.push(format!("«{ruta}» no dice lo mismo que el entero")),
    }
}

/// Lo que en el entero no es «pasa» tiene que estar igual en el corto, en el mismo sitio.
fn nada_se_esconde(
    entero: &Value,
    corto: &Value,
    ruta: &str,
    umbrales: &Value,
    fallos: &mut Vec<String>,
) {
    match entero {
        Value::Object(e) => {
            for (k, v) in e {
                let dentro = format!("{ruta}.{k}");
                if campo_avisa(e, k, v, umbrales) && corto.get(k) != Some(v) {
                    fallos.push(format!(
                        "«{dentro}» es algo que mirar y no está entero en el corto"
                    ));
                } else {
                    nada_se_esconde(v, &corto[k], &dentro, umbrales, fallos);
                }
            }
        }
        Value::Array(l) => {
            let filas = corto.as_array().or_else(|| corto["filas"].as_array());
            for (i, fila) in l.iter().enumerate() {
                if tiene_algo_que_mirar(fila, umbrales) && !filas.is_some_and(|f| f.contains(fila))
                {
                    fallos.push(format!(
                        "«{ruta}.{i}» es algo que mirar y no está en el corto: {fila}"
                    ));
                }
            }
        }
        _ => {}
    }
}

fn tiene_algo_que_mirar(v: &Value, umbrales: &Value) -> bool {
    match v {
        Value::String(s) => NO_ES_PASA.contains(&s.as_str()),
        Value::Array(l) => l.iter().any(|x| tiene_algo_que_mirar(x, umbrales)),
        Value::Object(m) => m
            .iter()
            .any(|(k, x)| campo_avisa(m, k, x, umbrales) || tiene_algo_que_mirar(x, umbrales)),
        _ => false,
    }
}

/// Si el campo `k` (con valor `v`) de `m` dice, él solo, que algo no pasa o no se sabe.
fn campo_avisa(m: &Map<String, Value>, k: &str, v: &Value, umbrales: &Value) -> bool {
    if let Some((_, umbral)) = NUMEROS.iter().find(|(campo, _)| *campo == k) {
        // Sin número, salvo que no haya nada que aguantar, no se sabe.
        let Some(x) = v.as_f64() else {
            return m.get("solicitacion").and_then(Value::as_f64) != Some(0.0);
        };
        return x < umbrales[*umbral]["valor"].as_f64().unwrap_or(1.0);
    }
    (PREGUNTAS.contains(&k) && v != &Value::Bool(true))
        || (MASAS.contains(&k) && v.is_null())
        || (LISTAS_QUE_AVISAN.contains(&k) && !vacio(v))
        || v.as_str().is_some_and(|s| NO_ES_PASA.contains(&s))
}
