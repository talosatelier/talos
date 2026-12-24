//! La orden genérica `talos <orden> <arguments.json | ->` y `talos explain`, con el binario ensamblado y las
//! declaraciones de prueba de `core/pruebas/commands/` (TALOS_EXTRA_COMMANDS).

mod comun;

use std::io::Write;
use std::path::Path;
use std::process::Stdio;
use std::time::Duration;

use comun::*;
use serde_json::{json, Value};

/// Lo medido el 28-11: `submit` 24–46 ms con la batería entera; la orden genérica lee además las declaraciones.
const ORDEN_SIN_ESPERAR_MAX: Duration = Duration::from_millis(300);

fn banco(nombre: &str) -> Banco {
    let mut b = Banco::nuevo(nombre);
    b.env_extra.push((
        "TALOS_EXTRA_COMMANDS".into(),
        ordenes_de_prueba().to_string_lossy().into_owned(),
    ));
    std::fs::write(b.dir.join("probeta.stl"), b"solid probeta\nendsolid\n").unwrap();
    b
}

fn argumentos(b: &Banco, v: &Value) -> String {
    b.peticion_texto(&v.to_string())
        .to_string_lossy()
        .into_owned()
}

fn trabajos(b: &Banco) -> usize {
    std::fs::read_dir(b.estado.join("jobs"))
        .map(|d| d.count())
        .unwrap_or(0)
}

#[test]
fn la_orden_generica_monta_la_peticion_lanza_y_espera_hasta_acabar() {
    let b = banco("generica");
    let a = argumentos(
        &b,
        &json!({ "mode": "tarda", "seconds": 0.3, "test_part": "probeta.stl", "etiqueta": "x" }),
    );
    let s = b.talos_con_limite(&["operacion-falsa", &a, "--until-done"], ESPERA_LARGA);
    assert_eq!(s.codigo, 0, "{}", s.json);
    assert_eq!(s.json["format"], "talos-receipt/1");
    assert_eq!(s.json["code"], "done");
    assert_eq!(s.json["data"]["etiqueta"], "x");
    assert_eq!(s.json["inputs"][0]["role"], "test_part");
    assert_eq!(s.json["inputs"][0]["path"], "probeta.stl");
    assert_eq!(
        s.json["context"]["base_folder"],
        b.dir.canonicalize().unwrap().to_str().unwrap()
    );
    // Es la misma petición que se habría escrito a mano para `talos submit`: el mismo trabajo.
    let p = b.peticion_texto(
        &json!({ "format": "talos-request/1", "command": "operacion_falsa",
            "inputs": [{ "role": "test_part", "path": "probeta.stl" }],
            "parameters": { "mode": "tarda", "seconds": 0.3, "etiqueta": "x" } })
        .to_string(),
    );
    let l = b.talos(&["submit", p.to_str().unwrap()]);
    assert_eq!(l.json["job_id"], s.json["job_id"], "{}", l.json);
    assert_eq!(l.json, s.json);
    // El nombre con guion bajo es la misma orden.
    let otra = b.talos(&["operacion_falsa", &a]);
    assert_eq!(otra.json, s.json);
}

#[test]
fn sin_esperar_vuelve_enseguida_con_el_estado_y_sale_con_cero() {
    let b = banco("generica_sin_esperar");
    let a = argumentos(&b, &json!({ "mode": "tarda", "seconds": 3 }));
    let s = b.talos(&["operacion_falsa", &a]);
    assert_eq!(
        s.codigo, 0,
        "accepted and without a receipt: 0 (D-022): {}",
        s.json
    );
    assert_eq!(s.json["format"], "talos-status/1");
    eprintln!("measured: generic command without waiting {:?}", s.duracion);
    assert!(
        s.duracion < umbral(ORDEN_SIN_ESPERAR_MAX),
        "it took {:?} (threshold {:?})",
        s.duracion,
        umbral(ORDEN_SIN_ESPERAR_MAX)
    );
    let id = s.json["job_id"].as_str().unwrap().to_string();
    let e = b.talos(&["operacion_falsa", &a, "--wait", "0.5"]);
    assert_eq!(e.codigo, 0, "{}", e.json);
    assert_eq!(e.json["job_id"], id.as_str());
    assert!(e.duracion >= Duration::from_millis(450), "{:?}", e.duracion);
    // Por la entrada estándar.
    let mut c = b.orden(&["operacion_falsa", "-", "--wait", "10"]);
    c.stdin(Stdio::piped()).stdout(Stdio::piped());
    let mut hijo = c.spawn().unwrap();
    hijo.stdin
        .take()
        .unwrap()
        .write_all(
            json!({ "seconds": 3, "mode": "tarda" })
                .to_string()
                .as_bytes(),
        )
        .unwrap();
    let out = hijo.wait_with_output().unwrap();
    let v: Value = serde_json::from_slice(&out.stdout).unwrap();
    validar_recibo(&v);
    assert_eq!(v["job_id"], id.as_str());
    assert_eq!(out.status.code(), Some(0));
}

