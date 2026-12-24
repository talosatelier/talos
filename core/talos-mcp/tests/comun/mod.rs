//! Banco de pruebas del adaptador MCP: carpeta de estado propia, ejecutores con la operación falsa, las
//! declaraciones de prueba (`TALOS_EXTRA_COMMANDS`) y un cliente MCP mínimo por stdio.
//!
//! El cliente habla JSON-RPC, un mensaje por línea, con el saludo que usa Claude Code 2.1.332 (protocolo
//! `2026-07-28`: `server/discover` y `_meta` en cada petición; medido en `experiments/mcp-tarea-larga/`). A
//! propósito no usa `rmcp`: el cliente no comparte biblioteca con lo que prueba.

#![allow(dead_code)]

use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, ExitStatus, Stdio};
use std::sync::atomic::{AtomicU32, Ordering};
use std::sync::mpsc::{channel, Receiver, RecvTimeoutError};
use std::time::{Duration, Instant};

use serde_json::{json, Value};

mod corto;
#[allow(unused_imports)] // cotejo.rs no mira el corto
pub use corto::comprobar_corto;

static SECUENCIA: AtomicU32 = AtomicU32::new(0);

pub const ESPERA_LARGA: Duration = Duration::from_secs(60);
pub const PLAZO: Duration = Duration::from_secs(20);
pub const VERSION_PROTOCOLO: &str = "2026-07-28";

pub fn raiz_repo() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..")
}

pub fn bin_mcp() -> PathBuf {
    PathBuf::from(env!("CARGO_BIN_EXE_talos-mcp"))
}

/// El binario `talos` junto a `talos-mcp`. `cargo test` en `core/` (lo que corre `scripts/check.sh`) compila los
/// dos antes de correr ninguna prueba; con `cargo test -p talos-mcp` solo, hay que compilar `talos` antes.
pub fn bin_talos() -> PathBuf {
    let t = bin_mcp().with_file_name("talos");
    assert!(
        t.is_file(),
        "falta {}: corre «cargo build» (o «cargo test» en core/, que compila los dos) antes de estas pruebas",
        t.display()
    );
    t
}

pub fn operacion_falsa() -> PathBuf {
    raiz_repo().join("core/pruebas/operacion_falsa.py")
}

pub fn ordenes_de_prueba() -> PathBuf {
    raiz_repo().join("core/pruebas/commands")
}

pub fn ejecutores(turnos: u32, memoria_max_mb: u64, tiempo_max_s: u64) -> Value {
    json!({
        "format": "talos-executors/1",
        "slots": turnos,
        "commands": {
            "operacion_falsa": {
                "version": "0.1.0",
                "argv": ["python3", operacion_falsa()],
                "max_memory_mb": memoria_max_mb,
                "max_time_s": tiempo_max_s
            }
        }
    })
}

/// Deja `contenido` como ejecutable (0755) en `ruta` sin que este proceso tenga nunca abierto un descriptor de
/// escritura de ese fichero: lo escribe un proceso hijo (`sh -c 'cat > …'`). Si lo escribiera este proceso, otro hilo
/// de las pruebas que hiciera `fork` a la vez heredaría ese descriptor hasta su `execve`, y ejecutar el fichero en ese
/// rato daría ETXTBSY («Text file busy»). Para un binario que solo tiene que estar en otra ruta, mejor un enlace duro.
pub fn escribir_ejecutable(ruta: &Path, contenido: &str) {
    let mut hijo = Command::new("sh")
        .args(["-c", "cat > \"$1\" && chmod 755 \"$1\"", "sh"])
        .arg(ruta)
        .stdin(Stdio::piped())
        .spawn()
        .expect("no arranca sh");
    hijo.stdin
        .take()
        .unwrap()
        .write_all(contenido.as_bytes())
        .unwrap();
    assert!(
        hijo.wait().unwrap().success(),
        "no se pudo escribir {}",
        ruta.display()
    );
}

