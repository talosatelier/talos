//! Lo común de las pruebas de `talos-ventana`: un proyecto sintético en una carpeta temporal (nada del T-rex), el
//! binario ensamblado arrancado de verdad y un cliente HTTP mínimo que habla con él por TCP.
#![allow(dead_code)]

use std::io::{BufRead, BufReader, Read, Write};
use std::net::TcpStream;
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStderr, ChildStdin, Command, ExitStatus, Stdio};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::{Duration, Instant};

use serde_json::{json, Value};

pub fn binario() -> PathBuf {
    PathBuf::from(env!("CARGO_BIN_EXE_talos-ventana"))
}

pub fn repo() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("../..")
}

/// Un umbral de «tiene que ser rápido», multiplicado por `TALOS_PRUEBAS_FACTOR_TIEMPO` (≥ 1; sin ella, 1).
pub fn umbral(base: Duration) -> Duration {
    match std::env::var("TALOS_PRUEBAS_FACTOR_TIEMPO") {
        Err(std::env::VarError::NotPresent) => base,
        Ok(v) => match v.trim().parse::<f64>() {
            Ok(f) if f >= 1.0 => base.mul_f64(f),
            _ => panic!("TALOS_PRUEBAS_FACTOR_TIEMPO={v:?} no vale: un número ≥ 1"),
        },
        Err(e) => panic!("TALOS_PRUEBAS_FACTOR_TIEMPO no se puede leer: {e}"),
    }
}

pub fn sha256(b: &[u8]) -> String {
    talos_contrato::sha256_hex(b)
}

/// Un STL binario de `n` triángulos (sus vértices, de relleno).
pub fn stl_binario(n: u32, marca: u8) -> Vec<u8> {
    let mut b = vec![marca; 80];
    b.extend_from_slice(&n.to_le_bytes());
    for i in 0..n {
        let mut t = [0u8; 50];
        t[..4].copy_from_slice(&i.to_le_bytes());
        t[4] = marca;
        b.extend_from_slice(&t);
    }
    b
}

// ---------------------------------------------------------------------------------------------------------------
// El proyecto sintético
// ---------------------------------------------------------------------------------------------------------------

static SECUENCIA: AtomicUsize = AtomicUsize::new(0);

/// Carpeta temporal con `proyecto/`, `estado/trabajos/` y `fuera/` (lo que nunca se puede leer). Se borra al soltarse.
pub struct Escenario {
    pub dir: PathBuf,
    pub proyecto: PathBuf,
    pub estado: PathBuf,
    pub fuera: PathBuf,
}

impl Drop for Escenario {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.dir);
    }
}

pub const T_MEDIR: &str = "1111111111111111111111111111111111111111111111111111111111111111";
pub const T_ENCAJA: &str = "2222222222222222222222222222222222222222222222222222222222222222";
pub const T_IMPRIME: &str = "3333333333333333333333333333333333333333333333333333333333333333";
pub const T_SIMULA: &str = "4444444444444444444444444444444444444444444444444444444444444444";
pub const T_AGUANTA: &str = "5555555555555555555555555555555555555555555555555555555555555555";
pub const T_OTRO: &str = "6666666666666666666666666666666666666666666666666666666666666666";

impl Escenario {
    pub fn vacio(nombre: &str) -> Escenario {
        let dir = std::env::temp_dir().join(format!(
            "talos-ventana-{nombre}-{}-{}",
            std::process::id(),
            SECUENCIA.fetch_add(1, Ordering::Relaxed)
        ));
        let _ = std::fs::remove_dir_all(&dir);
        let e = Escenario {
            proyecto: dir.join("proyecto"),
            estado: dir.join("estado"),
            fuera: dir.join("fuera"),
            dir,
        };
        for d in [&e.proyecto, &e.estado.join("trabajos"), &e.fuera] {
            std::fs::create_dir_all(d).unwrap();
        }
        e
    }

