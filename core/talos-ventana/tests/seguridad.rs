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
    for ruta in ["/api/v1/health", "/api/v1/project", "/api/v1/events"] {
        let r = pedir(s.puerto, "GET", ruta, &cab(&[("Host", &host)]));
        assert_eq!(r.estado, 401, "{ruta}");
        assert_eq!(r.json()["code"], "no_key");
        validar("error", &r.json());
        sin_comodin(&r);
    }
    let otra = format!("Bearer {}", "0".repeat(64));
    let r = pedir(
        s.puerto,
        "GET",
        "/api/v1/health",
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
        &format!("/api/v1/health?key={}", s.clave),
        &cab(&[("Host", &host)]),
    );
    assert_eq!(r.estado, 401);
    assert_eq!(r.json()["code"], "no_key");
    // Ni aunque además venga bien en la cabecera.
    let r = pedir(
        s.puerto,
        "GET",
        &format!("/api/v1/health?key={}", s.clave),
        &s.cabeceras(),
    );
    assert_eq!(r.estado, 401);
    // Ni en mayúsculas.
    let r = pedir(
        s.puerto,
        "GET",
        &format!("/api/v1/health?c={}", s.clave.to_ascii_uppercase()),
        &s.cabeceras(),
    );
    assert_eq!(r.estado, 401, "la clave en mayúsculas en la dirección");
    // El registro va en orden: cuando sale la línea de esta última petición, ya están las de antes.
    assert_eq!(s.get("/api/v1/project").estado, 200);
    assert!(s.esperar_registro(
        "GET /api/v1/project → 200",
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
            "/api/v1/health",
            &cab(&[("Host", &host), ("Authorization", &bearer)]),
        );
        assert_eq!(r.estado, 403, "{host}");
        assert_eq!(r.json()["code"], "host_not_allowed");
        validar("error", &r.json());
        sin_comodin(&r);
    }
    let r = pedir(
        s.puerto,
        "GET",
        "/api/v1/health",
        &cab(&[("Authorization", &bearer)]),
    );
    assert_eq!(r.estado, 403, "sin Host");
    let local = format!("localhost:{}", s.puerto);
    let r = pedir(
        s.puerto,
        "GET",
        "/api/v1/health",
        &cab(&[("Host", &local), ("Authorization", &bearer)]),
    );
    assert_eq!(r.estado, 200, "localhost:<puerto> sí vale");
}

#[test]
fn un_origen_no_permitido_da_403_y_uno_permitido_recibe_su_origen_nunca_un_asterisco() {
    let (e, _) = Escenario::de_prueba("origin");
    let s = arrancar_en(&e);
    for origen in ["https://evil.example", "null", "talos://otra"] {
        let mut c = s.cabeceras();
        c.push(("Origin".into(), origen.into()));
        let r = pedir(s.puerto, "GET", "/api/v1/health", &c);
        assert_eq!(r.estado, 403, "{origen}");
        assert_eq!(r.json()["code"], "origin_not_allowed");
        assert_eq!(r.cabecera("access-control-allow-origin"), None);
        validar("error", &r.json());
    }
    let mut c = s.cabeceras();
    c.push(("Origin".into(), "talos://ventana".into()));
    for ruta in ["/api/v1/health", "/api/v1/assemblies/nada"] {
        let r = pedir(s.puerto, "GET", ruta, &c);
        assert_eq!(
            r.cabecera("access-control-allow-origin"),
            Some("talos://ventana"),
            "{ruta}"
        );
        assert_eq!(r.cabecera("vary"), Some("Origin"), "{ruta}");
        sin_comodin(&r);
    }
    // Sin `--origin`, ningún origen vale.
    let solo = arrancar(&["--project", e.proyecto.to_str().unwrap()], &[]);
    let mut c = solo.cabeceras();
    c.push(("Origin".into(), "talos://ventana".into()));
    assert_eq!(pedir(solo.puerto, "GET", "/api/v1/health", &c).estado, 403);
    assert_eq!(solo.get("/api/v1/health").estado, 200, "sin Origin, sí");
}

