//! La tabla de casos por las dos caras (D-007): terminal y MCP dan lo mismo, con la tabla de `operacion_falsa`. La de
//! `se_imprime`, con el trabajador de verdad: `casos_se_imprime.rs`.

mod comun;
mod corredor;

use std::collections::BTreeSet;
use std::path::Path;

use comun::*;
use corredor::*;
use serde_json::{json, Value};

fn tabla_falsa() -> std::path::PathBuf {
    raiz_repo().join("core/pruebas/cases/operacion_falsa.json")
}

fn corredor(tabla: std::path::PathBuf) -> Corredor {
    Corredor {
        tabla,
        declaraciones: Some(ordenes_de_prueba()),
        ejecutores: ejecutores(2, 200, 60),
        preparar: Some(Preparador {
            python: "python3".into(),
            raiz: raiz_repo(),
            auxiliares: None,
            campo_probeta: None,
        }),
        plantilla: None,
        peticion_base: None,
        maximo: ESPERA_LARGA,
        carpeta: None,
        entorno: vec![],
        tope_total: None,
    }
}

#[test]
fn la_tabla_de_casos_de_operacion_falsa_da_lo_mismo_por_terminal_y_por_mcp() {
    let informe = corredor(tabla_falsa()).correr();
    for (id, t, m) in &informe.casos {
        eprintln!(
            "caso {id}: terminal {} {} salida {:?} · MCP {} {} · id {}",
            t.json["verdict"],
            t.json["code"],
            t.salida,
            m.json["verdict"],
            m.json["code"],
            &t.json["job_id"].as_str().unwrap_or("-")
                [..8.min(t.json["job_id"].as_str().unwrap_or("-").len())]
        );
    }
    let tabla = leer_json(&tabla_falsa());
    assert_eq!(
        informe.casos.len(),
        tabla["cases"].as_array().unwrap().len()
    );
    assert!(informe.fallos.is_empty(), "{:#?}", informe.fallos);
    assert!(informe.no_corridos.is_empty(), "{:?}", informe.no_corridos);
    // Cada veredicto de la lista cerrada sale al menos una vez, y también un código del núcleo.
    let veredictos: BTreeSet<&str> = informe
        .casos
        .iter()
        .filter_map(|(_, t, _)| t.json["verdict"].as_str())
        .collect();
    assert_eq!(
        veredictos,
        BTreeSet::from(["passes", "to_review", "fails", "not_evaluable", "rejected"])
    );
    assert!(informe
        .casos
        .iter()
        .any(|(_, t, _)| t.json["code"] == "out_of_memory"));
}

#[test]
fn el_corredor_caza_una_cara_que_no_da_lo_que_dice_la_tabla() {
    let b = Banco::nuevo("corredor_mal");
    let mut tabla = leer_json(&tabla_falsa());
    let casos = tabla["cases"].as_array_mut().unwrap();
    casos.retain(|c| {
        c["id"] == "pasa"
            || c["id"] == "misma-peticion-mismo-recibo"
            || c["id"] == "otra-etiqueta-otro-id"
            || c["id"] == "argumentos-que-no-cumplen"
            || c["id"] == "extra-que-no-existe"
    });
    casos[0]["expected"]["code"] = json!("falla_simulada");
    casos[1]["expected"]["on_repeat"]["relaunched"] = json!(true);
    casos[2]["expected"]["id_other_than"] = json!("no-hay-tal-caso");
    // Un error con otro código, y un error donde la tabla espera un recibo.
    casos[3]["expected"]["error"] = json!("unreadable_input");
    casos[4]["expected"] = json!({ "verdict": "passes", "code": "done", "exit_code": 0 });
    let ruta = b.dir.join("tabla.json");
    std::fs::write(&ruta, tabla.to_string()).unwrap();
    let informe = corredor(ruta).correr();
    let texto = informe.fallos.join("\n");
    for esperado in [
        "pasa: terminal: code",
        "pasa: MCP: code",
        "relaunched",
        "no-hay-tal-caso",
        "argumentos-que-no-cumplen: terminal: la tabla espera el error \"unreadable_input\"",
        "argumentos-que-no-cumplen: MCP: la tabla espera el error \"unreadable_input\"",
        "extra-que-no-existe: terminal: la tabla espera un recibo",
        "extra-que-no-existe: MCP: la tabla espera un recibo",
    ] {
        assert!(texto.contains(esperado), "no cazó «{esperado}»:\n{texto}");
    }
}

