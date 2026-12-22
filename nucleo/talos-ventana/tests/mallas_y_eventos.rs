//! Las mallas (cuándo hay, cuándo no y por qué, y que se sirven sin cargarlas en memoria) y los eventos (ráfagas y
//! latido), contra el binario de verdad.

mod comun;

use std::io::{BufWriter, Read, Write};
use std::net::TcpStream;
use std::time::{Duration, Instant};

use comun::*;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};

fn motivo(s: &Servidor, pieza: usize) -> Value {
    let c = s.json("/api/v1/conjuntos/brazo_y_mano");
    validar("conjunto", &c);
    c["piezas"][pieza]["malla"].clone()
}

fn malla_del_brazo(e: &Escenario) -> std::path::PathBuf {
    e.estado
        .join("trabajos")
        .join(T_MEDIR)
        .join("salida/malla/brazo.stl")
}

#[test]
fn una_malla_que_ya_no_es_la_del_recibo_da_malla_distinta() {
    let (e, _) = Escenario::de_prueba("malla-distinta");
    std::fs::write(malla_del_brazo(&e), stl_binario(3, b'X')).unwrap();
    let s = arrancar_en(&e);
    let m = motivo(&s, 0);
    assert_eq!(m["disponible"], false);
    assert_eq!(m["motivo"], "malla_distinta");
}

#[test]
fn una_malla_borrada_da_malla_borrada() {
    let (e, _) = Escenario::de_prueba("malla-borrada");
    std::fs::remove_file(malla_del_brazo(&e)).unwrap();
    let s = arrancar_en(&e);
    assert_eq!(motivo(&s, 0)["motivo"], "malla_borrada");
}

#[test]
fn un_stl_de_texto_da_stl_no_binario_venga_del_solido_o_de_medir() {
    let (e, _) = Escenario::de_prueba("stl-texto");
    let texto = b"solid mano\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\nendloop\nendfacet\nendsolid mano\n";
    e.escribir("piezas/mano.stl", texto);
    // Y el recibo de medir del brazo, republicado con una malla de texto con su huella.
    e.en_trabajo(T_MEDIR, "salida/malla/brazo.stl", texto);
    let medir = e.recibo(
        "medir",
        T_MEDIR,
        "2026-12-01T21:09:19.141+01:00",
        vec![e.entrada("solido", "piezas/brazo.step")],
        json!({ "malla": { "generada": true, "ruta": "salida/malla/brazo.stl", "sha256": sha256(texto),
                           "tolerancia_mm": 0.01, "triangulos": 1 } }),
    );
    e.publicar("recibos/brazo_y_mano/brazo.medir.json", &medir);
    let s = arrancar_en(&e);
    assert_eq!(motivo(&s, 0)["motivo"], "stl_no_binario");
    assert_eq!(motivo(&s, 1)["motivo"], "stl_no_binario");
}

#[test]
fn sin_recibo_de_medir_publicado_y_al_dia_no_hay_malla_y_se_dice_sin_medir() {
    // Sin recibo.
    let (e, _) = Escenario::de_prueba("sin-medir");
    std::fs::remove_file(e.proyecto.join("recibos/brazo_y_mano/brazo.medir.json")).unwrap();
    let s = arrancar_en(&e);
    assert_eq!(motivo(&s, 0)["motivo"], "sin_medir");
    drop(s);
    // Con el recibo caducado (el sólido cambió).
    let (e, _) = Escenario::de_prueba("medir-caducado");
    e.escribir("piezas/brazo.step", b"ISO-10303-21; otro brazo");
    let s = arrancar_en(&e);
    assert_eq!(motivo(&s, 0)["motivo"], "sin_medir");
    drop(s);
    // Con el del estado distinto del publicado.
    let (e, _) = Escenario::de_prueba("medir-distinto");
    e.en_trabajo(T_MEDIR, "recibo.json", b"{\"formato\":\"talos-recibo/1\"}");
    let s = arrancar_en(&e);
    assert_eq!(motivo(&s, 0)["motivo"], "sin_medir");
}

#[test]
fn un_solido_que_falta_o_de_tipo_desconocido_lo_dice() {
    let (e, _) = Escenario::de_prueba("solidos");
    std::fs::remove_file(e.proyecto.join("piezas/brazo.step")).unwrap();
    e.escribir("piezas/mano.obj", b"o mano");
    let mut c: Value =
        serde_json::from_slice(&std::fs::read(e.proyecto.join("brazo_y_mano.json")).unwrap())
            .unwrap();
    c["piezas"][1]["solido"] = json!("piezas/mano.obj");
    e.escribir_json("brazo_y_mano.json", &c);
    let s = arrancar_en(&e);
    let c = s.json("/api/v1/conjuntos/brazo_y_mano");
    validar("conjunto", &c);
    assert_eq!(c["piezas"][0]["solido"]["existe"], false);
    assert_eq!(c["piezas"][0]["malla"]["motivo"], "solido_no_existe");
    assert_eq!(c["piezas"][1]["solido"]["tipo"], "desconocido");
    assert_eq!(c["piezas"][1]["solido"]["existe"], true);
    assert_eq!(c["piezas"][1]["malla"]["motivo"], "tipo_desconocido");
}