#[test]
fn la_pregunta_previa_de_un_origen_permitido_da_204_sin_clave_con_sus_cabeceras() {
    let (e, _) = Escenario::de_prueba("options");
    let s = arrancar_en(&e);
    let host = format!("127.0.0.1:{}", s.puerto);
    let r = pedir(
        s.puerto,
        "OPTIONS",
        "/api/v1/assemblies/brazo_y_mano",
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
        "/api/v1/health",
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
            "/api/v1/project",
            &s.cabeceras(),
            b"{\"x\":1}",
        );
        assert_eq!(r.estado, 405, "{metodo}");
        assert_eq!(r.json()["code"], "method_not_allowed");
        assert_eq!(r.cabecera("allow"), Some("GET, OPTIONS"));
        validar("error", &r.json());
    }
    // Nada cambió en el disco.
    assert_eq!(
        s.json("/api/v1/project")["assemblies"]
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
    assert_eq!(s.get("/api/v1/health").estado, 200);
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
        br#"{"format":"talos-datasheet/1","name":"SECRETO"}"#,
    )
    .unwrap();
    let secreto_abs = e.fuera.join("secreto.stl");
    std::os::unix::fs::symlink(
        "../../fuera/secreto.stl",
        e.proyecto.join("parts/enlace.stl"),
    )
    .unwrap();
    std::os::unix::fs::symlink(&secreto_abs, e.proyecto.join("parts/absoluto.stl")).unwrap();
    // Una pieza STEP cuyo recibo de medir (publicado) apunta su malla fuera de la carpeta del trabajo.
    e.escribir("parts/hostil.step", b"ISO-10303-21; hostil");
    let t_hostil = "7777777777777777777777777777777777777777777777777777777777777777";
    let medir = e.recibo(
        "measure",
        t_hostil,
        "2026-12-02T10:00:00.000+01:00",
        vec![e.entrada("solid", "parts/hostil.step")],
        json!({ "mesh": { "closed": true, "generated": true, "path": "../../../fuera/secreto.stl",
                           "sha256": secreto, "tolerance_mm": 0.01, "triangles": 5 } }),
    );
    e.publicar("receipts/hostil/hostil.measure.json", &medir);
    // Otra con la malla del trabajo como enlace que sale del estado.
    e.escribir("parts/enlazada.step", b"ISO-10303-21; enlazada");
    let t_enl = "8888888888888888888888888888888888888888888888888888888888888888";
    let medir = e.recibo(
        "measure",
        t_enl,
        "2026-12-02T10:00:00.000+01:00",
        vec![e.entrada("solid", "parts/enlazada.step")],
        json!({ "mesh": { "closed": true, "generated": true, "path": "output/mesh/x.stl",
                           "sha256": secreto, "tolerance_mm": 0.01, "triangles": 5 } }),
    );
    e.publicar("receipts/hostil/enlazada.measure.json", &medir);
    let malla = e.estado.join("jobs").join(t_enl).join("output/mesh");
    std::fs::create_dir_all(&malla).unwrap();
    std::os::unix::fs::symlink(&secreto_abs, malla.join("x.stl")).unwrap();
    e.escribir_json(
        "hostil.json",
        &json!({
            "format": "talos-assembly/1", "name": "hostil",
            "parts": [
                { "id": "absoluta", "solid": secreto_abs.to_string_lossy(), "placement": { "position_mm": [0, 0, 0] } },
                { "id": "sube", "solid": "../fuera/secreto.stl", "placement": { "position_mm": [0, 0, 0] } },
                { "id": "enlace", "solid": "parts/enlace.stl", "placement": { "position_mm": [0, 0, 0] } },
                { "id": "absoluto", "solid": "parts/absoluto.stl", "placement": { "position_mm": [0, 0, 0] } },
                { "id": "malla_sube", "solid": "parts/hostil.step", "placement": { "position_mm": [0, 0, 0] } },
                { "id": "malla_enlazada", "solid": "parts/enlazada.step", "placement": { "position_mm": [0, 0, 0] } }
            ],
            "components": [
                { "id": "f1", "datasheet": "../fuera/ficha.json", "placement": { "position_mm": [0, 0, 0] } },
                { "id": "f2", "datasheet": e.fuera.join("ficha.json").to_string_lossy(), "placement": { "position_mm": [0, 0, 0] } }
            ]
        }),
    );
    // Recibos con job_id que no son 64 hexadecimales, detail_path que apunta a otro sitio y una entrada que sube.
    let mut raro = e.recibo(
        "fits",
        T_ENCAJA,
        "2026-12-02T11:00:00.000+01:00",
        vec![e.entrada("assembly", "hostil.json")],
        json!({}),
    );
    raro["job_id"] = json!("../../fuera");
    e.escribir_json("receipts/hostil/id_raro.json", &raro);
    // `detail_path` apunta a una carpeta de fuera con una copia idéntica: si se usara, saldría «publicado».
    let t_sin = "9999999999999999999999999999999999999999999999999999999999999999";
    let mut detalle = e.recibo(
        "simulate",
        t_sin,
        "2026-12-02T11:00:00.000+01:00",
        vec![e.entrada("assembly", "hostil.json")],
        json!({}),
    );
    detalle["context"]["detail_path"] = json!(e.fuera.join("trabajo").to_string_lossy());
    e.escribir_json("receipts/hostil/detalle.json", &detalle);
    std::fs::create_dir_all(e.fuera.join("trabajo")).unwrap();
    std::fs::write(e.fuera.join("trabajo/receipt.json"), detalle.to_string()).unwrap();
    let mut sube = e.recibo(
        "holds",
        T_AGUANTA,
        "2026-12-02T11:00:00.000+01:00",
        vec![e.entrada("assembly", "hostil.json")],
        json!({}),
    );
    sube["inputs"].as_array_mut().unwrap().push(
        json!({ "role": "loads", "path": "../fuera/secreto.stl", "sha256": secreto, "bytes": 1 }),
    );
    e.escribir_json("receipts/hostil/sube.json", &sube);
    Hostil { e, secreto }
}