/// El recibo se publica antes de borrar `tmp/`: con muchos temporales, quien copia la carpeta en cuanto tiene el recibo se
/// los encuentra a medio borrar. Es lo que tumbaba de vez en cuando las tablas con recibos de otra orden (D-181).
#[test]
fn copiar_un_trabajo_recien_acabado_espera_a_que_el_nucleo_lo_cierre() {
    let b = Banco::nuevo("copiar_trabajo");
    let base = b.base();
    let peticion = b.dir.join("request.json");
    let p = json!({ "format": "talos-request/1", "command": "operacion_falsa", "inputs": [],
                    "parameters": { "mode": "tmpdir", "files": 20000 } });
    std::fs::write(&peticion, p.to_string()).unwrap();
    let (salida, s) = b.talos(&["submit", peticion.to_str().unwrap()], &base);
    assert_eq!(salida, 0, "{s}");
    let id = s["job_id"].as_str().unwrap().to_string();
    let inicio = std::time::Instant::now();
    while b.talos(&["status", &id, "--wait", "5"], &base).1["format"] != "talos-receipt/1" {
        assert!(inicio.elapsed() < ESPERA_LARGA, "{id} no da su recibo");
    }
    let copia = b.dir.join("copia");
    publicar::copiar_trabajo(&b.carpeta_trabajo(&id), &copia);
    let mut hay: Vec<String> = std::fs::read_dir(&copia)
        .unwrap()
        .map(|e| e.unwrap().file_name().to_string_lossy().into_owned())
        .collect();
    hay.sort();
    assert!(hay.contains(&"receipt.json".to_string()), "{hay:?}");
    assert!(
        !hay.iter().any(|x| x == "tmp" || x.starts_with('.')),
        "{hay:?}"
    );
}

