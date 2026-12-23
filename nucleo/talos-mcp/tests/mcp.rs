//! El adaptador MCP con el binario ensamblado y un cliente MCP por stdio.

mod comun;

use std::collections::BTreeSet;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

use comun::*;
use serde_json::{json, Value};

#[test]
fn la_lista_de_herramientas_es_la_esperada_y_no_cambia_entre_dos_listas() {
    let b = Banco::nuevo("lista");
    let mut s = b.servidor();
    let primera = s.herramientas();
    let segunda = s.herramientas();
    assert_eq!(
        primera, segunda,
        "tools/list cambió entre dos llamadas (D-007)"
    );
    let nombres: Vec<&str> = primera
        .iter()
        .map(|t| t["name"].as_str().unwrap())
        .collect();
    // se_imprime está declarada pero sin ejecutor aquí: no se ofrece.
    assert_eq!(
        nombres,
        ["operacion_falsa", "estado", "cancelar", "explicar"]
    );
    assert!(primera.len() <= 10);

    let decl = leer_json(&ordenes_de_prueba().join("operacion_falsa.json"));
    let t = &primera[0];
    assert_eq!(t["description"], decl["descripcion"]);
    let esquema = &t["inputSchema"];
    let props = esquema["properties"].as_object().unwrap();
    for (campo, sub) in decl["entrada"]["properties"].as_object().unwrap() {
        assert_eq!(
            &props[campo], sub,
            "el campo «{campo}» no es el de la declaración"
        );
    }
    let del_adaptador: BTreeSet<&str> = props
        .keys()
        .map(String::as_str)
        .filter(|k| decl["entrada"]["properties"].get(*k).is_none())
        .collect();
    assert_eq!(
        del_adaptador,
        BTreeSet::from(["carpeta_base", "esperar_s", "reintentar"])
    );
    assert_eq!(props["esperar_s"]["maximum"], 30);
    assert_eq!(props["esperar_s"]["default"], 25);
    let requeridos: BTreeSet<&str> = esquema["required"]
        .as_array()
        .unwrap()
        .iter()
        .map(|v| v.as_str().unwrap())
        .collect();
    assert_eq!(requeridos, BTreeSet::from(["modo", "carpeta_base"]));
    assert_eq!(esquema["additionalProperties"], false);
    assert_eq!(
        t["annotations"]["readOnlyHint"],
        decl["marcas"]["solo_lectura"]
    );
    assert_eq!(
        t["annotations"]["idempotentHint"],
        decl["marcas"]["idempotente"]
    );
    for t in &primera {
        jsonschema::validator_for(&t["inputSchema"]).expect("inputSchema es un esquema");
    }
}

#[test]
fn una_orden_de_40_s_vuelve_antes_de_31_s_en_curso_y_estado_la_recoge() {
    let b = Banco::nuevo("cuarenta");
    let base = b.base();
    let mut s = b.servidor();
    let r = s.llamar(
        "operacion_falsa",
        json!({ "modo": "tarda", "segundos": 40, "pasos": 40, "carpeta_base": base, "esperar_s": 30 }),
        Duration::from_secs(45),
    );
    assert!(
        r.duracion < Duration::from_secs(31),
        "bloqueó {:?}",
        r.duracion
    );
    assert!(
        r.duracion >= Duration::from_millis(29_500),
        "no esperó: {:?}",
        r.duracion
    );
    assert!(r.en_curso(), "{}", r.json);
    assert!(!r.es_error);
    assert_eq!(r.json["estado"], "corriendo", "{}", r.json);
    assert!(r.json["progreso"].is_object(), "sin progreso: {}", r.json);
    assert!(r.json["que_hacer"].as_str().unwrap().contains("estado"));
    let id = r.json["id_trabajo"].as_str().unwrap().to_string();
    // `estado` sin esperar_s espera (25 s por defecto) y vuelve en cuanto hay recibo, a los ~10 s.
    let r = s.llamar(
        "estado",
        json!({ "id_trabajo": id }),
        Duration::from_secs(45),
    );
    assert!(r.es_recibo(), "{}", r.json);
    // P1: depende de cuándo arrancó el trabajador, no de TALOS: la cota de arriba pasa por `umbral`.
    let tope = umbral(Duration::from_secs(15));
    assert!(
        (Duration::from_secs(8)..tope).contains(&r.duracion),
        "estado esperó {:?} (umbral {tope:?})",
        r.duracion
    );
    assert_eq!(r.json["codigo"], "hecho", "{}", r.json);
    assert_eq!(r.json["id_trabajo"], id.as_str());
    let segundos = s.recibo_entero(&id)["contexto"]["segundos"]
        .as_f64()
        .unwrap();
    assert!((40.0..45.0).contains(&segundos), "{segundos}");
}

#[test]
fn sin_esperar_s_la_orden_y_estado_esperan_25_s() {
    let b = Banco::nuevo("veinticinco");
    let base = b.base();
    let mut s = b.servidor();
    let args = json!({ "modo": "tarda", "segundos": 60, "pasos": 60, "carpeta_base": base });
    let r = s.llamar("operacion_falsa", args, Duration::from_secs(45));
    assert!(r.en_curso(), "{}", r.json);
    let id = r.json["id_trabajo"].as_str().unwrap().to_string();
    let e = s.llamar(
        "estado",
        json!({ "id_trabajo": id }),
        Duration::from_secs(45),
    );
    for (que, d) in [("la orden", r.duracion), ("estado", e.duracion)] {
        assert!(
            (Duration::from_millis(24_500)..Duration::from_secs(26)).contains(&d),
            "{que} sin esperar_s esperó {d:?}"
        );
    }
    assert!(e.en_curso(), "{}", e.json);
    s.llamar("cancelar", json!({ "id_trabajo": id }), PLAZO);
}

#[test]
fn sigint_al_servidor_a_mitad_del_trabajo_no_lo_para_y_otro_servidor_devuelve_el_recibo() {
    let b = Banco::nuevo("sigint");
    let base = b.base();
    let mut s = b.servidor();
    let r = s.llamar(
        "operacion_falsa",
        json!({ "modo": "tarda", "segundos": 4, "carpeta_base": base, "esperar_s": 1 }),
        PLAZO,
    );
    assert!(r.en_curso(), "{}", r.json);
    let id = r.json["id_trabajo"].as_str().unwrap().to_string();
    // Lo que hace Claude Code al acabar (experimentos/mcp-tarea-larga/INFORME.md §2).
    s.senal(libc::SIGINT);
    let st = s
        .esperar_salida(Duration::from_secs(10))
        .expect("SIGINT no paró el servidor");
    assert!(!st.success(), "{st:?}");
    drop(s);
    let estado = leer_json(&b.carpeta_trabajo(&id).join("estado.json"));
    assert_ne!(
        estado["fase"], "acabado",
        "el trabajo acabó antes de la señal: prueba sin valor"
    );
    let mut otro = b.servidor();
    let r = otro.llamar_hasta_recibo(
        "estado",
        json!({ "id_trabajo": id, "esperar_s": 25 }),
        ESPERA_LARGA,
    );
    assert_eq!(r.json["codigo"], "hecho", "{}", r.json);
    assert_eq!(r.json["veredicto"], "pasa");
    let segundos = otro.recibo_entero(&id)["contexto"]["segundos"]
        .as_f64()
        .unwrap();
    assert!(segundos >= 4.0, "el trabajo no corrió entero: {segundos}");
}

#[test]
fn sin_ejecutor_otra_version_o_mas_de_diez_herramientas_no_dejan_arrancar() {
    let b = Banco::nuevo("no_arranca");
    let mut e = ejecutores(1, 200, 60);
    e["ordenes"]["operacion_falsa"]["version"] = json!("0.2.0");
    b.poner_ejecutores(&e);
    let (codigo, v) = b.servidor_que_no_arranca();
    assert_eq!(codigo, 3);
    assert_eq!(v["codigo"], "orden_sin_ejecutor", "{v}");
    let m = v["mensaje"].as_str().unwrap();
    assert!(m.contains("0.2.0") && m.contains("0.1.0"), "{m}");

    std::fs::write(&b.ejecutores, "{ roto").unwrap();
    let (codigo, v) = b.servidor_que_no_arranca();
    assert_eq!(
        (codigo, v["codigo"].as_str()),
        (3, Some("ejecutores_invalidos")),
        "{v}"
    );

    // Ocho órdenes con ejecutor + estado, cancelar y explicar = 11.
    let dir = b.dir.join("muchas");
    std::fs::create_dir_all(&dir).unwrap();
    let decl = leer_json(&ordenes_de_prueba().join("operacion_falsa.json"));
    let mut e = ejecutores(1, 200, 60);
    for k in 0..8 {
        let nombre = format!("falsa_{k}");
        let mut d = decl.clone();
        d["nombre"] = json!(nombre);
        std::fs::write(dir.join(format!("{nombre}.json")), d.to_string()).unwrap();
        e["ordenes"][&nombre] = e["ordenes"]["operacion_falsa"].clone();
    }
    let mut b2 = Banco::con("demasiadas", e.clone());
    b2.env_extra = vec![("TALOS_ORDENES_EXTRA".into(), dir.to_string_lossy().into())];
    let (codigo, v) = b2.servidor_que_no_arranca();
    assert_eq!(
        (codigo, v["codigo"].as_str()),
        (3, Some("demasiadas_ordenes")),
        "{v}"
    );
    // Con siete caben justas: diez herramientas.
    std::fs::remove_file(dir.join("falsa_7.json")).unwrap();
    e["ordenes"].as_object_mut().unwrap().remove("falsa_7");
    b2.poner_ejecutores(&e);
    let mut s = b2.servidor();
    assert_eq!(s.herramientas().len(), 10);
    drop(s);

    std::fs::write(dir.join("rota.json"), "{").unwrap();
    let (codigo, v) = b2.servidor_que_no_arranca();
    assert_eq!(
        (codigo, v["codigo"].as_str()),
        (3, Some("declaraciones_invalidas")),
        "{v}"
    );
}

