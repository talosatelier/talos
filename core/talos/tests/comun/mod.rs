//! Banco de pruebas: carpeta de estado propia, fichero de ejecutores con la operación falsa y el binario `talos`
//! ensamblado. Nada toca `~/.local/state`.

#![allow(dead_code)]

use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::atomic::{AtomicU32, Ordering};
use std::time::{Duration, Instant};

use serde_json::{json, Value};

static SECUENCIA: AtomicU32 = AtomicU32::new(0);

pub const ESPERA_LARGA: Duration = Duration::from_secs(60);

pub fn raiz_repo() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..")
}

pub fn operacion_falsa() -> PathBuf {
    raiz_repo().join("core/pruebas/operacion_falsa.py")
}

/// Carpeta de declaraciones de prueba (`TALOS_EXTRA_COMMANDS`): la de `operacion_falsa`.
pub fn ordenes_de_prueba() -> PathBuf {
    raiz_repo().join("core/pruebas/commands")
}

/// Un error sin trabajo lleva el `what_would_work` de su código en `contracts/core/codes.json`.
pub fn comprobar_que_si_funcionaria(error: &Value) {
    let lista = leer_json(&raiz_repo().join("contracts/core/codes.json"));
    let entrada = lista["codes"]
        .as_array()
        .unwrap()
        .iter()
        .find(|c| c["code"] == error["code"] && c["verdict"] == "error")
        .unwrap_or_else(|| panic!("error code that is not in codes.json: {error}"));
    assert_eq!(
        error["what_would_work"], entrada["what_would_work"],
        "what_would_work of {} is not the one in codes.json",
        error["code"]
    );
}

pub struct Salida {
    pub codigo: i32,
    pub json: Value,
    pub stderr: String,
    pub duracion: Duration,
}

pub struct Banco {
    pub dir: PathBuf,
    pub estado: PathBuf,
    pub ejecutores: PathBuf,
    pub env_extra: Vec<(String, String)>,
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

impl Banco {
    pub fn nuevo(nombre: &str) -> Banco {
        Banco::con(nombre, ejecutores(2, 200, 120))
    }

