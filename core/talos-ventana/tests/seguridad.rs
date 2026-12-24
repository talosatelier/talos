//! §2 contra el binario de verdad, una prueba por regla, y las rutas hostiles escritas dentro de los ficheros del
//! proyecto: en cada caso no se lee nada de fuera y la respuesta dice el motivo.

mod comun;

use comun::*;
use serde_json::{json, Value};

fn cab(pares: &[(&str, &str)]) -> Vec<(String, String)> {
    pares
        .iter()
        .map(|(k, v)| (k.to_string(), v.to_string()))
        .collect()
}

/// Ninguna respuesta lleva `Access-Control-Allow-Origin: *`.
fn sin_comodin(r: &Respuesta) {
    for (k, v) in &r.cabeceras {
        assert!(
            !(k == "access-control-allow-origin" && v.trim() == "*"),
            "{r:?}"
        );
    }
}

#[test]
fn sin_clave_da_401_sin_clave() {
    let (e, _) = Escenario::de_prueba("sin-clave");
    let s = arrancar_en(&e);
    let host = format!("127.0.0.1:{}", s.puerto);
    for ruta in ["/api/v1/salud", "/api/v1/proyecto", "/api/v1/eventos"] {
        let r = pedir(s.puerto, "GET", ruta, &cab(&[("Host", &host)]));
        assert_eq!(r.estado, 401, "{ruta}");
        assert_eq!(r.json()["codigo"], "sin_clave");
        validar("error", &r.json());
        sin_comodin(&r);
    }
    let otra = format!("Bearer {}", "0".repeat(64));
    let r = pedir(
        s.puerto,
        "GET",
        "/api/v1/salud",
        &cab(&[("Host", &host), ("Authorization", &otra)]),
    );
    assert_eq!(r.estado, 401);
}

#[test]
fn la_clave_en_la_direccion_da_401_y_no_va_al_registro() {
    let (e, _) = Escenario::de_prueba("clave-en-url");
    let s = arrancar_en(&e);
    let host = format!("127.0.0.1:{}", s.puerto);
    let r = pedir(
        s.puerto,
        "GET",
        &format!("/api/v1/salud?clave={}", s.clave),
        &cab(&[("Host", &host)]),
    );
    assert_eq!(r.estado, 401);
    assert_eq!(r.json()["codigo"], "sin_clave");
    // Ni aunque además venga bien en la cabecera.
    let r = pedir(
        s.puerto,
        "GET",
        &format!("/api/v1/salud?clave={}", s.clave),
        &s.cabeceras(),
    );
    assert_eq!(r.estado, 401);
    // Ni en mayúsculas.
    let r = pedir(
        s.puerto,
        "GET",
        &format!("/api/v1/salud?c={}", s.clave.to_ascii_uppercase()),
        &s.cabeceras(),
    );
    assert_eq!(r.estado, 401, "la clave en mayúsculas en la dirección");
    // El registro va en orden: cuando sale la línea de esta última petición, ya están las de antes.
    assert_eq!(s.get("/api/v1/proyecto").estado, 200);
    assert!(s.esperar_registro(
        "GET /api/v1/proyecto → 200",
        umbral(std::time::Duration::from_secs(2))
    ));
    assert!(!s.registro().contains(&s.clave), "{}", s.registro());
    assert!(
        !s.registro().to_ascii_lowercase().contains(&s.clave),
        "{}",
        s.registro()
    );
}

#[test]
fn un_host_ajeno_da_403_host_no_permitido() {
    let (e, _) = Escenario::de_prueba("host");
    let s = arrancar_en(&e);
    let bearer = format!("Bearer {}", s.clave);
    for host in [
        "evil.example:80".to_string(),
        format!("127.0.0.1:{}", s.puerto + 1),
        "127.0.0.1".to_string(),
        format!("rebind.example:{}", s.puerto),
    ] {
        let r = pedir(
            s.puerto,
            "GET",
            "/api/v1/salud",
            &cab(&[("Host", &host), ("Authorization", &bearer)]),
        );
        assert_eq!(r.estado, 403, "{host}");
        assert_eq!(r.json()["codigo"], "host_no_permitido");
        validar("error", &r.json());
        sin_comodin(&r);
    }
    let r = pedir(
        s.puerto,
        "GET",
        "/api/v1/salud",
        &cab(&[("Authorization", &bearer)]),
    );
    assert_eq!(r.estado, 403, "sin Host");
    let local = format!("localhost:{}", s.puerto);
    let r = pedir(
        s.puerto,
        "GET",
        "/api/v1/salud",
        &cab(&[("Host", &local), ("Authorization", &bearer)]),
    );
    assert_eq!(r.estado, 200, "localhost:<puerto> sí vale");
}

