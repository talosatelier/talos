//! `talos exportar <proyecto> <conjunto> [--formato mjcf|usd] [--sin-cargas] [--json]`: deja un conjunto en
//! `<proyecto>/exportado/` para abrirlo en un simulador. No es una orden del núcleo: ni trabajo, ni recibo, ni veredicto
//! (D-083, D-309). Lanza `python -m talos_trabajadores.exportar hacer`, el mismo programa que el botón de la ventana, y
//! cuenta en llano lo que contesta (con `--json`, sus líneas tal cual). Lo que se puede y lo que no lo dice él.
//!
//! Sale con 0 hecho · 2 no se puede, y por qué · 3 mal usada o un fallo. Si se para, muere de la señal (en una shell, 128 +
//! ella). Nunca con 1, que es el «falla» de una prueba.

use std::ffi::{OsStr, OsString};
use std::io::{BufRead, BufReader, Read, Write};
use std::os::unix::process::{CommandExt, ExitStatusExt};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdout, Command, ExitStatus, Stdio};
use std::sync::mpsc::{sync_channel, Receiver, RecvTimeoutError, SyncSender};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use serde_json::{json, Value};
use signal_hook::iterator::Signals;
use signal_hook::low_level::emulate_default_handler;
use talos_instalacion::datos::interprete_en;
use talos_instalacion::entorno::Entorno;
use talos_instalacion::paquete::Paquete;
use talos_instalacion::sistema::es_ejecutable;
use talos_nucleo::disco::leer_acotado;
use talos_nucleo::ejecutores::Ejecutores;

pub const USO: &str =
    "talos exportar <proyecto> <conjunto> [--formato mjcf|usd] [--sin-cargas] [--json]";
const MODULO: &str = "talos_trabajadores.exportar";
/// La orden de la que sale lo exportado: su Python es el que tiene lo que hace falta.
const SIMULA: &str = "simula";
/// Lo que se espera a que recoja lo suyo al pararlo: mientras carga sus bibliotecas no atiende a la señal.
const GRACIA: Duration = Duration::from_secs(5);
/// Lo que se espera, ya acabado el programa, a lo que quede por leer: alguien suyo puede tener cogida la salida.
const COLA: Duration = Duration::from_secs(2);
/// Más no es una respuesta suya.
const LINEA_MAX: u64 = 1 << 20;
const REGISTRO_MAX: usize = 4000;
/// `exportado.json` crece con el robot: de decenas de KB a algo más de 1 MB.
const EXPORTADO_MAX: u64 = 4 << 20;
const AVISOS_MAX: usize = 20;
const AVISO_LARGO: usize = 600;
const FALLO_LARGO: usize = 4000;

struct Fallo {
    codigo: String,
    texto: String,
    /// El programa ya lo ha dicho en su línea.
    dicho: bool,
    sale: i32,
}

/// Mal usada, o algo que ha fallado sin que el programa diga por qué no se puede.
fn mal(codigo: &str, texto: impl Into<String>) -> Fallo {
    Fallo {
        codigo: codigo.into(),
        texto: clean(&texto.into()),
        dicho: false,
        sale: 3,
    }
}

struct Pedido {
    proyecto: PathBuf,
    conjunto: OsString,
    formato: String,
    sin_cargas: bool,
}

/// Con qué se lanza: el Python con sus opciones, y la carpeta desde la que encuentra a los trabajadores.
struct Trabajadores {
    python: Vec<OsString>,
    carpeta: PathBuf,
}

pub fn orden(args: &[OsString]) -> i32 {
    let json = args
        .iter()
        .take_while(|a| *a != "--")
        .any(|a| a == "--json");
    match pedido(args).and_then(|p| hacer(&p, json)) {
        Ok(texto) => {
            // Si quien lee ya se ha ido, se sale con su código igual.
            if !json {
                let _ = writeln!(std::io::stdout(), "{texto}");
            }
            0
        }
        Err(f) => {
            if !json {
                let _ = writeln!(std::io::stderr(), "{}", f.texto);
            } else if !f.dicho {
                let l = json!({"fallo": {"codigo": f.codigo, "texto": f.texto}});
                let _ = writeln!(std::io::stdout(), "{l}");
            }
            // Stopped: it dies of that signal, as if it had not attended to it. A shell shows the same 128 + the signal, but
            // with an exit code Ctrl+C would not stop the loop or the script it was in.
            if f.sale > 128 {
                let _ = emulate_default_handler(f.sale - 128);
            }
            f.sale
        }
    }
}