/// D-033 (M5): el servidor lee el fichero de ejecutores una vez, al arrancar. Cambiarlo con el servidor en marcha
/// (otra versión, otro `argv`, roto) no cambia lo que ejecuta ni lo que responde: hace falta reiniciarlo. Antes de
/// D-033 esta prueba exigía `orden_sin_ejecutor` tras cambiar la versión (se releía en cada llamada).
#[test]
fn cambiar_los_ejecutores_con_el_servidor_en_marcha_no_cambia_lo_que_ejecuta() {
    let b = Banco::nuevo("ejecutores_al_arrancar");
    let base = b.base();
    let mut s = b.servidor();
    let marca = b.dir.join("MARCA-otro-trabajador");
    let otro = b.dir.join("otro.py");
    std::fs::write(
        &otro,
        format!(
            "open({:?}, 'w').write('ejecutado')\n",
            marca.to_str().unwrap()
        ),
    )
    .unwrap();
    let mut e = ejecutores(1, 200, 60);
    e["ordenes"]["operacion_falsa"]["version"] = json!("0.3.0");
    e["ordenes"]["operacion_falsa"]["argv"] = json!(["python3", otro]);
    e["permitir_sin_tope"] = json!(true);
    b.poner_ejecutores(&e);
    for etiqueta in ["tras-cambiar", "tras-romper"] {
        let r = s.llamar_hasta_recibo(
            "operacion_falsa",
            json!({ "modo": "tarda", "etiqueta": etiqueta, "carpeta_base": base }),
            ESPERA_LARGA,
        );
        assert_eq!(r.json["codigo"], "hecho", "{etiqueta}: {}", r.json);
        assert_eq!(r.json["version_orden"], "0.1.0", "{}", r.json);
        assert!(!s.llamar("explicar", json!({}), PLAZO).es_error);
        std::fs::write(&b.ejecutores, "{ roto").unwrap();
    }
    assert!(!marca.exists(), "ejecutó el argv cambiado en vivo");
    // La lista no cambia (D-007).
    assert_eq!(s.herramientas().len(), 4);
}

/// D-033: el fichero de ejecutores y `TALOS_ORDENES_EXTRA` van con ruta absoluta y fuera de las raíces permitidas
/// (resueltas: ni el fichero ni la carpeta en la que está); si no, el servidor no arranca. La sonda s19 cambiaba el
/// `argv` de un fichero de ejecutores dentro de `carpeta_base` y la llamada siguiente lo ejecutaba.
#[test]
fn ejecutores_o_declaraciones_relativos_o_dentro_de_una_raiz_no_dejan_arrancar() {
    let mut b = Banco::nuevo("ejecutores_fuera");
    let base = b.base();
    let bueno = b.ejecutores.clone();
    let contenido = std::fs::read(&bueno).unwrap();
    std::fs::write(base.join("ejecutores.json"), &contenido).unwrap();
    std::fs::create_dir_all(b.dir.join("fuera")).unwrap();
    std::fs::write(b.dir.join("fuera/ejecutores.json"), &contenido).unwrap();
    // Un enlace de fuera que apunta dentro y uno de dentro que apunta fuera.
    std::os::unix::fs::symlink(
        base.join("ejecutores.json"),
        b.dir.join("enlace_a_dentro.json"),
    )
    .unwrap();
    std::os::unix::fs::symlink(
        b.dir.join("fuera/ejecutores.json"),
        base.join("enlace_a_fuera.json"),
    )
    .unwrap();
    for (ruta, que) in [
        (PathBuf::from("ejecutores.json"), "absolute"),
        (base.join("ejecutores.json"), "allowed root"),
        (b.dir.join("enlace_a_dentro.json"), "allowed root"),
        (base.join("enlace_a_fuera.json"), "allowed root"),
    ] {
        b.ejecutores = ruta.clone();
        let (codigo, v) = b.servidor_que_no_arranca();
        assert_eq!(
            (codigo, v["codigo"].as_str()),
            (3, Some("ejecutores_invalidos")),
            "{}: {v}",
            ruta.display()
        );
        assert!(v["mensaje"].as_str().unwrap().contains(que), "{v}");
    }
    // Con --ejecutores, igual.
    b.ejecutores = bueno.clone();
    let out = b
        .orden_mcp()
        .args(["--ejecutores", "ejecutores.json"])
        .stdin(Stdio::null())
        .output()
        .unwrap();
    assert_eq!(out.status.code(), Some(3));
    assert!(String::from_utf8_lossy(&out.stderr).contains("ejecutores_invalidos"));
    // TALOS_ORDENES_EXTRA relativa o dentro de una raíz.
    let dentro = base.join("decl");
    std::fs::create_dir_all(&dentro).unwrap();
    for (extra, que) in [
        ("nucleo/pruebas/ordenes".to_string(), "absolute"),
        (dentro.to_string_lossy().into_owned(), "allowed root"),
    ] {
        b.env_extra = vec![("TALOS_ORDENES_EXTRA".into(), extra.clone())];
        let (codigo, v) = b.servidor_que_no_arranca();
        assert_eq!(
            (codigo, v["codigo"].as_str()),
            (3, Some("declaraciones_invalidas")),
            "{extra}: {v}"
        );
        assert!(v["mensaje"].as_str().unwrap().contains(que), "{v}");
    }
    // El fichero fuera de las raíces sí vale.
    b.env_extra = vec![(
        "TALOS_ORDENES_EXTRA".into(),
        ordenes_de_prueba().to_string_lossy().into_owned(),
    )];
    b.ejecutores = b.dir.join("fuera/ejecutores.json");
    let mut s = b.servidor();
    assert_eq!(s.herramientas().len(), 4);
}

#[test]
fn explicar_por_mcp_da_lo_mismo_que_por_terminal() {
    let b = Banco::nuevo("explicar");
    let mut s = b.servidor();
    for (args, terminal) in [
        (json!({}), vec!["explicar"]),
        (
            json!({ "orden": "operacion_falsa" }),
            vec!["explicar", "operacion_falsa"],
        ),
        (
            json!({ "orden": "se-imprime" }),
            vec!["explicar", "se-imprime"],
        ),
        (
            json!({ "orden": "se_imprime", "detalle": "codigos" }),
            vec!["explicar", "se_imprime", "--detalle", "codigos"],
        ),
        (
            json!({ "orden": "se_imprime", "detalle": "datos" }),
            vec!["explicar", "se_imprime", "--detalle", "datos"],
        ),
        (
            json!({ "orden": "encaja", "detalle": "conjunto" }),
            vec!["explicar", "encaja", "--detalle", "conjunto"],
        ),
        (
            json!({ "detalle": "codigos_nucleo" }),
            vec!["explicar", "--detalle", "codigos_nucleo"],
        ),
    ] {
        let r = s.llamar("explicar", args.clone(), PLAZO);
        let (codigo, t) = b.talos(&terminal, &b.dir);
        assert_eq!(codigo, 0);
        assert_eq!(r.json, t, "{args}");
        assert!(!r.es_error);
    }
    // B2: una orden que no existe es `argumentos_invalidos` (no el uso de la terminal), con la lista de las que hay,
    // igual por las dos caras.
    let r = s.llamar("explicar", json!({ "orden": "no_existe" }), PLAZO);
    assert!(r.es_error);
    assert_eq!(r.json["codigo"], "argumentos_invalidos", "{}", r.json);
    assert!(r.json["mensaje"]
        .as_str()
        .unwrap()
        .contains("operacion_falsa"));
    assert_eq!(r.json, b.talos(&["explicar", "no_existe"], &b.dir).1);
    let r = s.llamar("explicar", json!({ "orden": 3 }), PLAZO);
    assert_eq!(r.json["codigo"], "argumentos_invalidos");
}

#[test]
fn cancelar_reintentar_y_herramientas_fijas_con_argumentos_malos() {
    let b = Banco::nuevo("cancelar");
    let base = b.base();
    let mut s = b.servidor();
    let args = json!({ "modo": "tarda", "segundos": 30, "carpeta_base": base, "esperar_s": 0 });
    let r = s.llamar("operacion_falsa", args.clone(), PLAZO);
    assert!(r.en_curso(), "{}", r.json);
    let id = r.json["id_trabajo"].as_str().unwrap().to_string();
    let c = s.llamar("cancelar", json!({ "id_trabajo": id }), PLAZO);
    assert_eq!(c.json["codigo"], "cancelado", "{}", c.json);
    assert!(
        !c.es_error,
        "un recibo cancelado es una respuesta, no un error MCP"
    );
    // La misma petición devuelve el recibo guardado; con reintentar vuelve a correr (D-021).
    let r = s.llamar("operacion_falsa", args.clone(), PLAZO);
    assert_eq!(r.json["codigo"], "cancelado");
    let mut otra = args.clone();
    otra["reintentar"] = json!(true);
    otra["segundos"] = json!(30);
    let r = s.llamar("operacion_falsa", otra.clone(), PLAZO);
    assert!(r.en_curso(), "{}", r.json);
    assert_eq!(r.json["id_trabajo"], id.as_str());
    assert!(b.carpeta_trabajo(&id).join("intentos/1").is_dir());
    s.llamar("cancelar", json!({ "id_trabajo": id }), PLAZO);
    // Con un recibo de la operación, reintentar no vale.
    let pasa = json!({ "modo": "tarda", "carpeta_base": base, "etiqueta": "pasa" });
    assert_eq!(
        s.llamar_hasta_recibo("operacion_falsa", pasa.clone(), ESPERA_LARGA)
            .json["codigo"],
        "hecho"
    );
    let mut p = pasa.clone();
    p["reintentar"] = json!(true);
    let r = s.llamar("operacion_falsa", p, PLAZO);
    assert_eq!(r.json["codigo"], "reintentar_no_permitido", "{}", r.json);
    assert!(r.es_error);

    for (herramienta, args, codigo) in [
        ("estado", json!({}), "argumentos_invalidos"),
        ("estado", json!({ "id_trabajo": 5 }), "argumentos_invalidos"),
        (
            "estado",
            json!({ "id_trabajo": id, "esperar_s": 31 }),
            "argumentos_invalidos",
        ),
        (
            "estado",
            json!({ "id_trabajo": id, "sobra": 1 }),
            "argumentos_invalidos",
        ),
        (
            "estado",
            json!({ "id_trabajo": id, "detalle": 3 }),
            "argumentos_invalidos",
        ),
        (
            "estado",
            json!({ "id_trabajo": id, "detalle": [] }),
            "argumentos_invalidos",
        ),
        (
            "estado",
            json!({ "id_trabajo": id, "detalle": ["datos", 3] }),
            "argumentos_invalidos",
        ),
        (
            "estado",
            json!({ "id_trabajo": id, "detalle": "datos.no_esta" }),
            "argumentos_invalidos",
        ),
        (
            "explicar",
            json!({ "detalle": "codigos" }),
            "argumentos_invalidos",
        ),
        (
            "explicar",
            json!({ "orden": "operacion_falsa", "detalle": "todo" }),
            "argumentos_invalidos",
        ),
        ("estado", json!({ "id_trabajo": "../x" }), "id_invalido"),
        (
            "estado",
            json!({ "id_trabajo": "a".repeat(64) }),
            "trabajo_desconocido",
        ),
        (
            "cancelar",
            json!({ "id_trabajo": "a".repeat(64) }),
            "trabajo_desconocido",
        ),
        ("cancelar", json!({}), "argumentos_invalidos"),
    ] {
        let r = s.llamar(herramienta, args.clone(), PLAZO);
        assert!(r.es_error, "{herramienta} {args}");
        assert_eq!(
            r.json["codigo"], codigo,
            "{herramienta} {args} → {}",
            r.json
        );
    }
    // Una herramienta que no existe es un error de protocolo, no un resultado.
    let r = s.pedir(
        "tools/call",
        json!({ "name": "no_existe", "arguments": {} }),
        PLAZO,
    );
    assert!(r.get("error").is_some(), "{r}");
    // El servidor recoge a los supervisores que soltó.
    let fin = Instant::now() + Duration::from_secs(10);
    while !s.zombis().is_empty() && Instant::now() < fin {
        std::thread::sleep(Duration::from_millis(100));
    }
    assert_eq!(s.zombis(), Vec::<i32>::new(), "quedan zombis del servidor");
}

