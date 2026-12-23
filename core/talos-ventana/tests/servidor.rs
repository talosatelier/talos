//! El binario ensamblado, de verdad, por HTTP: la línea de arranque, cada ruta con su esquema, lo que dice de cada
//! recibo, y cómo vive y muere (§1, §3, §4).

mod comun;

use std::process::{Command, Stdio};
use std::time::Duration;

use comun::*;
use serde_json::{json, Value};

#[test]
fn la_linea_de_arranque_es_una_sola_y_dice_url_clave_version_y_pid() {
    let (e, _) = Escenario::de_prueba("arranque");
    let mut s = arrancar_en(&e);
    validar("arranque", &s.arranque);
    assert_eq!(s.arranque["pid"], json!(s.pid));
    assert_eq!(s.arranque["version"], json!(env!("CARGO_PKG_VERSION")));
    assert_ne!(s.puerto, 0);
    // Otro arranque, otra clave.
    let otro = arrancar_en(&e);
    assert_ne!(s.clave, otro.clave);
    // La clave no va al registro.
    let _ = s.get("/api/v1/salud");
    drop(s.entrada.take());
    assert_eq!(
        s.esperar_salida(Duration::from_secs(5))
            .and_then(|st| st.code()),
        Some(0)
    );
    assert_eq!(
        s.resto.recv_timeout(Duration::from_secs(5)).unwrap(),
        "",
        "nada más en stdout"
    );
    assert!(
        !s.registro().contains(&s.clave),
        "la clave salió en el registro"
    );
}

#[test]
fn las_siete_rutas_responden_y_cada_respuesta_cumple_su_esquema() {
    let (e, ids) = Escenario::de_prueba("rutas");
    let s = arrancar_en(&e);
    let salud = s.json("/api/v1/salud");
    validar("salud", &salud);
    assert_eq!(salud["proyecto"]["nombre"], "proyecto");
    assert_eq!(
        salud["estado"]["carpeta"],
        json!(std::fs::canonicalize(&e.estado).unwrap().to_string_lossy())
    );
    let ordenes: Vec<&str> = salud["ordenes"]
        .as_array()
        .unwrap()
        .iter()
        .map(|o| o["orden"].as_str().unwrap())
        .collect();
    assert_eq!(
        ordenes,
        ["aguanta", "encaja", "medir", "se_imprime", "simula"]
    );

    let proyecto = s.json("/api/v1/proyecto");
    validar("proyecto", &proyecto);
    let ids_conjuntos: Vec<&str> = proyecto["conjuntos"]
        .as_array()
        .unwrap()
        .iter()
        .map(|c| c["id"].as_str().unwrap())
        .collect();
    assert_eq!(
        ids_conjuntos,
        ["brazo_y_mano", "otro"],
        "las cargas no son un conjunto"
    );
    let bym = &proyecto["conjuntos"][0];
    assert_eq!(bym["sha256"], json!(e.huella("brazo_y_mano.json")));
    assert_eq!(
        (
            bym["piezas"].as_u64(),
            bym["componentes"].as_u64(),
            bym["juntas"].as_u64()
        ),
        (Some(2), Some(2), Some(0))
    );

    let conjunto = s.json("/api/v1/conjuntos/brazo_y_mano");
    validar("conjunto", &conjunto);
    let recibos = s.json("/api/v1/recibos?conjunto=brazo_y_mano");
    validar("recibos", &recibos);
    let recibo = s.json(&format!("/api/v1/recibos/{}", ids.encaja));
    validar("recibo", &recibo);
    assert_eq!(recibo["ruta"], "recibos/brazo_y_mano/encaja.json");
    assert_eq!(
        (recibo["al_dia"].as_bool(), recibo["cotejo"].as_str()),
        (Some(true), Some("publicado"))
    );
    assert_eq!(recibo["recibo"]["orden"], "encaja");

    let malla = s.get(&format!("/api/v1/mallas/{}", ids.malla_brazo));
    assert_eq!(malla.estado, 200);
    assert_eq!(malla.cabecera("content-type"), Some("model/stl"));
    assert_eq!(
        malla.cabecera("content-length"),
        Some(malla.cuerpo.len().to_string().as_str())
    );
    assert_eq!(
        malla.cabecera("etag"),
        Some(format!("\"{}\"", ids.malla_brazo).as_str())
    );
    assert_eq!(
        malla.cabecera("cache-control"),
        Some("private, max-age=31536000, immutable")
    );
    assert_eq!(sha256(&malla.cuerpo), ids.malla_brazo);

    // Eventos: la cabecera y el primer trozo (la conexión queda abierta: se lee solo el principio).
    let mut c = std::net::TcpStream::connect(("127.0.0.1", s.puerto)).unwrap();
    c.set_read_timeout(Some(Duration::from_secs(5))).unwrap();
    use std::io::{Read, Write};
    write!(
        c,
        "GET /api/v1/eventos HTTP/1.1\r\nHost: 127.0.0.1:{}\r\nAuthorization: Bearer {}\r\n\r\n",
        s.puerto, s.clave
    )
    .unwrap();
    let mut buf = vec![0u8; 4096];
    let mut leido = Vec::new();
    while !String::from_utf8_lossy(&leido).contains(": talos-ventana\n\n") {
        let n = c.read(&mut buf).unwrap();
        assert!(n > 0, "se cerró: {}", String::from_utf8_lossy(&leido));
        leido.extend_from_slice(&buf[..n]);
    }
    let texto = String::from_utf8_lossy(&leido);
    assert!(texto.starts_with("HTTP/1.1 200 OK\r\n"), "{texto}");
    assert!(
        texto.contains("Content-Type: text/event-stream\r\n"),
        "{texto}"
    );
    assert!(
        !texto.to_ascii_lowercase().contains("content-length"),
        "{texto}"
    );
}