    pub fn escribir(&self, rel: &str, bytes: &[u8]) -> PathBuf {
        let r = self.proyecto.join(rel);
        std::fs::create_dir_all(r.parent().unwrap()).unwrap();
        std::fs::write(&r, bytes).unwrap();
        r
    }

    pub fn escribir_json(&self, rel: &str, v: &Value) -> PathBuf {
        self.escribir(rel, serde_json::to_string_pretty(v).unwrap().as_bytes())
    }

    pub fn huella(&self, rel: &str) -> String {
        sha256(&std::fs::read(self.proyecto.join(rel)).unwrap())
    }

    /// Escribe `<estado>/trabajos/<id>/<rel>`.
    pub fn en_trabajo(&self, id: &str, rel: &str, bytes: &[u8]) {
        let r = self.estado.join("trabajos").join(id).join(rel);
        std::fs::create_dir_all(r.parent().unwrap()).unwrap();
        std::fs::write(r, bytes).unwrap();
    }

    /// Publica un recibo: en el proyecto (claves ordenadas y sangría, como la terminal) y en `trabajos/<id>/recibo.json`
    /// con el mismo contenido escrito de otra manera (compacto y con las claves en otro orden).
    pub fn publicar(&self, rel: &str, recibo: &Value) -> String {
        let en_proyecto = serde_json::to_string_pretty(recibo).unwrap() + "\n";
        self.escribir(rel, en_proyecto.as_bytes());
        let id = recibo["id_trabajo"].as_str().unwrap();
        self.en_trabajo(id, "recibo.json", compacto_al_reves(recibo).as_bytes());
        sha256(en_proyecto.as_bytes())
    }

    /// Una entrada de recibo con la huella de hoy del fichero.
    pub fn entrada(&self, papel: &str, rel: &str) -> Value {
        let b = std::fs::read(self.proyecto.join(rel)).unwrap();
        json!({ "papel": papel, "ruta": rel, "sha256": sha256(&b), "bytes": b.len() })
    }

    /// Un recibo con la forma de los reales (los de la pata D3, `proyecto/recibos/pata_colgando/*.json`, fuera del repo), validado contra
    /// `contratos/recibo.schema.json`.
    pub fn recibo(
        &self,
        orden: &str,
        id_trabajo: &str,
        generado: &str,
        entradas: Vec<Value>,
        datos: Value,
    ) -> Value {
        let r = json!({
            "alcance": {
                "medido_sobre": format!("lo que lee {orden} en esta prueba"),
                "no_cubre": [format!("{orden}: la pieza impresa"), "nada de esto es real: es una prueba"]
            },
            "codigo": "medido",
            "completo": true,
            "contexto": {
                "carpeta_base": self.proyecto.to_string_lossy(),
                "generado": generado,
                "ruta_detalle": self.estado.join("trabajos").join(id_trabajo).to_string_lossy(),
                "segundos": 2.212,
                "segundos_en_cola": 0.015
            },
            "datos": datos,
            "entradas": entradas,
            "formato": "talos-recibo/1",
            "herramientas": [{ "nombre": "talos_trabajadores", "version": "0.1.0" }, { "nombre": "python", "version": "3.10.12" }],
            "id_trabajo": id_trabajo,
            "mensaje": format!("Recibo de prueba de {orden}."),
            "orden": orden,
            "umbrales": {
                "tolerancia_malla_mm": { "detalle_origen": "la de serie", "origen": "decision_herramienta", "unidad": "mm", "valor": 0.01 }
            },
            "version_orden": "0.1.0",
            "veredicto": "pasa"
        });
        if let Err(e) = talos_contrato::validar_recibo(&r) {
            panic!("el recibo de prueba no cumple contratos/recibo.schema.json: {e:?}");
        }
        r
    }

