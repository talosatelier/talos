//! §8.8 contra el binario de verdad: varias conexiones a la vez, la cabecera con 10 s en total, sin plaza libre (503
//! `ocupado` enseguida y el servicio vuelve solo) y el tope aparte de los oyentes de eventos.

mod comun;

use std::io::{Read, Write};
use std::net::TcpStream;
use std::time::{Duration, Instant};

use comun::*;

/// Una conexión que manda media cabecera y se queda esperando: ocupa una plaza.
fn a_medias(s: &Servidor) -> TcpStream {
    let mut c = TcpStream::connect(("127.0.0.1", s.puerto)).unwrap();
    c.write_all(b"GET /api/v1/salud HTTP/1.1\r\n").unwrap();
    c
}

/// Abre `eventos` y espera el comentario inicial; `None` si en su lugar llega otra respuesta (con su estado).
fn oyente(s: &Servidor) -> Result<TcpStream, u16> {
    let mut c = TcpStream::connect(("127.0.0.1", s.puerto)).unwrap();
    c.set_read_timeout(Some(Duration::from_secs(5))).unwrap();
    write!(
        c,
        "GET /api/v1/eventos HTTP/1.1\r\nHost: 127.0.0.1:{}\r\nAuthorization: Bearer {}\r\n\r\n",
        s.puerto, s.clave
    )
    .unwrap();
    let mut leido = Vec::new();
    let mut buf = [0u8; 4096];
    loop {
        let n = c.read(&mut buf).unwrap_or(0);
        if n == 0 {
            return Err(leer_respuesta(&leido).estado);
        }
        leido.extend_from_slice(&buf[..n]);
        if leido.windows(17).any(|w| w == b": talos-ventana\n\n") {
            return Ok(c);
        }
    }
}

/// GET con la clave y su tiempo.
fn pedir_cronometrado(s: &Servidor, ruta: &str) -> (Respuesta, Duration) {
    let t0 = Instant::now();
    let r = s.get(ruta);
    (r, t0.elapsed())
}

#[test]
fn dos_conexiones_a_la_vez_se_atienden_las_dos() {
    let (e, _) = Escenario::de_prueba("dos-a-la-vez");
    let s = arrancar_en(&e);
    let _ocupa = a_medias(&s);
    std::thread::sleep(Duration::from_millis(100));
    let (r, t) = pedir_cronometrado(&s, "/api/v1/salud");
    assert_eq!(r.estado, 200, "{}", r.texto());
    assert!(t < umbral(Duration::from_secs(1)), "tardó {t:?}");
}

#[test]
fn sin_plaza_libre_contesta_503_ocupado_enseguida_y_el_servicio_vuelve_solo() {
    let (e, _) = Escenario::de_prueba("ocupado");
    let s = arrancar_en(&e);
    let mudas: Vec<TcpStream> = (0..64).map(|_| a_medias(&s)).collect();
    std::thread::sleep(Duration::from_millis(300));
    let (r, t) = pedir_cronometrado(&s, "/api/v1/salud");
    assert_eq!(r.estado, 503, "{}", r.texto());
    assert!(t < umbral(Duration::from_secs(1)), "tardó {t:?}");
    validar("error", &r.json());
    assert_eq!(r.json()["codigo"], "ocupado");
    assert_eq!(r.cabecera("cache-control"), Some("no-store"));
    // Con un origen permitido, la página puede leer el 503.
    let mut c = s.cabeceras();
    c.push(("Origin".into(), "talos://ventana".into()));
    let r = pedir(s.puerto, "GET", "/api/v1/salud", &c);
    assert_eq!(r.estado, 503);
    assert_eq!(
        r.cabecera("access-control-allow-origin"),
        Some("talos://ventana")
    );
    drop(mudas);
    let fin = Instant::now() + umbral(Duration::from_secs(2));
    loop {
        let r = s.get("/api/v1/salud");
        if r.estado == 200 {
            break;
        }
        assert!(Instant::now() < fin, "el servicio no vuelve: {}", r.estado);
        std::thread::sleep(Duration::from_millis(50));
    }
}