#[test]
fn las_piezas_dicen_su_solido_y_de_donde_sale_su_malla() {
    let (e, ids) = Escenario::de_prueba("piezas");
    let s = arrancar_en(&e);
    let c = s.json("/api/v1/conjuntos/brazo_y_mano");
    assert_eq!(c["sha256"], json!(e.huella("brazo_y_mano.json")));
    assert_eq!(
        c["conjunto"]["nombre"], "Brazo y mano de prueba",
        "el conjunto, tal cual"
    );
    let brazo = &c["piezas"][0];
    assert_eq!(brazo["id"], "brazo");
    assert_eq!(
        brazo["solido"],
        json!({ "ruta": "piezas/brazo.step", "tipo": "step", "existe": true,
                "sha256": e.huella("piezas/brazo.step"),
                "bytes": std::fs::metadata(e.proyecto.join("piezas/brazo.step")).unwrap().len() })
    );
    assert_eq!(
        brazo["malla"],
        json!({ "disponible": true, "id": ids.malla_brazo, "origen": "medir", "sistema": "pieza",
                "triangulos": 3, "bytes": 84 + 150, "tolerancia_mm": 0.01, "recibo": ids.medir })
    );
    let mano = &c["piezas"][1];
    assert_eq!(
        mano["malla"],
        json!({ "disponible": true, "id": ids.malla_mano, "origen": "solido_stl", "sistema": "pieza",
                "triangulos": 2, "bytes": 84 + 100, "tolerancia_mm": null, "recibo": null })
    );
    // Una ficha por ruta distinta, tal cual.
    assert_eq!(c["fichas"].as_object().unwrap().len(), 1);
    assert_eq!(
        c["fichas"]["fichas/servo.json"]["sha256"],
        json!(e.huella("fichas/servo.json"))
    );
    assert_eq!(
        c["fichas"]["fichas/servo.json"]["ficha"]["nombre"],
        "servo de prueba"
    );
    // El recibo de la malla se puede pedir.
    let r = s.json(&format!("/api/v1/recibos/{}", ids.medir));
    assert_eq!(r["recibo"]["orden"], "medir");
}