#[test]
fn un_origen_no_permitido_da_403_y_uno_permitido_recibe_su_origen_nunca_un_asterisco() {
    let (e, _) = Escenario::de_prueba("origen");
    let s = arrancar_en(&e);
    for origen in ["https://evil.example", "null", "talos://otra"] {
        let mut c = s.cabeceras();
        c.push(("Origin".into(), origen.into()));
        let r = pedir(s.puerto, "GET", "/api/v1/salud", &c);
        assert_eq!(r.estado, 403, "{origen}");
        assert_eq!(r.json()["codigo"], "origen_no_permitido");
        assert_eq!(r.cabecera("access-control-allow-origin"), None);
        validar("error", &r.json());
    }
    let mut c = s.cabeceras();
    c.push(("Origin".into(), "talos://ventana".into()));
    for ruta in ["/api/v1/salud", "/api/v1/conjuntos/nada"] {
        let r = pedir(s.puerto, "GET", ruta, &c);
        assert_eq!(
            r.cabecera("access-control-allow-origin"),
            Some("talos://ventana"),
            "{ruta}"
        );
        assert_eq!(r.cabecera("vary"), Some("Origin"), "{ruta}");
        sin_comodin(&r);
    }
    // Sin `--origen`, ningún origen vale.
    let solo = arrancar(&["--proyecto", e.proyecto.to_str().unwrap()], &[]);
    let mut c = solo.cabeceras();
    c.push(("Origin".into(), "talos://ventana".into()));
    assert_eq!(pedir(solo.puerto, "GET", "/api/v1/salud", &c).estado, 403);
    assert_eq!(solo.get("/api/v1/salud").estado, 200, "sin Origin, sí");
}

#[test]
fn la_pregunta_previa_de_un_origen_permitido_da_204_sin_clave_con_sus_cabeceras() {
    let (e, _) = Escenario::de_prueba("options");
    let s = arrancar_en(&e);
    let host = format!("127.0.0.1:{}", s.puerto);
    let r = pedir(
        s.puerto,
        "OPTIONS",
        "/api/v1/conjuntos/brazo_y_mano",
        &cab(&[
            ("Host", &host),
            ("Origin", "talos://ventana"),
            ("Access-Control-Request-Method", "GET"),
            ("Access-Control-Request-Headers", "authorization"),
        ]),
    );
    assert_eq!(r.estado, 204);
    assert_eq!(
        r.cabecera("access-control-allow-origin"),
        Some("talos://ventana")
    );
    assert_eq!(
        r.cabecera("access-control-allow-headers"),
        Some("authorization")
    );
    assert_eq!(r.cabecera("access-control-allow-methods"), Some("GET"));
    assert_eq!(r.cabecera("vary"), Some("Origin"));
    assert!(r.cuerpo.is_empty());
    let r = pedir(
        s.puerto,
        "OPTIONS",
        "/api/v1/salud",
        &cab(&[("Host", &host), ("Origin", "https://evil.example")]),
    );
    assert_eq!(r.estado, 403);
}

#[test]
fn todo_lo_que_no_es_get_da_405_aunque_lleve_cuerpo() {
    let (e, _) = Escenario::de_prueba("post");
    let s = arrancar_en(&e);
    for metodo in ["POST", "PUT", "DELETE", "PATCH"] {
        let r = pedir_con_cuerpo(
            s.puerto,
            metodo,
            "/api/v1/proyecto",
            &s.cabeceras(),
            b"{\"x\":1}",
        );
        assert_eq!(r.estado, 405, "{metodo}");
        assert_eq!(r.json()["codigo"], "metodo_no_permitido");
        assert_eq!(r.cabecera("allow"), Some("GET, OPTIONS"));
        validar("error", &r.json());
    }
    // Nada cambió en el disco.
    assert_eq!(
        s.json("/api/v1/proyecto")["conjuntos"]
            .as_array()
            .unwrap()
            .len(),
        2
    );
}

#[test]
fn algo_que_no_es_http_se_cierra_sin_respuesta_y_el_servidor_sigue() {
    use std::io::{Read, Write};
    let (e, _) = Escenario::de_prueba("basura");
    let s = arrancar_en(&e);
    let mut c = std::net::TcpStream::connect(("127.0.0.1", s.puerto)).unwrap();
    c.write_all(b"\x16\x03\x01\x02\x00 esto no es http\r\n\r\n")
        .unwrap();
    let mut todo = Vec::new();
    c.read_to_end(&mut todo).unwrap();
    assert!(todo.is_empty());
    assert_eq!(s.get("/api/v1/salud").estado, 200);
}

/// El proyecto hostil: rutas escritas dentro de sus ficheros que apuntan fuera, y un secreto fuera con su huella.
struct Hostil {
    e: Escenario,
    secreto: String,
}

