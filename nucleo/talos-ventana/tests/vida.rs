//! §1 y §8.1 con el binario de verdad lanzado como lo lanza la app (las tres tuberías): sale cuando se le cierra la
//! entrada estándar o con SIGTERM/SIGINT aunque su registro esté roto, no se queda huérfano si quien lo lanzó muere de
//! golpe, y con el registro roto sigue contestando.

mod comun;

use std::io::{BufRead, BufReader, Read, Write};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

use comun::*;

fn como_la_app(e: &Escenario) -> Servidor {
    arrancar_como_la_app(&[
        "--proyecto",
        e.proyecto.to_str().unwrap(),
        "--estado",
        e.estado.to_str().unwrap(),
    ])
}

/// Rompe el registro: suelta el extremo de lectura (lo que pasa cuando la app muere).
fn romper_registro(s: &mut Servidor) {
    drop(s.registro_tuberia.take().expect("arrancado como la app"));
}

#[test]
fn con_el_registro_roto_sale_con_cero_al_cerrarle_la_entrada_estandar() {
    let (e, _) = Escenario::de_prueba("vida-stdin");
    let mut s = como_la_app(&e);
    assert_eq!(s.get("/api/v1/salud").estado, 200);
    romper_registro(&mut s);
    // Una petición más: el servidor intenta apuntarla en el registro roto.
    assert_eq!(s.get("/api/v1/salud").estado, 200);
    let inicio = Instant::now();
    drop(s.entrada.take());
    let st = s.esperar_salida(umbral(Duration::from_secs(1)));
    assert_eq!(
        st.and_then(|st| st.code()),
        Some(0),
        "con el registro roto no salió en {:?} al cerrarle la entrada estándar",
        inicio.elapsed()
    );
}

#[test]
fn con_el_registro_roto_sigterm_y_sigint_lo_paran() {
    let (e, _) = Escenario::de_prueba("vida-senales");
    for senal in [libc::SIGTERM, libc::SIGINT] {
        let mut s = como_la_app(&e);
        romper_registro(&mut s);
        assert_eq!(s.get("/api/v1/salud").estado, 200);
        s.senal(senal);
        let st = s.esperar_salida(umbral(Duration::from_secs(1)));
        assert_eq!(
            st.and_then(|st| st.code()),
            Some(0),
            "señal {senal} con el registro roto"
        );
    }
}

#[test]
fn con_el_registro_roto_los_recibos_y_los_conjuntos_siguen_contestando() {
    // El proyecto de prueba tiene en recibos/ un JSON roto y unas cargas: las dos cosas van al registro.
    let (e, ids) = Escenario::de_prueba("vida-registro-roto");
    let mut s = como_la_app(&e);
    romper_registro(&mut s);
    for _ in 0..3 {
        let r = s.json("/api/v1/recibos?conjunto=brazo_y_mano");
        assert_eq!(r["recibos"].as_array().unwrap().len(), 5);
        let c = s.json("/api/v1/conjuntos/brazo_y_mano");
        assert_eq!(c["piezas"][0]["malla"]["id"], ids.malla_brazo.as_str());
        assert_eq!(s.get("/api/v1/conjuntos/nada").estado, 404);
    }
}