/// Las reglas de `contracts/pruebas/test_contratos.py` para una tabla: un código puede ser del núcleo
/// (`contracts/core/codes.json`) con su veredicto, y un caso de error lleva solo `error` y `salida: 3`.
#[test]
fn la_declaracion_y_la_tabla_de_prueba_cumplen_los_contratos() {
    let decl_texto =
        std::fs::read_to_string(ordenes_de_prueba().join("operacion_falsa.json")).unwrap();
    let orden = talos_contrato::Orden::leer("operacion_falsa.json", &decl_texto).unwrap();
    let decl: Value = serde_json::from_str(&decl_texto).unwrap();
    validar_con("contracts/command.schema.json", &decl);
    let tabla = leer_json(&tabla_falsa());
    assert_eq!(tabla["format"], "talos-cases/1");
    assert_eq!(tabla["command"], decl["name"]);
    let nucleo = leer_json(&raiz_repo().join("contracts/core/codes.json"));
    let salida = |v: &str| match v {
        "passes" | "to_review" => 0,
        "fails" => 1,
        _ => 2,
    };
    let casos = tabla["cases"].as_array().unwrap();
    let ids: Vec<&str> = casos.iter().map(|c| c["id"].as_str().unwrap()).collect();
    assert_eq!(
        ids.iter().collect::<BTreeSet<_>>().len(),
        ids.len(),
        "ids repetidos"
    );
    let base = valor_minimo(&decl["input"]);
    for c in casos {
        for k in ["id", "what_it_tests", "test_part", "request", "expected"] {
            assert!(c.get(k).is_some(), "{}: falta {k}", c["id"]);
        }
        let peticion = mezclar(&base, &c["request"]);
        let armada = orden.armar_peticion(&peticion, Path::new("/"));
        let e = &c["expected"];
        if e["error"] == "invalid_arguments" {
            assert!(
                armada.is_err(),
                "{}: la petición cumple la entrada",
                c["id"]
            );
        } else {
            armada.unwrap_or_else(|e| panic!("{}: la petición no cumple la entrada: {e}", c["id"]));
        }
        // Un error sin trabajo: un código de error del núcleo, salida 3 y nada más (contracts/README.md).
        if let Some(error) = e.get("error") {
            let claves: BTreeSet<&str> =
                e.as_object().unwrap().keys().map(|k| k.as_str()).collect();
            assert_eq!(
                claves,
                BTreeSet::from(["error", "exit_code"]),
                "{}",
                c["id"]
            );
            assert_eq!(e["exit_code"], 3, "{}", c["id"]);
            assert!(
                nucleo["codes"]
                    .as_array()
                    .unwrap()
                    .iter()
                    .any(|x| &x["code"] == error && x["verdict"] == "error"),
                "{}: {error} no es un error de codes.json",
                c["id"]
            );
        }
        if let Some(codigo) = e["code"].as_str() {
            let de_la_orden = decl["codes"]
                .as_array()
                .unwrap()
                .iter()
                .find(|x| x["code"] == codigo);
            let del_nucleo = nucleo["codes"]
                .as_array()
                .unwrap()
                .iter()
                .find(|x| x["code"] == codigo && x["verdict"] != "error");
            let declarado = de_la_orden
                .or(del_nucleo)
                .unwrap_or_else(|| panic!("{}: código {codigo} sin declarar", c["id"]));
            assert_eq!(declarado["verdict"], e["verdict"], "{}", c["id"]);
            assert_eq!(
                e["exit_code"],
                salida(e["verdict"].as_str().unwrap()),
                "{}",
                c["id"]
            );
        }
        if let Some(otro) = e["id_other_than"].as_str() {
            assert!(ids.contains(&otro), "{}: id_other_than {otro}", c["id"]);
        }
    }
}