#[test]
fn una_malla_solo_se_sirve_si_se_dio_y_sigue_siendo_la_misma() {
    let (e, ids) = Escenario::de_prueba("malla-dada");
    let s = arrancar_en(&e);
    // Aún no se ha dado.
    let r = s.get(&format!("/api/v1/mallas/{}", ids.malla_brazo));
    assert_eq!(r.estado, 404);
    validar("error", &r.json());
    s.json("/api/v1/conjuntos/brazo_y_mano");
    assert_eq!(
        s.get(&format!("/api/v1/mallas/{}", ids.malla_mano)).estado,
        200
    );
    assert_eq!(
        s.get(&format!("/api/v1/mallas/{}", ids.malla_brazo)).estado,
        200
    );
    // Cambia después de darse: ya no es esa.
    std::fs::write(malla_del_brazo(&e), stl_binario(4, b'Y')).unwrap();
    assert_eq!(
        s.get(&format!("/api/v1/mallas/{}", ids.malla_brazo)).estado,
        404
    );
    for malo in ["corto", &"G".repeat(64), &ids.malla_brazo.to_uppercase()] {
        assert_eq!(
            s.get(&format!("/api/v1/mallas/{malo}")).estado,
            404,
            "{malo}"
        );
    }
}

#[test]
fn una_malla_de_60_mb_se_sirve_entera_sin_que_el_proceso_suba_mas_de_unos_pocos_mb() {
    let (e, _) = Escenario::de_prueba("malla-grande");
    // 60 MB: 84 + 50·n.
    let n: u32 = (60_000_000 - 84) / 50;
    let ruta = e.proyecto.join("piezas/mano.stl");
    let mut huella = Sha256::new();
    {
        let mut w = BufWriter::new(std::fs::File::create(&ruta).unwrap());
        let mut cabeza = vec![b'g'; 80];
        cabeza.extend_from_slice(&n.to_le_bytes());
        w.write_all(&cabeza).unwrap();
        huella.update(&cabeza);
        let mut t = [0u8; 50];
        for i in 0..n {
            t[..4].copy_from_slice(&i.to_le_bytes());
            w.write_all(&t).unwrap();
            huella.update(t);
        }
    }
    let id = talos_contrato::hex(&huella.finalize());
    let bytes = 84 + 50 * u64::from(n);
    let s = arrancar_en(&e);
    s.json("/api/v1/salud");
    let (antes, _) = memoria_kib(s.pid);
    let c = s.json("/api/v1/conjuntos/brazo_y_mano");
    assert_eq!(c["piezas"][1]["malla"]["id"], json!(id));
    assert_eq!(c["piezas"][1]["malla"]["bytes"], json!(bytes));
    assert_eq!(c["piezas"][1]["malla"]["triangulos"], json!(n));
    // Se lee a trozos, sin guardarla: la memoria de la prueba tampoco sube.
    let inicio = Instant::now();
    let mut con = TcpStream::connect(("127.0.0.1", s.puerto)).unwrap();
    con.set_read_timeout(Some(Duration::from_secs(60))).unwrap();
    write!(
        con,
        "GET /api/v1/mallas/{id} HTTP/1.1\r\nHost: 127.0.0.1:{}\r\nAuthorization: Bearer {}\r\n\r\n",
        s.puerto, s.clave
    )
    .unwrap();
    let mut buf = vec![0u8; 1 << 16];
    let mut cabeza = Vec::new();
    let mut recibido = Sha256::new();
    let mut cuerpo = 0u64;
    loop {
        let k = con.read(&mut buf).unwrap();
        if k == 0 {
            break;
        }
        if cuerpo == 0 && !cabeza.windows(4).any(|w| w == b"\r\n\r\n") {
            cabeza.extend_from_slice(&buf[..k]);
            if let Some(p) = cabeza.windows(4).position(|w| w == b"\r\n\r\n") {
                let resto = cabeza.split_off(p + 4);
                recibido.update(&resto);
                cuerpo += resto.len() as u64;
            }
        } else {
            recibido.update(&buf[..k]);
            cuerpo += k as u64;
        }
    }
    let tarda = inicio.elapsed();
    let r = leer_respuesta(&cabeza);
    assert_eq!(r.estado, 200);
    assert_eq!(
        r.cabecera("content-length"),
        Some(bytes.to_string().as_str())
    );
    assert_eq!(cuerpo, bytes);
    assert_eq!(talos_contrato::hex(&recibido.finalize()), id);
    let (despues, maximo) = memoria_kib(s.pid);
    eprintln!(
        "malla de {bytes} B servida en {tarda:?}; memoria del servidor: {antes} KiB antes, {despues} KiB después, \
         máximo {maximo} KiB"
    );
    assert!(
        maximo.saturating_sub(antes) < 8 * 1024,
        "el servidor subió {} KiB sirviendo la malla",
        maximo - antes
    );
    // Quien la pide y no lee no retiene su plaza (ni su hilo) más de 30 s (§8.8). Antes, la conexión de arriba se
    // cierra y se espera a que acabe su drenaje (1 s).
    drop(con);
    std::thread::sleep(umbral(Duration::from_millis(1500)));
    let antes = hilos(s.pid);
    let mut muda = TcpStream::connect(("127.0.0.1", s.puerto)).unwrap();
    write!(
        muda,
        "GET /api/v1/mallas/{id} HTTP/1.1\r\nHost: 127.0.0.1:{}\r\nAuthorization: Bearer {}\r\n\r\n",
        s.puerto, s.clave
    )
    .unwrap();
    std::thread::sleep(Duration::from_secs(1));
    assert!(hilos(s.pid) > antes, "la malla ya se había mandado entera");
    let inicio = Instant::now();
    while hilos(s.pid) > antes {
        assert!(
            inicio.elapsed() < umbral(Duration::from_secs(35)),
            "quien no lee sigue reteniendo su hilo"
        );
        std::thread::sleep(Duration::from_millis(200));
    }
    drop(muda);
}