    pub fn con(nombre: &str, ejecutores: Value) -> Banco {
        let n = SECUENCIA.fetch_add(1, Ordering::Relaxed);
        let dir = PathBuf::from(env!("CARGO_TARGET_TMPDIR"))
            .join("pruebas")
            .join(format!("{nombre}-{}-{n}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let banco = Banco {
            estado: dir.join("state"),
            ejecutores: dir.join("executors.json"),
            dir,
            env_extra: vec![],
        };
        banco.poner_ejecutores(&ejecutores);
        banco
    }

    /// Pone un fichero de ejecutores bueno (cumple `contracts/core/executors.schema.json`); los malos se
    /// escriben a mano.
    pub fn poner_ejecutores(&self, v: &Value) {
        validar_con("contracts/core/executors.schema.json", v);
        std::fs::write(&self.ejecutores, serde_json::to_vec_pretty(v).unwrap()).unwrap();
    }

    /// Escribe una petición de la operación falsa (cumple `contracts/core/request.schema.json`) y devuelve su ruta.
    pub fn peticion(&self, parametros: Value) -> PathBuf {
        let p = json!({ "format": "talos-request/1", "command": "operacion_falsa", "parameters": parametros });
        validar_con("contracts/core/request.schema.json", &p);
        self.peticion_texto(&p.to_string())
    }

    pub fn peticion_texto(&self, texto: &str) -> PathBuf {
        self.peticion_bytes(texto.as_bytes())
    }

    pub fn peticion_bytes(&self, bytes: &[u8]) -> PathBuf {
        let n = SECUENCIA.fetch_add(1, Ordering::Relaxed);
        let ruta = self.dir.join(format!("peticion-{n}.json"));
        std::fs::write(&ruta, bytes).unwrap();
        ruta
    }

    pub fn orden(&self, args: &[&str]) -> Command {
        let mut c = Command::new(env!("CARGO_BIN_EXE_talos"));
        c.args(args)
            .env("TALOS_STATE", &self.estado)
            .env("TALOS_EXECUTORS", &self.ejecutores)
            .current_dir(&self.dir)
            .stdin(Stdio::null());
        for (k, v) in &self.env_extra {
            c.env(k, v);
        }
        c
    }

    pub fn talos(&self, args: &[&str]) -> Salida {
        let inicio = Instant::now();
        let out = self
            .orden(args)
            .output()
            .expect("the talos binary does not start");
        salida_de(args, out, inicio.elapsed())
    }

    /// Como [`Banco::talos`], pero si la orden no acaba en `maximo` la mata y la prueba falla (no se cuelga).
    pub fn talos_con_limite(&self, args: &[&str], maximo: Duration) -> Salida {
        salida_con_limite(self.orden(args), maximo)
    }
}

pub fn salida_con_limite(mut c: Command, maximo: Duration) -> Salida {
    let inicio = Instant::now();
    let mut hijo = c
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .expect("the talos binary does not start");
    while hijo.try_wait().unwrap().is_none() {
        if inicio.elapsed() > maximo {
            let _ = hijo.kill();
            let _ = hijo.wait();
            panic!("the command did not finish in {maximo:?}: it hung");
        }
        std::thread::sleep(Duration::from_millis(10));
    }
    let out = hijo.wait_with_output().unwrap();
    salida_de(&[], out, inicio.elapsed())
}

fn salida_de(args: &[&str], out: std::process::Output, duracion: Duration) -> Salida {
    {
        let stderr = String::from_utf8_lossy(&out.stderr).into_owned();
        assert!(
            !stderr.contains("panicked"),
            "talos {args:?} panicked: {stderr}"
        );
        let json: Value = serde_json::from_slice(&out.stdout).unwrap_or_else(|e| {
            panic!(
                "talos {args:?} did not print a JSON to stdout ({e}): {:?} / {stderr}",
                String::from_utf8_lossy(&out.stdout)
            )
        });
        let codigo = out.status.code().expect("talos was killed by a signal");
        // Todo lo que imprime el binario cumple su contrato (contracts/core/).
        if json["format"] == "talos-status/1" {
            validar_con("contracts/core/status.schema.json", &json);
            if json["status"] == "error" {
                comprobar_que_si_funcionaria(&json);
            }
        } else if json["format"] == "talos-receipt/1" {
            validar_recibo(&json);
        } else if json["format"] == "talos-explanation/2" {
            validar_con("contracts/core/explanation.schema.json", &json);
        } else if json["format"] == "talos-stages/1" {
            validar_con("contracts/core/stages.schema.json", &json);
        } else {
            panic!("talos {args:?} printed a JSON without a known format: {json}");
        }
        Salida {
            codigo,
            json,
            stderr,
            duracion,
        }
    }
}

impl Banco {
    /// `talos submit` con unos parámetros de la operación falsa. Devuelve el id y la salida.
    pub fn lanzar(&self, parametros: Value) -> (String, Salida) {
        let p = self.peticion(parametros);
        let s = self.talos(&["submit", p.to_str().unwrap()]);
        let id = s.json["job_id"]
            .as_str()
            .unwrap_or_else(|| panic!("submit without an id: {}", s.json))
            .to_string();
        (id, s)
    }

    /// Pregunta con `estado --wait` hasta que hay recibo; lo valida contra el esquema del repo.
    pub fn esperar_recibo(&self, id: &str, maximo: Duration) -> Salida {
        let inicio = Instant::now();
        loop {
            let s = self.talos(&["status", id, "--wait", "5"]);
            if s.json["format"] == "talos-receipt/1" {
                validar_recibo(&s.json);
                assert_eq!(s.json["job_id"], id);
                // Lo que leyó el trabajador cumple talos-job/1 (si la prueba no lo dañó a propósito).
                if let Ok(t) = std::fs::read(self.carpeta_trabajo(id).join("request.json")) {
                    if let Ok(v) = serde_json::from_slice::<Value>(&t) {
                        validar_con("contracts/core/job.schema.json", &v);
                    }
                }
                return s;
            }
            assert_eq!(
                s.codigo, 75,
                "status without a receipt must exit with 75: {}",
                s.json
            );
            assert!(
                inicio.elapsed() < maximo,
                "job {id} did not finish in {maximo:?}: {}",
                s.json
            );
        }
    }

    pub fn carpeta_trabajo(&self, id: &str) -> PathBuf {
        self.estado.join("jobs").join(id)
    }

    pub fn estado_interno(&self, id: &str) -> Value {
        let bytes = std::fs::read(self.carpeta_trabajo(id).join("status.json")).unwrap();
        serde_json::from_slice(&bytes).unwrap()
    }

