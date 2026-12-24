//! Contratos del núcleo (`contracts/nucleo/`): lo que el binario lee y escribe cumple sus esquemas, y la lista
//! cerrada de códigos de `codigos.json` es la del binario, en los dos sentidos.

mod comun;

use std::collections::BTreeSet;

use comun::*;
use serde_json::{json, Value};
use talos_nucleo::recibos::{CodigoNucleo, REINTENTABLES};
use talos_nucleo::trabajo::CODIGOS_ERROR;

fn codigos() -> Vec<Value> {
    leer_json(&raiz_repo().join("contracts/nucleo/codigos.json"))["codigos"]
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
            c["codigo"].as_str().unwrap().to_string(),
            c["veredicto"].as_str().unwrap().to_string(),
        );
        assert!(vistos.insert(clave.clone()), "repetido: {clave:?}");
        for campo in ["frase", "que_si_funcionaria"] {
            assert!(
                c[campo].as_str().is_some_and(|t| !t.is_empty()),
                "{clave:?} without {campo}"
            );
        }
        assert!(c["reintentar"].is_boolean(), "{clave:?}");
    }
    let mut del_binario = BTreeSet::new();
    for c in CodigoNucleo::TODOS {
        let v = veredicto(c);
        let e = lista
            .iter()
            .find(|x| x["codigo"] == c.codigo() && x["veredicto"] == v.as_str())
            .unwrap_or_else(|| panic!("missing from codigos.json: {} ({v})", c.codigo()));
        assert_eq!(
            e["que_si_funcionaria"].as_str().unwrap(),
            c.que_si_funcionaria(),
            "{}",
            c.codigo()
        );
        assert_eq!(
            e["reintentar"].as_bool().unwrap(),
            REINTENTABLES.contains(&c),
            "{}",
            c.codigo()
        );
        del_binario.insert((c.codigo().to_string(), v));
    }
    for c in CODIGOS_ERROR {
        let e = lista
            .iter()
            .find(|x| x["codigo"] == c && x["veredicto"] == "error")
            .unwrap_or_else(|| panic!("missing from codigos.json: {c} (error)"));
        assert_eq!(e["reintentar"], false, "{c}");
        del_binario.insert((c.to_string(), "error".to_string()));
    }
    assert_eq!(
        vistos, del_binario,
        "codigos.json has codes that the binary does not"
    );
    // El esquema del estado admite justo esos errores.
    let esquema = leer_json(&raiz_repo().join("contracts/nucleo/estado.schema.json"));
    let en_esquema: BTreeSet<&str> = esquema["$defs"]["error"]["properties"]["codigo"]["enum"]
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
    let dir = raiz_repo().join("contracts/nucleo");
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
    assert_eq!(vistos, 10, "9 schemas and codigos.json were expected");
}

#[test]
fn el_esquema_de_la_peticion_rechaza_lo_mismo_que_el_binario() {
    let b = Banco::nuevo("contrato_peticion");
    std::fs::write(b.dir.join("pieza.stl"), b"solid prueba\nendsolid\n").unwrap();
    let esquema = leer_json(&raiz_repo().join("contracts/nucleo/peticion.schema.json"));
    let validador = jsonschema::validator_for(&esquema).unwrap();
    let base = json!({ "formato": "talos-peticion/1", "orden": "operacion_falsa",
        "entradas": [{ "papel": "pieza", "ruta": "pieza.stl" }],
        "umbrales": { "hueco_min": { "valor": 0.4, "unidad": "mm", "origen": "regla_de_ale" } },
        "parametros": { "modo": "falla" } });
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
    con(&["sobra"], json!(1), false);
    con(&["formato"], json!("talos-peticion/2"), false);
    con(&["orden"], json!("Mal"), false);
    con(&["parametros"], json!([]), false);
    con(
        &["entradas"],
        json!([{ "papel": "pieza", "ruta": "/pieza.stl" }]),
        false,
    );
    con(
        &["entradas"],
        json!([{ "papel": "pieza", "ruta": "../pieza.stl" }]),
        false,
    );
    con(
        &["entradas"],
        json!([{ "papel": "", "ruta": "pieza.stl" }]),
        false,
    );
    con(
        &["umbrales", "nucleo_memoria_max"],
        json!({ "valor": 1, "origen": "regla_de_ale" }),
        false,
    );
    con(
        &["umbrales", "hueco_min", "origen"],
        json!("intuicion"),
        false,
    );
    con(&["umbrales", "hueco_min", "sobra"], json!(1), false);
    con(&["parametros", "modo"], json!("tarda"), true);
    for (p, vale) in casos {
        let ruta = b.peticion_texto(&p.to_string());
        let s = b.talos(&["lanzar", ruta.to_str().unwrap()]);
        let acepta = s.json["codigo"] != "peticion_invalida";
        assert_eq!(validador.is_valid(&p), vale, "esquema: {p}");
        assert_eq!(acepta, vale, "binario: {p} → {}", s.json);
        if acepta {
            let id = s.json["id_trabajo"].as_str().unwrap();
            b.esperar_recibo(id, ESPERA_LARGA);
        }
    }
}

#[test]
fn lo_que_escribe_el_binario_cumple_los_esquemas_del_nucleo() {
    let b = Banco::nuevo("contrato_salidas");
    std::fs::write(b.dir.join("pieza.stl"), b"solid prueba\nendsolid\n").unwrap();
    let p = b.peticion_texto(
        &json!({ "formato": "talos-peticion/1", "orden": "operacion_falsa",
            "entradas": [{ "papel": "pieza", "ruta": "pieza.stl" }],
            "umbrales": { "hueco_min": { "valor": 0.4, "unidad": "mm", "origen": "regla_de_ale" } },
            "parametros": { "modo": "tarda", "segundos": 1.0, "pasos": 2 } })
        .to_string(),
    );
    // `talos` valida cada salida (estado o recibo) en `salida_de`; aquí, además, que hay de cada tipo.
    let s = b.talos(&["lanzar", p.to_str().unwrap()]);
    assert_eq!(s.json["formato"], "talos-estado/1", "{}", s.json);
    let id = s.json["id_trabajo"].as_str().unwrap().to_string();
    let corriendo = b.talos(&["estado", &id, "--esperar", "0.6"]);
    assert_eq!(corriendo.codigo, 75, "{}", corriendo.json);
    b.esperar_recibo(&id, ESPERA_LARGA);
    let trabajo = leer_json(&b.carpeta_trabajo(&id).join("peticion.json"));
    validar_con("contracts/nucleo/trabajo.schema.json", &trabajo);
    assert_eq!(trabajo["entradas"][0]["ruta"], "pieza.stl");
    for args in [
        vec!["estado", "../x"],
        vec!["estado", &"a".repeat(64)],
        vec!["inventada"],
    ] {
        let e = b.talos(&args);
        assert_eq!(e.json["estado"], "error", "{args:?}");
    }
    validar_con(
        "contracts/nucleo/ejecutores.schema.json",
        &leer_json(&b.ejecutores),
    );
}