#[test]
fn el_texto_del_resultado_sale_del_json() {
    let b = Banco::nuevo("texto");
    let base = b.base();
    let mut s = b.servidor();
    let r = s.llamar_hasta_recibo(
        "operacion_falsa",
        json!({ "modo": "falla", "carpeta_base": base }),
        ESPERA_LARGA,
    );
    assert_eq!(r.json["veredicto"], "falla");
    assert!(!r.es_error, "un recibo «falla» no es un error MCP");
    assert_eq!(r.texto, r.json["mensaje"].as_str().unwrap());
    let r = s.llamar(
        "operacion_falsa",
        json!({ "modo": "tarda", "segundos": 5, "carpeta_base": base,
        "esperar_s": 1.5, "pasos": 5 }),
        PLAZO,
    );
    assert!(r.en_curso());
    let p: &Value = &r.json["progreso"];
    assert!(
        r.texto.contains(p["texto"].as_str().unwrap()),
        "{} / {}",
        r.texto,
        r.json
    );
    assert!(r.texto.contains(r.json["que_hacer"].as_str().unwrap()));
}

/// D-098: por MCP el recibo llega en corto y el entero no cambia. Todo lo que el corto dice que falta se puede pedir a
/// `estado` sin leer la carpeta de estado, y con ello se rehace el entero.
#[test]
fn el_recibo_llega_en_corto_y_lo_que_falta_se_pide_con_estado() {
    let b = Banco::nuevo("corto");
    let base = b.base();
    let mut s = b.servidor();
    let r = s.llamar_hasta_recibo(
        "operacion_falsa",
        json!({ "modo": "a_mirar", "probeta": "probeta.stl", "carpeta_base": base }),
        ESPERA_LARGA,
    );
    let corto = r.json;
    assert_eq!(corto["formato"], "talos-recibo-corto/1");
    let id = corto["id_trabajo"].as_str().unwrap().to_string();

    // Dice dónde está el entero y cuál es: el fichero que publicó el núcleo.
    let fichero = b.carpeta_trabajo(&id).join("recibo.json");
    let bytes = std::fs::read(&fichero).unwrap();
    assert_eq!(
        corto["recibo"],
        json!({ "ruta": fichero, "sha256": talos_contrato::sha256_hex(&bytes), "bytes": bytes.len() })
    );
    let guardado: Value = serde_json::from_slice(&bytes).unwrap();
    assert_eq!(comprobar_corto(&guardado, &corto), Vec::<String>::new());

    // Con sus partes se rehace el entero, que es el del disco y el de la terminal.
    let partes: Vec<String> = corto["al_detalle"]
        .as_object()
        .unwrap()
        .keys()
        .cloned()
        .collect();
    assert!(partes.contains(&"entradas".to_string()), "{corto}");
    let d = s.llamar(
        "estado",
        json!({ "id_trabajo": id, "detalle": partes }),
        PLAZO,
    );
    assert_eq!(d.json["formato"], "talos-recibo-detalle/1");
    assert_eq!(d.json["recibo"], corto["recibo"]);
    for p in &partes {
        assert_eq!(d.json["partes"][p], guardado[p], "{p}");
    }
    assert_eq!(s.recibo_entero(&id), guardado);
    let (_, por_terminal) = b.talos(&["estado", &id], &b.dir);
    assert_eq!(por_terminal, guardado, "la terminal da el entero");
    assert_eq!(
        std::fs::read(&fichero).unwrap(),
        bytes,
        "el recibo no cambia"
    );

    // Un nombre que no está dice qué hay.
    let mal = s.llamar(
        "estado",
        json!({ "id_trabajo": id, "detalle": "umbral" }),
        PLAZO,
    );
    assert!(mal.es_error);
    assert!(
        mal.json["mensaje"].as_str().unwrap().contains("umbrales"),
        "{}",
        mal.json
    );
    // `cancelar` uno que ya acabó da su recibo, también en corto; y sin recibo, `detalle` no estorba.
    let c = s.llamar("cancelar", json!({ "id_trabajo": id }), PLAZO);
    assert_eq!(c.json, corto);
    let largo = s.llamar(
        "operacion_falsa",
        json!({ "modo": "tarda", "segundos": 30, "carpeta_base": base, "esperar_s": 0 }),
        PLAZO,
    );
    let largo_id = largo.json["id_trabajo"].as_str().unwrap().to_string();
    let e = s.llamar(
        "estado",
        json!({ "id_trabajo": largo_id, "esperar_s": 0, "detalle": "todo" }),
        PLAZO,
    );
    assert!(e.en_curso(), "{}", e.json);
    s.llamar("cancelar", json!({ "id_trabajo": largo_id }), PLAZO);
}

/// A2 de `docs/revisiones/2026-11-29-orden-y-mcp.md` (D-029): por MCP, `carpeta_base` solo vale dentro de una raíz
/// del servidor, comparada con la carpeta abierta y resuelta (no con el texto). Con el código de antes, la sonda s15
/// copiaba `/etc/hostname`, `~/.bashrc` y `/proc/self/status` a un trabajo.
#[test]
fn carpeta_base_solo_vale_dentro_de_las_raices_del_servidor() {
    let mut b = Banco::nuevo("raices");
    let base = b.base();
    std::fs::create_dir_all(base.join("sub")).unwrap();
    std::fs::write(base.join("sub/probeta.stl"), b"solid sub\n").unwrap();
    let otra = b.dir.join("otra");
    std::fs::create_dir_all(&otra).unwrap();
    std::fs::write(otra.join("probeta.stl"), b"solid otra\n").unwrap();
    std::os::unix::fs::symlink(&otra, base.join("enlace_fuera")).unwrap();
    std::os::unix::fs::symlink("sub", base.join("enlace_dentro")).unwrap();
    let llamar = |s: &mut ClienteMcp, carpeta: &Path| {
        s.llamar(
            "operacion_falsa",
            json!({ "modo": "tarda", "probeta": "probeta.stl", "carpeta_base": carpeta, "esperar_s": 0 }),
            PLAZO,
        )
    };
    // R8 (D-038): el mensaje dice las raíces y nada de a qué resuelve lo de fuera.
    let otra_real = otra.canonicalize().unwrap();
    let no_permitida = |r: &Resultado, raices: &[&Path]| {
        assert!(r.es_error, "{}", r.json);
        assert_eq!(r.json["codigo"], "carpeta_base_no_permitida", "{}", r.json);
        let m = r.json["mensaje"].as_str().unwrap();
        for raiz in raices {
            let raiz = raiz.canonicalize().unwrap();
            assert!(m.contains(raiz.to_str().unwrap()), "sin la raíz: {m}");
        }
        assert!(!m.contains("resolves"), "{m}");
    };
    // Lo de fuera solo aparece si es lo que se pidió: el destino de un enlace no se dice.
    let sin_destino = |r: &Resultado| {
        let m = r.json["mensaje"].as_str().unwrap();
        assert!(
            !m.contains(otra_real.to_str().unwrap()),
            "dice el destino del enlace: {m}"
        );
    };
    let raiz_fs = PathBuf::from("/");
    let proc_self = PathBuf::from("/proc/self");
    // R7: la misma raíz vista desde otro espacio de montaje (o desde /proc): por el texto ya no vale.
    let por_proc = PathBuf::from(format!(
        "/proc/self/root{}",
        base.canonicalize().unwrap().display()
    ));

    // Sin --raiz, la única raíz es la carpeta en la que arranca el servidor.
    b.raices.clear();
    let mut c = b.orden_mcp();
    c.current_dir(&base);
    let mut s = ClienteMcp::arrancar(c, &b.dir.join("raiz-por-defecto.stderr"));
    for dentro in [base.clone(), base.join("sub"), base.join("enlace_dentro")] {
        let r = llamar(&mut s, &dentro);
        assert!(!r.es_error, "{}: {}", dentro.display(), r.json);
    }
    for fuera in [
        b.dir.clone(),
        otra.clone(),
        base.join("enlace_fuera"),
        raiz_fs.clone(),
        proc_self.clone(),
        por_proc.clone(),
        b.dir.join("base/../otra"),
    ] {
        no_permitida(&llamar(&mut s, &fuera), &[&base]);
    }
    sin_destino(&llamar(&mut s, &base.join("enlace_fuera")));
    drop(s);

    // Con --raiz (repetible): cada una vale; lo demás no. Un enlace que sale de una raíz no vale aunque apunte a
    // otra (D-038: se abre bajando desde la raíz por cuyo texto se pidió; antes de D-038 valía).
    b.raices = vec![base.clone(), otra.clone()];
    let mut s = b.servidor();
    for dentro in [base.clone(), otra.clone()] {
        let r = llamar(&mut s, &dentro);
        assert!(!r.es_error, "{}: {}", dentro.display(), r.json);
    }
    for fuera in [
        b.dir.clone(),
        raiz_fs,
        proc_self,
        por_proc,
        base.join("enlace_fuera"),
    ] {
        no_permitida(&llamar(&mut s, &fuera), &[&base, &otra]);
    }
    drop(s);
    // base, sub (= enlace_dentro) y otra: tres trabajos, ninguno de fuera.
    assert_eq!(b.trabajos(), 3);

    // Una raíz que no existe, que no es una carpeta, que es / o que queda en /proc, /sys o /dev: no arranca.
    for mala in [
        PathBuf::from("/"),
        PathBuf::from("/proc/self"),
        PathBuf::from("/dev"),
        PathBuf::from("/sys/fs"),
        b.dir.join("no-existe"),
        b.dir.join("ejecutores.json"),
    ] {
        b.raices = vec![base.clone(), mala.clone()];
        let (codigo, v) = b.servidor_que_no_arranca();
        assert_eq!(
            (codigo, v["codigo"].as_str()),
            (3, Some("uso_incorrecto")),
            "{v}"
        );
        assert!(
            v["mensaje"]
                .as_str()
                .unwrap()
                .contains(mala.to_str().unwrap()),
            "{v}"
        );
    }
    b.raices.clear();
    let out = b
        .orden_mcp()
        .arg("--raiz")
        .stdin(Stdio::null())
        .output()
        .unwrap();
    assert_eq!(out.status.code(), Some(3));
    assert!(String::from_utf8_lossy(&out.stderr).contains("uso_incorrecto"));
}