#[test]
fn sin_estado_no_hay_cotejo_ni_malla_de_medir_pero_si_la_del_stl() {
    let (e, _) = Escenario::de_prueba("sin-estado");
    let s = arrancar(&["--proyecto", e.proyecto.to_str().unwrap()], &[]);
    let salud = s.json("/api/v1/salud");
    assert_eq!(salud["estado"], Value::Null);
    validar("salud", &salud);
    let c = s.json("/api/v1/conjuntos/brazo_y_mano");
    validar("conjunto", &c);
    assert_eq!(c["piezas"][0]["malla"]["motivo"], "sin_estado");
    assert_eq!(c["piezas"][1]["malla"]["disponible"], true);
    let r = s.json("/api/v1/recibos?conjunto=brazo_y_mano");
    validar("recibos", &r);
    assert!(r["recibos"]
        .as_array()
        .unwrap()
        .iter()
        .all(|f| f["cotejo"] == "sin_estado"));
}

#[test]
fn los_recibos_de_un_conjunto_salen_por_sus_entradas_en_su_orden_con_cotejo_y_al_dia() {
    let (e, ids) = Escenario::de_prueba("recibos");
    let s = arrancar_en(&e);
    let r = s.json("/api/v1/recibos?conjunto=brazo_y_mano");
    let filas = r["recibos"].as_array().unwrap();
    let vista: Vec<(String, String, bool, String)> = filas
        .iter()
        .map(|f| {
            (
                f["orden"].as_str().unwrap().to_string(),
                match f["sobre"]["tipo"].as_str().unwrap() {
                    "pieza" => f["sobre"]["pieza"].as_str().unwrap().to_string(),
                    otro => otro.to_string(),
                },
                f["al_dia"].as_bool().unwrap(),
                f["cotejo"].as_str().unwrap().to_string(),
            )
        })
        .collect();
    let esperado = [
        ("se_imprime", "mano", false, "publicado"),
        ("medir", "brazo", true, "publicado"),
        ("encaja", "conjunto", true, "publicado"),
        ("simula", "conjunto", true, "distinto"),
        ("aguanta", "conjunto", true, "sin_trabajo"),
    ];
    let esperado: Vec<(String, String, bool, String)> = esperado
        .iter()
        .map(|(a, b, c, d)| (a.to_string(), b.to_string(), *c, d.to_string()))
        .collect();
    assert_eq!(
        vista, esperado,
        "ni el de otro conjunto, ni el roto, ni las cargas"
    );
    let ids_filas: Vec<&str> = filas.iter().map(|f| f["id"].as_str().unwrap()).collect();
    assert_eq!(
        ids_filas,
        [
            &ids.imprime,
            &ids.medir,
            &ids.encaja,
            &ids.simula,
            &ids.aguanta
        ]
        .map(String::as_str)
    );
    // La entrada caducada dice las dos huellas.
    let caducada = &filas[0]["entradas"][0];
    assert_eq!(caducada["ruta"], "piezas/mano.stl");
    assert_eq!(caducada["sha256_hoy"], json!(e.huella("piezas/mano.stl")));
    assert_eq!(
        caducada["sha256_recibo"],
        json!(sha256(b"la mano de antes"))
    );
    assert_eq!(caducada["al_dia"], false);
    // Lo demás, tal cual del recibo.
    let encaja = &filas[2];
    assert_eq!(encaja["version_orden"], "0.1.0");
    assert_eq!(encaja["version_hoy"], json!(version_de_hoy(&s, "encaja")));
    assert_eq!(encaja["generado"], "2026-12-01T21:08:47.838+01:00");
    assert_eq!(encaja["segundos"], 2.212);
    assert_eq!(encaja["id_trabajo"], T_ENCAJA);
    assert_eq!(encaja["mensaje"], "Recibo de prueba de encaja.");
    assert_eq!(encaja["no_cubre"][0], "encaja: la pieza impresa");
    assert_eq!(encaja["ruta"], "recibos/brazo_y_mano/encaja.json");
    assert_eq!(encaja["entradas"].as_array().unwrap().len(), 4);
    // Falta lo que no tiene ningún recibo al día y publicado (§8.4): imprimir las dos piezas (la mano caducó), medir
    // la mano, y simula y aguanta (sus recibos están al día, pero uno es distinto del publicado y el otro no tiene
    // trabajo: un recibo escrito a mano no tapa un hueco).
    assert_eq!(
        r["faltan"],
        json!([
            { "orden": "se_imprime", "sobre": { "tipo": "pieza", "pieza": "brazo" } },
            { "orden": "se_imprime", "sobre": { "tipo": "pieza", "pieza": "mano" } },
            { "orden": "medir", "sobre": { "tipo": "pieza", "pieza": "mano" } },
            { "orden": "simula", "sobre": { "tipo": "conjunto" } },
            { "orden": "aguanta", "sobre": { "tipo": "conjunto" } }
        ])
    );
    // Y en el otro conjunto, el suyo y el de medir del brazo (que no nombra ningún conjunto).
    let otro = s.json("/api/v1/recibos?conjunto=otro");
    let ordenes: Vec<&str> = otro["recibos"]
        .as_array()
        .unwrap()
        .iter()
        .map(|f| f["orden"].as_str().unwrap())
        .collect();
    assert_eq!(ordenes, ["medir", "encaja"]);
}