    /// El proyecto de las pruebas: el conjunto `brazo_y_mano` (una pieza STEP con su recibo de `medir` y su malla en
    /// el estado, una STL; un componente con ficha) y recibos de cada clase: al día y publicado, caducado, con cotejo
    /// `distinto`, sin trabajo, un JSON roto, uno de otro conjunto y unas cargas (que no son un recibo).
    pub fn de_prueba(nombre: &str) -> (Escenario, Ids) {
        let e = Escenario::vacio(nombre);
        e.escribir(
            "piezas/brazo.step",
            b"ISO-10303-21;\nHEADER;\n/* brazo de prueba */\nENDSEC;\nEND-ISO-10303-21;\n",
        );
        e.escribir("piezas/mano.stl", &stl_binario(2, b'm'));
        e.escribir_json(
            "fichas/servo.json",
            &json!({ "formato": "talos-ficha/1", "nombre": "servo de prueba", "fabricante": "nadie", "tipo": "actuador",
                     "masa_g": 18, "caja_mm": { "min": [-10, -10, -20], "max": [10, 10, 3] } }),
        );
        let conjunto = json!({
            "formato": "talos-conjunto/1",
            "nombre": "Brazo y mano de prueba",
            "base": "brazo",
            "piezas": [
                { "id": "brazo", "solido": "piezas/brazo.step", "colocacion": { "posicion_mm": [0, 0, 0] } },
                { "id": "mano", "solido": "piezas/mano.stl",
                  "colocacion": { "posicion_mm": [0, 0, 40], "giro": { "eje": [0, 0, 1], "grados": 90 } } }
            ],
            "componentes": [
                { "id": "servo", "ficha": "fichas/servo.json", "colocacion": { "posicion_mm": [0, 0, 30] } },
                { "id": "servo_dos", "ficha": "fichas/servo.json", "colocacion": { "posicion_mm": [0, 0, 60] } }
            ],
            "uniones": [],
            "juntas": [],
            "montaje": []
        });
        e.escribir_json("brazo_y_mano.json", &conjunto);
        e.escribir_json(
            "otro.json",
            &json!({ "formato": "talos-conjunto/1", "nombre": "otro", "piezas": [
                { "id": "brazo", "solido": "piezas/brazo.step", "colocacion": { "posicion_mm": [0, 0, 0] } }] }),
        );
        e.escribir_json(
            "cargas.json",
            &json!({ "formato": "talos-cargas/1", "casos": [] }),
        );
        // medir del brazo: al día y publicado, con su malla en el estado.
        let malla = stl_binario(3, b'b');
        e.en_trabajo(T_MEDIR, "salida/malla/brazo.stl", &malla);
        let medir = e.recibo(
            "medir",
            T_MEDIR,
            "2026-12-01T21:09:19.141+01:00",
            vec![e.entrada("solido", "piezas/brazo.step")],
            json!({ "malla": { "cerrada": true, "generada": true, "ruta": "salida/malla/brazo.stl",
                               "sha256": sha256(&malla), "tolerancia_mm": 0.01, "triangulos": 3 },
                    "volumen_mm3": 1000.0 }),
        );
        let medir_id = e.publicar("recibos/brazo_y_mano/brazo.medir.json", &medir);
        // encaja del conjunto: al día y publicado.
        let encaja = e.recibo(
            "encaja",
            T_ENCAJA,
            "2026-12-01T21:08:47.838+01:00",
            vec![
                e.entrada("conjunto", "brazo_y_mano.json"),
                e.entrada("ficha", "fichas/servo.json"),
                e.entrada("solido", "piezas/brazo.step"),
                e.entrada("solido", "piezas/mano.stl"),
            ],
            json!({}),
        );
        let encaja_id = e.publicar("recibos/brazo_y_mano/encaja.json", &encaja);
        // se_imprime de la mano: publicado pero caducado (la mano cambió después).
        let mut imprime_mano = e.entrada("pieza", "piezas/mano.stl");
        imprime_mano["sha256"] = json!(sha256(b"la mano de antes"));
        let imprime = e.recibo(
            "se_imprime",
            T_IMPRIME,
            "2026-12-01T21:09:05.229+01:00",
            vec![imprime_mano],
            json!({}),
        );
        let imprime_id = e.publicar("recibos/brazo_y_mano/mano.se_imprime.json", &imprime);
        // simula: al día, pero el del estado dice otra cosa (cotejo distinto).
        let simula = e.recibo(
            "simula",
            T_SIMULA,
            "2026-12-01T21:09:57.691+01:00",
            vec![e.entrada("conjunto", "brazo_y_mano.json")],
            json!({}),
        );
        let simula_id = e.publicar("recibos/brazo_y_mano/simula.json", &simula);
        let mut cambiado = simula.clone();
        cambiado["mensaje"] = json!("Otro mensaje: este no es el recibo que hay en el proyecto.");
        e.en_trabajo(T_SIMULA, "recibo.json", cambiado.to_string().as_bytes());
        // aguanta: al día, sin trabajo en el estado.
        let aguanta = e.recibo(
            "aguanta",
            T_AGUANTA,
            "2026-12-01T21:10:18.200+01:00",
            vec![e.entrada("conjunto", "brazo_y_mano.json")],
            json!({}),
        );
        let texto = serde_json::to_string_pretty(&aguanta).unwrap();
        e.escribir("recibos/brazo_y_mano/aguanta.json", texto.as_bytes());
        let aguanta_id = sha256(texto.as_bytes());
        // De otro conjunto (no sale en la lista de brazo_y_mano aunque nombre el brazo).
        let otro = e.recibo(
            "encaja",
            T_OTRO,
            "2026-12-01T21:00:00.000+01:00",
            vec![
                e.entrada("conjunto", "otro.json"),
                e.entrada("solido", "piezas/brazo.step"),
            ],
            json!({}),
        );
        e.publicar("recibos/otro/encaja.json", &otro);
        e.escribir("recibos/brazo_y_mano/roto.json", b"{ esto no es json");
        e.escribir_json(
            "recibos/brazo_y_mano/cargas.json",
            &json!({ "formato": "talos-cargas/1" }),
        );
        let ids = Ids {
            medir: medir_id,
            encaja: encaja_id,
            imprime: imprime_id,
            simula: simula_id,
            aguanta: aguanta_id,
            malla_brazo: sha256(&malla),
            malla_mano: e.huella("piezas/mano.stl"),
        };
        (e, ids)
    }
}

