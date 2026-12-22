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
    raiz_repo().join("nucleo/pruebas/casos/operacion_falsa.json")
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
            t.json["veredicto"],
            t.json["codigo"],
            t.salida,
            m.json["veredicto"],
            m.json["codigo"],
            &t.json["id_trabajo"].as_str().unwrap_or("-")
                [..8.min(t.json["id_trabajo"].as_str().unwrap_or("-").len())]
        );
    }
    let tabla = leer_json(&tabla_falsa());
    assert_eq!(
        informe.casos.len(),
        tabla["casos"].as_array().unwrap().len()
    );
    assert!(informe.fallos.is_empty(), "{:#?}", informe.fallos);
    assert!(informe.no_corridos.is_empty(), "{:?}", informe.no_corridos);
    // Cada veredicto de la lista cerrada sale al menos una vez, y también un código del núcleo.
    let veredictos: BTreeSet<&str> = informe
        .casos
        .iter()
        .filter_map(|(_, t, _)| t.json["veredicto"].as_str())
        .collect();
    assert_eq!(
        veredictos,
        BTreeSet::from(["pasa", "a_mirar", "falla", "no_evaluable", "rechazado"])
    );
    assert!(informe
        .casos
        .iter()
        .any(|(_, t, _)| t.json["codigo"] == "memoria"));
}