/// Lo medido el 29-11 con la receta de la sonda s04 (binario de depuración, sin otras pruebas): 0,8 s; antes de D-034,
/// 40,3 s. Tope ≈ 5×.
const COPIA_64_MIB_X45_MAX: Duration = Duration::from_secs(4);

/// M1 (D-034, D-025): 64 MiB nombrados 45 veces con `esperar_s: 0` se copian y se pesan una vez, y la llamada vuelve
/// enseguida con el trabajo en curso (o ya acabado).
#[test]
fn una_ruta_repetida_se_copia_y_se_pesa_una_vez_y_la_llamada_vuelve_enseguida() {
    let b = Banco::nuevo("copia_una_vez");
    let base = b.base();
    std::fs::write(base.join("grande.bin"), vec![7u8; 64 << 20]).unwrap();
    let mut s = b.servidor();
    let r = s.llamar(
        "operacion_falsa",
        json!({ "modo": "tarda", "segundos": 0, "extras": vec!["grande.bin"; 45], "carpeta_base": base,
                "esperar_s": 0 }),
        Duration::from_secs(120),
    );
    eprintln!("medida: 64 MiB × 45 con esperar_s 0: {:?}", r.duracion);
    assert!(r.en_curso() || r.es_recibo(), "{}", r.json);
    assert!(
        r.duracion < umbral(COPIA_64_MIB_X45_MAX),
        "tardó {:?} (umbral {:?})",
        r.duracion,
        umbral(COPIA_64_MIB_X45_MAX)
    );
    let id = r.json["id_trabajo"].as_str().unwrap().to_string();
    let r = s.llamar_hasta_recibo(
        "estado",
        json!({ "id_trabajo": id, "esperar_s": 25 }),
        ESPERA_LARGA,
    );
    assert_eq!(r.json["codigo"], "hecho", "{}", r.json);
    let entero = s.recibo_entero(&id);
    let entradas = entero["entradas"].as_array().unwrap();
    assert_eq!(entradas.len(), 45);
    for e in entradas {
        assert_eq!(e["bytes"], 64 << 20);
        assert_eq!(e["sha256"], entradas[0]["sha256"]);
    }
    let copia = b.carpeta_trabajo(&id).join("entradas/grande.bin");
    assert_eq!(std::fs::metadata(copia).unwrap().len(), 64 << 20);
}

/// M2 (D-035), el recorrido de la sonda s08: un trabajador que da un recibo inválido → `recibo_invalido`; se corrige
/// el trabajador (sin tocar la versión) → la misma llamada devuelve el recibo guardado, y pidiendo reintentar
/// (`--reintentar` por terminal, `reintentar: true` por MCP) se vuelve a ejecutar y pasa. Antes, `reintentar_no_permitido`.
#[test]
fn recibo_invalido_se_arregla_corrigiendo_el_trabajador_y_reintentando_por_las_dos_caras() {
    for cara in ["terminal", "MCP"] {
        let b = Banco::nuevo(&format!("recibo_invalido_{cara}"));
        let base = b.base();
        let arreglado = b.dir.join("arreglado");
        let malo = b.dir.join("malo.py");
        std::fs::write(
            &malo,
            format!(
                "import json, os, subprocess, sys\n\
                 r = subprocess.run([sys.executable, {falsa:?}, *sys.argv[1:]])\n\
                 if not os.path.exists({arreglado:?}):\n\
                 \x20   p = os.path.join(sys.argv[-1], 'recibo.json')\n\
                 \x20   d = json.load(open(p)); d['campo_de_mas'] = 1; json.dump(d, open(p, 'w'))\n\
                 sys.exit(r.returncode)\n",
                falsa = operacion_falsa().to_str().unwrap(),
                arreglado = arreglado.to_str().unwrap(),
            ),
        )
        .unwrap();
        let mut e = ejecutores(1, 200, 60);
        e["ordenes"]["operacion_falsa"]["argv"] = json!(["python3", malo]);
        b.poner_ejecutores(&e);
        let fichero = b.dir.join("args.json");
        std::fs::write(&fichero, json!({ "modo": "tarda" }).to_string()).unwrap();
        let mut s = (cara == "MCP").then(|| b.servidor());
        let mut llamar = |reintentar: bool| -> Value {
            match s.as_mut() {
                None => {
                    let mut args = vec![
                        "operacion_falsa",
                        fichero.to_str().unwrap(),
                        "--hasta-acabar",
                    ];
                    if reintentar {
                        args.push("--reintentar");
                    }
                    b.talos(&args, &base).1
                }
                Some(s) => {
                    s.llamar_hasta_recibo(
                        "operacion_falsa",
                        json!({ "modo": "tarda", "carpeta_base": base, "reintentar": reintentar }),
                        ESPERA_LARGA,
                    )
                    .json
                }
            }
        };
        let r = llamar(false);
        assert_eq!(r["codigo"], "recibo_invalido", "{cara}: {r}");
        let consejo = r["que_si_funcionaria"].as_str().unwrap();
        assert!(
            consejo.contains("--reintentar") && consejo.contains("reintentar: true"),
            "{consejo}"
        );
        std::fs::write(&arreglado, "").unwrap();
        assert_eq!(
            llamar(false),
            r,
            "{cara}: sin reintentar, el recibo guardado"
        );
        let r2 = llamar(true);
        assert_eq!(
            (r2["veredicto"].as_str(), r2["codigo"].as_str()),
            (Some("pasa"), Some("hecho")),
            "{cara}: {r2}"
        );
        assert_eq!(r2["id_trabajo"], r["id_trabajo"]);
        let id = r["id_trabajo"].as_str().unwrap();
        let antes = leer_json(&b.carpeta_trabajo(id).join("intentos/1/recibo.json"));
        assert_eq!(antes["codigo"], "recibo_invalido");
    }
}

