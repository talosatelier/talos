//! Contratos del núcleo (`contracts/core/`): lo que el binario lee y escribe cumple sus esquemas, y la lista
//! cerrada de códigos de `codes.json` es la del binario, en los dos sentidos.

mod comun;

use std::collections::BTreeSet;

use comun::*;
use serde_json::{json, Value};
use talos_nucleo::recibos::{CodigoNucleo, REINTENTABLES};
use talos_nucleo::trabajo::CODIGOS_ERROR;

fn codigos() -> Vec<Value> {
    leer_json(&raiz_repo().join("contracts/core/codes.json"))["codes"]
        .as_array()
        .unwrap()
        .clone()
}

fn veredicto(c: CodigoNucleo) -> String {
    serde_json::to_value(c.veredicto())
        .unwrap()
        .as_str()
        .unwrap()
        .to_string()
}

#[test]
fn codigos_json_es_la_lista_del_binario_en_los_dos_sentidos() {
    let lista = codigos();
    let mut vistos = BTreeSet::new();
    for c in &lista {
        let clave = (
            c["code"].as_str().unwrap().to_string(),
            c["verdict"].as_str().unwrap().to_string(),
        );
        assert!(vistos.insert(clave.clone()), "repetido: {clave:?}");
        for campo in ["sentence", "what_would_work"] {
            assert!(
                c[campo].as_str().is_some_and(|t| !t.is_empty()),
                "{clave:?} without {campo}"
            );
        }
        assert!(c["retry"].is_boolean(), "{clave:?}");
    }
    let mut del_binario = BTreeSet::new();
    for c in CodigoNucleo::TODOS {
        let v = veredicto(c);
        let e = lista
            .iter()
            .find(|x| x["code"] == c.codigo() && x["verdict"] == v.as_str())
            .unwrap_or_else(|| panic!("missing from codes.json: {} ({v})", c.codigo()));
        assert_eq!(
            e["what_would_work"].as_str().unwrap(),
            c.que_si_funcionaria(),
            "{}",
            c.codigo()
        );
        assert_eq!(
            e["retry"].as_bool().unwrap(),
            REINTENTABLES.contains(&c),
            "{}",
            c.codigo()
        );
        del_binario.insert((c.codigo().to_string(), v));
    }
    for c in CODIGOS_ERROR {
        let e = lista
            .iter()
            .find(|x| x["code"] == c && x["verdict"] == "error")
            .unwrap_or_else(|| panic!("missing from codes.json: {c} (error)"));
        assert_eq!(e["retry"], false, "{c}");
        del_binario.insert((c.to_string(), "error".to_string()));
    }
    assert_eq!(
        vistos, del_binario,
        "codes.json has codes that the binary does not"
    );
    // El esquema del estado admite justo esos errores.
    let esquema = leer_json(&raiz_repo().join("contracts/core/status.schema.json"));
    let en_esquema: BTreeSet<&str> = esquema["$defs"]["error"]["properties"]["code"]["enum"]
        .as_array()
        .unwrap()
        .iter()
        .map(|v| v.as_str().unwrap())
        .collect();
    assert_eq!(en_esquema, CODIGOS_ERROR.into_iter().collect());
}

/// Los códigos de error escritos en el código fuente (`Respuesta::error("…"` y `codigo: "…"`).
fn codigos_en_el_fuente() -> BTreeSet<String> {
    let mut hallados = BTreeSet::new();
    let carpetas = [
        "core/talos-nucleo/src",
        "core/talos/src",
        "core/talos-mcp/src",
    ];
    for carpeta in carpetas {
        for f in std::fs::read_dir(raiz_repo().join(carpeta))
            .unwrap()
            .flatten()
        {
            let texto = std::fs::read_to_string(f.path()).unwrap();
            for marca in ["Respuesta::error(", "codigo: \""] {
                for (k, _) in texto.match_indices(marca) {
                    let resto = texto[k + marca.len()..].trim_start();
                    let resto = resto.strip_prefix('"').unwrap_or(resto);
                    let nombre: String = resto
                        .chars()
                        .take_while(|c| c.is_ascii_lowercase() || *c == '_')
                        .collect();
                    if !nombre.is_empty() && resto[nombre.len()..].starts_with('"') {
                        hallados.insert(nombre);
                    }
                }
            }
        }
    }
    hallados
}

#[test]
fn todo_codigo_de_error_del_fuente_esta_en_la_lista_cerrada() {
    let fuente = codigos_en_el_fuente();
    assert!(
        fuente.len() >= 10,
        "the search found almost nothing: {fuente:?}"
    );
    let lista: BTreeSet<String> = CODIGOS_ERROR.iter().map(|c| c.to_string()).collect();
    let sobran: Vec<_> = fuente.difference(&lista).collect();
    assert!(
        sobran.is_empty(),
        "error codes that are not in the list: {sobran:?}"
    );
    let sin_uso: Vec<_> = lista.difference(&fuente).collect();
    assert!(
        sin_uso.is_empty(),
        "codes in the list that the source does not use: {sin_uso:?}"
    );
}