fn pedido(args: &[OsString]) -> Result<Pedido, Fallo> {
    let uso = || mal("uso_incorrecto", format!("uso: {USO}"));
    let (mut sueltos, mut formato, mut sin_cargas) = (vec![], None, false);
    let mut resto = args.iter();
    while let Some(a) = resto.next() {
        match a.to_str() {
            Some("--") => {
                sueltos.extend(resto.by_ref());
            }
            Some("--json") => {}
            Some("--sin-cargas") => sin_cargas = true,
            Some("--formato") if formato.is_none() => {
                let f = resto.next().and_then(|f| f.to_str());
                formato = Some(f.filter(|f| !f.starts_with('-')).ok_or_else(uso)?);
            }
            Some(t) if formato.is_none() && t.starts_with("--formato=") => {
                formato = t.split_once('=').map(|(_, f)| f).filter(|f| !f.is_empty());
                formato.ok_or_else(uso)?;
            }
            // Un conjunto puede llamarse «-x»; si se llama como una opción, va detrás de «--».
            Some(t) if t.starts_with("--") => return Err(uso()),
            _ => sueltos.push(a),
        }
    }
    let [proyecto, conjunto] = sueltos[..] else {
        return Err(uso());
    };
    Ok(Pedido {
        proyecto: std::path::absolute(proyecto).map_err(|_| uso())?,
        conjunto: conjunto.clone(),
        formato: formato.unwrap_or("mjcf").to_string(),
        sin_cargas,
    })
}

// ---- con qué Python ----------------------------------------------------------------------------------------------

/// El mismo Python que usan las órdenes del núcleo: el que dice el fichero de ejecutores para `simula` (`TALOS_EJECUTORES`
/// o, en el paquete, el que generó `talos preparar`).
fn trabajadores() -> Result<Trabajadores, String> {
    let dado = std::env::var_os("TALOS_EJECUTORES").is_some_and(|v| !v.is_empty());
    match crate::leer_ejecutores(None) {
        Ok(bytes) => del_ejecutor(&bytes),
        Err(e) if dado => Err(e),
        Err(e) => match Paquete::propio() {
            Ok(Some(p)) => del_path(&p).ok_or(e),
            Ok(None) => Err(
                "no se sabe con qué Python. Este «talos» está compilado en el repo: ponle TALOS_EJECUTORES y el .venv en \
                 el PATH, como dice README.md («From source»)"
                    .into(),
            ),
            Err(_) => Err(e),
        },
    }
}

/// Las dos formas que tiene el ejecutor de `simula`: `[python, …, -m, talos_trabajadores.simula]` (desde el código fuente) y
/// `[python, …, <carpeta>/correr.py, …, simula]` (la que genera `talos preparar`).
fn del_ejecutor(bytes: &[u8]) -> Result<Trabajadores, String> {
    let ejecutores = Ejecutores::leer(bytes)?;
    let argv = ejecutores
        .ordenes
        .get(SIMULA)
        .map(|e| &e.argv[..])
        .unwrap_or_default();
    let (python, carpeta) = match argv {
        // Desde una carpeta donde nadie deja programas: `-m` mira primero en la actual, y podría ser la del proyecto.
        [python @ .., m, modulo] if m == "-m" && modulo == "talos_trabajadores.simula" => {
            (python, Some(Path::new("/")))
        }
        _ => {
            let n = argv
                .iter()
                .position(|a| Path::new(a).file_name() == Some(OsStr::new("correr.py")))
                .unwrap_or(0);
            (&argv[..n], argv.get(n).and_then(|c| Path::new(c).parent()))
        }
    };
    match carpeta.filter(|_| !python.is_empty()) {
        // From here it would be looked for in the project. Jobs do not run from it: for them it leads nowhere.
        Some(c) if c.is_relative() => Err(
            "the executors file gives `correr.py` with a relative path, and it has to be the full one".into(),
        ),
        Some(c) => Ok(Trabajadores {
            python: python.iter().map(OsString::from).collect(),
            carpeta: c.into(),
        }),
        None => Err(
            "del fichero de ejecutores no se saca con qué Python se lanza «simula», que es el que exporta".into(),
        ),
    }
}