fn version_de_hoy(s: &Servidor, orden: &str) -> String {
    let salud = s.json("/api/v1/salud");
    salud["ordenes"]
        .as_array()
        .unwrap()
        .iter()
        .find(|o| o["orden"] == orden)
        .unwrap()["version"]
        .as_str()
        .unwrap()
        .to_string()
}

#[test]
fn un_recibo_que_cambia_despues_de_la_lista_o_que_nunca_se_dio_da_404() {
    let (e, ids) = Escenario::de_prueba("recibo-cambia");
    let s = arrancar_en(&e);
    // Antes de pedir la lista, ningún recibo se ha dado.
    let r = s.get(&format!("/api/v1/recibos/{}", ids.encaja));
    assert_eq!(r.estado, 404);
    validar("error", &r.json());
    assert_eq!(r.json()["codigo"], "no_existe");
    s.json("/api/v1/recibos?conjunto=brazo_y_mano");
    assert_eq!(
        s.get(&format!("/api/v1/recibos/{}", ids.encaja)).estado,
        200
    );
    e.escribir(
        "recibos/brazo_y_mano/encaja.json",
        b"{\"formato\":\"talos-recibo/1\"}",
    );
    assert_eq!(
        s.get(&format!("/api/v1/recibos/{}", ids.encaja)).estado,
        404
    );
    for malo in ["x", "../../etc/passwd", &"A".repeat(64)] {
        assert_eq!(
            s.get(&format!("/api/v1/recibos/{malo}")).estado,
            404,
            "{malo}"
        );
    }
}

#[test]
fn un_conjunto_que_no_existe_o_no_es_un_conjunto_da_404() {
    let (e, _) = Escenario::de_prueba("no-existe");
    let s = arrancar_en(&e);
    for ruta in [
        "/api/v1/conjuntos/nada",
        "/api/v1/conjuntos/cargas",
        "/api/v1/conjuntos/..%2Fproyecto",
        "/api/v1/conjuntos/",
        "/api/v1/recibos?conjunto=nada",
        "/api/v1/recibos",
        "/api/v1/otra",
        "/",
    ] {
        let r = s.get(ruta);
        assert_eq!(r.estado, 404, "{ruta}");
        validar("error", &r.json());
        assert_eq!(r.json()["codigo"], "no_existe");
    }
}