/// Los identificadores (huellas) del proyecto de prueba.
pub struct Ids {
    pub medir: String,
    pub encaja: String,
    pub imprime: String,
    pub simula: String,
    pub aguanta: String,
    pub malla_brazo: String,
    pub malla_mano: String,
}

/// El mismo JSON, compacto y con las claves de cada objeto al revés (otro orden de bytes, mismo contenido).
pub fn compacto_al_reves(v: &Value) -> String {
    match v {
        Value::Object(m) => {
            let mut claves: Vec<&String> = m.keys().collect();
            claves.reverse();
            let partes: Vec<String> = claves
                .iter()
                .map(|k| {
                    format!(
                        "{}:{}",
                        Value::String((*k).clone()),
                        compacto_al_reves(&m[*k])
                    )
                })
                .collect();
            format!("{{{}}}", partes.join(","))
        }
        Value::Array(l) => format!(
            "[{}]",
            l.iter()
                .map(compacto_al_reves)
                .collect::<Vec<_>>()
                .join(",")
        ),
        otro => otro.to_string(),
    }
}

// ---------------------------------------------------------------------------------------------------------------
// El servidor de verdad
// ---------------------------------------------------------------------------------------------------------------

pub struct Servidor {
    pub hijo: Child,
    pub entrada: Option<ChildStdin>,
    pub url: String,
    pub puerto: u16,
    pub clave: String,
    pub pid: i32,
    pub arranque: Value,
    pub registro: PathBuf,
    /// Arrancado como la app (`arrancar_como_la_app`): el extremo de lectura del registro. Soltarlo es lo que pasa
    /// cuando la app muere: el registro queda roto.
    pub registro_tuberia: Option<ChildStderr>,
    /// Lo que escribió en la salida estándar después de la línea de arranque (llega al cerrarse).
    pub resto: std::sync::mpsc::Receiver<String>,
}