#[test]
fn el_veredicto_da_el_codigo_de_salida_de_la_orden_generica() {
    let b = banco("generica_salidas");
    std::fs::write(b.dir.join("mala.stl"), b"no soy un stl").unwrap();
    for (args, veredicto, codigo, salida) in [
        (
            json!({ "mode": "to_review" }),
            "to_review",
            "hecho_con_a_mirar",
            0,
        ),
        (json!({ "mode": "fails" }), "fails", "falla_simulada", 1),
        (
            json!({ "mode": "not_measured" }),
            "not_evaluable",
            "not_measured",
            2,
        ),
        (
            json!({ "mode": "tarda", "test_part": "mala.stl" }),
            "rejected",
            "probeta_no_valida",
            2,
        ),
    ] {
        let a = argumentos(&b, &args);
        let s = b.talos_con_limite(&["operacion_falsa", &a, "--until-done"], ESPERA_LARGA);
        assert_eq!(s.json["verdict"], veredicto, "{args} → {}", s.json);
        assert_eq!(s.json["code"], codigo, "{args} → {}", s.json);
        assert_eq!(s.codigo, salida, "{args} → {}", s.json);
    }
}

#[test]
fn argumentos_malos_se_rechazan_con_codigo_y_que_si_funcionaria_sin_lanzar_nada() {
    let b = banco("generica_malos");
    let casos = [
        (json!({ "mode": "tarda", "excess": 1 }), "excess"),
        (json!({ "mode": "tarda", "seconds": "tres" }), "seconds"),
        (json!({ "mode": "volar" }), "mode"),
        (json!({}), "mode"),
        (
            json!({ "mode": "tarda", "test_part": "../fuera.stl" }),
            "test_part",
        ),
        (
            json!({ "mode": "tarda", "test_part": "/etc/hostname" }),
            "test_part",
        ),
        (
            json!({ "mode": "tarda", "extras": ["a/../../b"] }),
            "extras",
        ),
        (json!(["mode"]), "JSON object"),
    ];
    for (args, campo) in casos {
        let a = argumentos(&b, &args);
        let s = b.talos(&["operacion_falsa", &a]);
        assert_eq!(s.codigo, 3, "{args} → {}", s.json);
        assert_eq!(s.json["code"], "invalid_arguments", "{args} → {}", s.json);
        assert!(
            s.json["message"].as_str().unwrap().contains(campo),
            "{args} → {}",
            s.json
        );
        assert!(s.json["what_would_work"].is_string(), "{}", s.json);
    }
    for texto in [
        "{",
        "\u{0}\u{7f}",
        r#"{"mode":"tarda","mode":"fails"}"#,
        r#"{"mode":"tarda","seconds":0.30000000000000000001}"#,
    ] {
        let a = b.peticion_texto(texto);
        let s = b.talos(&["operacion_falsa", a.to_str().unwrap()]);
        assert_eq!(
            s.json["code"], "invalid_arguments",
            "{texto:?} → {}",
            s.json
        );
    }
    assert_eq!(trabajos(&b), 0, "something was launched with bad arguments");
    // Un fichero que no existe lo dice el núcleo al lanzar, igual que con `talos submit`.
    let a = argumentos(
        &b,
        &json!({ "mode": "tarda", "test_part": "no/existe.stl" }),
    );
    let s = b.talos(&["operacion_falsa", &a]);
    assert_eq!(s.json["code"], "unreadable_input", "{}", s.json);
    assert_eq!(trabajos(&b), 0);
}