#[test]
fn la_lista_de_conjuntos_avisa_de_un_json_roto_y_de_un_nombre_que_no_vale() {
    let (e, _) = Escenario::de_prueba("avisos");
    e.escribir("roto.json", b"{ no es json");
    e.escribir_json(
        "con espacio.json",
        &json!({ "formato": "talos-conjunto/1", "nombre": "x", "piezas": [] }),
    );
    let s = arrancar_en(&e);
    let p = s.json("/api/v1/proyecto");
    validar("proyecto", &p);
    let avisos: Vec<(&str, &str)> = p["avisos"]
        .as_array()
        .unwrap()
        .iter()
        .map(|a| (a["codigo"].as_str().unwrap(), a["ruta"].as_str().unwrap()))
        .collect();
    assert_eq!(
        avisos,
        [
            ("nombre_no_valido", "con espacio.json"),
            ("json_ilegible", "roto.json")
        ]
    );
    assert_eq!(p["conjuntos"].as_array().unwrap().len(), 2);
}

#[test]
fn una_carpeta_de_proyecto_que_deja_de_leerse_da_proyecto_ilegible() {
    let (e, _) = Escenario::de_prueba("ilegible");
    let s = arrancar_en(&e);
    s.json("/api/v1/proyecto");
    std::fs::remove_dir_all(&e.proyecto).unwrap();
    for ruta in ["/api/v1/proyecto", "/api/v1/conjuntos/brazo_y_mano"] {
        let r = s.get(ruta);
        assert_eq!(r.estado, 500, "{ruta}");
        assert_eq!(r.json()["codigo"], "proyecto_ilegible");
        validar("error", &r.json());
    }
}

#[test]
fn muere_con_cero_al_cerrarle_la_entrada_estandar() {
    let (e, _) = Escenario::de_prueba("stdin");
    let mut s = arrancar_en(&e);
    assert_eq!(s.get("/api/v1/salud").estado, 200);
    drop(s.entrada.take());
    let st = s.esperar_salida(umbral(Duration::from_secs(2)));
    assert_eq!(st.and_then(|st| st.code()), Some(0), "{}", s.registro());
    assert!(std::net::TcpStream::connect(("127.0.0.1", s.puerto)).is_err());
}

#[test]
fn con_sigterm_o_sigint_sale_con_cero() {
    let (e, _) = Escenario::de_prueba("senales");
    for senal in [libc::SIGTERM, libc::SIGINT] {
        let mut s = arrancar_en(&e);
        s.senal(senal);
        let st = s.esperar_salida(umbral(Duration::from_secs(2)));
        assert_eq!(st.and_then(|st| st.code()), Some(0), "señal {senal}");
    }
}

/// Arranca con estos argumentos y espera que no arranque: salida 2, nada en stdout, un mensaje en stderr.
fn no_arranca(args: &[&str]) -> String {
    let o = Command::new(binario())
        .args(args)
        .stdin(Stdio::piped())
        .output()
        .unwrap();
    assert_eq!(o.status.code(), Some(2), "{args:?}: {o:?}");
    assert!(o.stdout.is_empty(), "{args:?}: stdout {:?}", o.stdout);
    let err = String::from_utf8(o.stderr).unwrap();
    assert!(err.starts_with("talos-ventana: "), "{err}");
    err
}