impl Drop for Servidor {
    fn drop(&mut self) {
        let _ = self.hijo.kill();
        let _ = self.hijo.wait();
        let _ = std::fs::remove_file(&self.registro);
    }
}

/// Arranca `talos-ventana` con estos argumentos y espera su línea de arranque (como mucho 10 s).
pub fn arrancar(args: &[&str], entorno: &[(&str, &str)]) -> Servidor {
    lanzar(args, entorno, false)
}

/// Arranca como la app (`ventana/electron/main.ts`): entrada, salida y registro en tuberías. El registro queda en
/// `registro_tuberia`, sin leer: la prueba lo suelta para romperlo.
pub fn arrancar_como_la_app(args: &[&str]) -> Servidor {
    lanzar(args, &[], true)
}

fn lanzar(args: &[&str], entorno: &[(&str, &str)], como_la_app: bool) -> Servidor {
    let registro = std::env::temp_dir().join(format!(
        "talos-ventana-registro-{}-{}.log",
        std::process::id(),
        SECUENCIA.fetch_add(1, Ordering::Relaxed)
    ));
    let mut c = Command::new(binario());
    c.args(args).stdin(Stdio::piped()).stdout(Stdio::piped());
    if como_la_app {
        c.stderr(Stdio::piped());
    } else {
        c.stderr(Stdio::from(std::fs::File::create(&registro).unwrap()));
    }
    for (k, v) in entorno {
        c.env(k, v);
    }
    let mut hijo = c.spawn().expect("no arranca talos-ventana");
    let registro_tuberia = hijo.stderr.take();
    let salida = hijo.stdout.take().unwrap();
    let (tx, rx) = std::sync::mpsc::channel();
    let (tx_resto, resto) = std::sync::mpsc::channel();
    std::thread::spawn(move || {
        let mut r = BufReader::new(salida);
        let mut linea = String::new();
        let _ = r.read_line(&mut linea);
        let _ = tx.send(linea);
        // Lo que escriba después (tiene que ser nada), cuando se cierre su salida estándar.
        let mut despues = String::new();
        let _ = r.read_to_string(&mut despues);
        let _ = tx_resto.send(despues);
    });
    let linea = rx
        .recv_timeout(Duration::from_secs(10))
        .unwrap_or_else(|_| {
            let _ = hijo.kill();
            panic!(
                "sin línea de arranque en 10 s; registro: {}",
                std::fs::read_to_string(&registro).unwrap_or_default()
            )
        });
    let arranque: Value = serde_json::from_str(&linea).unwrap_or_else(|e| {
        panic!(
            "la línea de arranque no es JSON ({e}): {linea:?}; registro: {}",
            std::fs::read_to_string(&registro).unwrap_or_default()
        )
    });
    let url = arranque["url"].as_str().unwrap().to_string();
    let puerto = url.rsplit(':').next().unwrap().parse().unwrap();
    Servidor {
        entrada: hijo.stdin.take(),
        pid: hijo.id() as i32,
        hijo,
        url,
        puerto,
        clave: arranque["clave"].as_str().unwrap().to_string(),
        arranque,
        registro,
        registro_tuberia,
        resto,
    }
}