#[test]
fn el_corredor_caza_una_cara_que_no_da_lo_que_dice_la_tabla() {
    let b = Banco::nuevo("corredor_mal");
    let mut tabla = leer_json(&tabla_falsa());
    let casos = tabla["casos"].as_array_mut().unwrap();
    casos.retain(|c| {
        c["id"] == "pasa"
            || c["id"] == "misma-peticion-mismo-recibo"
            || c["id"] == "otra-etiqueta-otro-id"
            || c["id"] == "argumentos-que-no-cumplen"
            || c["id"] == "extra-que-no-existe"
    });
    casos[0]["espera"]["codigo"] = json!("falla_simulada");
    casos[1]["espera"]["al_repetir"]["relanzado"] = json!(true);
    casos[2]["espera"]["id_distinto_de"] = json!("no-hay-tal-caso");
    // Un error con otro código, y un error donde la tabla espera un recibo.
    casos[3]["espera"]["error"] = json!("entrada_ilegible");
    casos[4]["espera"] = json!({ "veredicto": "pasa", "codigo": "hecho", "salida": 0 });
    let ruta = b.dir.join("tabla.json");
    std::fs::write(&ruta, tabla.to_string()).unwrap();
    let informe = corredor(ruta).correr();
    let texto = informe.fallos.join("\n");
    for esperado in [
        "pasa: terminal: codigo",
        "pasa: MCP: codigo",
        "relanzado",
        "no-hay-tal-caso",
        "argumentos-que-no-cumplen: terminal: la tabla espera el error \"entrada_ilegible\"",
        "argumentos-que-no-cumplen: MCP: la tabla espera el error \"entrada_ilegible\"",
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
    let peticion = b.dir.join("peticion.json");
    let p = json!({ "formato": "talos-peticion/1", "orden": "operacion_falsa", "entradas": [],
                    "parametros": { "modo": "tmpdir", "ficheros": 20000 } });
    std::fs::write(&peticion, p.to_string()).unwrap();
    let (salida, s) = b.talos(&["lanzar", peticion.to_str().unwrap()], &base);
    assert_eq!(salida, 0, "{s}");
    let id = s["id_trabajo"].as_str().unwrap().to_string();
    let inicio = std::time::Instant::now();
    while b.talos(&["estado", &id, "--esperar", "5"], &base).1["formato"] != "talos-recibo/1" {
        assert!(inicio.elapsed() < ESPERA_LARGA, "{id} no da su recibo");
    }
    let copia = b.dir.join("copia");
    publicar::copiar_trabajo(&b.carpeta_trabajo(&id), &copia);
    let mut hay: Vec<String> = std::fs::read_dir(&copia)
        .unwrap()
        .map(|e| e.unwrap().file_name().to_string_lossy().into_owned())
        .collect();
    hay.sort();
    assert!(hay.contains(&"recibo.json".to_string()), "{hay:?}");
    assert!(
        !hay.iter().any(|x| x == "tmp" || x.starts_with('.')),
        "{hay:?}"
    );
}

/// Las reglas de `contratos/pruebas/test_contratos.py` para una tabla: un código puede ser del núcleo
/// (`contratos/nucleo/codigos.json`) con su veredicto, y un caso de error lleva solo `error` y `salida: 3`.
#[test]
fn la_declaracion_y_la_tabla_de_prueba_cumplen_los_contratos() {
    let decl_texto =
        std::fs::read_to_string(ordenes_de_prueba().join("operacion_falsa.json")).unwrap();
    let orden = talos_contrato::Orden::leer("operacion_falsa.json", &decl_texto).unwrap();
    let decl: Value = serde_json::from_str(&decl_texto).unwrap();
    validar_con("contratos/orden.schema.json", &decl);
    let tabla = leer_json(&tabla_falsa());
    assert_eq!(tabla["formato"], "talos-casos/1");
    assert_eq!(tabla["orden"], decl["nombre"]);
    let nucleo = leer_json(&raiz_repo().join("contratos/nucleo/codigos.json"));
    let salida = |v: &str| match v {
        "pasa" | "a_mirar" => 0,
        "falla" => 1,
        _ => 2,
    };
    let casos = tabla["casos"].as_array().unwrap();
    let ids: Vec<&str> = casos.iter().map(|c| c["id"].as_str().unwrap()).collect();
    assert_eq!(
        ids.iter().collect::<BTreeSet<_>>().len(),
        ids.len(),
        "ids repetidos"
    );
    let base = valor_minimo(&decl["entrada"]);
    for c in casos {
        for k in ["id", "que_prueba", "probeta", "peticion", "espera"] {
            assert!(c.get(k).is_some(), "{}: falta {k}", c["id"]);
        }
        let peticion = mezclar(&base, &c["peticion"]);
        let armada = orden.armar_peticion(&peticion, Path::new("/"));
        let e = &c["espera"];
        if e["error"] == "argumentos_invalidos" {
            assert!(
                armada.is_err(),
                "{}: la petición cumple la entrada",
                c["id"]
            );
        } else {
            armada.unwrap_or_else(|e| panic!("{}: la petición no cumple la entrada: {e}", c["id"]));
        }
        // Un error sin trabajo: un código de error del núcleo, salida 3 y nada más (contratos/README.md).
        if let Some(error) = e.get("error") {
            let claves: BTreeSet<&str> =
                e.as_object().unwrap().keys().map(|k| k.as_str()).collect();
            assert_eq!(claves, BTreeSet::from(["error", "salida"]), "{}", c["id"]);
            assert_eq!(e["salida"], 3, "{}", c["id"]);
            assert!(
                nucleo["codigos"]
                    .as_array()
                    .unwrap()
                    .iter()
                    .any(|x| &x["codigo"] == error && x["veredicto"] == "error"),
                "{}: {error} no es un error de codigos.json",
                c["id"]
            );
        }
        if let Some(codigo) = e["codigo"].as_str() {
            let de_la_orden = decl["codigos"]
                .as_array()
                .unwrap()
                .iter()
                .find(|x| x["codigo"] == codigo);
            let del_nucleo = nucleo["codigos"]
                .as_array()
                .unwrap()
                .iter()
                .find(|x| x["codigo"] == codigo && x["veredicto"] != "error");
            let declarado = de_la_orden
                .or(del_nucleo)
                .unwrap_or_else(|| panic!("{}: código {codigo} sin declarar", c["id"]));
            assert_eq!(declarado["veredicto"], e["veredicto"], "{}", c["id"]);
            assert_eq!(
                e["salida"],
                salida(e["veredicto"].as_str().unwrap()),
                "{}",
                c["id"]
            );
        }
        if let Some(otro) = e["id_distinto_de"].as_str() {
            assert!(ids.contains(&otro), "{}: id_distinto_de {otro}", c["id"]);
        }
    }
}

#[test]
fn argumentos_malos_se_rechazan_igual_por_las_dos_caras_sin_lanzar_nada() {
    let b = Banco::nuevo("malos_dos_caras");
    let base = b.base();
    let mut s = b.servidor();
    let por_las_dos = [
        (json!({ "modo": "tarda", "sobra": 1 }), "sobra"),
        (json!({ "modo": "tarda", "segundos": "uno" }), "segundos"),
        (json!({ "modo": "nadar" }), "modo"),
        (json!({ "segundos": 1 }), "modo"),
        (
            json!({ "modo": "tarda", "probeta": "../fuera.stl" }),
            "probeta",
        ),
        (
            json!({ "modo": "tarda", "probeta": "a/../../fuera.stl" }),
            "probeta",
        ),
        (
            json!({ "modo": "tarda", "extras": ["/etc/hostname"] }),
            "extras",
        ),
    ];
    for (args, campo) in por_las_dos {
        let t = Corredor::por_terminal(&b, "operacion_falsa", &args, &base, PLAZO);
        let m = Corredor::por_mcp(&mut s, "operacion_falsa", &args, Some(&base), PLAZO);
        for (cara, c) in [("terminal", &t), ("MCP", &m)] {
            assert_eq!(c.tipo, Tipo::Error, "{cara} {args}: {}", c.json);
            assert_eq!(
                c.json["codigo"], "argumentos_invalidos",
                "{cara} {args}: {}",
                c.json
            );
            assert!(
                c.json["mensaje"].as_str().unwrap().contains(campo),
                "{cara}: {}",
                c.json
            );
        }
        assert_eq!(t.salida, Some(3));
        assert_eq!(t.json["mensaje"], m.json["mensaje"], "{args}");
        assert_eq!(t.json["que_si_funcionaria"], m.json["que_si_funcionaria"]);
    }
    // La carpeta base solo se da por MCP (en la terminal es la carpeta actual). Relativa o fuera de las raíces, por su
    // texto: `carpeta_base_no_permitida` sin mirar el disco (D-038; antes, `argumentos_invalidos`). Dentro de la raíz
    // pero que no es una carpeta, o que no es texto o falta: `argumentos_invalidos`.
    let otro_fichero = base.join("probeta.stl");
    for (carpeta, codigo, dice) in [
        (
            Some(json!("relativa/sub")),
            "carpeta_base_no_permitida",
            "relativa/sub",
        ),
        (
            Some(json!("/no/existe/de/verdad")),
            "carpeta_base_no_permitida",
            "/no/existe/de/verdad",
        ),
        (
            Some(json!(otro_fichero)),
            "argumentos_invalidos",
            "carpeta_base",
        ),
        (Some(json!(7)), "argumentos_invalidos", "carpeta_base"),
        (None, "argumentos_invalidos", "carpeta_base"),
    ] {
        let mut a = json!({ "modo": "tarda" });
        if let Some(c) = carpeta.clone() {
            a["carpeta_base"] = c;
        }
        let m = Corredor::por_mcp(&mut s, "operacion_falsa", &a, None, PLAZO);
        assert_eq!(m.tipo, Tipo::Error, "{carpeta:?}: {}", m.json);
        assert_eq!(m.json["codigo"], codigo, "{carpeta:?}: {}", m.json);
        assert!(
            m.json["mensaje"].as_str().unwrap().contains(dice),
            "{}",
            m.json
        );
    }
    for (campo, valor) in [
        ("esperar_s", json!(31)),
        ("esperar_s", json!(-1)),
        ("esperar_s", json!("5")),
        ("reintentar", json!("sí")),
    ] {
        let mut a = json!({ "modo": "tarda" });
        a[campo] = valor.clone();
        let m = Corredor::por_mcp(&mut s, "operacion_falsa", &a, Some(&base), PLAZO);
        assert_eq!(
            m.json["codigo"], "argumentos_invalidos",
            "{campo}={valor}: {}",
            m.json
        );
        assert!(m.json["mensaje"].as_str().unwrap().contains(campo));
    }
    assert_eq!(b.trabajos(), 0, "se lanzó algo con argumentos malos");
}

/// Que el comprobador del corto (`comun/corto.rs`) ve lo que tiene que ver: un corto bueno pasa, y cada forma de esconder
/// algo da un fallo que lo nombra.
#[test]
fn el_comprobador_del_corto_caza_lo_que_se_esconde() {
    let entero = json!({
        "formato": "talos-recibo/1", "orden": "o", "version_orden": "1.0.0", "id_trabajo": "a", "veredicto": "falla",
        "codigo": "c", "mensaje": "m", "completo": true, "alcance": { "medido_sobre": "x", "no_cubre": ["y"] },
        "contexto": { "ruta_detalle": "/e" }, "entradas": [{ "papel": "tabla", "ruta": "t/mia.json" }], "herramientas": [1], "umbrales": { "u": 1, "v": 2 },
        "datos": {
            "a_mirar": [{ "tipo": "t", "texto": "uno" }, { "tipo": "t", "texto": "dos" }],
            "uniones": [{ "union": "a", "sujeta": true }, { "union": "b", "sujeta": null }, { "union": "c", "coeficiente": 0.5 },
                        { "union": "d", "coeficiente": 9 }, { "union": "e", "coeficiente": 1.5 }],
            "como": { "log": "l", "nivel": "a_mirar" }
        }
    });
    let todo = |n: u64| json!({ "faltan": n, "de": n });
    let bueno = json!({
        "formato": "talos-recibo-corto/1", "orden": "o", "version_orden": "1.0.0", "id_trabajo": "a",
        "veredicto": "falla", "codigo": "c", "mensaje": "m", "completo": true,
        "alcance": { "medido_sobre": "x", "no_cubre": ["y"] }, "umbrales": { "u": 1 },
        "datos": {
            "a_mirar": entero["datos"]["a_mirar"],
            "uniones": { "filas": [entero["datos"]["uniones"][1], entero["datos"]["uniones"][2]], "al_detalle": 3,
                         "de": 5, "porque": "sujetan", "en_breve": [{ "union": "a" }],
                         "mas_justa": { "union": "e", "coeficiente": 1.5 } },
            "como": { "nivel": "a_mirar" }
        },
        "recibo": { "ruta": "/e/recibo.json" },
        "no_de_serie": [{ "argumento": "tabla", "valor": "t/mia.json", "de_serie": "la de la orden" }],
        "al_detalle": {
            "contexto": todo(1), "entradas": todo(1), "herramientas": todo(1), "umbrales": { "faltan": 1, "de": 2 },
            "datos.uniones": { "faltan": 3, "de": 5 }, "datos.como": { "faltan": 1, "de": 2 }
        }
    });
    assert_eq!(comprobar_corto(&entero, &bueno), Vec::<String>::new());
    let a_mirar = json!([{ "tipo": "t", "texto": "uno" }]);
    for (donde, valor, nombra) in [
        ("/datos/a_mirar", a_mirar, "datos.a_mirar"),
        (
            "/datos/uniones/filas",
            json!([{ "union": "c", "coeficiente": 0.5 }]),
            "datos.uniones.1",
        ),
        (
            "/datos/uniones/filas",
            json!([{ "union": "b", "sujeta": null }]),
            "datos.uniones.2",
        ),
        (
            "/datos/uniones/filas/0/sujeta",
            json!(true),
            "datos.uniones",
        ),
        ("/datos/uniones/al_detalle", json!(0), "datos.uniones"),
        ("/datos/como", json!({}), "datos.como"),
        (
            "/al_detalle/umbrales",
            json!({ "faltan": 2, "de": 2 }),
            "umbrales",
        ),
        ("/al_detalle/datos.como", Value::Null, "datos.como"),
        ("/no_de_serie", json!([]), "t/mia.json"),
        ("/no_de_serie/0/valor", json!("t/otra.json"), "t/mia.json"),
        ("/datos/uniones/mas_justa", Value::Null, "más justa"),
        (
            "/datos/uniones/mas_justa",
            json!({ "union": "d", "coeficiente": 9 }),
            "más justa",
        ),
        (
            "/datos/uniones/mas_justa/union",
            json!("a"),
            "datos.uniones",
        ),
        ("/alcance/no_cubre", json!([]), "alcance"),
        ("/veredicto", json!("a_mirar"), "veredicto"),
        ("/datos/como/nuevo", Value::Null, "datos.como"),
    ] {
        let mut malo = bueno.clone();
        match malo.pointer_mut(donde) {
            Some(v) => *v = valor.clone(),
            None => malo["datos"]["como"]["nuevo"] = json!("inventado"),
        }
        let fallos = comprobar_corto(&entero, &malo);
        assert!(
            fallos.iter().any(|f| f.contains(nombra)),
            "{donde} = {valor} no se ve: {fallos:?}"
        );
    }
    // Qué filas pueden salir de una lista, con un coeficiente mínimo de 2 y un margen mínimo de 1 (no lo trae).
    for (fila, puede) in [
        (json!({ "coeficiente": 2.0, "margen": 1.0 }), true),
        (json!({ "coeficiente": 1.9 }), false),
        (json!({ "coeficiente": null, "solicitacion": 0.0 }), true),
        (json!({ "coeficiente": null, "solicitacion": 0.1 }), false),
        (json!({ "coeficiente": null }), false),
        (json!({ "margen": 0.9 }), false),
        (json!({ "masa_g": null }), false),
        (json!({ "dentro": [{ "cabe": null }] }), false),
        (json!({ "cumple": true, "masa_g": 3 }), true),
    ] {
        let mut e = entero.clone();
        e["datos"] = json!({ "lista": [fila] });
        e["umbrales"] = json!({ "coeficiente_min": { "valor": 2.0, "origen": "propuesta" } });
        let mut c = bueno.clone();
        c["datos"] = json!({ "lista": { "filas": [], "al_detalle": 1, "de": 1, "porque": "pasan", "en_breve": [fila] } });
        c["umbrales"] = e["umbrales"].clone();
        c["al_detalle"] = json!({ "contexto": todo(1), "entradas": todo(1), "herramientas": todo(1), "datos.lista": todo(1) });
        let fallos = comprobar_corto(&e, &c);
        assert_eq!(fallos.is_empty(), puede, "{fila}: {fallos:?}");
    }
}