#[test]
fn usos_raros_de_la_orden_generica_son_uso_incorrecto() {
    let b = banco("generica_uso");
    let a = argumentos(&b, &json!({ "mode": "tarda" }));
    for args in [
        vec!["operacion_falsa"],
        vec!["operacion_falsa", &a, "--wait", "31"],
        vec!["operacion_falsa", &a, "--wait", "-1"],
        vec!["operacion_falsa", &a, "--wait", "x"],
        vec!["operacion_falsa", &a, "--wait"],
        vec!["operacion_falsa", &a, "--wait", "1", "--until-done"],
        vec!["operacion_falsa", &a, "--inventada"],
        vec!["operacion_falsa", &a, &a],
        vec!["orden_que_no_existe", &a],
        vec!["explain", "operacion_falsa", "otra"],
    ] {
        let s = b.talos(&args);
        assert_eq!(s.codigo, 3, "{args:?} → {}", s.json);
        assert_eq!(s.json["code"], "incorrect_usage", "{args:?} → {}", s.json);
    }
    // B2: `explain` de una orden que no existe es un argumento malo, igual que por MCP, con la lista de las que hay.
    let s = b.talos(&["explain", "orden_que_no_existe"]);
    assert_eq!(
        (s.codigo, s.json["code"].as_str()),
        (3, Some("invalid_arguments")),
        "{}",
        s.json
    );
    let m = s.json["message"].as_str().unwrap();
    assert!(m.contains("operacion_falsa") && m.contains("prints"), "{m}");
    assert_eq!(trabajos(&b), 0);
}

#[test]
fn una_orden_declarada_sin_ejecutor_o_con_otra_version_da_un_error_claro() {
    let b = banco("generica_sin_ejecutor");
    let a = argumentos(&b, &json!({ "mode": "tarda" }));
    let mut e = ejecutores(1, 200, 60);
    e["commands"]["operacion_falsa"]["version"] = json!("0.2.0");
    b.poner_ejecutores(&e);
    for args in [vec!["operacion_falsa", &a], vec!["explain"]] {
        let s = b.talos(&args);
        assert_eq!(
            s.json["code"], "command_without_executor",
            "{args:?} → {}",
            s.json
        );
        let m = s.json["message"].as_str().unwrap();
        assert!(m.contains("0.2.0") && m.contains("0.1.0"), "{m}");
    }
    e["commands"] = json!({});
    b.poner_ejecutores(&e);
    let s = b.talos(&["operacion_falsa", &a]);
    assert_eq!(s.json["code"], "command_without_executor", "{}", s.json);
    // se_imprime está declarada en contracts/ y no tiene ejecutor aquí.
    let s = b.talos(&["prints", &a]);
    assert_eq!(s.json["code"], "command_without_executor", "{}", s.json);
    assert!(s.json["message"].as_str().unwrap().contains("prints"));
    assert_eq!(trabajos(&b), 0);
}

#[test]
fn declaraciones_extra_que_no_valen_no_dejan_arrancar_nada() {
    let mut b = banco("generica_decl_rotas");
    let dir = b.dir.join("decl");
    std::fs::create_dir_all(&dir).unwrap();
    std::fs::write(dir.join("rota.json"), "{").unwrap();
    b.env_extra = vec![("TALOS_EXTRA_COMMANDS".into(), dir.to_string_lossy().into())];
    let a = argumentos(&b, &json!({ "mode": "tarda" }));
    for args in [vec!["operacion_falsa", &a], vec!["explain"]] {
        let s = b.talos(&args);
        assert_eq!(s.codigo, 3);
        assert_eq!(s.json["code"], "invalid_declarations", "{}", s.json);
        assert!(s.json["message"].as_str().unwrap().contains("rota.json"));
    }
}