/// `true` si el proceso `pid` ya no existe (o es un zombi a la espera de que lo recojan).
pub fn muerto(pid: i32) -> bool {
    // SAFETY: `kill` con señal 0 no manda nada ni toca memoria: solo dice si el proceso existe.
    if unsafe { libc::kill(pid, 0) } != 0 {
        return true;
    }
    std::fs::read_to_string(format!("/proc/{pid}/stat"))
        .map(|s| {
            s.rsplit(')')
                .next()
                .unwrap_or("")
                .trim_start()
                .starts_with('Z')
        })
        .unwrap_or(true)
}

/// Arranca sobre el escenario, con su estado y el origen `talos://ventana`.
pub fn arrancar_en(e: &Escenario) -> Servidor {
    arrancar(
        &[
            "--proyecto",
            e.proyecto.to_str().unwrap(),
            "--estado",
            e.estado.to_str().unwrap(),
            "--origen",
            "talos://ventana",
        ],
        &[],
    )
}

impl Servidor {
    pub fn senal(&self, senal: i32) {
        // SAFETY: `kill` no toca memoria.
        let r = unsafe { libc::kill(self.pid, senal) };
        assert_eq!(r, 0, "no se pudo mandar la señal {senal} a {}", self.pid);
    }

    pub fn esperar_salida(&mut self, plazo: Duration) -> Option<ExitStatus> {
        let fin = Instant::now() + plazo;
        while Instant::now() < fin {
            if let Ok(Some(st)) = self.hijo.try_wait() {
                return Some(st);
            }
            std::thread::sleep(Duration::from_millis(10));
        }
        None
    }

    pub fn registro(&self) -> String {
        std::fs::read_to_string(&self.registro).unwrap_or_default()
    }

    /// Espera a que el registro lleve `texto` (lo escribe un hilo aparte: puede llegar un poco después de la
    /// respuesta). Dice si llegó.
    pub fn esperar_registro(&self, texto: &str, plazo: Duration) -> bool {
        let fin = Instant::now() + plazo;
        loop {
            if self.registro().contains(texto) {
                return true;
            }
            if Instant::now() > fin {
                return false;
            }
            std::thread::sleep(Duration::from_millis(10));
        }
    }

    /// Las cabeceras de serie: `Host` bueno y la clave.
    pub fn cabeceras(&self) -> Vec<(String, String)> {
        vec![
            ("Host".into(), format!("127.0.0.1:{}", self.puerto)),
            ("Authorization".into(), format!("Bearer {}", self.clave)),
        ]
    }

    pub fn get(&self, ruta: &str) -> Respuesta {
        pedir(self.puerto, "GET", ruta, &self.cabeceras())
    }

    /// GET que tiene que dar 200 con JSON; devuelve el JSON.
    pub fn json(&self, ruta: &str) -> Value {
        let r = self.get(ruta);
        assert_eq!(r.estado, 200, "{ruta}: {}", r.texto());
        assert_eq!(
            r.cabecera("content-type"),
            Some("application/json"),
            "{ruta}"
        );
        assert_eq!(r.cabecera("cache-control"), Some("no-store"), "{ruta}");
        r.json()
    }
}

// ---------------------------------------------------------------------------------------------------------------
// Cliente HTTP mínimo
// ---------------------------------------------------------------------------------------------------------------

#[derive(Debug)]
pub struct Respuesta {
    pub estado: u16,
    pub cabeceras: Vec<(String, String)>,
    pub cuerpo: Vec<u8>,
}

impl Respuesta {
    pub fn cabecera(&self, nombre: &str) -> Option<&str> {
        self.cabeceras
            .iter()
            .find(|(n, _)| n == nombre)
            .map(|(_, v)| v.as_str())
    }

    pub fn texto(&self) -> String {
        String::from_utf8_lossy(&self.cuerpo).into_owned()
    }

    pub fn json(&self) -> Value {
        serde_json::from_slice(&self.cuerpo)
            .unwrap_or_else(|e| panic!("no es JSON ({e}): {}", self.texto()))
    }
}