#[test]
fn una_configuracion_que_no_vale_no_arranca_y_sale_con_dos() {
    let (e, _) = Escenario::de_prueba("config");
    let p = e.proyecto.to_str().unwrap();
    let est = e.estado.to_str().unwrap();
    assert!(no_arranca(&["--proyecto", "/no/existe/esto"]).contains("does not exist"));
    assert!(
        no_arranca(&["--proyecto", p, "--estado", "/no/existe/esto"]).contains("does not exist")
    );
    std::fs::create_dir_all(e.proyecto.join("estado_dentro/trabajos")).unwrap();
    let dentro = e.proyecto.join("estado_dentro");
    assert!(
        no_arranca(&["--proyecto", p, "--estado", dentro.to_str().unwrap()])
            .contains("one inside the other")
    );
    assert!(
        no_arranca(&["--proyecto", est, "--estado", e.dir.to_str().unwrap()])
            .contains("one inside the other")
    );
    assert!(
        no_arranca(&["--proyecto", p, "--estado", e.fuera.to_str().unwrap()]).contains("trabajos/")
    );
    let fichero = e.proyecto.join("brazo_y_mano.json");
    assert!(no_arranca(&["--proyecto", fichero.to_str().unwrap()]).contains("is not a folder"));
    assert!(no_arranca(&["--proyecto", p, "--origen", "*"]).contains("is not a page origin"));
    assert!(no_arranca(&["--estado", est]).contains("`--proyecto` is missing"));
    let ocupado = std::net::TcpListener::bind(("127.0.0.1", 0)).unwrap();
    let puerto = ocupado.local_addr().unwrap().port().to_string();
    assert!(no_arranca(&["--proyecto", p, "--puerto", &puerto]).contains("is it in use?"));
}

#[test]
fn el_latido_de_pruebas_que_no_vale_no_deja_arrancar() {
    let (e, _) = Escenario::de_prueba("latido-malo");
    let o = Command::new(binario())
        .args(["--proyecto", e.proyecto.to_str().unwrap()])
        .env("TALOS_VENTANA_LATIDO_MS", "cero")
        .stdin(Stdio::piped())
        .output()
        .unwrap();
    assert_eq!(o.status.code(), Some(2));
    assert!(String::from_utf8_lossy(&o.stderr).contains("TALOS_VENTANA_LATIDO_MS"));
}

#[test]
fn sin_poder_leer_las_ordenes_declaradas_salud_las_da_vacias_y_lo_dice_el_registro() {
    let (e, _) = Escenario::de_prueba("sin-ordenes");
    let malas = e.fuera.join("ordenes");
    std::fs::create_dir_all(&malas).unwrap();
    std::fs::write(malas.join("rota.json"), b"{").unwrap();
    let s = arrancar(
        &["--proyecto", e.proyecto.to_str().unwrap()],
        &[("TALOS_ORDENES_EXTRA", malas.to_str().unwrap())],
    );
    let salud = s.json("/api/v1/salud");
    validar("salud", &salud);
    assert_eq!(salud["ordenes"], json!([]));
    assert!(s.esperar_registro(
        "the declared commands cannot be read",
        umbral(Duration::from_secs(2))
    ));
    // Y la versión de hoy de cada recibo, null.
    let r = s.json("/api/v1/recibos?conjunto=brazo_y_mano");
    assert!(r["recibos"]
        .as_array()
        .unwrap()
        .iter()
        .all(|f| f["version_hoy"].is_null()));
}

#[test]
fn lo_que_no_es_un_recibo_se_dice_una_vez_por_arranque() {
    let (e, _) = Escenario::de_prueba("una-vez");
    let s = arrancar_en(&e);
    for _ in 0..3 {
        assert_eq!(s.get("/api/v1/recibos?conjunto=brazo_y_mano").estado, 200);
    }
    // El registro va en orden: cuando sale esta línea, las de antes ya están.
    assert_eq!(s.get("/api/v1/salud").estado, 200);
    assert!(s.esperar_registro("GET /api/v1/salud", umbral(Duration::from_secs(2))));
    let veces = s
        .registro()
        .matches("recibos/brazo_y_mano/cargas.json: not a receipt")
        .count();
    assert_eq!(veces, 1, "{}", s.registro());
}

const T_NUEVO: &str = "7777777777777777777777777777777777777777777777777777777777777777";