#[test]
fn con_el_registro_lleno_y_sin_leer_sigue_contestando_y_sale_al_cerrarle_la_entrada_estandar() {
    // La app deja de leer el registro (sin cerrarlo): la tubería y la cola del registro se llenan.
    let (e, _) = Escenario::de_prueba("vida-registro-lleno");
    let mut s = como_la_app(&e);
    let ruta = format!("/api/v1/conjuntos/{}", "n".repeat(2000));
    let peticion = format!(
        "GET {ruta} HTTP/1.1\r\nHost: 127.0.0.1:{}\r\nAuthorization: Bearer {}\r\n\r\n",
        s.puerto, s.clave
    );
    for i in 0..1500 {
        let mut c = std::net::TcpStream::connect(("127.0.0.1", s.puerto)).unwrap();
        c.set_read_timeout(Some(Duration::from_secs(5))).unwrap();
        c.write_all(peticion.as_bytes()).unwrap();
        let mut todo = Vec::new();
        let _ = c.read_to_end(&mut todo);
        assert!(!todo.is_empty(), "la petición {i} se quedó sin respuesta");
        assert_eq!(leer_respuesta(&todo).estado, 404, "petición {i}");
    }
    let inicio = Instant::now();
    drop(s.entrada.take());
    let st = s.esperar_salida(umbral(Duration::from_secs(2)));
    assert_eq!(
        st.and_then(|st| st.code()),
        Some(0),
        "con el registro lleno no salió en {:?} al cerrarle la entrada estándar",
        inicio.elapsed()
    );
}

/// Variable con la que el binario de pruebas hace de padre (`ayudante_padre`).
const PADRE: &str = "TALOS_VENTANA_PRUEBA_PADRE";

/// No es una prueba: es el padre que lanza `talos-ventana` como la app (tres tuberías, leyendo el registro) para que
/// `si_quien_lo_lanzo_muere_de_golpe_no_queda_vivo` lo mate con SIGKILL. Sin la variable, no hace nada.
#[test]
#[ignore]
fn ayudante_padre() {
    let Ok(proyecto) = std::env::var(PADRE) else {
        return;
    };
    let mut hijo = Command::new(binario())
        .args(["--proyecto", &proyecto])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    let mut linea = String::new();
    BufReader::new(hijo.stdout.take().unwrap())
        .read_line(&mut linea)
        .unwrap();
    let mut registro = hijo.stderr.take().unwrap();
    std::thread::spawn(move || {
        let mut b = [0u8; 4096];
        while matches!(registro.read(&mut b), Ok(n) if n > 0) {}
    });
    println!("HIJO {}", hijo.id());
    let entrada = hijo.stdin.take();
    std::thread::sleep(Duration::from_secs(600));
    // Solo si nadie lo ha matado antes (lo normal es morir arriba con SIGKILL).
    drop(entrada);
    let _ = hijo.wait();
}

#[test]
fn si_quien_lo_lanzo_muere_de_golpe_no_queda_vivo() {
    let (e, _) = Escenario::de_prueba("vida-huerfano");
    let mut padre = Command::new(std::env::current_exe().unwrap())
        .args([
            "--exact",
            "ayudante_padre",
            "--ignored",
            "--nocapture",
            "--test-threads=1",
        ])
        .env(PADRE, &e.proyecto)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .unwrap();
    let mut salida = BufReader::new(padre.stdout.take().unwrap());
    let mut pid = None;
    let mut linea = String::new();
    while pid.is_none() {
        linea.clear();
        if salida.read_line(&mut linea).unwrap() == 0 {
            break;
        }
        // Con `--nocapture`, libtest escribe «test ayudante_padre ... » delante, en la misma línea.
        pid = linea
            .split("HIJO ")
            .nth(1)
            .map(|p| p.trim().parse::<i32>().unwrap());
    }
    let pid = pid.expect("el padre no dijo el pid de su hijo");
    std::thread::sleep(Duration::from_millis(300));
    padre.kill().unwrap(); // SIGKILL
    padre.wait().unwrap();
    let fin = Instant::now() + umbral(Duration::from_secs(2));
    while !muerto(pid) && Instant::now() < fin {
        std::thread::sleep(Duration::from_millis(20));
    }
    let vivo = !muerto(pid);
    if vivo {
        // SAFETY: `kill` no toca memoria; es la limpieza de la prueba.
        unsafe { libc::kill(pid, libc::SIGKILL) };
    }
    assert!(
        !vivo,
        "el servidor {pid} sigue vivo tras morir su padre con SIGKILL"
    );
}