/// Lo que `explicar <orden>` tiene que decir, sacado a mano del fichero de la declaración.
fn explicacion_esperada(decl: &Value) -> (Vec<Value>, Value) {
    let props = decl["input"]["properties"].as_object().unwrap();
    let obligatorios = decl["input"]["required"]
        .as_array()
        .cloned()
        .unwrap_or_default();
    let mut nombres: Vec<&String> = props.keys().collect();
    nombres.sort();
    let campos = nombres
        .into_iter()
        .map(|n| {
            let mut esquema = props[n].clone();
            for dicho_fuera in ["description", "x-role", "x-receipt-of"] {
                esquema.as_object_mut().unwrap().remove(dicho_fuera);
            }
            json!({ "field": n, "description": props[n]["description"], "required": obligatorios.contains(&json!(n)),
                "file": props[n].get("x-role").is_some(), "schema": esquema })
        })
        .collect();
    (campos, codigos_por_veredicto(decl))
}

/// Veredicto → sus códigos sin los retirados, en el orden de la declaración.
fn codigos_por_veredicto(decl: &Value) -> Value {
    let mut v = json!({});
    for c in decl["codes"].as_array().unwrap() {
        if c["retired"] != true {
            let lista = &mut v[c["verdict"].as_str().unwrap()];
            let mut nombres = lista.as_array().cloned().unwrap_or_default();
            nombres.push(c["code"].clone());
            *lista = json!(nombres);
        }
    }
    v
}

fn comprobar_explicar(b: &Banco, decl: &Value) {
    let s = b.talos(&["explain", "operacion-falsa"]);
    assert_eq!(s.codigo, 0, "{}", s.json);
    validar_con("contracts/core/explanation.schema.json", &s.json);
    let o = &s.json["command"];
    for k in ["name", "version", "description", "flags"] {
        assert_eq!(o[k], decl[k], "{k}");
    }
    assert_eq!(o["available"], true);
    let (campos, codigos) = explicacion_esperada(decl);
    assert_eq!(o["fields"], Value::Array(campos));
    assert_eq!(o["codes"], codigos);
    // Lo demás, entero y a petición; y la respuesta corta dice cómo.
    let mas = s.json["more"].as_str().unwrap();
    let nucleo = leer_json(&raiz_repo().join("contracts/core/codes.json"));
    for (parte, entera) in [
        ("codes", &decl["codes"]),
        ("data", &decl["data"]),
        ("core_codes", &nucleo["codes"]),
    ] {
        assert!(
            mas.contains(parte),
            "it is not said how to ask for “{parte}”: {mas}"
        );
        let d = b.talos(&["explain", "operacion-falsa", "--detail", parte]);
        assert_eq!(d.codigo, 0, "{}", d.json);
        validar_con("contracts/core/explanation.schema.json", &d.json);
        assert_eq!(&d.json[parte], entera, "{parte}");
    }
    // Los del núcleo son de todas: no hace falta nombrar ninguna.
    let d = b.talos(&["explain", "--detail", "core_codes"]);
    assert_eq!(d.json["core_codes"], nucleo["codes"]);
}

#[test]
fn explicar_dice_lo_que_dice_la_declaracion_y_cambia_con_ella() {
    let mut b = banco("explain");
    let lista = b.talos(&["explain"]);
    assert_eq!(lista.codigo, 0, "{}", lista.json);
    validar_con("contracts/core/explanation.schema.json", &lista.json);
    let nombres: Vec<&str> = lista.json["commands"]
        .as_array()
        .unwrap()
        .iter()
        .map(|o| o["name"].as_str().unwrap())
        .collect();
    assert_eq!(nombres, ["operacion_falsa"], "{}", lista.json);
    assert!(lista.json["without_executor"]
        .as_array()
        .unwrap()
        .contains(&json!("prints")));

    let original = leer_json(&ordenes_de_prueba().join("operacion_falsa.json"));
    comprobar_explicar(&b, &original);

    // Otra declaración de prueba: otra descripción, otra frase, un campo más que es un fichero.
    let dir = b.dir.join("decl");
    std::fs::create_dir_all(&dir).unwrap();
    let mut cambiada = original.clone();
    cambiada["description"] = json!("Descripción cambiada para la prueba.");
    cambiada["codes"][0]["sentence"] = json!("Otra frase: {x}.");
    cambiada["input"]["properties"]["rules"] =
        json!({ "description": "Reglas de la prueba.", "type": "string", "x-role": "rules" });
    std::fs::write(dir.join("operacion_falsa.json"), cambiada.to_string()).unwrap();
    b.env_extra = vec![("TALOS_EXTRA_COMMANDS".into(), dir.to_string_lossy().into())];
    comprobar_explicar(&b, &cambiada);
    let s = b.talos(&["explain", "operacion_falsa"]);
    assert_ne!(s.json["command"]["description"], original["description"]);
    let lista = b.talos(&["explain"]);
    assert_eq!(
        lista.json["commands"][0]["description"],
        cambiada["description"]
    );
}

