//! La orden genérica `talos <orden> <argumentos.json | ->` y `talos explicar`, con el binario ensamblado y las
//! declaraciones de prueba de `core/pruebas/ordenes/` (TALOS_ORDENES_EXTRA).

mod comun;

use std::io::Write;
use std::path::Path;
use std::process::Stdio;
use std::time::Duration;

use comun::*;
use serde_json::{json, Value};

/// Lo medido el 28-11: `lanzar` 24–46 ms con la batería entera; la orden genérica lee además las declaraciones.
const ORDEN_SIN_ESPERAR_MAX: Duration = Duration::from_millis(300);

fn banco(nombre: &str) -> Banco {
    let mut b = Banco::nuevo(nombre);
    b.env_extra.push((
        "TALOS_ORDENES_EXTRA".into(),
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
    std::fs::read_dir(b.estado.join("trabajos"))
        .map(|d| d.count())
        .unwrap_or(0)
}

#[test]
fn la_orden_generica_monta_la_peticion_lanza_y_espera_hasta_acabar() {
    let b = banco("generica");
    let a = argumentos(
        &b,
        &json!({ "modo": "tarda", "segundos": 0.3, "probeta": "probeta.stl", "etiqueta": "x" }),
    );
    let s = b.talos_con_limite(&["operacion-falsa", &a, "--hasta-acabar"], ESPERA_LARGA);
    assert_eq!(s.codigo, 0, "{}", s.json);
    assert_eq!(s.json["formato"], "talos-recibo/1");
    assert_eq!(s.json["codigo"], "hecho");
    assert_eq!(s.json["datos"]["etiqueta"], "x");
    assert_eq!(s.json["entradas"][0]["papel"], "probeta");
    assert_eq!(s.json["entradas"][0]["ruta"], "probeta.stl");
    assert_eq!(
        s.json["contexto"]["carpeta_base"],
        b.dir.canonicalize().unwrap().to_str().unwrap()
    );
    // Es la misma petición que se habría escrito a mano para `talos lanzar`: el mismo trabajo.
    let p = b.peticion_texto(
        &json!({ "formato": "talos-peticion/1", "orden": "operacion_falsa",
            "entradas": [{ "papel": "probeta", "ruta": "probeta.stl" }],
            "parametros": { "modo": "tarda", "segundos": 0.3, "etiqueta": "x" } })
        .to_string(),
    );
    let l = b.talos(&["lanzar", p.to_str().unwrap()]);
    assert_eq!(l.json["id_trabajo"], s.json["id_trabajo"], "{}", l.json);
    assert_eq!(l.json, s.json);
    // El nombre con guion bajo es la misma orden.
    let otra = b.talos(&["operacion_falsa", &a]);
    assert_eq!(otra.json, s.json);
}

#[test]
fn sin_esperar_vuelve_enseguida_con_el_estado_y_sale_con_cero() {
    let b = banco("generica_sin_esperar");
    let a = argumentos(&b, &json!({ "modo": "tarda", "segundos": 3 }));
    let s = b.talos(&["operacion_falsa", &a]);
    assert_eq!(
        s.codigo, 0,
        "accepted and without a receipt: 0 (D-022): {}",
        s.json
    );
    assert_eq!(s.json["formato"], "talos-estado/1");
    eprintln!("measured: generic command without waiting {:?}", s.duracion);
    assert!(
        s.duracion < umbral(ORDEN_SIN_ESPERAR_MAX),
        "it took {:?} (threshold {:?})",
        s.duracion,
        umbral(ORDEN_SIN_ESPERAR_MAX)
    );
    let id = s.json["id_trabajo"].as_str().unwrap().to_string();
    let e = b.talos(&["operacion_falsa", &a, "--esperar", "0.5"]);
    assert_eq!(e.codigo, 0, "{}", e.json);
    assert_eq!(e.json["id_trabajo"], id.as_str());
    assert!(e.duracion >= Duration::from_millis(450), "{:?}", e.duracion);
    // Por la entrada estándar.
    let mut c = b.orden(&["operacion_falsa", "-", "--esperar", "10"]);
    c.stdin(Stdio::piped()).stdout(Stdio::piped());
    let mut hijo = c.spawn().unwrap();
    hijo.stdin
        .take()
        .unwrap()
        .write_all(
            json!({ "segundos": 3, "modo": "tarda" })
                .to_string()
                .as_bytes(),
        )
        .unwrap();
    let out = hijo.wait_with_output().unwrap();
    let v: Value = serde_json::from_slice(&out.stdout).unwrap();
    validar_recibo(&v);
    assert_eq!(v["id_trabajo"], id.as_str());
    assert_eq!(out.status.code(), Some(0));
}

#[test]
fn el_veredicto_da_el_codigo_de_salida_de_la_orden_generica() {
    let b = banco("generica_salidas");
    std::fs::write(b.dir.join("mala.stl"), b"no soy un stl").unwrap();
    for (args, veredicto, codigo, salida) in [
        (
            json!({ "modo": "a_mirar" }),
            "a_mirar",
            "hecho_con_a_mirar",
            0,
        ),
        (json!({ "modo": "falla" }), "falla", "falla_simulada", 1),
        (
            json!({ "modo": "sin_medir" }),
            "no_evaluable",
            "sin_medir",
            2,
        ),
        (
            json!({ "modo": "tarda", "probeta": "mala.stl" }),
            "rechazado",
            "probeta_no_valida",
            2,
        ),
    ] {
        let a = argumentos(&b, &args);
        let s = b.talos_con_limite(&["operacion_falsa", &a, "--hasta-acabar"], ESPERA_LARGA);
        assert_eq!(s.json["veredicto"], veredicto, "{args} → {}", s.json);
        assert_eq!(s.json["codigo"], codigo, "{args} → {}", s.json);
        assert_eq!(s.codigo, salida, "{args} → {}", s.json);
    }
}

#[test]
fn argumentos_malos_se_rechazan_con_codigo_y_que_si_funcionaria_sin_lanzar_nada() {
    let b = banco("generica_malos");
    let casos = [
        (json!({ "modo": "tarda", "sobra": 1 }), "sobra"),
        (json!({ "modo": "tarda", "segundos": "tres" }), "segundos"),
        (json!({ "modo": "volar" }), "modo"),
        (json!({}), "modo"),
        (
            json!({ "modo": "tarda", "probeta": "../fuera.stl" }),
            "probeta",
        ),
        (
            json!({ "modo": "tarda", "probeta": "/etc/hostname" }),
            "probeta",
        ),
        (
            json!({ "modo": "tarda", "extras": ["a/../../b"] }),
            "extras",
        ),
        (json!(["modo"]), "JSON object"),
    ];
    for (args, campo) in casos {
        let a = argumentos(&b, &args);
        let s = b.talos(&["operacion_falsa", &a]);
        assert_eq!(s.codigo, 3, "{args} → {}", s.json);
        assert_eq!(
            s.json["codigo"], "argumentos_invalidos",
            "{args} → {}",
            s.json
        );
        assert!(
            s.json["mensaje"].as_str().unwrap().contains(campo),
            "{args} → {}",
            s.json
        );
        assert!(s.json["que_si_funcionaria"].is_string(), "{}", s.json);
    }
    for texto in [
        "{",
        "\u{0}\u{7f}",
        r#"{"modo":"tarda","modo":"falla"}"#,
        r#"{"modo":"tarda","segundos":0.30000000000000000001}"#,
    ] {
        let a = b.peticion_texto(texto);
        let s = b.talos(&["operacion_falsa", a.to_str().unwrap()]);
        assert_eq!(
            s.json["codigo"], "argumentos_invalidos",
            "{texto:?} → {}",
            s.json
        );
    }
    assert_eq!(trabajos(&b), 0, "something was launched with bad arguments");
    // Un fichero que no existe lo dice el núcleo al lanzar, igual que con `talos lanzar`.
    let a = argumentos(&b, &json!({ "modo": "tarda", "probeta": "no/existe.stl" }));
    let s = b.talos(&["operacion_falsa", &a]);
    assert_eq!(s.json["codigo"], "entrada_ilegible", "{}", s.json);
    assert_eq!(trabajos(&b), 0);
}

#[test]
fn usos_raros_de_la_orden_generica_son_uso_incorrecto() {
    let b = banco("generica_uso");
    let a = argumentos(&b, &json!({ "modo": "tarda" }));
    for args in [
        vec!["operacion_falsa"],
        vec!["operacion_falsa", &a, "--esperar", "31"],
        vec!["operacion_falsa", &a, "--esperar", "-1"],
        vec!["operacion_falsa", &a, "--esperar", "x"],
        vec!["operacion_falsa", &a, "--esperar"],
        vec!["operacion_falsa", &a, "--esperar", "1", "--hasta-acabar"],
        vec!["operacion_falsa", &a, "--inventada"],
        vec!["operacion_falsa", &a, &a],
        vec!["orden_que_no_existe", &a],
        vec!["explicar", "operacion_falsa", "otra"],
    ] {
        let s = b.talos(&args);
        assert_eq!(s.codigo, 3, "{args:?} → {}", s.json);
        assert_eq!(s.json["codigo"], "uso_incorrecto", "{args:?} → {}", s.json);
    }
    // B2: `explicar` de una orden que no existe es un argumento malo, igual que por MCP, con la lista de las que hay.
    let s = b.talos(&["explicar", "orden_que_no_existe"]);
    assert_eq!(
        (s.codigo, s.json["codigo"].as_str()),
        (3, Some("argumentos_invalidos")),
        "{}",
        s.json
    );
    let m = s.json["mensaje"].as_str().unwrap();
    assert!(
        m.contains("operacion_falsa") && m.contains("se_imprime"),
        "{m}"
    );
    assert_eq!(trabajos(&b), 0);
}

#[test]
fn una_orden_declarada_sin_ejecutor_o_con_otra_version_da_un_error_claro() {
    let b = banco("generica_sin_ejecutor");
    let a = argumentos(&b, &json!({ "modo": "tarda" }));
    let mut e = ejecutores(1, 200, 60);
    e["ordenes"]["operacion_falsa"]["version"] = json!("0.2.0");
    b.poner_ejecutores(&e);
    for args in [vec!["operacion_falsa", &a], vec!["explicar"]] {
        let s = b.talos(&args);
        assert_eq!(
            s.json["codigo"], "orden_sin_ejecutor",
            "{args:?} → {}",
            s.json
        );
        let m = s.json["mensaje"].as_str().unwrap();
        assert!(m.contains("0.2.0") && m.contains("0.1.0"), "{m}");
    }
    e["ordenes"] = json!({});
    b.poner_ejecutores(&e);
    let s = b.talos(&["operacion_falsa", &a]);
    assert_eq!(s.json["codigo"], "orden_sin_ejecutor", "{}", s.json);
    // se_imprime está declarada en contracts/ y no tiene ejecutor aquí.
    let s = b.talos(&["se-imprime", &a]);
    assert_eq!(s.json["codigo"], "orden_sin_ejecutor", "{}", s.json);
    assert!(s.json["mensaje"].as_str().unwrap().contains("se_imprime"));
    assert_eq!(trabajos(&b), 0);
}

#[test]
fn declaraciones_extra_que_no_valen_no_dejan_arrancar_nada() {
    let mut b = banco("generica_decl_rotas");
    let dir = b.dir.join("decl");
    std::fs::create_dir_all(&dir).unwrap();
    std::fs::write(dir.join("rota.json"), "{").unwrap();
    b.env_extra = vec![("TALOS_ORDENES_EXTRA".into(), dir.to_string_lossy().into())];
    let a = argumentos(&b, &json!({ "modo": "tarda" }));
    for args in [vec!["operacion_falsa", &a], vec!["explicar"]] {
        let s = b.talos(&args);
        assert_eq!(s.codigo, 3);
        assert_eq!(s.json["codigo"], "declaraciones_invalidas", "{}", s.json);
        assert!(s.json["mensaje"].as_str().unwrap().contains("rota.json"));
    }
}

/// Lo que `explicar <orden>` tiene que decir, sacado a mano del fichero de la declaración.
fn explicacion_esperada(decl: &Value) -> (Vec<Value>, Value) {
    let props = decl["entrada"]["properties"].as_object().unwrap();
    let obligatorios = decl["entrada"]["required"]
        .as_array()
        .cloned()
        .unwrap_or_default();
    let mut nombres: Vec<&String> = props.keys().collect();
    nombres.sort();
    let campos = nombres
        .into_iter()
        .map(|n| {
            let mut esquema = props[n].clone();
            for dicho_fuera in ["description", "x-papel", "x-recibo-de"] {
                esquema.as_object_mut().unwrap().remove(dicho_fuera);
            }
            json!({ "campo": n, "descripcion": props[n]["description"], "obligatorio": obligatorios.contains(&json!(n)),
                "fichero": props[n].get("x-papel").is_some(), "esquema": esquema })
        })
        .collect();
    (campos, codigos_por_veredicto(decl))
}

/// Veredicto → sus códigos sin los retirados, en el orden de la declaración.
fn codigos_por_veredicto(decl: &Value) -> Value {
    let mut v = json!({});
    for c in decl["codigos"].as_array().unwrap() {
        if c["retirado"] != true {
            let lista = &mut v[c["veredicto"].as_str().unwrap()];
            let mut nombres = lista.as_array().cloned().unwrap_or_default();
            nombres.push(c["codigo"].clone());
            *lista = json!(nombres);
        }
    }
    v
}

fn comprobar_explicar(b: &Banco, decl: &Value) {
    let s = b.talos(&["explicar", "operacion-falsa"]);
    assert_eq!(s.codigo, 0, "{}", s.json);
    validar_con("contracts/nucleo/explicacion.schema.json", &s.json);
    let o = &s.json["orden"];
    for k in ["nombre", "version", "descripcion", "marcas"] {
        assert_eq!(o[k], decl[k], "{k}");
    }
    assert_eq!(o["disponible"], true);
    let (campos, codigos) = explicacion_esperada(decl);
    assert_eq!(o["campos"], Value::Array(campos));
    assert_eq!(o["codigos"], codigos);
    // Lo demás, entero y a petición; y la respuesta corta dice cómo.
    let mas = s.json["mas"].as_str().unwrap();
    let nucleo = leer_json(&raiz_repo().join("contracts/nucleo/codigos.json"));
    for (parte, entera) in [
        ("codigos", &decl["codigos"]),
        ("datos", &decl["datos"]),
        ("codigos_nucleo", &nucleo["codigos"]),
    ] {
        assert!(
            mas.contains(parte),
            "it is not said how to ask for “{parte}”: {mas}"
        );
        let d = b.talos(&["explicar", "operacion-falsa", "--detalle", parte]);
        assert_eq!(d.codigo, 0, "{}", d.json);
        validar_con("contracts/nucleo/explicacion.schema.json", &d.json);
        assert_eq!(&d.json[parte], entera, "{parte}");
    }
    // Los del núcleo son de todas: no hace falta nombrar ninguna.
    let d = b.talos(&["explicar", "--detalle", "codigos_nucleo"]);
    assert_eq!(d.json["codigos_nucleo"], nucleo["codigos"]);
}

#[test]
fn explicar_dice_lo_que_dice_la_declaracion_y_cambia_con_ella() {
    let mut b = banco("explicar");
    let lista = b.talos(&["explicar"]);
    assert_eq!(lista.codigo, 0, "{}", lista.json);
    validar_con("contracts/nucleo/explicacion.schema.json", &lista.json);
    let nombres: Vec<&str> = lista.json["ordenes"]
        .as_array()
        .unwrap()
        .iter()
        .map(|o| o["nombre"].as_str().unwrap())
        .collect();
    assert_eq!(nombres, ["operacion_falsa"], "{}", lista.json);
    assert!(lista.json["sin_ejecutor"]
        .as_array()
        .unwrap()
        .contains(&json!("se_imprime")));

    let original = leer_json(&ordenes_de_prueba().join("operacion_falsa.json"));
    comprobar_explicar(&b, &original);

    // Otra declaración de prueba: otra descripción, otra frase, un campo más que es un fichero.
    let dir = b.dir.join("decl");
    std::fs::create_dir_all(&dir).unwrap();
    let mut cambiada = original.clone();
    cambiada["descripcion"] = json!("Descripción cambiada para la prueba.");
    cambiada["codigos"][0]["frase"] = json!("Otra frase: {x}.");
    cambiada["entrada"]["properties"]["reglas"] =
        json!({ "description": "Reglas de la prueba.", "type": "string", "x-papel": "reglas" });
    std::fs::write(dir.join("operacion_falsa.json"), cambiada.to_string()).unwrap();
    b.env_extra = vec![("TALOS_ORDENES_EXTRA".into(), dir.to_string_lossy().into())];
    comprobar_explicar(&b, &cambiada);
    let s = b.talos(&["explicar", "operacion_falsa"]);
    assert_ne!(s.json["orden"]["descripcion"], original["descripcion"]);
    let lista = b.talos(&["explicar"]);
    assert_eq!(
        lista.json["ordenes"][0]["descripcion"],
        cambiada["descripcion"]
    );
}

#[test]
fn explicar_una_orden_sin_ejecutor_dice_que_no_esta_disponible() {
    let b = banco("explicar_sin_ejecutor");
    let s = b.talos(&["explicar", "se_imprime"]);
    assert_eq!(s.codigo, 0, "{}", s.json);
    assert_eq!(s.json["orden"]["disponible"], false);
    let decl = leer_json(&raiz_repo().join("contracts/ordenes/se_imprime.json"));
    assert_eq!(s.json["orden"]["codigos"], codigos_por_veredicto(&decl));
    let piezas = s.json["orden"]["campos"]
        .as_array()
        .unwrap()
        .iter()
        .find(|c| c["campo"] == "piezas")
        .unwrap();
    assert_eq!(piezas["fichero"], true);
}

#[test]
fn los_ficheros_de_la_orden_generica_se_leen_desde_la_carpeta_actual() {
    let b = banco("generica_cwd");
    let sub = b.dir.join("sub");
    std::fs::create_dir_all(&sub).unwrap();
    std::fs::write(sub.join("probeta.stl"), b"solid de sub\n").unwrap();
    let a = argumentos(&b, &json!({ "modo": "tarda", "probeta": "probeta.stl" }));
    let mut c = b.orden(&["operacion_falsa", &a, "--hasta-acabar"]);
    c.current_dir(&sub);
    let s = salida_con_limite(c, ESPERA_LARGA);
    assert_eq!(s.json["codigo"], "hecho", "{}", s.json);
    assert_eq!(
        s.json["entradas"][0]["sha256"],
        talos_contrato::sha256_hex(b"solid de sub\n")
    );
    assert_eq!(
        Path::new(s.json["contexto"]["carpeta_base"].as_str().unwrap()),
        sub.canonicalize().unwrap()
    );
}

/// D-123: quien tiene que escribir un conjunto pide sus campos a una orden que lo lee; las demás dicen cuáles son.
#[test]
fn explicar_da_los_campos_del_conjunto_en_las_ordenes_que_lo_leen() {
    let b = banco("explicar-conjunto");
    let version = |o: &str| {
        leer_json(&raiz_repo().join(format!("contracts/ordenes/{o}.json")))["version"].clone()
    };
    for orden in ["encaja", "simula", "aguanta"] {
        let s = b.talos(&["explicar", orden, "--detalle", "conjunto"]);
        assert_eq!(s.codigo, 0, "{}", s.json);
        validar_con("contracts/nucleo/explicacion.schema.json", &s.json);
        assert_eq!(
            s.json["orden"],
            json!({ "nombre": orden, "version": version(orden) })
        );
        assert_eq!(s.json["conjunto"]["formato"], "talos-conjunto/1");
        assert!(s.json["conjunto"]["piezas"][0]["colocacion"]["posicion_mm"].is_string());
        // Y se dice que se puede pedir, solo donde se puede.
        let mas = b.talos(&["explicar", orden]).json["mas"].to_string();
        assert!(mas.contains("`conjunto`"), "{orden}: {mas}");
    }
    let s = b.talos(&["explicar", "medir", "--detalle", "conjunto"]);
    assert_eq!(
        (s.codigo, &s.json["codigo"]),
        (3, &json!("argumentos_invalidos"))
    );
    let m = s.json["mensaje"].as_str().unwrap();
    assert!(m.contains("aguanta, encaja, simula"), "{m}");
    let mas = b.talos(&["explicar", "medir"]).json["mas"].to_string();
    assert!(!mas.contains("`conjunto`"), "{mas}");
    let s = b.talos(&["explicar", "--detalle", "conjunto"]);
    assert!(
        s.json["mensaje"]
            .as_str()
            .unwrap()
            .contains("`orden` is missing"),
        "{}",
        s.json
    );
}