    /// Espera a que `status.json` cumpla una condición.
    pub fn esperar_estado(
        &self,
        id: &str,
        maximo: Duration,
        cond: impl Fn(&Value) -> bool,
    ) -> Value {
        let inicio = Instant::now();
        loop {
            if let Ok(bytes) = std::fs::read(self.carpeta_trabajo(id).join("status.json")) {
                if let Ok(v) = serde_json::from_slice::<Value>(&bytes) {
                    if cond(&v) {
                        return v;
                    }
                }
            }
            assert!(
                inicio.elapsed() < maximo,
                "status.json of {id} did not reach the condition in {maximo:?}"
            );
            std::thread::sleep(Duration::from_millis(20));
        }
    }

    pub fn registro(&self, id: &str) -> String {
        std::fs::read_to_string(self.carpeta_trabajo(id).join("log.txt")).unwrap_or_default()
    }
}

impl Drop for Banco {
    /// Si una prueba falla a medias, que no queden trabajadores vivos: se mata el ámbito de cada trabajo.
    fn drop(&mut self) {
        if let Ok(trabajos) = std::fs::read_dir(self.estado.join("jobs")) {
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
        if !std::thread::panicking() {
            let _ = std::fs::remove_dir_all(&self.dir);
        }
    }
}

/// Valida un recibo contra `contracts/receipt.schema.json` del repo, leído del disco en cada llamada.
pub fn validar_recibo(recibo: &Value) {
    validar_con("contracts/receipt.schema.json", recibo);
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

/// Espera a que el supervisor del trabajo haya salido (nadie tiene ya `close.lock`): después ya no escribe nada.
pub fn esperar_cierre(b: &Banco, id: &str) {
    let e = b.estado_interno(id);
    if let Some(pid) = e["supervisor_pid"].as_i64() {
        assert!(
            esperar_muerte(pid as i32, Duration::from_secs(10)),
            "supervisor {pid} did not exit"
        );
    }
}

/// `true` si el proceso ya no existe o es un zombi a la espera de que lo recojan.
pub fn muerto(pid: i32) -> bool {
    match std::fs::read_to_string(format!("/proc/{pid}/stat")) {
        Err(_) => true,
        Ok(t) => {
            let tras = &t[t.rfind(')').unwrap() + 1..];
            matches!(tras.split_whitespace().next(), Some("Z") | Some("X"))
        }
    }
}

pub fn esperar_muerte(pid: i32, maximo: Duration) -> bool {
    let inicio = Instant::now();
    while inicio.elapsed() < maximo {
        if muerto(pid) {
            return true;
        }
        std::thread::sleep(Duration::from_millis(20));
    }
    muerto(pid)
}

pub fn esperar_fichero(ruta: &Path, maximo: Duration) -> String {
    let inicio = Instant::now();
    loop {
        if let Ok(t) = std::fs::read_to_string(ruta) {
            if !t.trim().is_empty() {
                return t;
            }
        }
        assert!(
            inicio.elapsed() < maximo,
            "{} did not appear in {maximo:?}",
            ruta.display()
        );
        std::thread::sleep(Duration::from_millis(20));
    }
}

pub fn matar(pid: i32, senal: i32) {
    // SAFETY: `kill` no toca memoria.
    let r = unsafe { libc::kill(pid, senal) };
    assert_eq!(r, 0, "signal {senal} could not be sent to {pid}");
}

const ESPACIO_PROPIO: [&str; 3] = ["-m", "--map-current-user", "--keep-caps"];

/// Por qué el sistema no deja crear el espacio de nombres de `en_disco_pequeno`, o `None` si deja. Solo cuenta la negativa
/// del núcleo: que falte `unshare`, o cualquier otro fallo suyo, no es «no deja» y la prueba falla con él.
fn no_deja_espacio_propio() -> Option<String> {
    let o = Command::new("unshare")
        .args(ESPACIO_PROPIO)
        .arg("true")
        .env("LC_ALL", "C")
        .stdin(Stdio::null())
        .output()
        .ok()?;
    let dicho = String::from_utf8_lossy(&o.stderr).trim().to_string();
    // EPERM y EACCES (AppArmor, seccomp o `kernel.unprivileged_userns_clone`); ENOSPC (`user.max_user_namespaces` a 0).
    let negado = [
        "Operation not permitted",
        "Permission denied",
        "No space left on device",
    ];
    if o.status.success() || !negado.iter().any(|n| dicho.contains(n)) {
        return None;
    }
    let restringe = "/proc/sys/kernel/apparmor_restrict_unprivileged_userns";
    let quien = match std::fs::read_to_string(restringe) {
        Ok(v) if v.trim() == "1" => {
            "; AppArmor restricts it, as Ubuntu 24.04 comes (kernel.apparmor_restrict_unprivileged_userns = 1)"
        }
        _ => "",
    };
    Some(format!("{dicho}{quien}"))
}

/// Corre `guion` (bash) en un espacio de nombres propio con un tmpfs de `kib` KiB montado en `$D`, sin sudo
/// (`unshare -m --map-current-user --keep-caps`). Variables: `TALOS`, `D`, `BASE` (carpeta del banco), `OUT`.
/// Si el sistema no deja crear ese espacio, la prueba se salta: devuelve `None` y lo dice por stderr (directo, no con
/// `eprintln!`, que `cargo test` se guarda si la prueba pasa). En el CI (`CI` puesta, como hace GitHub) no se salta nunca:
/// FALLA. Cualquier otro fallo es un fallo en todas partes.
pub fn en_disco_pequeno(b: &Banco, kib: u32, guion: &str) -> Option<PathBuf> {
    if let Some(motivo) = no_deja_espacio_propio() {
        let texto = format!(
            "FULL DISK TEST NOT DONE ({}): this system does not let a user namespace be created, which is how it mounts a \
             small disk without sudo (unshare {}): {motivo}",
            std::thread::current().name().unwrap_or("?"),
            ESPACIO_PROPIO.join(" "),
        );
        assert!(
            std::env::var_os("CI").is_none_or(|v| v.is_empty()),
            "{texto}. In the CI it has to run."
        );
        use std::io::Write;
        let _ = writeln!(std::io::stderr().lock(), "{texto}");
        return None;
    }
    let d = b.dir.join("tmpfs");
    let out = b.dir.join("out");
    std::fs::create_dir_all(&d).unwrap();
    std::fs::create_dir_all(&out).unwrap();
    let todo = format!(
        "set -u\nmount -t tmpfs -o size={kib}k tmpfs \"$D\" || {{ echo 'mount: the tmpfs could not be mounted' >&2; exit 90; }}\n\
         export TALOS_STATE=\"$D/est\"\n{guion}\n"
    );
    let ruta = b.dir.join("guion.sh");
    std::fs::write(&ruta, todo).unwrap();
    let st = Command::new("unshare")
        .args(ESPACIO_PROPIO)
        .arg("bash")
        .arg(&ruta)
        .env("TALOS", env!("CARGO_BIN_EXE_talos"))
        .env("TALOS_EXECUTORS", &b.ejecutores)
        .env("D", &d)
        .env("BASE", &b.dir)
        .env("OUT", &out)
        .current_dir(&b.dir)
        .stdin(Stdio::null())
        .output();
    let fallo = match &st {
        Ok(o) if o.status.success() => return Some(out),
        Ok(o) => format!(
            "the script exited with {:?}: {}",
            o.status.code(),
            String::from_utf8_lossy(&o.stderr)
        ),
        Err(e) => format!("unshare could not be run: {e}"),
    };
    panic!("full disk test not done: {fallo}");
}

/// Deja `contenido` como ejecutable (0755) en `ruta` sin que este proceso tenga nunca abierto un descriptor de
/// escritura de ese fichero: lo escribe un proceso hijo (`sh -c 'cat > …'`). Si lo escribiera este proceso, otro hilo
/// de las pruebas que hiciera `fork` a la vez heredaría ese descriptor hasta su `execve`, y ejecutar el fichero en ese
/// rato daría ETXTBSY («Text file busy»). Para un binario que solo tiene que estar en otra ruta, mejor un enlace duro.
pub fn escribir_ejecutable(ruta: &Path, contenido: &str) {
    use std::io::Write;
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
        "{} could not be written",
        ruta.display()
    );
}

/// Copies a program that is going to be run, as `escribir_ejecutable`: another process writes it. For where a hard link is
/// no good (another file system, or a program of the system).
pub fn copy_executable(from: &Path, to: &Path) {
    let status = Command::new("cp").arg("--").arg(from).arg(to).status();
    assert!(
        status.expect("cp does not start").success(),
        "{} could not be copied to {}",
        from.display(),
        to.display()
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
                "TALOS_TESTS_TIME_FACTOR={v:?} is not valid: it has to be a number ≥ 1 (without the variable, 1)"
            ),
        },
        Err(e) => panic!("TALOS_TESTS_TIME_FACTOR cannot be read: {e}"),
    }
}

pub fn leer_json(ruta: &Path) -> Value {
    let texto = std::fs::read_to_string(ruta)
        .unwrap_or_else(|e| panic!("{} cannot be read: {e}", ruta.display()));
    serde_json::from_str(&texto)
        .unwrap_or_else(|e| panic!("{} is not JSON ({e}): {texto}", ruta.display()))
}