fn hostil() -> Hostil {
    let (e, _) = Escenario::de_prueba("hostil");
    let secreto_stl = stl_binario(5, b's');
    let secreto = sha256(&secreto_stl);
    std::fs::write(e.fuera.join("secreto.stl"), &secreto_stl).unwrap();
    std::fs::write(
        e.fuera.join("ficha.json"),
        br#"{"formato":"talos-ficha/1","nombre":"SECRETO"}"#,
    )
    .unwrap();
    let secreto_abs = e.fuera.join("secreto.stl");
    std::os::unix::fs::symlink(
        "../../fuera/secreto.stl",
        e.proyecto.join("piezas/enlace.stl"),
    )
    .unwrap();
    std::os::unix::fs::symlink(&secreto_abs, e.proyecto.join("piezas/absoluto.stl")).unwrap();
    // Una pieza STEP cuyo recibo de medir (publicado) apunta su malla fuera de la carpeta del trabajo.
    e.escribir("piezas/hostil.step", b"ISO-10303-21; hostil");
    let t_hostil = "7777777777777777777777777777777777777777777777777777777777777777";
    let medir = e.recibo(
        "medir",
        t_hostil,
        "2026-12-02T10:00:00.000+01:00",
        vec![e.entrada("solido", "piezas/hostil.step")],
        json!({ "malla": { "cerrada": true, "generada": true, "ruta": "../../../fuera/secreto.stl",
                           "sha256": secreto, "tolerancia_mm": 0.01, "triangulos": 5 } }),
    );
    e.publicar("recibos/hostil/hostil.medir.json", &medir);
    // Otra con la malla del trabajo como enlace que sale del estado.
    e.escribir("piezas/enlazada.step", b"ISO-10303-21; enlazada");
    let t_enl = "8888888888888888888888888888888888888888888888888888888888888888";
    let medir = e.recibo(
        "medir",
        t_enl,
        "2026-12-02T10:00:00.000+01:00",
        vec![e.entrada("solido", "piezas/enlazada.step")],
        json!({ "malla": { "cerrada": true, "generada": true, "ruta": "salida/malla/x.stl",
                           "sha256": secreto, "tolerancia_mm": 0.01, "triangulos": 5 } }),
    );
    e.publicar("recibos/hostil/enlazada.medir.json", &medir);
    let malla = e.estado.join("trabajos").join(t_enl).join("salida/malla");
    std::fs::create_dir_all(&malla).unwrap();
    std::os::unix::fs::symlink(&secreto_abs, malla.join("x.stl")).unwrap();
    e.escribir_json(
        "hostil.json",
        &json!({
            "formato": "talos-conjunto/1", "nombre": "hostil",
            "piezas": [
                { "id": "absoluta", "solido": secreto_abs.to_string_lossy(), "colocacion": { "posicion_mm": [0, 0, 0] } },
                { "id": "sube", "solido": "../fuera/secreto.stl", "colocacion": { "posicion_mm": [0, 0, 0] } },
                { "id": "enlace", "solido": "piezas/enlace.stl", "colocacion": { "posicion_mm": [0, 0, 0] } },
                { "id": "absoluto", "solido": "piezas/absoluto.stl", "colocacion": { "posicion_mm": [0, 0, 0] } },
                { "id": "malla_sube", "solido": "piezas/hostil.step", "colocacion": { "posicion_mm": [0, 0, 0] } },
                { "id": "malla_enlazada", "solido": "piezas/enlazada.step", "colocacion": { "posicion_mm": [0, 0, 0] } }
            ],
            "componentes": [
                { "id": "f1", "ficha": "../fuera/ficha.json", "colocacion": { "posicion_mm": [0, 0, 0] } },
                { "id": "f2", "ficha": e.fuera.join("ficha.json").to_string_lossy(), "colocacion": { "posicion_mm": [0, 0, 0] } }
            ]
        }),
    );
    // Recibos con id_trabajo que no son 64 hexadecimales, ruta_detalle que apunta a otro sitio y una entrada que sube.
    let mut raro = e.recibo(
        "encaja",
        T_ENCAJA,
        "2026-12-02T11:00:00.000+01:00",
        vec![e.entrada("conjunto", "hostil.json")],
        json!({}),
    );
    raro["id_trabajo"] = json!("../../fuera");
    e.escribir_json("recibos/hostil/id_raro.json", &raro);
    // `ruta_detalle` apunta a una carpeta de fuera con una copia idéntica: si se usara, saldría «publicado».
    let t_sin = "9999999999999999999999999999999999999999999999999999999999999999";
    let mut detalle = e.recibo(
        "simula",
        t_sin,
        "2026-12-02T11:00:00.000+01:00",
        vec![e.entrada("conjunto", "hostil.json")],
        json!({}),
    );
    detalle["contexto"]["ruta_detalle"] = json!(e.fuera.join("trabajo").to_string_lossy());
    e.escribir_json("recibos/hostil/detalle.json", &detalle);
    std::fs::create_dir_all(e.fuera.join("trabajo")).unwrap();
    std::fs::write(e.fuera.join("trabajo/recibo.json"), detalle.to_string()).unwrap();
    let mut sube = e.recibo(
        "aguanta",
        T_AGUANTA,
        "2026-12-02T11:00:00.000+01:00",
        vec![e.entrada("conjunto", "hostil.json")],
        json!({}),
    );
    sube["entradas"].as_array_mut().unwrap().push(
        json!({ "papel": "cargas", "ruta": "../fuera/secreto.stl", "sha256": secreto, "bytes": 1 }),
    );
    e.escribir_json("recibos/hostil/sube.json", &sube);
    Hostil { e, secreto }
}