/// Manda una petición (cuerpo opcional al final de `cabeceras` con «» como nombre) y lee la respuesta entera.
pub fn pedir(puerto: u16, metodo: &str, ruta: &str, cabeceras: &[(String, String)]) -> Respuesta {
    pedir_con_cuerpo(puerto, metodo, ruta, cabeceras, b"")
}

pub fn pedir_con_cuerpo(
    puerto: u16,
    metodo: &str,
    ruta: &str,
    cabeceras: &[(String, String)],
    cuerpo: &[u8],
) -> Respuesta {
    let mut s = TcpStream::connect(("127.0.0.1", puerto)).unwrap();
    s.set_read_timeout(Some(Duration::from_secs(30))).unwrap();
    let mut p = format!("{metodo} {ruta} HTTP/1.1\r\n");
    for (k, v) in cabeceras {
        p.push_str(&format!("{k}: {v}\r\n"));
    }
    if !cuerpo.is_empty() {
        p.push_str(&format!("Content-Length: {}\r\n", cuerpo.len()));
    }
    p.push_str("\r\n");
    s.write_all(p.as_bytes()).unwrap();
    s.write_all(cuerpo).unwrap();
    let mut todo = Vec::new();
    s.read_to_end(&mut todo).unwrap();
    leer_respuesta(&todo)
}

pub fn leer_respuesta(todo: &[u8]) -> Respuesta {
    let fin = todo
        .windows(4)
        .position(|w| w == b"\r\n\r\n")
        .unwrap_or_else(|| panic!("respuesta sin cabecera: {}", String::from_utf8_lossy(todo)));
    let cabeza = std::str::from_utf8(&todo[..fin]).unwrap();
    let mut lineas = cabeza.split("\r\n");
    let estado = lineas
        .next()
        .unwrap()
        .split(' ')
        .nth(1)
        .unwrap()
        .parse()
        .unwrap();
    let cabeceras = lineas
        .map(|l| {
            let (k, v) = l.split_once(':').unwrap();
            (k.trim().to_ascii_lowercase(), v.trim().to_string())
        })
        .collect();
    Respuesta {
        estado,
        cabeceras,
        cuerpo: todo[fin + 4..].to_vec(),
    }
}

/// Valida `v` contra `contratos/ventana/<nombre>.schema.json`.
pub fn validar(nombre: &str, v: &Value) {
    let ruta = repo().join(format!("contratos/ventana/{nombre}.schema.json"));
    let esquema: Value = serde_json::from_str(&std::fs::read_to_string(&ruta).unwrap()).unwrap();
    let validador = jsonschema::validator_for(&esquema).unwrap();
    let fallos: Vec<String> = validador
        .iter_errors(v)
        .map(|e| format!("{}: {e}", e.instance_path()))
        .collect();
    assert!(
        fallos.is_empty(),
        "no cumple {nombre}.schema.json: {fallos:#?}\n{}",
        serde_json::to_string_pretty(v).unwrap()
    );
}

/// Memoria residente del proceso y su máximo, en KiB (`/proc/<pid>/status`).
/// Hilos del proceso `pid` ahora mismo.
pub fn hilos(pid: i32) -> usize {
    let estado = std::fs::read_to_string(format!("/proc/{pid}/status")).unwrap();
    estado
        .lines()
        .find_map(|l| l.strip_prefix("Threads:"))
        .unwrap()
        .trim()
        .parse()
        .unwrap()
}

pub fn memoria_kib(pid: i32) -> (u64, u64) {
    let s = std::fs::read_to_string(format!("/proc/{pid}/status")).unwrap();
    let campo = |nombre: &str| -> u64 {
        s.lines()
            .find(|l| l.starts_with(nombre))
            .and_then(|l| l.split_whitespace().nth(1))
            .and_then(|n| n.parse().ok())
            .unwrap_or_else(|| panic!("sin {nombre} en /proc/{pid}/status"))
    };
    (campo("VmRSS:"), campo("VmHWM:"))
}