#[test]
fn los_oyentes_de_eventos_tienen_su_tope_y_no_quitan_plaza_a_lo_demas() {
    let (e, _) = Escenario::de_prueba("oyentes");
    let s = arrancar_en(&e);
    let mut oyentes: Vec<TcpStream> = (0..8)
        .map(|i| oyente(&s).unwrap_or_else(|st| panic!("oyente {i}: {st}")))
        .collect();
    assert_eq!(oyente(&s).err(), Some(503), "el noveno oyente");
    // Con los ocho oyentes y 56 conexiones a medias, las demás rutas siguen teniendo plaza.
    let _mudas: Vec<TcpStream> = (0..56).map(|_| a_medias(&s)).collect();
    std::thread::sleep(Duration::from_millis(300));
    let (r, t) = pedir_cronometrado(&s, "/api/v1/salud");
    assert_eq!(r.estado, 200, "{}", r.texto());
    assert!(t < umbral(Duration::from_secs(1)), "tardó {t:?}");
    // Un oyente que se va deja su sitio enseguida, sin esperar al latido (15 s).
    drop(oyentes.pop());
    let fin = Instant::now() + umbral(Duration::from_secs(3));
    loop {
        match oyente(&s) {
            Ok(c) => {
                oyentes.push(c);
                break;
            }
            Err(st) => {
                assert_eq!(st, 503);
                assert!(
                    Instant::now() < fin,
                    "el sitio del oyente que se fue no vuelve"
                );
                std::thread::sleep(Duration::from_millis(100));
            }
        }
    }
}

#[test]
fn la_cabecera_tiene_diez_segundos_en_total_aunque_llegue_un_byte_cada_segundo() {
    let (e, _) = Escenario::de_prueba("goteo");
    let s = arrancar_en(&e);
    let mut c = TcpStream::connect(("127.0.0.1", s.puerto)).unwrap();
    c.set_read_timeout(Some(Duration::from_millis(1000)))
        .unwrap();
    let t0 = Instant::now();
    let goteo = b"GET /api/v1/salud HTTP/1.1\r\nX: aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    let tope = umbral(Duration::from_secs(13));
    let mut cerrada = None;
    for b in goteo.iter() {
        if c.write_all(&[*b]).is_err() {
            cerrada = Some(t0.elapsed());
            break;
        }
        // Espera un segundo leyendo: un 0 (o un error que no es de tiempo) es que el servidor ha cerrado.
        let mut buf = [0u8; 64];
        match c.read(&mut buf) {
            Ok(0) => {
                cerrada = Some(t0.elapsed());
                break;
            }
            Ok(_) => panic!("contestó a una cabecera sin acabar"),
            Err(e)
                if matches!(
                    e.kind(),
                    std::io::ErrorKind::WouldBlock | std::io::ErrorKind::TimedOut
                ) => {}
            Err(_) => {
                cerrada = Some(t0.elapsed());
                break;
            }
        }
        if t0.elapsed() > tope {
            break;
        }
    }
    let t = cerrada.expect("la conexión sigue abierta goteando pasados los 10 s");
    assert!(
        t >= Duration::from_secs(9) && t <= tope,
        "se cerró a los {t:?}"
    );
}

/// Conexiones de otro proceso local sin la clave: cada una manda una petición entera (401) y luego un byte cada
/// 100 ms sin leer nada. Se paran al soltarlas.
struct Goteo {
    parar: std::sync::Arc<std::sync::atomic::AtomicBool>,
    hilos: Vec<std::thread::JoinHandle<()>>,
}

impl Goteo {
    fn abrir(s: &Servidor, n: usize) -> Goteo {
        let parar = std::sync::Arc::new(std::sync::atomic::AtomicBool::new(false));
        let hilos = (0..n)
            .map(|_| {
                let mut c = TcpStream::connect(("127.0.0.1", s.puerto)).unwrap();
                let p = format!(
                    "GET /api/v1/salud HTTP/1.1\r\nHost: 127.0.0.1:{}\r\n\r\n",
                    s.puerto
                );
                c.write_all(p.as_bytes()).unwrap();
                let parar = parar.clone();
                std::thread::spawn(move || {
                    while !parar.load(std::sync::atomic::Ordering::SeqCst) {
                        if c.write_all(b"x").is_err() {
                            return;
                        }
                        std::thread::sleep(Duration::from_millis(100));
                    }
                })
            })
            .collect();
        std::thread::sleep(Duration::from_millis(300));
        Goteo { parar, hilos }
    }
}

impl Drop for Goteo {
    fn drop(&mut self) {
        self.parar.store(true, std::sync::atomic::Ordering::SeqCst);
        for h in self.hilos.drain(..) {
            let _ = h.join();
        }
    }
}