/// En el encierro del agente no se ve la carpeta de datos, pero sí este paquete y, en el PATH, el Python que `talos preparar`
/// puso para él (D-276, D-305). Se reconoce por su carpeta, que lleva la huella del entorno.
fn del_path(p: &Paquete) -> Option<Trabajadores> {
    let suyo = interprete_en(&Path::new("python").join(Entorno::leer(&p.dir).ok()?.id));
    let bin = suyo.parent()?;
    let python = std::env::split_paths(&std::env::var_os("PATH")?)
        .filter(|d| d.is_absolute() && d.ends_with(bin))
        .map(|d| d.join(suyo.file_name().unwrap_or_default()))
        .find(|r| es_ejecutable(r))?;
    Some(Trabajadores {
        python: vec![python.into(), "-s".into()],
        carpeta: p.dir.join("trabajadores"),
    })
}

// ---- lanzarlo, seguirlo y pararlo ----------------------------------------------------------------------------------

enum Leido {
    Linea(Vec<u8>),
    SinFin,
}

fn leer_lineas(salida: ChildStdout, a: SyncSender<Leido>) {
    let mut salida = BufReader::new(salida);
    loop {
        let mut l = Vec::new();
        let n = salida.by_ref().take(LINEA_MAX).read_until(b'\n', &mut l);
        if !n.is_ok_and(|n| n > 0) {
            return;
        }
        let sin_fin = l.len() as u64 == LINEA_MAX && !l.ends_with(b"\n");
        if a.send(if sin_fin {
            Leido::SinFin
        } else {
            Leido::Linea(l)
        })
        .is_err()
            || sin_fin
        {
            return;
        }
    }
}

/// Las señales que paran la orden, menos las que ya venían ignoradas (`nohup`, un `&` desde un guion): siguen igual.
fn senales() -> std::io::Result<Signals> {
    Signals::new(
        [libc::SIGINT, libc::SIGTERM, libc::SIGHUP]
            .into_iter()
            .filter(|s| {
                // SAFETY: con la acción nueva en nulo, `sigaction` solo escribe la de ahora en `antes`, que es nuestra.
                unsafe {
                    let mut antes: libc::sigaction = std::mem::zeroed();
                    libc::sigaction(*s, std::ptr::null(), &mut antes) != 0
                        || antes.sa_sigaction != libc::SIG_IGN
                }
            }),
    )
}

/// Al programa y a todo lo que cuelgue de él, que va en su propio grupo.
fn senal(pid: i32, s: i32) {
    // SAFETY: `kill` no toca memoria; el grupo es el del hijo, que aún no se ha recogido.
    unsafe { libc::kill(-pid, s) };
}

/// Si ha acabado, sin recogerlo: hasta entonces su número no puede ser de otro grupo.
fn ha_acabado(pid: i32) -> bool {
    // SAFETY: `waitid` solo escribe en `i`, que es nuestra.
    unsafe {
        let mut i: libc::siginfo_t = std::mem::zeroed();
        let como = libc::WEXITED | libc::WNOHANG | libc::WNOWAIT;
        libc::waitid(libc::P_PID, pid as libc::id_t, &mut i, como) != 0 || i.si_pid() != 0
    }
}

#[derive(Default)]
struct Fin {
    estado: Option<ExitStatus>,
    hecho: Option<Value>,
    fallo: Option<Value>,
    sin_fin: bool,
    /// La señal que ha parado la orden.
    parado: Option<i32>,
    a_la_fuerza: bool,
}

impl Fin {
    /// Una línea del programa: lo que no sea un objeto JSON no es una respuesta suya.
    fn leer(&mut self, l: &[u8], json: bool) {
        let Ok(x) = serde_json::from_slice::<Value>(l) else {
            return;
        };
        if !x.is_object() {
            return;
        }
        if json {
            let mut salida = std::io::stdout();
            let _ = salida
                .write_all(one_json_line(l).as_bytes())
                .and_then(|()| salida.flush());
        }
        if x["hecho"].is_object() {
            self.hecho = Some(x["hecho"].clone());
        } else if x["fallo"].is_object() {
            self.fallo = Some(x["fallo"].clone());
        } else if let (Some(f), false) = (x["fase"].as_str(), json) {
            let cuenta = match (x["hecho"].as_u64(), x["total"].as_u64()) {
                (Some(n), Some(t)) if n < t => format!(" ({} de {t})", n + 1),
                _ => String::new(),
            };
            let _ = writeln!(std::io::stderr(), "{}{cuenta}…", fase(f));
        }
    }
}