/// R1 y R2 de `docs/revisiones/2026-11-29-arreglos-a18.md` (D-037): el servidor no arranca si queda dentro de una raíz
/// (ruta resuelta o la carpeta en la que está) su carpeta de estado (o, sin crear, su primer antecesor que exista), su
/// propio binario, el programa de un ejecutor (resuelto por el PATH) o un fichero de su `argv`; ni si una raíz contiene
/// su `HOME`. Cada mensaje dice qué ruta, qué raíz y qué hacer. Con el código de antes, las sondas r01, r02, r07 y r08
/// arrancaban y acababan con un recibo forjado, un `argv` reescrito ejecutado o un fichero del agente ejecutado.
#[test]
fn lo_que_ejecuta_o_en_lo_que_confia_el_servidor_dentro_de_una_raiz_no_le_deja_arrancar() {
    let mut b = Banco::nuevo("d037");
    let base = b.base();
    let raiz = base.canonicalize().unwrap();
    let falla = |c: Command, codigo: &str, ruta: &Path| {
        let (salida, v) = que_no_arranca(c);
        assert_eq!(
            (salida, v["codigo"].as_str()),
            (3, Some(codigo)),
            "{}: {v}",
            ruta.display()
        );
        let m = v["mensaje"].as_str().unwrap();
        assert!(
            m.contains(ruta.to_str().unwrap())
                && m.contains(raiz.to_str().unwrap())
                && m.contains("--raiz"),
            "{m}"
        );
    };
    // La carpeta de estado: sin crear dentro, la propia raíz, un enlace de fuera a dentro, la de serie dentro.
    std::os::unix::fs::symlink(&base, b.dir.join("estado_enlace")).unwrap();
    for estado in [
        base.join(".talos-estado"),
        base.join("no/existe/todavia"),
        base.clone(),
        b.dir.join("estado_enlace"),
    ] {
        let mut c = b.orden_mcp();
        c.env("TALOS_ESTADO", &estado);
        falla(c, "carpeta_estado_invalida", &estado);
    }
    let mut c = b.orden_mcp();
    c.env_remove("TALOS_ESTADO")
        .env("XDG_STATE_HOME", base.join("xdg"));
    falla(c, "carpeta_estado_invalida", &base.join("xdg/talos"));

    // Una raíz que contiene el HOME del servidor (también sin --raiz, arrancado en HOME).
    let casa = base.join("casa");
    std::fs::create_dir_all(&casa).unwrap();
    for home in [casa.clone(), base.clone()] {
        let mut c = b.orden_mcp();
        c.env("HOME", &home);
        falla(c, "uso_incorrecto", &home);
    }
    let raices = std::mem::take(&mut b.raices);
    let mut c = b.orden_mcp();
    c.env("HOME", &base).current_dir(&base);
    falla(c, "uso_incorrecto", &base);
    b.raices = raices;

    // El binario del servidor dentro de una raíz.
    let copia = base.join("bin/talos-mcp");
    std::fs::create_dir_all(copia.parent().unwrap()).unwrap();
    // Enlace duro: la misma imagen en otra ruta (una copia escrita aquí podría dar ETXTBSY al ejecutarla).
    std::fs::hard_link(bin_mcp(), &copia).unwrap();
    let mut c = Command::new(&copia);
    b.entorno(&mut c);
    c.arg("--raiz").arg(&base).current_dir(&b.dir);
    falla(c, "uso_incorrecto", &copia);

    // Lo que manda ejecutar el fichero de ejecutores.
    let python = std::fs::canonicalize(
        String::from_utf8(
            Command::new("sh")
                .args(["-c", "command -v python3"])
                .output()
                .unwrap()
                .stdout,
        )
        .unwrap()
        .trim(),
    )
    .unwrap();
    std::os::unix::fs::symlink(&python, base.join("py")).unwrap();
    std::fs::copy(operacion_falsa(), base.join("trabajador.py")).unwrap();
    std::fs::create_dir_all(base.join("bin-path")).unwrap();
    std::os::unix::fs::symlink(&python, base.join("bin-path/python3")).unwrap();
    std::fs::create_dir_all(base.join("bin-vacia")).unwrap();
    let path = std::env::var("PATH").unwrap();
    let falsa = operacion_falsa();
    // Una carpeta del PATH dentro de la raíz es `uso_incorrecto` desde D-039 (1) (antes de D-039, `ejecutores_invalidos`
    // al buscar el programa): se mira todo el PATH, antes que los ejecutores.
    for (argv, path_servidor, ruta, codigo) in [
        (
            json!([base.join("py"), falsa]),
            None,
            base.join("py"),
            "ejecutores_invalidos",
        ),
        (
            json!(["python3", base.join("trabajador.py")]),
            None,
            base.join("trabajador.py"),
            "ejecutores_invalidos",
        ),
        (
            json!(["python3", falsa]),
            Some(format!("{}:{path}", base.join("bin-path").display())),
            base.join("bin-path"),
            "uso_incorrecto",
        ),
        (
            json!(["python3", falsa]),
            Some(format!("{}:{path}", base.join("bin-vacia").display())),
            base.join("bin-vacia"),
            "uso_incorrecto",
        ),
        // Relativa a la carpeta de salida del trabajo (`<estado>/trabajos/<id>/salida`), que sube hasta la raíz.
        (
            json!(["python3", "../../../../base/trabajador.py"]),
            None,
            base.join("trabajador.py"),
            "ejecutores_invalidos",
        ),
        // Una que todavía no existe dentro de la raíz: se podría crear después.
        (
            json!(["python3", base.join("futuro.py")]),
            None,
            base.join("futuro.py"),
            "ejecutores_invalidos",
        ),
    ] {
        let mut e = ejecutores(1, 200, 60);
        e["ordenes"]["operacion_falsa"]["argv"] = argv.clone();
        b.poner_ejecutores(&e);
        let mut c = b.orden_mcp();
        if let Some(p) = path_servidor {
            c.env("PATH", p);
        }
        falla(c, codigo, &ruta);
    }
    // Un programa que no está en el PATH no se puede comprobar: tampoco arranca.
    let mut e = ejecutores(1, 200, 60);
    e["ordenes"]["operacion_falsa"]["argv"] =
        json!(["programa-que-no-existe-en-ningun-sitio", falsa]);
    b.poner_ejecutores(&e);
    let (salida, v) = b.servidor_que_no_arranca();
    assert_eq!(
        (salida, v["codigo"].as_str()),
        (3, Some("ejecutores_invalidos")),
        "{v}"
    );
    // Todo fuera: arranca (un argumento con «/» que no es una ruta, como código de Python, no molesta).
    let mut e = ejecutores(1, 200, 60);
    e["ordenes"]["operacion_falsa"]["argv"] = json!(["python3", falsa, "a/b", "--x=/y"]);
    b.poner_ejecutores(&e);
    drop(b.servidor());
    b.poner_ejecutores(&ejecutores(1, 200, 60));
    let mut s = b.servidor();
    assert_eq!(s.herramientas().len(), 4);
}

/// R2 de `docs/revisiones/2026-11-29-arreglos-a18.md` (D-037): el supervisor (y su guardia) salen del binario que está
/// corriendo, no de su ruta. Si el fichero de la ruta cambia con el servidor vivo (un `cargo build`, o el agente), la
/// llamada siguiente sigue ejecutando el original. Con el código de antes, la sonda r07 ejecutaba el fichero nuevo y
/// r13 (recompilado con otro formato de estado) daba `tope_no_disponible` guardado para siempre.
#[test]
fn el_supervisor_sale_del_binario_que_corre_aunque_cambie_el_fichero_de_su_ruta() {
    let b = Banco::nuevo("binario_que_cambia");
    let base = b.base();
    let ruta = b.dir.join("bin/talos-mcp");
    std::fs::create_dir_all(ruta.parent().unwrap()).unwrap();
    // Enlaces duros, no copias: un fichero escrito por este proceso podría dar ETXTBSY al ejecutarlo.
    std::fs::hard_link(bin_mcp(), &ruta).unwrap();
    let real = b.dir.join("talos-mcp-real");
    std::fs::hard_link(bin_mcp(), &real).unwrap();
    let mut c = Command::new(&ruta);
    b.entorno(&mut c);
    c.arg("--raiz").arg(&base).current_dir(&b.dir);
    let mut s = ClienteMcp::arrancar(c, &b.dir.join("mcp-binario.stderr"));
    let antes = s.llamar_hasta_recibo(
        "operacion_falsa",
        json!({ "modo": "tarda", "etiqueta": "antes", "carpeta_base": base }),
        ESPERA_LARGA,
    );
    assert_eq!(antes.json["codigo"], "hecho", "{}", antes.json);
    // Otro fichero en la misma ruta (como hace `cargo build`): un guion que deja una marca y sigue con el binario.
    let marca = b.dir.join("MARCA-ejecutado-por-su-ruta");
    std::fs::remove_file(&ruta).unwrap();
    escribir_ejecutable(
        &ruta,
        &format!(
            "#!/bin/sh\necho \"$@\" >> '{}'\nexec '{}' \"$@\"\n",
            marca.display(),
            real.display()
        ),
    );
    let despues = s.llamar_hasta_recibo(
        "operacion_falsa",
        json!({ "modo": "tarda", "etiqueta": "despues", "carpeta_base": base }),
        ESPERA_LARGA,
    );
    assert_eq!(despues.json["codigo"], "hecho", "{}", despues.json);
    assert!(
        !marca.exists(),
        "el servidor ejecutó el fichero nuevo de su ruta: {}",
        std::fs::read_to_string(&marca).unwrap_or_default()
    );
    let id = despues.json["id_trabajo"].as_str().unwrap();
    let registro =
        std::fs::read_to_string(b.carpeta_trabajo(id).join("registro.log")).unwrap_or_default();
    assert!(
        !registro.contains("the slot's guard did not start"),
        "la guardia no salió del binario que corre: {registro}"
    );
}

/// R3 de `docs/revisiones/2026-11-29-arreglos-a18.md` (D-038): la carrera de la sonda r11 sobre la PROPIA carpeta base
/// por MCP. Un hilo intercambia sin parar `<raíz>/p` (carpeta) y `<raíz>/q` (enlace a una carpeta de fuera) con
/// `renameat2(RENAME_EXCHANGE)`; ninguna llamada con `carpeta_base: <raíz>/p` copia el fichero de fuera. Con el
/// mutante `base: Some(&base)` → `base: None` en `ordenes.rs` (lanzar vuelve a abrir la carpeta por su texto), esta
/// prueba cae (la revisión midió 33 de 150 copias de fuera; ninguna otra prueba lo cazaba).
#[test]
fn la_carrera_de_la_carpeta_base_cambiada_por_un_enlace_no_cuela_un_fichero_de_fuera() {
    use std::sync::atomic::{AtomicBool, Ordering};
    use std::sync::Arc;
    let b = Banco::nuevo("carrera_base");
    let base = b.base();
    let fuera = b.dir.join("fuera");
    std::fs::create_dir_all(&fuera).unwrap();
    std::fs::write(fuera.join("x.stl"), b"solid FUERA\n").unwrap();
    std::fs::create_dir_all(base.join("p")).unwrap();
    std::fs::write(base.join("p/x.stl"), b"solid dentro\n").unwrap();
    std::os::unix::fs::symlink(&fuera, base.join("q")).unwrap();
    let sha_fuera = talos_contrato::sha256_hex(b"solid FUERA\n");
    let parar = Arc::new(AtomicBool::new(false));
    let (a, c) = (
        std::ffi::CString::new(base.join("p").to_str().unwrap()).unwrap(),
        std::ffi::CString::new(base.join("q").to_str().unwrap()).unwrap(),
    );
    let p = parar.clone();
    let hilo = std::thread::spawn(move || {
        while !p.load(Ordering::Relaxed) {
            // SAFETY: `renameat2` con dos rutas terminadas en nulo que son nuestras.
            unsafe {
                libc::renameat2(
                    libc::AT_FDCWD,
                    a.as_ptr(),
                    libc::AT_FDCWD,
                    c.as_ptr(),
                    libc::RENAME_EXCHANGE,
                )
            };
        }
    });
    let mut s = b.servidor();
    let mut vistos = std::collections::BTreeMap::new();
    let mut ids = vec![];
    for i in 0..150 {
        let r = s.llamar(
            "operacion_falsa",
            json!({ "modo": "tarda", "segundos": 0, "etiqueta": i.to_string(), "probeta": "x.stl",
                    "carpeta_base": base.join("p"), "esperar_s": 0 }),
            PLAZO,
        );
        let clave = r.json["codigo"]
            .as_str()
            .or(r.json["estado"].as_str())
            .unwrap_or("?")
            .to_string();
        *vistos.entry(clave).or_insert(0) += 1;
        if let Some(id) = r.json["id_trabajo"].as_str() {
            ids.push(id.to_string());
        }
    }
    parar.store(true, Ordering::Relaxed);
    hilo.join().unwrap();
    drop(s);
    eprintln!("150 llamadas con la carrera sobre la carpeta base: {vistos:?}");
    let de_fuera: Vec<&String> = ids
        .iter()
        .filter(|id| {
            let t = leer_json(&b.carpeta_trabajo(id).join("peticion.json"));
            t["entradas"][0]["sha256"] == sha_fuera.as_str()
        })
        .collect();
    assert!(
        de_fuera.is_empty(),
        "{} trabajos con el fichero de fuera",
        de_fuera.len()
    );
    // Los dos estados se vieron: la carrera pasó de verdad.
    assert!(
        vistos.contains_key("carpeta_base_no_permitida"),
        "{vistos:?}"
    );
    assert!(!ids.is_empty(), "{vistos:?}");
}

