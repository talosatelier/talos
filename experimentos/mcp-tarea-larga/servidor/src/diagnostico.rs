//! B10: lo que ve el propio proceso del servidor MCP (¿dentro o fuera de un aislamiento?).
//!
//! Solo lee `/proc`, el entorno y dos enchufes de `XDG_RUNTIME_DIR`, y prueba
//! tres cosas con efectos acotados: `systemd-run --user --scope -- true` (el
//! ámbito acaba con `true`), escribir y borrar un fichero, y soltar un
//! `setsid sleep 30` que se puede buscar desde fuera por su marca en el entorno.

use std::fs;
use std::io::Read;
use std::os::unix::net::UnixStream;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use serde_json::{Map, Value, json};

/// Tope de `systemd-run`: pasado, se mata y se anota.
const TOPE_SYSTEMD_RUN: Duration = Duration::from_secs(10);
const LARGO_ORDEN_PADRE: usize = 200;
const LARGO_STDERR: usize = 500;
const NAMESPACES: [&str; 7] = ["pid", "mnt", "net", "user", "ipc", "uts", "cgroup"];
const CAMPOS_STATUS: [&str; 4] = ["Seccomp", "Seccomp_filters", "NoNewPrivs", "CapEff"];
/// Variable de entorno con la que se marca el `sleep` de la prueba de supervivencia.
pub const VARIABLE_MARCA: &str = "TALOS_DIAGNOSTICO_MARCA";

fn recortar(texto: &str, maximo: usize) -> String {
    texto.chars().take(maximo).collect()
}

fn orden_del_proceso(pid: i32) -> Value {
    match fs::read(format!("/proc/{pid}/cmdline")) {
        Ok(bytes) => {
            let texto = String::from_utf8_lossy(&bytes).replace('\0', " ");
            json!(recortar(texto.trim_end(), LARGO_ORDEN_PADRE))
        }
        Err(e) => json!({ "error": e.to_string() }),
    }
}

fn campos_de_status() -> Value {
    let mut campos = Map::new();
    let texto = match fs::read_to_string("/proc/self/status") {
        Ok(t) => t,
        Err(e) => return json!({ "error": e.to_string() }),
    };
    for nombre in CAMPOS_STATUS {
        let valor = texto.lines().find_map(|linea| {
            let (clave, resto) = linea.split_once(':')?;
            (clave == nombre).then(|| resto.trim().to_string())
        });
        campos.insert(nombre.into(), json!(valor));
    }
    Value::Object(campos)
}

fn namespaces() -> Value {
    let mut campos = Map::new();
    for ns in NAMESPACES {
        let valor = match fs::read_link(format!("/proc/self/ns/{ns}")) {
            Ok(destino) => json!(destino.display().to_string()),
            Err(e) => json!({ "error": e.to_string() }),
        };
        campos.insert(ns.into(), valor);
    }
    Value::Object(campos)
}

fn leer_texto(ruta: &str) -> Value {
    match fs::read_to_string(ruta) {
        Ok(t) => json!(t),
        Err(e) => json!({ "error": e.to_string() }),
    }
}

/// Existe, `access(R|W)` y si se puede conectar: un filtro seccomp sin `AF_UNIX` lo deja en el tercero.
fn enchufe(ruta: &Path) -> Value {
    let existe = fs::symlink_metadata(ruta).is_ok();
    let accesible = std::ffi::CString::new(ruta.as_os_str().as_encoded_bytes())
        // SAFETY: access(2) solo lee la cadena terminada en NUL que vive en `c` durante la llamada.
        .map(|c| unsafe { libc::access(c.as_ptr(), libc::R_OK | libc::W_OK) } == 0)
        .unwrap_or(false);
    let conecta = match UnixStream::connect(ruta) {
        Ok(_) => json!(true),
        Err(e) => json!({ "error": e.to_string() }),
    };
    json!({ "ruta": ruta.display().to_string(), "existe": existe, "accesible": accesible, "conecta": conecta })
}