fn malla_de<'a>(c: &'a Value, id: &str) -> &'a Value {
    &c["parts"]
        .as_array()
        .unwrap()
        .iter()
        .find(|p| p["id"] == id)
        .unwrap_or_else(|| panic!("sin pieza {id}"))["mesh"]
}

#[test]
fn las_rutas_hostiles_de_un_conjunto_no_leen_nada_de_fuera_y_dicen_por_que() {
    let h = hostil();
    let s = arrancar_en(&h.e);
    let r = s.get("/api/v1/assemblies/hostil");
    assert_eq!(r.estado, 200, "{}", r.texto());
    let c = r.json();
    validar("assembly", &c);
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
        assert_eq!(m["available"], false, "{id}");
        assert_eq!(m["reason"], "invalid_path", "{id}: {m}");
        assert!(!m["text"].as_str().unwrap().is_empty());
    }
    for id in ["absoluta", "sube", "enlace", "absoluto"] {
        let p = c["parts"]
            .as_array()
            .unwrap()
            .iter()
            .find(|p| p["id"] == id)
            .unwrap();
        assert_eq!(p["solid"]["exists"], false, "{id}");
        assert_eq!(p["solid"]["sha256"], Value::Null, "{id}");
    }
    for (ruta, codigo) in [
        ("../fuera/ficha.json", "invalid_path"),
        (
            h.e.fuera.join("ficha.json").to_str().unwrap(),
            "invalid_path",
        ),
    ] {
        assert_eq!(c["datasheets"][ruta]["error"]["code"], codigo, "{ruta}");
    }
    // Y la malla de fuera no se sirve aunque se pida por su huella.
    assert_eq!(s.get(&format!("/api/v1/meshes/{}", h.secreto)).estado, 404);
}

#[test]
fn los_recibos_hostiles_no_abren_nada_de_fuera_y_lo_dicen_en_su_cotejo_y_su_entrada() {
    let h = hostil();
    let s = arrancar_en(&h.e);
    let r = s.get("/api/v1/receipts?assembly=hostil");
    assert_eq!(r.estado, 200);
    assert!(!r.texto().contains("SECRETO"));
    let lista = r.json();
    validar("receipts", &lista);
    let por_ruta = |ruta: &str| -> Value {
        lista["receipts"]
            .as_array()
            .unwrap()
            .iter()
            .find(|f| f["path"] == ruta)
            .unwrap_or_else(|| panic!("sin {ruta}"))
            .clone()
    };
    let raro = por_ruta("receipts/hostil/id_raro.json");
    assert_eq!(raro["job_id"], "../../fuera", "se enseña tal cual");
    assert_eq!(raro["cross_check"], "no_job");
    let detalle = por_ruta("receipts/hostil/detalle.json");
    assert_eq!(detalle["cross_check"], "no_job", "detail_path no se usa");
    let sube = por_ruta("receipts/hostil/sube.json");
    let e = sube["inputs"]
        .as_array()
        .unwrap()
        .iter()
        .find(|e| e["path"] == "../fuera/secreto.stl")
        .unwrap();
    assert_eq!(e["sha256_now"], Value::Null);
    assert_eq!(e["up_to_date"], false);
    assert_eq!(sube["up_to_date"], false);
    assert!(s.esperar_registro(
        "job_id is not 64 hexadecimal digits",
        umbral(std::time::Duration::from_secs(2))
    ));
}