fn fase(f: &str) -> String {
    match f {
        "leyendo" => "Leyendo el conjunto".into(),
        "mallando" => "Sacando la forma de cada pieza".into(),
        "escribiendo" => "Escribiendo el robot".into(),
        "comprobando" => "Repasando lo escrito".into(),
        "guardando" => "Guardando".into(),
        otra => llano(otra, 40),
    }
}

/// Sigue al programa hasta que acaba. Una señal lo para: SIGTERM a su grupo y, si a los 5 s sigue, SIGKILL.
fn seguir(mut hijo: Child, lineas: Receiver<Leido>, senales: &mut Signals, json: bool) -> Fin {
    let pid = hijo.id() as i32;
    let mut fin = Fin::default();
    let mut limite: Option<Instant> = None;
    while !ha_acabado(pid) {
        match lineas.recv_timeout(Duration::from_millis(50)) {
            Ok(Leido::Linea(l)) => fin.leer(&l, json),
            Ok(Leido::SinFin) => fin.sin_fin = true,
            Err(RecvTimeoutError::Timeout) => {}
            // Ha cerrado su salida y sigue: solo queda esperarlo.
            Err(RecvTimeoutError::Disconnected) => std::thread::sleep(Duration::from_millis(50)),
        }
        if let (None, Some(s)) = (fin.parado, senales.pending().next()) {
            fin.parado = Some(s);
            if !json {
                let _ = writeln!(std::io::stderr(), "Parando…");
            }
        }
        match limite {
            None if fin.sin_fin || fin.parado.is_some() => {
                senal(pid, libc::SIGTERM);
                limite = Some(Instant::now() + GRACIA);
            }
            Some(t) if !fin.a_la_fuerza && Instant::now() >= t => {
                senal(pid, libc::SIGKILL);
                fin.a_la_fuerza = true;
            }
            _ => {}
        }
    }
    // Lo que hubiera lanzado y siga vivo, fuera.
    senal(pid, libc::SIGKILL);
    fin.estado = hijo.wait().ok();
    let hasta = Instant::now() + COLA;
    while let Ok(x) = lineas.recv_timeout(hasta.saturating_duration_since(Instant::now())) {
        match x {
            Leido::Linea(l) => fin.leer(&l, json),
            Leido::SinFin => fin.sin_fin = true,
        }
    }
    fin
}