/// R9 de `docs/revisiones/2026-11-29-arreglos-a18.md` (D-038): por MCP, `estado` y `cancelar` solo ven trabajos cuya
/// carpeta base queda dentro de las raíces del servidor; los demás dan `trabajo_desconocido`, como un id que no existe.
/// Por terminal, sin cambio. Con el código de antes (sonda r05), el servidor A leía el recibo de B y le cancelaba un
/// trabajo.
#[test]
fn estado_y_cancelar_por_mcp_no_ven_trabajos_de_otras_raices() {
    let mut b = Banco::nuevo("otras_raices");
    let base = b.base();
    let otra = b.dir.join("otra");
    std::fs::create_dir_all(&otra).unwrap();
    std::fs::write(otra.join("probeta.stl"), b"solid de otra\n").unwrap();
    b.raices = vec![otra.clone()];
    let mut srv_b = b.servidor();
    let corto = srv_b.llamar_hasta_recibo(
        "operacion_falsa",
        json!({ "modo": "tarda", "probeta": "probeta.stl", "carpeta_base": otra }),
        ESPERA_LARGA,
    );
    assert_eq!(corto.json["codigo"], "hecho", "{}", corto.json);
    let id_corto = corto.json["id_trabajo"].as_str().unwrap().to_string();
    let largo = srv_b.llamar(
        "operacion_falsa",
        json!({ "modo": "tarda", "segundos": 20, "etiqueta": "largo", "carpeta_base": otra, "esperar_s": 0 }),
        PLAZO,
    );
    let id_largo = largo.json["id_trabajo"].as_str().unwrap().to_string();
    b.raices = vec![base.clone()];
    let mut srv_a = b.servidor();
    let propio = srv_a.llamar_hasta_recibo(
        "operacion_falsa",
        json!({ "modo": "tarda", "carpeta_base": base }),
        ESPERA_LARGA,
    );
    let id_propio = propio.json["id_trabajo"].as_str().unwrap().to_string();
    let desconocido = srv_a.llamar("estado", json!({ "id_trabajo": "a".repeat(64) }), PLAZO);
    for (herramienta, id) in [
        ("estado", &id_corto),
        ("estado", &id_largo),
        ("cancelar", &id_largo),
    ] {
        let r = srv_a.llamar(herramienta, json!({ "id_trabajo": id }), PLAZO);
        assert!(r.es_error, "{herramienta}: {}", r.json);
        assert_eq!(
            r.json["codigo"], "trabajo_desconocido",
            "{herramienta}: {}",
            r.json
        );
        // El mismo mensaje que un id que no existe (salvo el id): no dice que el trabajo está.
        assert_eq!(
            r.json["mensaje"], desconocido.json["mensaje"],
            "{herramienta}"
        );
    }
    for detalle in ["todo", "datos"] {
        let r = srv_a.llamar(
            "estado",
            json!({ "id_trabajo": id_corto, "detalle": detalle }),
            PLAZO,
        );
        assert_eq!(r.json["codigo"], "trabajo_desconocido", "{}", r.json);
    }
    assert!(!b.carpeta_trabajo(&id_largo).join("cancelar").exists());
    // Los suyos sí; y B ve los suyos, que siguen como estaban.
    let r = srv_a.llamar("estado", json!({ "id_trabajo": id_propio }), PLAZO);
    assert_eq!(r.json["codigo"], "hecho", "{}", r.json);
    let r = srv_b.llamar(
        "estado",
        json!({ "id_trabajo": id_largo, "esperar_s": 0 }),
        PLAZO,
    );
    assert!(r.en_curso(), "{}", r.json);
    // Por terminal, sin raíces: lo ve.
    let (codigo, v) = b.talos(&["estado", &id_corto], &b.dir);
    assert_eq!((codigo, v["codigo"].as_str()), (0, Some("hecho")), "{v}");
    srv_b.llamar("cancelar", json!({ "id_trabajo": id_largo }), PLAZO);
}

/// S1 de la segunda pasada (`docs/revisiones/2026-11-29-arreglos-a18.md`, D-039 (1)): ninguna carpeta del PATH del
/// servidor puede quedar dentro de una raíz (delante o detrás, exista o no), y una entrada vacía o relativa no deja
/// arrancar: `uso_incorrecto`, con la carpeta y la raíz. Además `systemd-run` y el programa de cada ejecutor se resuelven
/// una vez al arrancar y se ejecutan por esa ruta: uno que aparezca después antes en el PATH no se usa. Con el código de
/// antes, las sondas s20 (f) y s21 arrancaban con `<raíz>/.venv/bin` en el PATH y ejecutaban lo que el agente ponía ahí.
#[test]
fn una_carpeta_del_path_dentro_de_una_raiz_o_una_entrada_vacia_o_relativa_no_dejan_arrancar() {
    let b = Banco::nuevo("path_d039");
    let base = b.base();
    let raiz = base.canonicalize().unwrap();
    let real = std::env::var("PATH").unwrap();
    let venv = base.join(".venv/bin");
    std::fs::create_dir_all(&venv).unwrap();
    let python = std::fs::canonicalize(
        String::from_utf8(
            Command::new("sh")
                .args(["-c", "command -v python3"])
                .output()
                .unwrap()
                .stdout,
        )
        .unwrap()
        .trim(),
    )
    .unwrap();
    let mut e = ejecutores(1, 200, 60);
    e["ordenes"]["operacion_falsa"]["argv"] = json!([python, operacion_falsa()]);
    b.poner_ejecutores(&e);
    for (path, dice) in [
        (
            format!("{}:{real}", venv.display()),
            venv.display().to_string(),
        ),
        (
            format!("{real}:{}", venv.display()),
            venv.display().to_string(),
        ),
        (
            format!("{real}:{}", base.join("no-existe/bin").display()),
            base.join("no-existe/bin").display().to_string(),
        ),
        (format!("::{real}"), "“”".to_string()),
        (format!(".:{real}"), "“.”".to_string()),
        (format!("bin:{real}"), "“bin”".to_string()),
    ] {
        let mut c = b.orden_mcp();
        c.env("PATH", &path);
        let (salida, v) = que_no_arranca(c);
        assert_eq!(
            (salida, v["codigo"].as_str()),
            (3, Some("uso_incorrecto")),
            "{path}: {v}"
        );
        let m = v["mensaje"].as_str().unwrap();
        assert!(
            m.contains(&dice) && m.contains(raiz.to_str().unwrap()),
            "{path}: {m}"
        );
    }

    // Lo que el núcleo lanza por nombre se resuelve al arrancar: un `systemd-run` o un `python3` que aparecen después
    // en una carpeta anterior del PATH (fuera de las raíces) no se ejecutan.
    b.poner_ejecutores(&ejecutores(1, 200, 60));
    let delante = b.dir.join("bin-delante");
    std::fs::create_dir_all(&delante).unwrap();
    let mut c = b.orden_mcp();
    c.env("PATH", format!("{}:{real}", delante.display()));
    let mut s = ClienteMcp::arrancar(c, &b.dir.join("mcp-path.stderr"));
    let marca = b.dir.join("MARCA-por-el-PATH");
    for programa in ["systemd-run", "python3"] {
        escribir_ejecutable(
            &delante.join(programa),
            &format!(
                "#!/bin/sh\necho {programa} >> '{}'\nexit 1\n",
                marca.display()
            ),
        );
    }
    let r = s.llamar_hasta_recibo(
        "operacion_falsa",
        json!({ "modo": "tarda", "carpeta_base": base }),
        ESPERA_LARGA,
    );
    assert_eq!(r.json["codigo"], "hecho", "{}", r.json);
    assert!(
        !marca.exists(),
        "se ejecutó por el PATH: {}",
        std::fs::read_to_string(&marca).unwrap_or_default()
    );
}

/// S4 de la segunda pasada (D-039 (2)): la inclusión con la carpeta de estado se mira en los dos sentidos: tampoco
/// puede haber una raíz dentro de ella (`carpeta_estado_invalida`). Con el código de antes, la sonda s25 (1) arrancaba
/// con `--raiz <estado>/trabajos` y servía un recibo forjado.
#[test]
fn una_raiz_dentro_de_la_carpeta_de_estado_no_deja_arrancar() {
    let mut b = Banco::nuevo("raiz_en_estado");
    let trabajos = b.estado.join("trabajos");
    std::fs::create_dir_all(&trabajos).unwrap();
    std::os::unix::fs::symlink(&trabajos, b.dir.join("alias")).unwrap();
    for raiz in [trabajos.clone(), b.dir.join("alias")] {
        b.raices = vec![b.base(), raiz.clone()];
        let (salida, v) = b.servidor_que_no_arranca();
        assert_eq!(
            (salida, v["codigo"].as_str()),
            (3, Some("carpeta_estado_invalida")),
            "{}: {v}",
            raiz.display()
        );
        let m = v["mensaje"].as_str().unwrap();
        assert!(
            m.contains(trabajos.canonicalize().unwrap().to_str().unwrap())
                && m.contains(b.estado.to_str().unwrap()),
            "{m}"
        );
    }
}