#[test]
fn explicar_una_orden_sin_ejecutor_dice_que_no_esta_disponible() {
    let b = banco("explicar_sin_ejecutor");
    let s = b.talos(&["explain", "prints"]);
    assert_eq!(s.codigo, 0, "{}", s.json);
    assert_eq!(s.json["command"]["available"], false);
    let decl = leer_json(&raiz_repo().join("contracts/commands/prints.json"));
    assert_eq!(s.json["command"]["codes"], codigos_por_veredicto(&decl));
    let piezas = s.json["command"]["fields"]
        .as_array()
        .unwrap()
        .iter()
        .find(|c| c["field"] == "parts")
        .unwrap();
    assert_eq!(piezas["file"], true);
}

#[test]
fn los_ficheros_de_la_orden_generica_se_leen_desde_la_carpeta_actual() {
    let b = banco("generica_cwd");
    let sub = b.dir.join("sub");
    std::fs::create_dir_all(&sub).unwrap();
    std::fs::write(sub.join("probeta.stl"), b"solid de sub\n").unwrap();
    let a = argumentos(&b, &json!({ "mode": "tarda", "test_part": "probeta.stl" }));
    let mut c = b.orden(&["operacion_falsa", &a, "--until-done"]);
    c.current_dir(&sub);
    let s = salida_con_limite(c, ESPERA_LARGA);
    assert_eq!(s.json["code"], "done", "{}", s.json);
    assert_eq!(
        s.json["inputs"][0]["sha256"],
        talos_contrato::sha256_hex(b"solid de sub\n")
    );
    assert_eq!(
        Path::new(s.json["context"]["base_folder"].as_str().unwrap()),
        sub.canonicalize().unwrap()
    );
}

/// D-123: quien tiene que escribir un conjunto pide sus campos a una orden que lo lee; las demás dicen cuáles son.
#[test]
fn explicar_da_los_campos_del_conjunto_en_las_ordenes_que_lo_leen() {
    let b = banco("explicar-conjunto");
    let version = |o: &str| {
        leer_json(&raiz_repo().join(format!("contracts/commands/{o}.json")))["version"].clone()
    };
    for orden in ["fits", "simulate", "holds"] {
        let s = b.talos(&["explain", orden, "--detail", "assembly"]);
        assert_eq!(s.codigo, 0, "{}", s.json);
        validar_con("contracts/core/explanation.schema.json", &s.json);
        assert_eq!(
            s.json["command"],
            json!({ "name": orden, "version": version(orden) })
        );
        assert_eq!(s.json["assembly"]["format"], "talos-assembly/1");
        assert!(s.json["assembly"]["parts"][0]["placement"]["position_mm"].is_string());
        // Y se dice que se puede pedir, solo donde se puede.
        let mas = b.talos(&["explain", orden]).json["more"].to_string();
        assert!(mas.contains("`assembly`"), "{orden}: {mas}");
    }
    let s = b.talos(&["explain", "measure", "--detail", "assembly"]);
    assert_eq!(
        (s.codigo, &s.json["code"]),
        (3, &json!("invalid_arguments"))
    );
    let m = s.json["message"].as_str().unwrap();
    assert!(m.contains("fits, holds, simulate"), "{m}");
    let mas = b.talos(&["explain", "measure"]).json["more"].to_string();
    assert!(!mas.contains("`assembly`"), "{mas}");
    let s = b.talos(&["explain", "--detail", "assembly"]);
    assert!(
        s.json["message"]
            .as_str()
            .unwrap()
            .contains("`command` is missing"),
        "{}",
        s.json
    );
}