fn hacer(p: &Pedido, json: bool) -> Result<String, Fallo> {
    let t =
        trabajadores().map_err(|e| mal("sin_programa", format!("No se puede exportar: {e}.")))?;
    let mut senales =
        senales().map_err(|e| mal("interno", format!("No se pueden atender las señales: {e}.")))?;
    let pegado = |opcion: &str, valor: &OsStr| {
        let mut a = OsString::from(opcion);
        a.push(valor);
        a
    };
    let mut c = Command::new(&t.python[0]);
    c.args(&t.python[1..])
        .args(["-m", MODULO, "hacer"])
        // Pegado: un conjunto «-x» suelto lo tomaría por otra opción.
        .arg(pegado("--proyecto=", p.proyecto.as_os_str()))
        .arg(pegado("--formato=", OsStr::new(&p.formato)))
        .args(p.sin_cargas.then_some("--sin-cargas"))
        .arg(pegado("--conjunto=", &p.conjunto))
        .current_dir(&t.carpeta)
        // Con ellas, su Python no sería el de los trabajos, que no las reciben.
        .env_remove("PYTHONPATH")
        .env_remove("PYTHONHOME")
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .process_group(0);
    let yo = std::process::id() as i32;
    // SAFETY: entre `fork` y `exec` solo `prctl` y `getppid`, seguras ahí.
    unsafe {
        c.pre_exec(move || {
            // Si matan a esta orden sin avisar, el programa se entera y recoge lo suyo.
            if libc::prctl(libc::PR_SET_PDEATHSIG, libc::SIGTERM) != 0 {
                return Err(std::io::Error::last_os_error());
            }
            if libc::getppid() != yo {
                return Err(std::io::Error::other("«talos exportar» ya no está"));
            }
            Ok(())
        });
    }
    let python = t.python[0].to_string_lossy().into_owned();
    let mut hijo = c.spawn().map_err(|e| {
        let texto = format!("El programa que exporta no arranca con «{python}»: {e}.");
        mal("sin_programa", texto)
    })?;

    let registro = Arc::new(Mutex::new(Vec::new()));
    let errores = hijo.stderr.take().map(|mut f| {
        let registro = registro.clone();
        std::thread::spawn(move || {
            let mut trozo = [0u8; 8192];
            while let Ok(n @ 1..) = f.read(&mut trozo) {
                let mut r = registro.lock().unwrap_or_else(|e| e.into_inner());
                r.extend_from_slice(&trozo[..n]);
                let sobra = r.len().saturating_sub(REGISTRO_MAX);
                r.drain(..sobra);
            }
        })
    });
    let (a, lineas) = sync_channel(64);
    if let Some(salida) = hijo.stdout.take() {
        std::thread::spawn(move || leer_lineas(salida, a));
    }
    let fin = seguir(hijo, lineas, &mut senales, json);
    let registro = move || {
        let hasta = Instant::now() + COLA;
        while errores.as_ref().is_some_and(|h| !h.is_finished()) && Instant::now() < hasta {
            std::thread::sleep(Duration::from_millis(10));
        }
        let r = registro.lock().unwrap_or_else(|e| e.into_inner());
        String::from_utf8_lossy(&r).into_owned()
    };
    contar(p, &t, fin, registro)
}

// ---- lo que se dice ------------------------------------------------------------------------------------------------

/// Cómo ha acabado: lo hecho, en llano, o por qué no.
fn contar(
    p: &Pedido,
    t: &Trabajadores,
    fin: Fin,
    registro: impl FnOnce() -> String,
) -> Result<String, Fallo> {
    let python = t.python[0].to_string_lossy();
    // Lo último que escribió el programa en su salida de errores: dice por qué se ha roto.
    let ensenar = |r: &str| {
        for l in r.lines() {
            let _ = writeln!(std::io::stderr(), "  | {}", llano(l, AVISO_LARGO));
        }
    };
    // Cuando ya guarda no se para: si ha acabado bien, está hecho aunque se le haya pedido parar.
    let bien = fin.estado.is_some_and(|e| e.success()) && !fin.sin_fin;
    if let (true, Some(h)) = (bien, &fin.hecho) {
        let nombre = |x: &Value| x.as_str().filter(|n| es_carpeta(n)).map(str::to_string);
        let ident = nombre(&h["id"]).ok_or_else(no_se_entiende)?;
        return Ok(hecho(p, t, &ident, h.get("apartada").map(nombre)));
    }
    if fin.sin_fin {
        return Err(no_se_entiende());
    }
    if let Some(f) = &fin.fallo {
        let codigo = f["codigo"].as_str().unwrap_or("interno");
        // Los que no son un «no se puede»: la petición no se entiende, o ha fallado TALOS.
        let sale = if ["peticion_mala", "interno", "no_cuadra"].contains(&codigo) {
            3
        } else {
            2
        };
        if codigo == "interno" {
            ensenar(&registro());
        }
        let mas = match codigo {
            "faltan_cargas" | "cargas_viejas" => {
                "\n«Se sostiene» es la orden «simula»: pásala con «talos simula» y guarda su recibo en recibos/, o pídeselo a \
                 tu agente."
            }
            "conjunto_no_existe" => {
                "\nEl conjunto se nombra como su fichero, el que está en la carpeta del proyecto, sin «.json».\n\
                 In that name only plain letters (A-Z, a-z), digits, “_” and “-” are valid."
            }
            _ => "",
        };
        let porque = f["texto"].as_str().unwrap_or("no se sabe por qué.");
        return Err(Fallo {
            codigo: codigo.into(),
            texto: format!("No se ha exportado: {}{mas}", llano(porque, FALLO_LARGO)),
            dicho: true,
            sale,
        });
    }
    if let Some(s) = fin.parado {
        let matado = fin.estado.and_then(|e| e.signal()) == Some(libc::SIGKILL);
        let texto = if fin.a_la_fuerza || matado {
            "Parado a la fuerza: no hacía caso. En exportado/ puede quedar una carpeta oculta a medias; la quita la siguiente \
             exportación."
        } else {
            "Parado: no se ha exportado y no queda nada a medias."
        };
        return Err(Fallo {
            sale: 128 + s,
            ..mal("parado", texto)
        });
    }
    let registro = registro();
    if program_missing(&registro) {
        return Err(mal(
            "sin_programa",
            format!(
                "Con «{python}» no se encuentra el programa que exporta. Desde el código fuente, el .venv de TALOS va delante en \
                 el PATH: README.md, «From source»."
            ),
        ));
    }
    ensenar(&registro);
    let como = match fin.estado.map(|e| (e.code(), e.signal())) {
        Some((Some(c), _)) => format!("salida {c}"),
        Some((_, Some(s))) => format!("señal {s}"),
        _ => "sin salida".into(),
    };
    Err(mal(
        "cortado",
        format!("No se ha exportado: el programa se ha cortado sin decir por qué ({como})."),
    ))
}