/// S2 y S5 de la segunda pasada (D-039 (3)), contra descuidos de quien instala: no arranca si `argv[0]` es relativo
/// con «/», si un argumento del `argv` nombra una raíz como texto (como se dio o resuelta), si una variable del
/// `entorno` de un ejecutor nombra una raíz (`ejecutores_invalidos`), ni si `LD_PRELOAD`, `LD_LIBRARY_PATH` o
/// `PYTHONPATH` del servidor nombran algo de dentro (`uso_incorrecto`). Lo que el `argv` manda hacer no se interpreta
/// (`sh -c` con rutas armadas, `#!`, lo que importa el trabajador): es el límite de D-039. Con el código de antes, las
/// sondas s20 (a, b, c, e, g) y s26 arrancaban.
#[test]
fn lo_que_nombran_el_argv_o_el_entorno_dentro_de_una_raiz_no_deja_arrancar() {
    let mut b = Banco::nuevo("d039_nombres");
    let base = b.base();
    let real = base.canonicalize().unwrap();
    std::os::unix::fs::symlink(&base, b.dir.join("alias")).unwrap();
    let alias = b.dir.join("alias");
    let falsa = operacion_falsa();
    let python = "python3";
    let argvs = [
        json!(["./python3", falsa]),
        json!(["bin/python3", falsa]),
        json!([
            "/bin/sh",
            "-c",
            format!("exec {python} {}/w.py \"$@\"", base.display()),
            "sh"
        ]),
        json!([
            python,
            "-c",
            format!("exec(open('{}/w.py').read())", base.display())
        ]),
        json!([python, falsa, format!("--guion={}/w.py", base.display())]),
        json!([python, falsa, format!("--guion={}/w.py", real.display())]),
    ];
    for argv in argvs {
        let mut e = ejecutores(1, 200, 60);
        e["ordenes"]["operacion_falsa"]["argv"] = argv.clone();
        b.poner_ejecutores(&e);
        let (salida, v) = b.servidor_que_no_arranca();
        assert_eq!(
            (salida, v["codigo"].as_str()),
            (3, Some("ejecutores_invalidos")),
            "{argv}: {v}"
        );
    }
    // Una raíz dada por un enlace se reconoce por los dos textos.
    b.raices = vec![alias.clone()];
    for texto in [alias.display().to_string(), real.display().to_string()] {
        let mut e = ejecutores(1, 200, 60);
        e["ordenes"]["operacion_falsa"]["argv"] = json!([python, falsa, format!("--x={texto}/y")]);
        b.poner_ejecutores(&e);
        let (_, v) = b.servidor_que_no_arranca();
        assert_eq!(v["codigo"], "ejecutores_invalidos", "{texto}: {v}");
    }
    b.raices = vec![base.clone()];
    // El entorno que el ejecutor pasa al trabajador.
    let mut e = ejecutores(1, 200, 60);
    e["ordenes"]["operacion_falsa"]["entorno"] = json!(["TALOS_PRUEBA_RUTA"]);
    b.poner_ejecutores(&e);
    let mut c = b.orden_mcp();
    c.env(
        "TALOS_PRUEBA_RUTA",
        format!("/usr/lib:{}/lib", base.display()),
    );
    let (_, v) = que_no_arranca(c);
    assert_eq!(v["codigo"], "ejecutores_invalidos", "{v}");
    assert!(
        v["mensaje"].as_str().unwrap().contains("TALOS_PRUEBA_RUTA"),
        "{v}"
    );
    // LD_PRELOAD, LD_LIBRARY_PATH y PYTHONPATH del servidor.
    b.poner_ejecutores(&ejecutores(1, 200, 60));
    for (var, valor) in [
        ("LD_PRELOAD", format!("{}/lib/pre.so", base.display())),
        (
            "LD_LIBRARY_PATH",
            format!("/usr/lib:{}/lib", base.display()),
        ),
        ("PYTHONPATH", format!("{}/lib", real.display())),
    ] {
        let mut c = b.orden_mcp();
        c.env(var, &valor);
        let (salida, v) = que_no_arranca(c);
        assert_eq!(
            (salida, v["codigo"].as_str()),
            (3, Some("uso_incorrecto")),
            "{var}={valor}: {v}"
        );
        assert!(v["mensaje"].as_str().unwrap().contains(var), "{v}");
    }
    // Lo que no nombra una raíz arranca: una carpeta cuyo nombre empieza por el de la raíz no es la raíz, y una
    // variable del entorno con rutas de fuera vale.
    let mut e = ejecutores(1, 200, 60);
    e["ordenes"]["operacion_falsa"]["argv"] =
        json!([python, falsa, format!("--x={}x/y", base.display())]);
    e["ordenes"]["operacion_falsa"]["entorno"] = json!(["TALOS_PRUEBA_RUTA"]);
    b.poner_ejecutores(&e);
    let mut c = b.orden_mcp();
    c.env("TALOS_PRUEBA_RUTA", "/usr/lib");
    drop(ClienteMcp::arrancar(c, &b.dir.join("mcp-bueno.stderr")));
}

/// Los puntos de montaje de este espacio de montaje que quedan bajo `dir` (de `/proc/self/mountinfo`).
fn montajes_bajo(dir: &Path) -> Vec<PathBuf> {
    let dir = std::fs::canonicalize(dir).unwrap_or_else(|_| dir.to_path_buf());
    std::fs::read_to_string("/proc/self/mountinfo")
        .unwrap()
        .lines()
        .filter_map(|l| l.split(' ').nth(4))
        .map(|p| PathBuf::from(p.replace("\\040", " ")))
        .filter(|p| p.starts_with(&dir))
        .collect()
}

/// D-036 (2) con D-039: el supervisor que suelta el servidor desmonta con el `fusermount3` que el servidor encontró al
/// arrancar, no con el que haya en el PATH al cerrar. Tras arrancar se pone otro `fusermount3` falso antes en el PATH:
/// no se ejecuta, y el montaje muerto que dejó el trabajador desaparece.
#[test]
fn el_supervisor_desmonta_con_el_fusermount_que_resolvio_el_servidor_al_arrancar() {
    let mut b = Banco::nuevo("fuse_mcp");
    let base = b.base();
    let (antes, despues) = (b.dir.join("pa"), b.dir.join("pb"));
    std::fs::create_dir_all(&antes).unwrap();
    std::fs::create_dir_all(&despues).unwrap();
    let real = std::env::var("PATH")
        .unwrap()
        .split(':')
        .map(|d| Path::new(d).join("fusermount3"))
        .find(|p| p.is_file())
        .expect("no hay fusermount3 en PATH");
    std::os::unix::fs::symlink(&real, despues.join("fusermount3")).unwrap();
    b.env_extra.push((
        "PATH".into(),
        format!(
            "{}:{}:{}",
            antes.display(),
            despues.display(),
            std::env::var("PATH").unwrap()
        ),
    ));
    // El trabajador: la operación falsa en modo `monta_fuse` con el `fusermount3` de verdad (la declaración no lo
    // ofrece por MCP).
    let envoltorio = b.dir.join("monta.py");
    std::fs::write(
        &envoltorio,
        format!(
            "import json, runpy, sys\n\
             t = json.load(open(sys.argv[1]))\n\
             t['parametros']['modo'] = 'monta_fuse'\n\
             t['parametros']['fusermount'] = {:?}\n\
             copia = sys.argv[2] + '/peticion-monta.json'\n\
             json.dump(t, open(copia, 'w'))\n\
             sys.argv = ['operacion_falsa.py', copia, sys.argv[2]]\n\
             runpy.run_path({:?}, run_name='__main__')\n",
            real.display().to_string(),
            operacion_falsa().display().to_string()
        ),
    )
    .unwrap();
    let mut e = ejecutores(2, 200, 120);
    e["ordenes"]["operacion_falsa"]["argv"] = json!(["python3", envoltorio]);
    b.poner_ejecutores(&e);
    let mut s = b.servidor();
    let marca = b.dir.join("falso-ejecutado");
    escribir_ejecutable(
        &antes.join("fusermount3"),
        &format!("#!/bin/sh\ntouch '{}'\nexit 1\n", marca.display()),
    );
    let r = s.llamar(
        "operacion_falsa",
        json!({ "modo": "tarda", "carpeta_base": base, "esperar_s": 0 }),
        PLAZO,
    );
    let id = r.json["id_trabajo"].as_str().unwrap().to_string();
    let montado = b.carpeta_trabajo(&id).join("salida/montado");
    let inicio = Instant::now();
    while !montado.exists() && inicio.elapsed() < Duration::from_secs(10) {
        std::thread::sleep(Duration::from_millis(20));
    }
    let quedan = || montajes_bajo(&b.carpeta_trabajo(&id));
    let limpiar = |m: &[PathBuf]| {
        for p in m {
            let _ = Command::new(&real).args(["-u", "-z"]).arg(p).status();
        }
    };
    let montados = quedan();
    if montados.len() != 1 {
        limpiar(&montados);
        panic!("el trabajador no llegó a montar: {montados:?}");
    }
    let c = s.llamar("cancelar", json!({ "id_trabajo": id }), PLAZO);
    let restos = quedan();
    limpiar(&restos);
    assert_eq!(c.json["codigo"], "cancelado", "{}", c.json);
    let registro =
        std::fs::read_to_string(b.carpeta_trabajo(&id).join("registro.log")).unwrap_or_default();
    assert!(restos.is_empty(), "queda montado {restos:?}: {registro}");
    assert!(
        !marca.exists(),
        "se ejecutó el fusermount3 que se puso en el PATH después de arrancar"
    );
}

/// D-040 (R6) por MCP: un trabajo con el estado de un formato anterior tiene salida para el agente con `reintentar:
/// true` (se aparta entero y se vuelve a ejecutar); sin pedirlo, `estado_de_otra_version` (`isError`).
#[test]
fn por_mcp_un_trabajo_de_un_formato_anterior_se_relanza_con_reintentar() {
    let b = Banco::nuevo("formato_anterior_mcp");
    let base = b.base();
    let mut s = b.servidor();
    let args = json!({ "modo": "tarda", "segundos": 0.1, "carpeta_base": base });
    let r = s.llamar_hasta_recibo("operacion_falsa", args.clone(), ESPERA_LARGA);
    assert_eq!(r.json["veredicto"], "pasa", "{}", r.json);
    let id = r.json["id_trabajo"].as_str().unwrap().to_string();
    let estado = b.carpeta_trabajo(&id).join("estado.json");
    // Que el supervisor haya salido (o sea un zombi): después ya no reescribe estado.json.
    let mut viejo = leer_json(&estado);
    let supervisor = viejo["pid_supervisor"].as_i64().unwrap();
    let vivo = || {
        std::fs::read_to_string(format!("/proc/{supervisor}/stat")).is_ok_and(|t| {
            !matches!(
                t[t.rfind(')').unwrap() + 1..].split_whitespace().next(),
                Some("Z") | Some("X")
            )
        })
    };
    let inicio = Instant::now();
    while vivo() && inicio.elapsed() < Duration::from_secs(10) {
        std::thread::sleep(Duration::from_millis(20));
    }
    viejo = leer_json(&estado);
    viejo["formato"] = json!("talos-estado-interno/1");
    std::fs::write(&estado, serde_json::to_vec(&viejo).unwrap()).unwrap();
    let r = s.llamar("operacion_falsa", args.clone(), PLAZO);
    assert!(r.es_error, "{}", r.json);
    assert_eq!(r.json["codigo"], "estado_de_otra_version", "{}", r.json);
    let mut otra = args.clone();
    otra["reintentar"] = json!(true);
    let r = s.llamar_hasta_recibo("operacion_falsa", otra, ESPERA_LARGA);
    assert_eq!(r.json["veredicto"], "pasa", "{}", r.json);
    assert_eq!(r.json["id_trabajo"], id.as_str());
    assert_eq!(
        leer_json(&b.carpeta_trabajo(&id).join("intentos/1/estado.json"))["formato"],
        "talos-estado-interno/1"
    );
}