#[test]
fn los_contratos_del_nucleo_compilan_y_no_llevan_rutas_de_ninguna_maquina() {
    let dir = raiz_repo().join("contracts/core");
    let mut vistos = 0;
    for f in std::fs::read_dir(&dir).unwrap().flatten() {
        let texto = std::fs::read_to_string(f.path()).unwrap();
        for raiz in [
            "/home/", "/tmp/", "/sys/", "/usr/", "/root/", "/var/", "/proc/", "/run/", "/etc/",
        ] {
            assert!(
                !texto.contains(raiz),
                "{} carries an absolute path ({raiz}): D-020",
                f.path().display()
            );
        }
        let v: Value = serde_json::from_str(&texto).unwrap();
        if f.file_name().to_string_lossy().ends_with(".schema.json") {
            assert_eq!(v["$schema"], "https://json-schema.org/draft/2020-12/schema");
            jsonschema::validator_for(&v).unwrap();
        }
        vistos += 1;
    }
    assert_eq!(vistos, 10, "9 schemas and codes.json were expected");
}

#[test]
fn el_esquema_de_la_peticion_rechaza_lo_mismo_que_el_binario() {
    let b = Banco::nuevo("contrato_peticion");
    std::fs::write(b.dir.join("pieza.stl"), b"solid prueba\nendsolid\n").unwrap();
    let esquema = leer_json(&raiz_repo().join("contracts/core/request.schema.json"));
    let validador = jsonschema::validator_for(&esquema).unwrap();
    let base = json!({ "format": "talos-request/1", "command": "operacion_falsa",
        "inputs": [{ "role": "part", "path": "pieza.stl" }],
        "thresholds": { "min_gap": { "value": 0.4, "unit": "mm", "origin": "house_rule" } },
        "parameters": { "mode": "fails" } });
    let mut casos = vec![(base.clone(), true)];
    let mut con = |ruta: &[&str], valor: Value, vale: bool| {
        let mut p = base.clone();
        let mut v = &mut p;
        for k in &ruta[..ruta.len() - 1] {
            v = &mut v[*k];
        }
        v[ruta[ruta.len() - 1]] = valor;
        casos.push((p, vale));
    };
    con(&["excess"], json!(1), false);
    con(&["format"], json!("talos-request/2"), false);
    con(&["command"], json!("Mal"), false);
    con(&["parameters"], json!([]), false);
    con(
        &["inputs"],
        json!([{ "role": "part", "path": "/pieza.stl" }]),
        false,
    );
    con(
        &["inputs"],
        json!([{ "role": "part", "path": "../pieza.stl" }]),
        false,
    );
    con(
        &["inputs"],
        json!([{ "role": "", "path": "pieza.stl" }]),
        false,
    );
    con(
        &["thresholds", "core_max_memory"],
        json!({ "value": 1, "origin": "house_rule" }),
        false,
    );
    con(
        &["thresholds", "min_gap", "origin"],
        json!("intuicion"),
        false,
    );
    con(&["thresholds", "min_gap", "excess"], json!(1), false);
    con(&["parameters", "mode"], json!("tarda"), true);
    for (p, vale) in casos {
        let ruta = b.peticion_texto(&p.to_string());
        let s = b.talos(&["submit", ruta.to_str().unwrap()]);
        let acepta = s.json["code"] != "invalid_request";
        assert_eq!(validador.is_valid(&p), vale, "esquema: {p}");
        assert_eq!(acepta, vale, "binario: {p} → {}", s.json);
        if acepta {
            let id = s.json["job_id"].as_str().unwrap();
            b.esperar_recibo(id, ESPERA_LARGA);
        }
    }
}

#[test]
fn lo_que_escribe_el_binario_cumple_los_esquemas_del_nucleo() {
    let b = Banco::nuevo("contrato_salidas");
    std::fs::write(b.dir.join("pieza.stl"), b"solid prueba\nendsolid\n").unwrap();
    let p = b.peticion_texto(
        &json!({ "format": "talos-request/1", "command": "operacion_falsa",
            "inputs": [{ "role": "part", "path": "pieza.stl" }],
            "thresholds": { "min_gap": { "value": 0.4, "unit": "mm", "origin": "house_rule" } },
            "parameters": { "mode": "tarda", "seconds": 1.0, "pasos": 2 } })
        .to_string(),
    );
    // `talos` valida cada salida (estado o recibo) en `salida_de`; aquí, además, que hay de cada tipo.
    let s = b.talos(&["submit", p.to_str().unwrap()]);
    assert_eq!(s.json["format"], "talos-status/1", "{}", s.json);
    let id = s.json["job_id"].as_str().unwrap().to_string();
    let corriendo = b.talos(&["status", &id, "--wait", "0.6"]);
    assert_eq!(corriendo.codigo, 75, "{}", corriendo.json);
    b.esperar_recibo(&id, ESPERA_LARGA);
    let trabajo = leer_json(&b.carpeta_trabajo(&id).join("request.json"));
    validar_con("contracts/core/job.schema.json", &trabajo);
    assert_eq!(trabajo["inputs"][0]["path"], "pieza.stl");
    for args in [
        vec!["status", "../x"],
        vec!["status", &"a".repeat(64)],
        vec!["inventada"],
    ] {
        let e = b.talos(&args);
        assert_eq!(e.json["status"], "error", "{args:?}");
    }
    validar_con(
        "contracts/core/executors.schema.json",
        &leer_json(&b.ejecutores),
    );
}