/// Whether what Python does not find is the program itself. If it is one of its libraries, that is the cause to show.
fn program_missing(log: &str) -> bool {
    log.split("No module named ").skip(1).any(|after| {
        let name = after.split_whitespace().next().unwrap_or_default();
        ["talos_trabajadores", MODULO].contains(&name.trim_matches(['\'', ')']))
    })
}

fn no_se_entiende() -> Fallo {
    mal(
        "no_se_entiende",
        "No se entiende lo que ha contestado el programa que exporta.",
    )
}

/// El nombre de una carpeta de `exportado/`: lo que puede salir del id de un conjunto, nunca una ruta.
fn es_carpeta(n: &str) -> bool {
    (1..=255).contains(&n.len())
        && n.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-')
}

/// `apartada`: la de antes, si no estaba como se dejó, con su nombre de ahora si se entiende.
fn hecho(p: &Pedido, t: &Trabajadores, ident: &str, apartada: Option<Option<String>>) -> String {
    let sitio = p.proyecto.join("exportado").join(ident);
    let mut d = vec![format!("Exportado en {}", clean(&sitio.to_string_lossy()))];
    match p.formato.as_str() {
        "mjcf" => {
            let python: Vec<String> = t.python.iter().map(|a| entre_comillas(a)).collect();
            d.push(format!(
                "Se abre en MuJoCo:  env -C {} {} -I -m mujoco.viewer --mjcf={}",
                from_where(&p.proyecto),
                python.join(" "),
                entre_comillas(sitio.join("robot.xml").as_os_str())
            ));
        }
        "usd" => d.push(
            "Se abre robot.usdc en Isaac Sim, Isaac Lab o Newton. El paso de tiempo y el integrador se ponen a mano: están en \
             exportado.json, «paso»."
                .into(),
        ),
        _ => {}
    }
    match exportado(&sitio) {
        Some(Exportado {
            cargas,
            avisos,
            no_cubre,
        }) => {
            if let Some(cargas) = cargas {
                d.push(format!("Cargas: {}", llano(&cargas, AVISO_LARGO)));
            }
            if !avisos.is_empty() {
                d.push(format!("{}:", cuantos(avisos.len(), "aviso", "avisos")));
                let caben = avisos.iter().take(AVISOS_MAX);
                d.extend(caben.map(|a| format!("  - {}", llano(a, AVISO_LARGO))));
                if avisos.len() > AVISOS_MAX {
                    let mas = avisos.len() - AVISOS_MAX;
                    d.push(format!("  y {mas} más, en exportado.json"));
                }
            }
            if !no_cubre.is_empty() {
                let n = cuantos(no_cubre.len(), "cosa", "cosas");
                d.push(format!(
                    "No lleva {n}: están en exportado.json, «no_cubre»."
                ));
            }
        }
        None => {
            d.push("No se han podido leer sus avisos ni lo que no lleva (exportado.json).".into())
        }
    }
    if let Some(nombre) = apartada {
        let donde = nombre.map_or("al lado, con otro nombre".into(), |n| {
            format!("en exportado/{n}")
        });
        d.push(format!(
            "La anterior no estaba como se dejó: está guardada {donde}."
        ));
    }
    d.push("Es para mirarlo y simularlo: no es una prueba.".into());
    d.join("\n")
}