/// Un umbral de tiempo de «tiene que ser rápido», multiplicado por `TALOS_TESTS_TIME_FACTOR` (un número ≥ 1; sin la
/// variable, 1). El CI la pone a 5: un corredor compartido va varias veces más lento que un portátil. Un valor que no
/// sea un número ≥ 1 hace fallar la prueba, no se ignora. No vale para topes de espera de un bucle ni para los plazos
/// que son contrato (D-025).
pub fn umbral(d: Duration) -> Duration {
    match std::env::var("TALOS_TESTS_TIME_FACTOR") {
        Err(std::env::VarError::NotPresent) => d,
        Ok(v) => match v.trim().parse::<f64>() {
            Ok(f) if f.is_finite() && f >= 1.0 => d.mul_f64(f),
            _ => panic!(
                "TALOS_TESTS_TIME_FACTOR={v:?} no vale: tiene que ser un número ≥ 1 (sin la variable, 1)"
            ),
        },
        Err(e) => panic!("TALOS_TESTS_TIME_FACTOR no se puede leer: {e}"),
    }
}

pub fn leer_json(ruta: &Path) -> Value {
    let texto = std::fs::read_to_string(ruta)
        .unwrap_or_else(|e| panic!("no se lee {}: {e}", ruta.display()));
    serde_json::from_str(&texto)
        .unwrap_or_else(|e| panic!("{} no es JSON ({e}): {texto}", ruta.display()))
}

/// Valida `valor` contra un esquema del repo (ruta relativa a la raíz), leído del disco en cada llamada.
pub fn validar_con(esquema: &str, valor: &Value) {
    let texto = std::fs::read_to_string(raiz_repo().join(esquema)).unwrap();
    let esquema_json: Value = serde_json::from_str(&texto).unwrap();
    let validador = jsonschema::validator_for(&esquema_json).unwrap();
    let fallos: Vec<String> = validador
        .iter_errors(valor)
        .map(|e| format!("{}: {e}", e.instance_path()))
        .collect();
    assert!(
        fallos.is_empty(),
        "no cumple {esquema}: {fallos:?}\n{valor:#}"
    );
}

/// Todo lo que sale de TALOS cumple su contrato: recibo, estado (y su `what_would_work`, el de codes.json) o
/// explicación.
pub fn validar_salida(v: &Value) {
    match v["format"].as_str() {
        Some("talos-receipt/1") => validar_con("contracts/receipt.schema.json", v),
        Some("talos-status/1") => {
            validar_con("contracts/core/status.schema.json", v);
            if v["status"] == "error" {
                let lista = leer_json(&raiz_repo().join("contracts/core/codes.json"));
                let c = lista["codes"]
                    .as_array()
                    .unwrap()
                    .iter()
                    .find(|c| c["code"] == v["code"] && c["verdict"] == "error")
                    .unwrap_or_else(|| panic!("código de error fuera de codes.json: {v}"));
                assert_eq!(v["what_would_work"], c["what_would_work"], "{v}");
            }
        }
        Some("talos-short-receipt/1") => validar_con("contracts/core/short-receipt.schema.json", v),
        Some("talos-receipt-detail/1") => {
            validar_con("contracts/core/receipt-detail.schema.json", v)
        }
        Some("talos-explanation/2") => validar_con("contracts/core/explanation.schema.json", v),
        _ => panic!("salida sin formato conocido: {v}"),
    }
}

pub struct Banco {
    pub dir: PathBuf,
    pub estado: PathBuf,
    pub ejecutores: PathBuf,
    pub env_extra: Vec<(String, String)>,
    /// `--root` de `talos-mcp` (D-029); de serie, `base/`. Vacía = sin `--root` (la raíz es la carpeta actual).
    pub raices: Vec<PathBuf>,
}

impl Banco {
    pub fn nuevo(nombre: &str) -> Banco {
        Banco::con(nombre, ejecutores(2, 200, 120))
    }

    pub fn con(nombre: &str, ejecutores: Value) -> Banco {
        Banco::en(
            &PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join("pruebas-mcp"),
            nombre,
            ejecutores,
        )
    }