#[test]
fn a_igualdad_de_orden_y_de_sobre_el_recibo_mas_reciente_sale_primero() {
    let (e, ids) = Escenario::de_prueba("orden-generado");
    let nuevo = e.recibo(
        "encaja",
        T_NUEVO,
        "2026-12-02T09:00:00.000+01:00",
        vec![e.entrada("conjunto", "brazo_y_mano.json")],
        json!({}),
    );
    let nuevo_id = e.publicar("recibos/brazo_y_mano/encaja.nuevo.json", &nuevo);
    let s = arrancar_en(&e);
    let r = s.json("/api/v1/recibos?conjunto=brazo_y_mano");
    let encajas: Vec<&str> = r["recibos"]
        .as_array()
        .unwrap()
        .iter()
        .filter(|f| f["orden"] == "encaja")
        .map(|f| f["id"].as_str().unwrap())
        .collect();
    assert_eq!(encajas, [nuevo_id.as_str(), ids.encaja.as_str()]);
}

#[test]
fn la_malla_de_medir_sale_del_recibo_publicado_mas_reciente() {
    let (e, ids) = Escenario::de_prueba("medir-reciente");
    let malla = stl_binario(4, b'n');
    e.en_trabajo(T_NUEVO, "salida/malla/brazo.stl", &malla);
    let medir = e.recibo(
        "medir",
        T_NUEVO,
        "2026-12-02T09:00:00.000+01:00",
        vec![e.entrada("solido", "piezas/brazo.step")],
        json!({ "malla": { "cerrada": true, "generada": true, "ruta": "salida/malla/brazo.stl",
                           "sha256": sha256(&malla), "tolerancia_mm": 0.01, "triangulos": 4 } }),
    );
    // Con un nombre que va antes en la carpeta que el del recibo viejo.
    let nuevo_id = e.publicar("recibos/brazo_y_mano/a.medir.json", &medir);
    let s = arrancar_en(&e);
    let c = s.json("/api/v1/conjuntos/brazo_y_mano");
    assert_eq!(c["piezas"][0]["malla"]["id"], sha256(&malla));
    assert_eq!(c["piezas"][0]["malla"]["recibo"], nuevo_id);
    assert_ne!(sha256(&malla), ids.malla_brazo);
}

#[test]
fn una_pieza_sin_id_no_casa_recibos_ni_entra_en_faltan() {
    let (e, _) = Escenario::de_prueba("pieza-sin-id");
    e.escribir_json(
        "sin_id.json",
        &json!({ "formato": "talos-conjunto/1", "nombre": "sin id",
                 "piezas": [{ "solido": "piezas/brazo.step" }] }),
    );
    let s = arrancar_en(&e);
    let r = s.json("/api/v1/recibos?conjunto=sin_id");
    validar("recibos", &r);
    assert_eq!(
        r["recibos"],
        json!([]),
        "el medir del brazo no es de una pieza sin id"
    );
    let ordenes: Vec<&str> = r["faltan"]
        .as_array()
        .unwrap()
        .iter()
        .map(|f| f["orden"].as_str().unwrap())
        .collect();
    assert_eq!(ordenes, ["encaja", "simula", "aguanta"]);
}

#[test]
fn los_conjuntos_salen_por_id_byte_a_byte() {
    let e = Escenario::vacio("orden-ids");
    for id in ["a", "a-b", "a0", "a_b", "A"] {
        e.escribir_json(
            &format!("{id}.json"),
            &json!({ "formato": "talos-conjunto/1", "nombre": id, "piezas": [] }),
        );
    }
    let s = arrancar_en(&e);
    let p = s.json("/api/v1/proyecto");
    let ids: Vec<&str> = p["conjuntos"]
        .as_array()
        .unwrap()
        .iter()
        .map(|c| c["id"].as_str().unwrap())
        .collect();
    assert_eq!(ids, ["A", "a", "a-b", "a0", "a_b"]);
}