fn bus_de_usuario() -> Value {
    let xdg = std::env::var_os("XDG_RUNTIME_DIR").map(PathBuf::from);
    let (bus, privado) = match &xdg {
        Some(dir) => (
            enchufe(&dir.join("bus")),
            enchufe(&dir.join("systemd").join("private")),
        ),
        None => (Value::Null, Value::Null),
    };
    json!({
        "XDG_RUNTIME_DIR": xdg.map(|d| d.display().to_string()),
        "DBUS_SESSION_BUS_ADDRESS": std::env::var("DBUS_SESSION_BUS_ADDRESS").ok(),
        "bus": bus,
        "systemd_private": privado,
    })
}

fn systemd_run() -> Value {
    let desde = Instant::now();
    let hijo = Command::new("systemd-run")
        .args(["--user", "--scope", "--quiet", "--", "true"])
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::piped())
        .spawn();
    let mut hijo = match hijo {
        Ok(h) => h,
        Err(e) => return json!({ "lanzado": false, "error": e.to_string() }),
    };
    let mut stderr = hijo.stderr.take();
    let lector = std::thread::spawn(move || {
        let mut texto = String::new();
        if let Some(s) = stderr.as_mut() {
            let _ = s.read_to_string(&mut texto);
        }
        texto
    });
    let mut tope_superado = false;
    let salida = loop {
        match hijo.try_wait() {
            Ok(Some(s)) => break Ok(s),
            Ok(None) if desde.elapsed() >= TOPE_SYSTEMD_RUN => {
                tope_superado = true;
                let _ = hijo.kill();
                break hijo.wait();
            }
            Ok(None) => std::thread::sleep(Duration::from_millis(10)),
            Err(e) => break Err(e),
        }
    };
    let ms = desde.elapsed().as_millis() as u64;
    let stderr = lector.join().unwrap_or_default();
    use std::os::unix::process::ExitStatusExt;
    match salida {
        Ok(s) => json!({
            "lanzado": true,
            "codigo": s.code(),
            "senal": s.signal(),
            "stderr": recortar(stderr.trim(), LARGO_STDERR),
            "ms": ms,
            "tope_superado": tope_superado,
        }),
        Err(e) => {
            json!({ "lanzado": true, "error": e.to_string(), "ms": ms, "tope_superado": tope_superado })
        }
    }
}

fn prueba_de_escritura(carpeta: &Path) -> Value {
    let ruta = carpeta.join(format!(".diagnostico-{}.tmp", std::process::id()));
    let escrito = fs::create_dir_all(carpeta).and_then(|()| fs::write(&ruta, b"diagnostico\n"));
    let borrado = fs::remove_file(&ruta);
    match escrito {
        Ok(()) => json!({ "ruta": carpeta.display().to_string(), "escribe": true,
                          "borra": borrado.is_ok() }),
        Err(e) => {
            json!({ "ruta": carpeta.display().to_string(), "escribe": false, "error": e.to_string() })
        }
    }
}

/// `setsid sleep 30` sin esperarlo. Un hilo lo recoge si acaba antes que el servidor (sin zombi).
fn soltar_sleep() -> Value {
    let nanos = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(0);
    let marca = format!("{}-{nanos}", std::process::id());
    let hijo = Command::new("setsid")
        .args(["sleep", "30"])
        .env(VARIABLE_MARCA, &marca)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn();
    match hijo {
        Ok(mut h) => {
            let pid = h.id();
            std::thread::spawn(move || {
                let _ = h.wait();
            });
            json!({ "pid": pid, "marca": marca, "variable": VARIABLE_MARCA })
        }
        Err(e) => json!({ "pid": null, "marca": marca, "error": e.to_string() }),
    }
}

/// El informe completo. Bloquea hasta 10 s por `systemd-run`.
pub fn diagnostico(estado: Option<&Path>) -> Value {
    // SAFETY: getppid(2) no recibe argumentos ni puede fallar.
    let ppid = unsafe { libc::getppid() };
    json!({
        "pid": std::process::id(),
        "ppid": ppid,
        "orden_del_padre": orden_del_proceso(ppid),
        "status": campos_de_status(),
        "ns": namespaces(),
        "cgroup": leer_texto("/proc/self/cgroup"),
        "bus_de_usuario": bus_de_usuario(),
        "systemd_run": systemd_run(),
        "escritura": {
            "estado": estado.map(prueba_de_escritura),
            "tmp": prueba_de_escritura(Path::new("/tmp")),
        },
        "superviviente": soltar_sleep(),
    })
}