    /// Como `con`, con la carpeta del banco dentro de `padre` (p. ej. una temporal fuera del repo).
    pub fn en(padre: &Path, nombre: &str, ejecutores: Value) -> Banco {
        let n = SECUENCIA.fetch_add(1, Ordering::Relaxed);
        let dir = padre.join(format!("{nombre}-{}-{n}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(dir.join("base")).unwrap();
        let banco = Banco {
            estado: dir.join("state"),
            ejecutores: dir.join("executors.json"),
            raices: vec![dir.join("base")],
            dir,
            env_extra: vec![(
                "TALOS_EXTRA_COMMANDS".into(),
                ordenes_de_prueba().to_string_lossy().into_owned(),
            )],
        };
        banco.poner_ejecutores(&ejecutores);
        banco
    }

    /// Carpeta base de las llamadas (absoluta), con una probeta buena dentro.
    pub fn base(&self) -> PathBuf {
        let b = self.dir.join("base");
        std::fs::write(b.join("probeta.stl"), b"solid probeta\nendsolid\n").unwrap();
        b
    }

    pub fn poner_ejecutores(&self, v: &Value) {
        validar_con("contracts/core/executors.schema.json", v);
        std::fs::write(&self.ejecutores, serde_json::to_vec_pretty(v).unwrap()).unwrap();
    }

    pub fn entorno(&self, c: &mut Command) {
        c.env("TALOS_STATE", &self.estado)
            .env("TALOS_EXECUTORS", &self.ejecutores)
            .env_remove("TALOS_EXTRA_COMMANDS");
        for (k, v) in &self.env_extra {
            c.env(k, v);
        }
    }

    pub fn orden_mcp(&self) -> Command {
        let mut c = Command::new(bin_mcp());
        self.entorno(&mut c);
        for r in &self.raices {
            c.arg("--root").arg(r);
        }
        c.current_dir(&self.dir);
        c
    }

    /// Arranca `talos-mcp` y hace el saludo.
    pub fn servidor(&self) -> ClienteMcp {
        ClienteMcp::arrancar(
            self.orden_mcp(),
            &self.dir.join(format!(
                "mcp-{}.stderr",
                SECUENCIA.fetch_add(1, Ordering::Relaxed)
            )),
        )
    }

    /// Arranca `talos-mcp` esperando que no arranque: (código de salida, el error JSON de stderr).
    pub fn servidor_que_no_arranca(&self) -> (i32, Value) {
        que_no_arranca(self.orden_mcp())
    }

    /// La orden de terminal `talos` con el mismo entorno, desde `cwd`.
    pub fn orden_talos(&self, args: &[&str], cwd: &Path) -> Command {
        let mut c = Command::new(bin_talos());
        self.entorno(&mut c);
        c.args(args).current_dir(cwd).stdin(Stdio::null());
        c
    }

    /// `talos …`: (código de salida, JSON de stdout, ya validado).
    pub fn talos(&self, args: &[&str], cwd: &Path) -> (i32, Value) {
        let out = self
            .orden_talos(args, cwd)
            .output()
            .expect("no arranca talos");
        let v: Value = serde_json::from_slice(&out.stdout).unwrap_or_else(|e| {
            panic!(
                "talos {args:?} no sacó JSON ({e}): {:?} / {}",
                String::from_utf8_lossy(&out.stdout),
                String::from_utf8_lossy(&out.stderr)
            )
        });
        validar_salida(&v);
        (out.status.code().expect("talos murió por una señal"), v)
    }

    pub fn carpeta_trabajo(&self, id: &str) -> PathBuf {
        self.estado.join("jobs").join(id)
    }

    pub fn trabajos(&self) -> usize {
        std::fs::read_dir(self.estado.join("jobs"))
            .map(|d| d.count())
            .unwrap_or(0)
    }
}

/// Corre una orden de `talos-mcp` esperando que no arranque: (código de salida, el error JSON de stderr, validado).
pub fn que_no_arranca(mut c: Command) -> (i32, Value) {
    let out = c
        .stdin(Stdio::null())
        .output()
        .expect("no arranca talos-mcp");
    assert!(
        out.stdout.is_empty(),
        "sacó algo por stdout: {:?}",
        String::from_utf8_lossy(&out.stdout)
    );
    let stderr = String::from_utf8_lossy(&out.stderr);
    // La primera línea JSON: antes puede haber avisos del cargador (p. ej. un LD_PRELOAD que no se carga).
    let linea = stderr
        .lines()
        .find(|l| l.starts_with('{'))
        .unwrap_or_default();
    let v: Value = serde_json::from_str(linea)
        .unwrap_or_else(|e| panic!("stderr no empieza por un JSON ({e}): {stderr}"));
    validar_salida(&v);
    (out.status.code().expect("murió por una señal"), v)
}

impl Drop for Banco {
    /// Si una prueba falla a medias, que no queden trabajadores vivos: se mata el ámbito de cada trabajo.
    fn drop(&mut self) {
        matar_ambitos(&self.estado);
        if !std::thread::panicking() {
            let _ = std::fs::remove_dir_all(&self.dir);
        }
    }
}

pub fn matar_ambitos(estado: &Path) {
    if let Ok(trabajos) = std::fs::read_dir(estado.join("jobs")) {
        for t in trabajos.flatten() {
            if let Ok(bytes) = std::fs::read(t.path().join("status.json")) {
                if let Ok(v) = serde_json::from_slice::<Value>(&bytes) {
                    if let Some(g) = v["group"].as_str() {
                        let _ = std::fs::write(Path::new(g).join("cgroup.kill"), "1");
                    }
                }
            }
        }
    }
}

/// Lo que devolvió una herramienta.
#[derive(Debug, Clone)]
pub struct Resultado {
    pub es_error: bool,
    /// `structuredContent`, ya validado contra su contrato.
    pub json: Value,
    pub texto: String,
    pub duracion: Duration,
}

impl Resultado {
    /// El recibo, en corto (lo que se contesta) o entero (`estado` con «todo»).
    pub fn es_recibo(&self) -> bool {
        ["talos-short-receipt/1", "talos-receipt/1"]
            .iter()
            .any(|f| self.json["format"] == *f)
    }

    pub fn en_curso(&self) -> bool {
        self.json["format"] == "talos-status/1" && self.json["status"] != "error"
    }
}

pub struct ClienteMcp {
    hijo: Child,
    entrada: Option<ChildStdin>,
    recibidos: Receiver<Value>,
    siguiente: u64,
    pub pid: i32,
    pub stderr: PathBuf,
}

fn meta() -> Value {
    json!({
        "io.modelcontextprotocol/protocolVersion": VERSION_PROTOCOLO,
        "io.modelcontextprotocol/clientCapabilities": {},
        "io.modelcontextprotocol/clientInfo": { "name": "pruebas-talos", "version": "0.1.0" },
    })
}

impl ClienteMcp {
    pub fn arrancar(mut c: Command, stderr: &Path) -> ClienteMcp {
        let mut hijo = c
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(std::fs::File::create(stderr).unwrap())
            .spawn()
            .expect("no arranca talos-mcp");
        let salida = hijo.stdout.take().unwrap();
        let (tx, rx) = channel();
        std::thread::spawn(move || {
            for linea in BufReader::new(salida).lines() {
                let Ok(linea) = linea else { break };
                let v: Value = serde_json::from_str(&linea)
                    .unwrap_or_else(|e| json!({ "_no_es_json": linea, "_error": e.to_string() }));
                if tx.send(v).is_err() {
                    break;
                }
            }
        });
        let pid = hijo.id() as i32;
        let mut cliente = ClienteMcp {
            entrada: hijo.stdin.take(),
            hijo,
            recibidos: rx,
            siguiente: 0,
            pid,
            stderr: stderr.to_path_buf(),
        };
        let r = cliente.pedir("server/discover", json!({}), PLAZO);
        assert!(r.get("result").is_some(), "el saludo falló: {r}");
        cliente
    }

    /// Manda una petición (con `_meta`) y devuelve la respuesta JSON-RPC entera.
    pub fn pedir(&mut self, metodo: &str, mut params: Value, plazo: Duration) -> Value {
        self.siguiente += 1;
        let id = self.siguiente;
        params["_meta"] = meta();
        let mensaje = json!({ "jsonrpc": "2.0", "id": id, "method": metodo, "params": params });
        let entrada = self.entrada.as_mut().expect("la entrada ya se cerró");
        writeln!(entrada, "{mensaje}").expect("no se pudo escribir al servidor");
        entrada.flush().unwrap();
        let fin = Instant::now() + plazo;
        loop {
            let queda = fin.saturating_duration_since(Instant::now());
            match self.recibidos.recv_timeout(queda) {
                Ok(v) if v.get("_no_es_json").is_some() => {
                    panic!("el servidor sacó algo que no es JSON: {v}")
                }
                Ok(v) if v["id"] == id && v.get("method").is_none() => return v,
                Ok(_) => {}
                Err(RecvTimeoutError::Timeout) => {
                    panic!(
                        "sin respuesta a {metodo} en {plazo:?}; stderr: {}",
                        self.leer_stderr()
                    )
                }
                Err(RecvTimeoutError::Disconnected) => {
                    panic!(
                        "el servidor cerró stdout sin responder a {metodo}; stderr: {}",
                        self.leer_stderr()
                    )
                }
            }
        }
    }

    pub fn leer_stderr(&self) -> String {
        std::fs::read_to_string(&self.stderr).unwrap_or_default()
    }

    pub fn herramientas(&mut self) -> Vec<Value> {
        let r = self.pedir("tools/list", json!({}), PLAZO);
        r["result"]["tools"]
            .as_array()
            .unwrap_or_else(|| panic!("tools/list sin herramientas: {r}"))
            .clone()
    }

    /// `tools/call` que tiene que dar un resultado (no un error de protocolo); lo valida.
    pub fn llamar(&mut self, nombre: &str, args: Value, plazo: Duration) -> Resultado {
        let inicio = Instant::now();
        let r = self.pedir(
            "tools/call",
            json!({ "name": nombre, "arguments": args }),
            plazo,
        );
        let duracion = inicio.elapsed();
        let res = r
            .get("result")
            .unwrap_or_else(|| panic!("{nombre}: error de protocolo en vez de resultado: {r}"));
        let json = res["structuredContent"].clone();
        validar_salida(&json);
        let texto = res["content"][0]["text"]
            .as_str()
            .unwrap_or_default()
            .to_string();
        assert!(!texto.is_empty(), "sin texto: {res}");
        let es_error = res["isError"] == true;
        // El texto sale del JSON (D-012) y un recibo nunca es un error MCP.
        if json["format"] == "talos-receipt/1" || json["format"] == "talos-short-receipt/1" {
            assert!(!es_error, "un recibo no es un error MCP: {res}");
            assert_eq!(texto, json["message"].as_str().unwrap());
        } else if json["status"] == "error" {
            assert!(es_error, "un error sin trabajo es isError: {res}");
            assert!(
                texto.starts_with(json["message"].as_str().unwrap()),
                "{res}"
            );
        } else if json["format"] == "talos-status/1" {
            assert!(!es_error, "{res}");
            let id = json["job_id"].as_str().unwrap();
            assert!(texto.contains(id) && texto.contains("status"), "{texto}");
        }
        Resultado {
            es_error,
            json,
            texto,
            duracion,
        }
    }

    /// Llama a la orden y sigue con `estado` hasta el recibo (o un error).
    pub fn llamar_hasta_recibo(
        &mut self,
        nombre: &str,
        args: Value,
        maximo: Duration,
    ) -> Resultado {
        let inicio = Instant::now();
        let mut r = self.llamar(nombre, args, Duration::from_secs(40));
        while r.en_curso() {
            assert!(
                inicio.elapsed() < maximo,
                "sin recibo en {maximo:?}: {}",
                r.json
            );
            let id = r.json["job_id"].as_str().unwrap().to_string();
            r = self.llamar(
                "status",
                json!({ "job_id": id, "wait_s": 25 }),
                Duration::from_secs(40),
            );
        }
        r
    }

    /// El recibo entero de un trabajo acabado, por MCP: `estado` con `detalle: "all"`.
    pub fn recibo_entero(&mut self, id: &str) -> Value {
        let r = self.llamar("status", json!({ "job_id": id, "detail": "all" }), PLAZO);
        assert_eq!(r.json["format"], "talos-receipt/1", "{}", r.json);
        r.json
    }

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
            std::thread::sleep(Duration::from_millis(20));
        }
        None
    }

    /// Hijos del servidor que son zombis (nadie los recogió).
    pub fn zombis(&self) -> Vec<i32> {
        let mut z = vec![];
        for e in std::fs::read_dir("/proc").unwrap().flatten() {
            let Ok(pid) = e.file_name().to_string_lossy().parse::<i32>() else {
                continue;
            };
            let Ok(stat) = std::fs::read_to_string(format!("/proc/{pid}/stat")) else {
                continue;
            };
            let tras: Vec<&str> = stat[stat.rfind(')').unwrap() + 1..]
                .split_whitespace()
                .collect();
            if tras.first() == Some(&"Z") && tras.get(1) == Some(&self.pid.to_string().as_str()) {
                z.push(pid);
            }
        }
        z
    }
}

impl Drop for ClienteMcp {
    fn drop(&mut self) {
        let _ = self.hijo.kill();
        let _ = self.hijo.wait();
    }
}