/// Abre `eventos` y espera el comentario inicial; devuelve la conexión y lo leído.
fn escuchar(s: &Servidor) -> (TcpStream, String) {
    let mut c = TcpStream::connect(("127.0.0.1", s.puerto)).unwrap();
    c.set_read_timeout(Some(Duration::from_millis(100)))
        .unwrap();
    write!(
        c,
        "GET /api/v1/eventos HTTP/1.1\r\nHost: 127.0.0.1:{}\r\nAuthorization: Bearer {}\r\n\r\n",
        s.puerto, s.clave
    )
    .unwrap();
    let mut leido = String::new();
    leer_hasta(
        &mut c,
        &mut leido,
        ": talos-ventana\n\n",
        Duration::from_secs(5),
    );
    (c, leido)
}

/// Lee de `c` hasta que `leido` contiene `fin` o pasa `plazo`; dice si llegó.
fn leer_hasta(c: &mut TcpStream, leido: &mut String, fin: &str, plazo: Duration) -> bool {
    let limite = Instant::now() + plazo;
    let mut buf = [0u8; 4096];
    while !leido.contains(fin) {
        if Instant::now() > limite {
            return false;
        }
        match c.read(&mut buf) {
            Ok(0) => return false,
            Ok(k) => leido.push_str(&String::from_utf8_lossy(&buf[..k])),
            Err(e)
                if matches!(
                    e.kind(),
                    std::io::ErrorKind::WouldBlock | std::io::ErrorKind::TimedOut
                ) => {}
            Err(e) => panic!("{e}"),
        }
    }
    true
}

/// Los eventos `cambio` de un trozo del flujo, con sus rutas.
fn cambios(flujo: &str) -> Vec<Vec<String>> {
    flujo
        .split("\n\n")
        .filter_map(|ev| {
            let mut lineas = ev.lines();
            let tipo = lineas.find(|l| l.starts_with("event: "))?;
            if tipo != "event: cambio" {
                return None;
            }
            let datos = ev.lines().find_map(|l| l.strip_prefix("data: "))?;
            let v: Value = serde_json::from_str(datos).unwrap();
            Some(
                v["rutas"]
                    .as_array()
                    .unwrap()
                    .iter()
                    .map(|r| r.as_str().unwrap().to_string())
                    .collect(),
            )
        })
        .collect()
}