/// La página pide `salud` hasta que le dan 200 (un 503 breve vale; quedarse sin respuesta, no). Cuánto tardó.
fn hasta_200(s: &Servidor, plazo: Duration) -> Duration {
    let t0 = Instant::now();
    loop {
        let mut c = TcpStream::connect(("127.0.0.1", s.puerto)).unwrap();
        c.set_read_timeout(Some(Duration::from_secs(5))).unwrap();
        write!(
            c,
            "GET /api/v1/salud HTTP/1.1\r\nHost: 127.0.0.1:{}\r\nAuthorization: Bearer {}\r\n\r\n",
            s.puerto, s.clave
        )
        .unwrap();
        let mut todo = Vec::new();
        if let Err(e) = c.read_to_end(&mut todo) {
            panic!(
                "la página se quedó sin respuesta ({e}) a los {:?}",
                t0.elapsed()
            );
        }
        assert!(
            !todo.is_empty(),
            "la página se quedó sin respuesta a los {:?}",
            t0.elapsed()
        );
        match leer_respuesta(&todo).estado {
            200 => return t0.elapsed(),
            503 => {}
            otro => panic!("{otro}"),
        }
        assert!(t0.elapsed() < plazo, "sin 200 en {plazo:?}");
        std::thread::sleep(Duration::from_millis(100));
    }
}

#[test]
fn quien_sigue_mandando_tras_su_respuesta_no_retiene_la_plaza() {
    let (e, _) = Escenario::de_prueba("goteo-tras-respuesta");
    let s = arrancar_en(&e);
    // 64 conexiones (todas las plazas) que siguen goteando tras su 401: la página tiene plaza ya, sin esperar a que
    // acabe el segundo de drenaje de las otras.
    let goteo = Goteo::abrir(&s, 64);
    let t = hasta_200(&s, umbral(Duration::from_secs(3)));
    assert!(t < umbral(Duration::from_millis(200)), "tardó {t:?}");
    drop(goteo);
    // Con 80 (más que plazas y porteros juntos), tampoco se queda sin respuesta.
    let goteo = Goteo::abrir(&s, 80);
    hasta_200(&s, umbral(Duration::from_secs(3)));
    drop(goteo);
}

#[test]
fn quien_sigue_mandando_tras_su_503_no_retiene_al_que_lo_contesta() {
    let (e, _) = Escenario::de_prueba("goteo-tras-503");
    let s = arrancar_en(&e);
    // Todas las plazas con conexiones a medias, y 16 (todos los que contestan el 503) que siguen goteando tras él.
    let _mudas: Vec<TcpStream> = (0..64).map(|_| a_medias(&s)).collect();
    std::thread::sleep(Duration::from_millis(300));
    let goteo = Goteo::abrir(&s, 16);
    // La página tiene su 503 (no un cierre sin respuesta) sin esperar a que acabe el drenaje de los otros.
    let mut c = TcpStream::connect(("127.0.0.1", s.puerto)).unwrap();
    c.set_read_timeout(Some(Duration::from_secs(5))).unwrap();
    write!(
        c,
        "GET /api/v1/salud HTTP/1.1\r\nHost: 127.0.0.1:{}\r\nAuthorization: Bearer {}\r\n\r\n",
        s.puerto, s.clave
    )
    .unwrap();
    let mut todo = Vec::new();
    let _ = c.read_to_end(&mut todo);
    assert!(!todo.is_empty(), "la página se quedó sin respuesta");
    assert_eq!(leer_respuesta(&todo).estado, 503);
    drop(goteo);
}

#[test]
fn las_conexiones_que_se_drenan_a_la_vez_tienen_tope() {
    let (e, _) = Escenario::de_prueba("drenajes");
    let s = arrancar_en(&e);
    let antes = hilos(s.pid);
    // 300 conexiones seguidas que mandan su petición y se quedan calladas sin cerrar: cada una, tras su respuesta,
    // se drenaría su segundo entero. Sin tope serían ~300 hilos a la vez.
    let p = format!(
        "GET /api/v1/salud HTTP/1.1\r\nHost: 127.0.0.1:{}\r\n\r\n",
        s.puerto
    );
    let calladas: Vec<TcpStream> = (0..300)
        .map(|_| {
            let mut c = TcpStream::connect(("127.0.0.1", s.puerto)).unwrap();
            c.write_all(p.as_bytes()).unwrap();
            c
        })
        .collect();
    // Lo más alto en 1,5 s, no una sola mirada: con la máquina cargada, el servidor tarda en aceptarlas todas.
    let mut durante = 0;
    let fin = Instant::now() + Duration::from_millis(1500);
    while Instant::now() < fin {
        durante = durante.max(hilos(s.pid));
        std::thread::sleep(Duration::from_millis(10));
    }
    assert!(
        durante <= antes + 64 + 16 + 64,
        "{antes} hilos antes y {durante} durante"
    );
    drop(calladas);
}