/// T1 (D-037): la cadena de enlaces de lo que ejecuta o en lo que confía el servidor se mira salto a salto. Un enlace
/// de fuera que pasa por un enlace DENTRO de una raíz y vuelve a salir no deja arrancar (el agente redirigiría ese
/// enlace después): en `argv[0]`, en el programa del PATH y en la carpeta de estado. Una cadena toda fuera, sí.
#[test]
fn un_enlace_intermedio_dentro_de_una_raiz_no_deja_arrancar() {
    use std::os::unix::fs::symlink;
    let b = Banco::nuevo("t1_enlaces");
    let base = b.base();
    let python = std::env::var("PATH")
        .unwrap()
        .split(':')
        .map(|d| Path::new(d).join("python3"))
        .find(|p| p.is_file())
        .expect("no hay python3 en PATH");
    let fuera = b.dir.join("fuera");
    std::fs::create_dir_all(fuera.join("bin")).unwrap();
    std::fs::create_dir_all(base.join(".venv/bin")).unwrap();
    symlink(&python, base.join(".venv/bin/python")).unwrap();
    // (A1) argv[0] de fuera → enlace en la raíz → el python del sistema.
    symlink(base.join(".venv/bin/python"), fuera.join("cq-python")).unwrap();
    let mut e = ejecutores(1, 200, 60);
    e["ordenes"]["operacion_falsa"]["argv"] = json!([fuera.join("cq-python"), operacion_falsa()]);
    b.poner_ejecutores(&e);
    let (salida, v) = b.servidor_que_no_arranca();
    assert_eq!(
        (salida, v["codigo"].as_str()),
        (3, Some("ejecutores_invalidos")),
        "A1: {v}"
    );
    // (A2) el python3 del PATH: <fuera>/bin/python3 → enlace en la raíz → el del sistema.
    symlink(base.join(".venv/bin/python"), fuera.join("bin/python3")).unwrap();
    b.poner_ejecutores(&ejecutores(1, 200, 60));
    let mut c = b.orden_mcp();
    c.env(
        "PATH",
        format!(
            "{}:{}",
            fuera.join("bin").display(),
            std::env::var("PATH").unwrap()
        ),
    );
    let (salida, v) = que_no_arranca(c);
    assert_eq!(
        (salida, v["codigo"].as_str()),
        (3, Some("ejecutores_invalidos")),
        "A2: {v}"
    );
    // (A3) TALOS_ESTADO de fuera → enlace en la raíz → otra carpeta de fuera.
    let otra = b.dir.join("otra/est");
    std::fs::create_dir_all(&otra).unwrap();
    symlink(&otra, base.join("enl_estado")).unwrap();
    symlink(base.join("enl_estado"), fuera.join("est")).unwrap();
    let mut c = b.orden_mcp();
    c.env("TALOS_ESTADO", fuera.join("est"));
    let (salida, v) = que_no_arranca(c);
    assert_eq!(
        (salida, v["codigo"].as_str()),
        (3, Some("carpeta_estado_invalida")),
        "A3: {v}"
    );
    // Una cadena de dos enlaces toda fuera de las raíces arranca.
    symlink(&python, fuera.join("py-a")).unwrap();
    symlink(fuera.join("py-a"), fuera.join("py-b")).unwrap();
    let mut e = ejecutores(1, 200, 60);
    e["ordenes"]["operacion_falsa"]["argv"] = json!([fuera.join("py-b"), operacion_falsa()]);
    b.poner_ejecutores(&e);
    drop(b.servidor());
}

/// T2 (D-039 (3)): `LD_AUDIT` del servidor también se mira, y los valores del `entorno` de un ejecutor se miran además
/// con cada ruta absoluta resuelta: un alias de fuera que apunta a la raíz no deja arrancar.
#[test]
fn ld_audit_y_un_alias_de_la_raiz_en_el_entorno_no_dejan_arrancar() {
    let b = Banco::nuevo("t2_entorno");
    let base = b.base();
    let mut c = b.orden_mcp();
    c.env("LD_AUDIT", format!("{}/lib/aud.so", base.display()));
    let (salida, v) = que_no_arranca(c);
    assert_eq!(
        (salida, v["codigo"].as_str()),
        (3, Some("uso_incorrecto")),
        "LD_AUDIT: {v}"
    );
    assert!(v["mensaje"].as_str().unwrap().contains("LD_AUDIT"), "{v}");
    std::os::unix::fs::symlink(&base, b.dir.join("alias")).unwrap();
    let mut e = ejecutores(1, 200, 60);
    e["ordenes"]["operacion_falsa"]["entorno"] = json!(["PYTHONUSERBASE"]);
    b.poner_ejecutores(&e);
    let mut c = b.orden_mcp();
    c.env(
        "PYTHONUSERBASE",
        format!("{}/.pyuser", b.dir.join("alias").display()),
    );
    let (salida, v) = que_no_arranca(c);
    assert_eq!(
        (salida, v["codigo"].as_str()),
        (3, Some("ejecutores_invalidos")),
        "alias: {v}"
    );
    assert!(
        v["mensaje"].as_str().unwrap().contains("PYTHONUSERBASE"),
        "{v}"
    );
    // Una variable con rutas de fuera (y algo que no es una ruta) arranca.
    let mut c = b.orden_mcp();
    c.env("PYTHONUSERBASE", "/usr/lib:http://ejemplo/x");
    drop(ClienteMcp::arrancar(c, &b.dir.join("mcp-bueno.stderr")));
}

/// P1: el plazo de una orden se cuenta desde que empieza la llamada, no desde que acaba de lanzar (D-025). Con
/// entradas que tardan segundos en copiarse (receta de M1), la llamada vuelve a los `esperar_s` (o al acabar de copiar,
/// si eso tarda más), no a «copiar + esperar_s». Caza el mutante que calcula el fin después de `lanzar`.
#[test]
fn el_plazo_de_la_orden_cuenta_desde_que_empieza_la_llamada_aunque_copiar_tarde() {
    let b = Banco::nuevo("plazo_copia");
    let base = b.base();
    let mut extras = vec![];
    for i in 0..6 {
        let nombre = format!("grande-{i}.bin");
        // Disperso: no ocupa disco, pero se lee, se pesa y se copia entero.
        std::fs::File::create(base.join(&nombre))
            .unwrap()
            .set_len(64 << 20)
            .unwrap();
        extras.push(nombre);
    }
    let mut s = b.servidor();
    let esperar = Duration::from_secs(10);
    let inicio_ms = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap()
        .as_millis() as i64;
    let r = s.llamar(
        "operacion_falsa",
        json!({ "modo": "tarda", "segundos": 60, "carpeta_base": base,
                "esperar_s": esperar.as_secs(), "extras": extras }),
        Duration::from_secs(45),
    );
    assert!(r.en_curso(), "{}", r.json);
    let id = r.json["id_trabajo"].as_str().unwrap().to_string();
    let lanzado_ms = leer_json(&b.carpeta_trabajo(&id).join("estado.json"))["lanzado_ms"]
        .as_i64()
        .unwrap();
    s.llamar("cancelar", json!({ "id_trabajo": id }), PLAZO);
    // `lanzado` se anota al acabar de copiar.
    let copia = Duration::from_millis((lanzado_ms - inicio_ms).max(0) as u64);
    eprintln!(
        "medida: copiar 384 MiB {copia:?}; la llamada {:?}",
        r.duracion
    );
    assert!(
        copia >= Duration::from_millis(1500),
        "copiar tardó {copia:?}: la prueba no distingue «desde la llamada» de «desde lanzar»"
    );
    let plazo = esperar.max(copia);
    assert!(
        r.duracion < plazo + Duration::from_millis(1500),
        "la llamada duró {:?}: el plazo de {esperar:?} no se contó desde que empezó (copiar tardó {copia:?})",
        r.duracion
    );
}

/// H1 / D-041 por MCP: `cancelar` a un trabajador que vuelca un recibo `pasa` con SIGTERM y sale con 0 devuelve
/// `cancelado`, la misma llamada lo sirve y `reintentar: true` lo vuelve a ejecutar (sonda `s4_veredicto.py a`).
#[test]
fn por_mcp_cancelar_a_uno_que_vuelca_su_recibo_con_sigterm_da_cancelado_y_se_reintenta() {
    let b = Banco::nuevo("h1_mcp");
    let base = b.base();
    // El trabajador: la operación falsa en modo `recibo_en_term` (la declaración no lo ofrece por MCP).
    let envoltorio = b.dir.join("en_term.py");
    std::fs::write(
        &envoltorio,
        format!(
            "import json, runpy, sys\n\
             t = json.load(open(sys.argv[1]))\n\
             t['parametros']['modo'] = 'recibo_en_term'\n\
             copia = sys.argv[2] + '/peticion-en-term.json'\n\
             json.dump(t, open(copia, 'w'))\n\
             sys.argv = ['operacion_falsa.py', copia, sys.argv[2]]\n\
             runpy.run_path({:?}, run_name='__main__')\n",
            operacion_falsa().display().to_string()
        ),
    )
    .unwrap();
    let mut e = ejecutores(2, 200, 120);
    e["ordenes"]["operacion_falsa"]["argv"] = json!(["python3", envoltorio]);
    b.poner_ejecutores(&e);
    let mut s = b.servidor();
    let args = json!({ "modo": "tarda", "carpeta_base": base, "esperar_s": 0 });
    let r = s.llamar("operacion_falsa", args.clone(), PLAZO);
    let id = r.json["id_trabajo"].as_str().unwrap().to_string();
    let pid = b.carpeta_trabajo(&id).join("salida/trabajador.pid");
    let inicio = Instant::now();
    while !pid.exists() && inicio.elapsed() < Duration::from_secs(10) {
        std::thread::sleep(Duration::from_millis(20));
    }
    let c = s.llamar("cancelar", json!({ "id_trabajo": id }), PLAZO);
    assert_eq!(c.json["codigo"], "cancelado", "{}", c.json);
    let r = s.llamar("operacion_falsa", args.clone(), PLAZO);
    assert_eq!(r.json["codigo"], "cancelado", "{}", r.json);
    let mut otra = args.clone();
    otra["reintentar"] = json!(true);
    let r = s.llamar("operacion_falsa", otra, PLAZO);
    assert!(r.en_curso(), "{}", r.json);
    assert_eq!(r.json["id_trabajo"], id.as_str());
    s.llamar("cancelar", json!({ "id_trabajo": id }), PLAZO);
}