#[test]
fn tocar_tres_ficheros_seguidos_da_un_solo_evento_con_los_tres() {
    let (e, _) = Escenario::de_prueba("rafaga");
    let s = arrancar_en(&e);
    let (mut c, mut leido) = escuchar(&s);
    // El vigilante hace su foto de partida en su primer paso tras la suscripción (cada 100 ms).
    std::thread::sleep(umbral(Duration::from_millis(400)));
    e.escribir("piezas/brazo.step", b"ISO-10303-21; brazo nuevo");
    e.escribir("notas/nueva.txt", b"nota");
    e.escribir(
        "fichas/servo.json",
        b"{\"formato\":\"talos-ficha/1\",\"nombre\":\"otro\"}",
    );
    assert!(
        leer_hasta(
            &mut c,
            &mut leido,
            "event: cambio",
            umbral(Duration::from_secs(3))
        ),
        "no llegó ningún cambio: {leido:?}"
    );
    // Lo que llegue en el medio segundo siguiente también cuenta: tiene que seguir siendo un solo evento.
    leer_hasta(
        &mut c,
        &mut leido,
        "\u{0}nunca",
        umbral(Duration::from_millis(500)),
    );
    let eventos = cambios(&leido);
    assert_eq!(
        eventos,
        vec![vec![
            "fichas/servo.json".to_string(),
            "notas/nueva.txt".to_string(),
            "piezas/brazo.step".to_string()
        ]],
        "{leido:?}"
    );
    // Las carpetas ocultas no cuentan.
    e.escribir(".git/HEAD", b"ref: x");
    let antes = leido.len();
    leer_hasta(
        &mut c,
        &mut leido,
        "\u{0}nunca",
        umbral(Duration::from_millis(500)),
    );
    assert!(cambios(&leido[antes..]).is_empty(), "{leido:?}");
}

#[test]
fn un_cambio_en_la_carpeta_de_simulaciones_da_su_evento() {
    // §9.5: `simulaciones/` está dentro del proyecto y avisa como cualquier otro fichero.
    let (e, _) = Escenario::de_prueba("rafaga-simulaciones");
    e.escribir("simulaciones/aire/simulacion.json", b"{}");
    let s = arrancar_en(&e);
    let (mut c, mut leido) = escuchar(&s);
    std::thread::sleep(umbral(Duration::from_millis(400)));
    e.escribir(
        "simulaciones/aire/simulacion.json",
        b"{\"formato\":\"talos-simulacion/1\"}",
    );
    e.escribir("simulaciones/aire/von_mises.f32", &[0u8; 16]);
    assert!(
        leer_hasta(
            &mut c,
            &mut leido,
            "event: cambio",
            umbral(Duration::from_secs(3))
        ),
        "no llegó ningún cambio: {leido:?}"
    );
    leer_hasta(
        &mut c,
        &mut leido,
        "\u{0}nunca",
        umbral(Duration::from_millis(500)),
    );
    assert_eq!(
        cambios(&leido),
        vec![vec![
            "simulaciones/aire/simulacion.json".to_string(),
            "simulaciones/aire/von_mises.f32".to_string()
        ]],
        "{leido:?}"
    );
}

#[test]
fn el_latido_llega_aunque_no_cambie_nada() {
    let (e, _) = Escenario::de_prueba("latido");
    let s = arrancar(
        &["--proyecto", e.proyecto.to_str().unwrap()],
        &[("TALOS_VENTANA_LATIDO_MS", "200")],
    );
    let (mut c, mut leido) = escuchar(&s);
    assert!(
        leer_hasta(
            &mut c,
            &mut leido,
            "event: latido\ndata: {}\n\n",
            umbral(Duration::from_secs(3))
        ),
        "{leido:?}"
    );
    assert!(cambios(&leido).is_empty());
}

#[test]
fn sin_latido_de_pruebas_el_latido_es_de_quince_segundos() {
    // No se espera 15 s: se comprueba que en 1 s no llega ninguno (el de pruebas, a 200 ms, sí llega arriba).
    let (e, _) = Escenario::de_prueba("latido-serie");
    let s = arrancar(&["--proyecto", e.proyecto.to_str().unwrap()], &[]);
    let (mut c, mut leido) = escuchar(&s);
    assert!(!leer_hasta(
        &mut c,
        &mut leido,
        "event: latido",
        Duration::from_secs(1)
    ));
}

#[test]
fn una_carpeta_mas_honda_de_lo_que_se_mira_se_dice_una_vez_en_el_registro() {
    let (e, _) = Escenario::de_prueba("hondura");
    let mut ruta = e.proyecto.join("hondo");
    for i in 0..70 {
        ruta = ruta.join(format!("h{i}"));
    }
    std::fs::create_dir_all(&ruta).unwrap();
    std::fs::write(ruta.join("perdido.json"), b"{}").unwrap();
    let s = arrancar_en(&e);
    let (_c, _) = escuchar(&s);
    // Unas cuantas fotos (con un proyecto pequeño, una cada 100 ms).
    std::thread::sleep(Duration::from_millis(800));
    let registro = std::fs::read_to_string(&s.registro).unwrap();
    let lineas = registro.lines().filter(|l| l.contains("de hondo")).count();
    assert_eq!(lineas, 1, "{registro}");
}