/// Where the viewer is opened from. Not from the project, where the line will be pasted: `python -m` runs what is in the
/// current folder, and so does the other Python that glfw launches to load its library, which does not inherit `-I`. And
/// from one that can be written: when the viewer cannot save a screenshot there, it closes.
fn from_where(project: &Path) -> &'static str {
    let home = std::env::home_dir().and_then(|h| h.canonicalize().ok());
    if home.is_none() || home == project.canonicalize().ok() {
        "/"
    } else {
        "~"
    }
}

/// Lo que se cuenta de `exportado.json`.
struct Exportado {
    /// Qué cargas van dentro o se han dejado fuera; nada, si el conjunto no tiene.
    cargas: Option<String>,
    avisos: Vec<String>,
    no_cubre: Vec<String>,
}

fn exportado(sitio: &Path) -> Option<Exportado> {
    let bytes = leer_acotado(&sitio.join("exportado.json"), EXPORTADO_MAX, false).ok()?;
    let x: Value = serde_json::from_slice(&bytes).ok()?;
    let textos = |k: &str| -> Option<Vec<String>> {
        let l = x[k].as_array()?;
        Some(
            l.iter()
                .filter_map(|a| a.as_str().map(str::to_string))
                .collect(),
        )
    };
    let cargas = &x["cargas"];
    let hay = cargas["lista"].as_array().is_some_and(|l| !l.is_empty());
    (x["formato"] == "talos-exportado/1").then_some(Exportado {
        cargas: cargas["texto"].as_str().filter(|_| hay).map(str::to_string),
        avisos: textos("avisos")?,
        no_cubre: textos("no_cubre")?,
    })
}

fn cuantos(n: usize, uno: &str, varios: &str) -> String {
    format!("{n} {}", if n == 1 { uno } else { varios })
}

/// Could move the terminal, paint it, start a line, or show a text in another order (the marks for text from right to left).
fn disturbs(c: char) -> bool {
    c.is_control()
        || matches!(c, '\u{61c}' | '\u{200e}' | '\u{200f}' | '\u{2028}'..='\u{202e}' | '\u{2066}'..='\u{2069}')
}

fn clean(t: &str) -> String {
    t.replace(disturbs, " ")
}

/// One of the program's answers, which is valid JSON, alone in its line even if it was cut off. What could disturb the
/// terminal goes as `\uXXXX`, which inside a text says the same; outside of one there can only be blanks.
fn one_json_line(l: &[u8]) -> String {
    let mut out = String::new();
    for c in String::from_utf8_lossy(l).trim_ascii_end().chars() {
        match c {
            _ if !disturbs(c) => out.push(c),
            _ if c.is_ascii_whitespace() => out.push(' '),
            _ => out += &format!("\\u{:04x}", c as u32),
        }
    }
    out + "\n"
}

/// Un texto que viene del proyecto, para la terminal: limpio y con tope.
fn llano(t: &str, max: usize) -> String {
    let limpio = clean(t.trim_end());
    let mut corto: String = limpio.chars().take(max).collect();
    if limpio.chars().count() > max {
        corto.push('…');
    }
    corto
}

/// Para copiarlo y pegarlo en la terminal.
fn entre_comillas(a: &OsStr) -> String {
    let t = a.to_string_lossy();
    let simple = |c: char| c.is_ascii_alphanumeric() || "/._-+:@%".contains(c);
    if !t.is_empty() && t.chars().all(simple) {
        t.into_owned()
    } else if t.contains(disturbs) {
        // `$'…'`, which names by their bytes the characters that cannot be shown.
        let mut out = String::new();
        for c in t.chars() {
            match c {
                _ if disturbs(c) => out.extend(c.to_string().bytes().map(|b| format!("\\{b:03o}"))),
                '\'' | '\\' => out.extend(['\\', c]),
                _ => out.push(c),
            }
        }
        format!("$'{out}'")
    } else {
        format!("'{}'", t.replace('\'', r"'\''"))
    }
}