#[test]
fn argumentos_malos_se_rechazan_igual_por_las_dos_caras_sin_lanzar_nada() {
    let b = Banco::nuevo("malos_dos_caras");
    let base = b.base();
    let mut s = b.servidor();
    let por_las_dos = [
        (json!({ "mode": "tarda", "excess": 1 }), "excess"),
        (json!({ "mode": "tarda", "seconds": "uno" }), "seconds"),
        (json!({ "mode": "nadar" }), "mode"),
        (json!({ "seconds": 1 }), "mode"),
        (
            json!({ "mode": "tarda", "test_part": "../fuera.stl" }),
            "test_part",
        ),
        (
            json!({ "mode": "tarda", "test_part": "a/../../fuera.stl" }),
            "test_part",
        ),
        (
            json!({ "mode": "tarda", "extras": ["/etc/hostname"] }),
            "extras",
        ),
    ];
    for (args, campo) in por_las_dos {
        let t = Corredor::por_terminal(&b, "operacion_falsa", &args, &base, PLAZO);
        let m = Corredor::por_mcp(&mut s, "operacion_falsa", &args, Some(&base), PLAZO);
        for (cara, c) in [("terminal", &t), ("MCP", &m)] {
            assert_eq!(c.tipo, Tipo::Error, "{cara} {args}: {}", c.json);
            assert_eq!(
                c.json["code"], "invalid_arguments",
                "{cara} {args}: {}",
                c.json
            );
            assert!(
                c.json["message"].as_str().unwrap().contains(campo),
                "{cara}: {}",
                c.json
            );
        }
        assert_eq!(t.salida, Some(3));
        assert_eq!(t.json["message"], m.json["message"], "{args}");
        assert_eq!(t.json["what_would_work"], m.json["what_would_work"]);
    }
    // La carpeta base solo se da por MCP (en la terminal es la carpeta actual). Relativa o fuera de las raíces, por su
    // texto: `base_folder_not_allowed` sin mirar el disco (D-038; antes, `invalid_arguments`). Dentro de la raíz
    // pero que no es una carpeta, o que no es texto o falta: `invalid_arguments`.
    let otro_fichero = base.join("probeta.stl");
    for (carpeta, codigo, dice) in [
        (
            Some(json!("relativa/sub")),
            "base_folder_not_allowed",
            "relativa/sub",
        ),
        (
            Some(json!("/no/existe/de/verdad")),
            "base_folder_not_allowed",
            "/no/existe/de/verdad",
        ),
        (
            Some(json!(otro_fichero)),
            "invalid_arguments",
            "base_folder",
        ),
        (Some(json!(7)), "invalid_arguments", "base_folder"),
        (None, "invalid_arguments", "base_folder"),
    ] {
        let mut a = json!({ "mode": "tarda" });
        if let Some(c) = carpeta.clone() {
            a["base_folder"] = c;
        }
        let m = Corredor::por_mcp(&mut s, "operacion_falsa", &a, None, PLAZO);
        assert_eq!(m.tipo, Tipo::Error, "{carpeta:?}: {}", m.json);
        assert_eq!(m.json["code"], codigo, "{carpeta:?}: {}", m.json);
        assert!(
            m.json["message"].as_str().unwrap().contains(dice),
            "{}",
            m.json
        );
    }
    for (campo, valor) in [
        ("wait_s", json!(31)),
        ("wait_s", json!(-1)),
        ("wait_s", json!("5")),
        ("retry", json!("sí")),
    ] {
        let mut a = json!({ "mode": "tarda" });
        a[campo] = valor.clone();
        let m = Corredor::por_mcp(&mut s, "operacion_falsa", &a, Some(&base), PLAZO);
        assert_eq!(
            m.json["code"], "invalid_arguments",
            "{campo}={valor}: {}",
            m.json
        );
        assert!(m.json["message"].as_str().unwrap().contains(campo));
    }
    assert_eq!(b.trabajos(), 0, "se lanzó algo con argumentos malos");
}