fn malla_de<'a>(c: &'a Value, id: &str) -> &'a Value {
    &c["piezas"]
        .as_array()
        .unwrap()
        .iter()
        .find(|p| p["id"] == id)
        .unwrap_or_else(|| panic!("sin pieza {id}"))["malla"]
}

#[test]
fn las_rutas_hostiles_de_un_conjunto_no_leen_nada_de_fuera_y_dicen_por_que() {
    let h = hostil();
    let s = arrancar_en(&h.e);
    let r = s.get("/api/v1/conjuntos/hostil");
    assert_eq!(r.estado, 200, "{}", r.texto());
    let c = r.json();
    validar("conjunto", &c);
    assert!(
        !r.texto().contains(&h.secreto) && !r.texto().contains("SECRETO"),
        "se leyó algo de fuera: {}",
        r.texto()
    );
    for id in [
        "absoluta",
        "sube",
        "enlace",
        "absoluto",
        "malla_sube",
        "malla_enlazada",
    ] {
        let m = malla_de(&c, id);
        assert_eq!(m["disponible"], false, "{id}");
        assert_eq!(m["motivo"], "ruta_no_valida", "{id}: {m}");
        assert!(!m["texto"].as_str().unwrap().is_empty());
    }
    for id in ["absoluta", "sube", "enlace", "absoluto"] {
        let p = c["piezas"]
            .as_array()
            .unwrap()
            .iter()
            .find(|p| p["id"] == id)
            .unwrap();
        assert_eq!(p["solido"]["existe"], false, "{id}");
        assert_eq!(p["solido"]["sha256"], Value::Null, "{id}");
    }
    for (ruta, codigo) in [
        ("../fuera/ficha.json", "ruta_no_valida"),
        (
            h.e.fuera.join("ficha.json").to_str().unwrap(),
            "ruta_no_valida",
        ),
    ] {
        assert_eq!(c["fichas"][ruta]["error"]["codigo"], codigo, "{ruta}");
    }
    // Y la malla de fuera no se sirve aunque se pida por su huella.
    assert_eq!(s.get(&format!("/api/v1/mallas/{}", h.secreto)).estado, 404);
}

#[test]
fn los_recibos_hostiles_no_abren_nada_de_fuera_y_lo_dicen_en_su_cotejo_y_su_entrada() {
    let h = hostil();
    let s = arrancar_en(&h.e);
    let r = s.get("/api/v1/recibos?conjunto=hostil");
    assert_eq!(r.estado, 200);
    assert!(!r.texto().contains("SECRETO"));
    let lista = r.json();
    validar("recibos", &lista);
    let por_ruta = |ruta: &str| -> Value {
        lista["recibos"]
            .as_array()
            .unwrap()
            .iter()
            .find(|f| f["ruta"] == ruta)
            .unwrap_or_else(|| panic!("sin {ruta}"))
            .clone()
    };
    let raro = por_ruta("recibos/hostil/id_raro.json");
    assert_eq!(raro["id_trabajo"], "../../fuera", "se enseña tal cual");
    assert_eq!(raro["cotejo"], "sin_trabajo");
    let detalle = por_ruta("recibos/hostil/detalle.json");
    assert_eq!(detalle["cotejo"], "sin_trabajo", "ruta_detalle no se usa");
    let sube = por_ruta("recibos/hostil/sube.json");
    let e = sube["entradas"]
        .as_array()
        .unwrap()
        .iter()
        .find(|e| e["ruta"] == "../fuera/secreto.stl")
        .unwrap();
    assert_eq!(e["sha256_hoy"], Value::Null);
    assert_eq!(e["al_dia"], false);
    assert_eq!(sube["al_dia"], false);
    assert!(s.esperar_registro(
        "id_trabajo is not 64 hexadecimal digits",
        umbral(std::time::Duration::from_secs(2))
    ));
}