/// Que el comprobador del corto (`comun/corto.rs`) ve lo que tiene que ver: un corto bueno pasa, y cada forma de esconder
/// algo da un fallo que lo nombra.
#[test]
fn el_comprobador_del_corto_caza_lo_que_se_esconde() {
    let entero = json!({
        "format": "talos-receipt/1", "command": "o", "command_version": "1.0.0", "job_id": "a", "verdict": "fails",
        "code": "c", "message": "m", "complete": true, "scope": { "measured_on": "x", "does_not_cover": ["y"] },
        "context": { "detail_path": "/e" }, "inputs": [{ "role": "table", "path": "t/mia.json" }], "tools": [1], "thresholds": { "u": 1, "v": 2 },
        "data": {
            "to_review": [{ "type": "time", "text": "uno" }, { "type": "time", "text": "dos" }],
            "connections": [{ "connection": "a", "clamped": true }, { "connection": "b", "clamped": null }, { "connection": "c", "safety_factor": 0.5 },
                        { "connection": "d", "safety_factor": 9 }, { "connection": "e", "safety_factor": 1.5 }],
            "condition": { "log": "l", "level": "to_review" }
        }
    });
    let todo = |n: u64| json!({ "missing": n, "total": n });
    let bueno = json!({
        "format": "talos-short-receipt/1", "command": "o", "command_version": "1.0.0", "job_id": "a",
        "verdict": "fails", "code": "c", "message": "m", "complete": true,
        "scope": { "measured_on": "x", "does_not_cover": ["y"] }, "thresholds": { "u": 1 },
        "data": {
            "to_review": entero["data"]["to_review"],
            "connections": { "rows": [entero["data"]["connections"][1], entero["data"]["connections"][2]], "to_detail": 3,
                         "total": 5, "because": "sujetan", "condensed": [{ "connection": "a" }],
                         "tightest": { "connection": "e", "safety_factor": 1.5 } },
            "condition": { "level": "to_review" }
        },
        "receipt": { "path": "/e/receipt.json" },
        "non_default": [{ "argument": "table", "value": "t/mia.json", "default": "la de la orden" }],
        "to_detail": {
            "context": todo(1), "inputs": todo(1), "tools": todo(1), "thresholds": { "missing": 1, "total": 2 },
            "data.connections": { "missing": 3, "total": 5 }, "data.condition": { "missing": 1, "total": 2 }
        }
    });
    assert_eq!(comprobar_corto(&entero, &bueno), Vec::<String>::new());
    let a_mirar = json!([{ "type": "time", "text": "uno" }]);
    for (donde, valor, nombra) in [
        ("/data/to_review", a_mirar, "data.to_review"),
        (
            "/data/connections/rows",
            json!([{ "connection": "c", "safety_factor": 0.5 }]),
            "data.connections.1",
        ),
        (
            "/data/connections/rows",
            json!([{ "connection": "b", "clamped": null }]),
            "data.connections.2",
        ),
        (
            "/data/connections/rows/0/clamped",
            json!(true),
            "data.connections",
        ),
        ("/data/connections/to_detail", json!(0), "data.connections"),
        ("/data/condition", json!({}), "data.condition"),
        (
            "/to_detail/thresholds",
            json!({ "missing": 2, "total": 2 }),
            "thresholds",
        ),
        ("/to_detail/data.condition", Value::Null, "data.condition"),
        ("/non_default", json!([]), "t/mia.json"),
        ("/non_default/0/value", json!("t/otra.json"), "t/mia.json"),
        ("/data/connections/tightest", Value::Null, "más justa"),
        (
            "/data/connections/tightest",
            json!({ "connection": "d", "safety_factor": 9 }),
            "más justa",
        ),
        (
            "/data/connections/tightest/connection",
            json!("a"),
            "data.connections",
        ),
        ("/scope/does_not_cover", json!([]), "scope"),
        ("/verdict", json!("to_review"), "verdict"),
        ("/data/condition/new", Value::Null, "data.condition"),
    ] {
        let mut malo = bueno.clone();
        match malo.pointer_mut(donde) {
            Some(v) => *v = valor.clone(),
            None => malo["data"]["condition"]["new"] = json!("inventado"),
        }
        let fallos = comprobar_corto(&entero, &malo);
        assert!(
            fallos.iter().any(|f| f.contains(nombra)),
            "{donde} = {valor} no se ve: {fallos:?}"
        );
    }
    // Qué filas pueden salir de una lista, con un coeficiente mínimo de 2 y un margen mínimo de 1 (no lo trae).
    for (fila, puede) in [
        (json!({ "safety_factor": 2.0, "margin": 1.0 }), true),
        (json!({ "safety_factor": 1.9 }), false),
        (json!({ "safety_factor": null, "demand": 0.0 }), true),
        (json!({ "safety_factor": null, "demand": 0.1 }), false),
        (json!({ "safety_factor": null }), false),
        (json!({ "margin": 0.9 }), false),
        (json!({ "mass_g": null }), false),
        (json!({ "dentro": [{ "goes_in": null }] }), false),
        (json!({ "met": true, "mass_g": 3 }), true),
    ] {
        let mut e = entero.clone();
        e["data"] = json!({ "lista": [fila] });
        e["thresholds"] = json!({ "min_safety_factor": { "value": 2.0, "origin": "proposal" } });
        let mut c = bueno.clone();
        c["data"] = json!({ "lista": { "rows": [], "to_detail": 1, "total": 1, "because": "pasan", "condensed": [fila] } });
        c["thresholds"] = e["thresholds"].clone();
        c["to_detail"] = json!({ "context": todo(1), "inputs": todo(1), "tools": todo(1), "data.lista": todo(1) });
        let fallos = comprobar_corto(&e, &c);
        assert_eq!(fallos.is_empty(), puede, "{fila}: {fallos:?}");
    }
}
