//! `talos`: orden de terminal. Adaptador fino sobre `talos-nucleo`, sin reglas propias.
//!
//! ```text
//! talos <command> <arguments.json | -> [--wait S] [--until-done] [--retry] [--executors <path>]
//! talos explain [<command>] [--detail codes | data | assembly | core_codes] [--executors <path>]
//! talos submit [--retry] <request.json | -> [--executors <path>]
//! talos status <id> [--wait S]        (S ≤ 30)
//! talos cancel <id>
//! talos stages <project>
//! talos setup [--bambu <path>] [--yes] [--json]      lo que falta en el equipo (D-145, D-146); talos uninstall [--json]
//! talos doctor [--json]                               qué está, qué falta y qué se puede hacer
//! talos example <folder> [--json]                     un proyecto que recorre las cinco pruebas
//! talos export <project> <assembly> [--format mjcf|usd] [--without-payloads] [--json]   para un simulador (`exportar.rs`)
//! talos convert <project> <new folder> [--check] [--json]   a copy of a project of before, with today's names (`convert.rs`)
//! ```
//! Las seis últimas son para una persona: hablan en llano y, con `--json`, en JSON.
//! En las demás la salida estándar es siempre un JSON: un recibo (`talos-receipt/1`), un estado (`talos-status/1`), una
//! explicación (`talos-explanation/2`) o las etapas de un proyecto (`talos-stages/1`). `<command>` es una de las
//! declaradas en `contracts/commands/` (o en `TALOS_EXTRA_COMMANDS`); `operacion-falsa` y `operacion_falsa` son la misma.
//! Código de salida: 0 pasa o to_review · 1 falla · 2 not_evaluable o rechazado · 3 error sin trabajo · 75 sin recibo todavía
//! (`lanzar` que acepta el trabajo y aún no tiene recibo sale con 0, D-022).

mod convert;
mod exportar;

use std::ffi::OsString;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::time::Duration;

use talos_instalacion::datos::Datos;
use talos_instalacion::preparar::{despues, ejemplo, preparar, quitar, Pedido, Voz};
use talos_instalacion::revisar::revisar;
use talos_instalacion::{serie, Fallo};
use talos_nucleo::consulta::{self, ESPERA_MAX};
use talos_nucleo::disco::{leer_acotado, leer_hasta};
use talos_nucleo::lanzar::{lanzar, or_old_project, CarpetaBase, Lanzamiento};
use talos_nucleo::old_project;
use talos_nucleo::ordenes::{self, Llamada};
use talos_nucleo::reloj::RelojSistema;
use talos_nucleo::rutas::{carpeta_estado, Rutas};
use talos_nucleo::supervisor::orden_interna;
use talos_nucleo::trabajo::Respuesta;
use talos_nucleo::{Nucleo, EJECUTORES_MAX, PETICION_MAX};
use talos_ventana::arranque::{abrir_carpetas, Config};
use talos_ventana::proyecto::{vaciar_registro, Proyecto};

const USO: &str = "usage: talos <command> <arguments.json | -> [--wait S] [--until-done] [--retry] \
                   [--executors <path>] · talos explain [<command>] [--detail <part>] · talos submit [--retry] \
                   <request.json | -> [--executors <path>] · talos status <id> [--wait S] · talos cancel <id> · talos stages \
                   <project> · talos setup [--bambu <path>] [--yes] [--json] · talos doctor [--json] · talos example \
                   <folder> [--json] · talos export <project> <assembly> [--format mjcf|usd] [--without-payloads] [--json] \
                   · talos convert <project> <new folder> [--check] [--json] · talos uninstall [--json]";

fn main() {
    let args: Vec<OsString> = std::env::args_os().skip(1).collect();
    if let Some(codigo) = orden_interna(&args) {
        std::process::exit(codigo);
    }
    if let Some(codigo) = del_equipo(&args) {
        std::process::exit(codigo);
    }
    serie::pasar_a_lo_instalado("talos");
    let respuesta = ejecutar(&args);
    let texto = serde_json::to_string_pretty(&respuesta.a_json())
        .expect("the answer can always be turned into JSON");
    // Whoever was reading may have gone (`talos stages . | head`): it ends with its code all the same. Any other failure is said.
    if let Err(e) = writeln!(std::io::stdout(), "{texto}") {
        assert!(
            e.kind() == std::io::ErrorKind::BrokenPipe,
            "the answer could not be written: {e}"
        );
    }
    // D-022: `lanzar` y la orden genérica salen con 0 al aceptar el trabajo; `estado` y `cancelar`, con 75. Con
    // `--until-done` no hay «aceptado»: un estado ahí es `no_space` (B4) y sale con 75, como `estado`.
    let hasta_acabar = args.iter().skip(1).any(|a| a == "--until-done");
    let codigo = if !hasta_acabar && args.first().is_some_and(|a| a != "status" && a != "cancel") {
        respuesta.codigo_salida_lanzar()
    } else {
        respuesta.codigo_salida()
    };
    std::process::exit(codigo);
}

fn texto(a: &OsString) -> Result<&str, Respuesta> {
    a.to_str()
        .ok_or_else(|| Respuesta::error("incorrect_usage", "One argument is not UTF-8 text."))
}

fn nucleo() -> Result<Nucleo, Respuesta> {
    let raiz = carpeta_estado(|k| std::env::var_os(k))
        .map_err(|e| Respuesta::error("invalid_state_folder", e))?;
    let mut n = Nucleo::new(Rutas::new(raiz), Box::new(RelojSistema));
    if let Some(s) = std::env::var("TALOS_MAX_HEARTBEAT_S")
        .ok()
        .and_then(|s| s.parse::<u64>().ok())
    {
        n.latido_max = Duration::from_secs(s.max(1));
    }
    n.gracia = talos_nucleo::gracia_del_entorno();
    Ok(n)
}

/// Las órdenes que hablan con la persona (en llano o, con `--json`, en JSON) y no con el núcleo. `None` si no es una.
fn del_equipo(args: &[OsString]) -> Option<i32> {
    let orden = args.first()?.to_str()?;
    if orden == "export" {
        return Some(exportar::orden(&args[1..]));
    }
    if orden == "convert" {
        return Some(convert::order(&args[1..]));
    }
    if !["setup", "doctor", "uninstall", "example"].contains(&orden) {
        return None;
    }
    let json = args.iter().any(|a| a == "--json");
    let hecho = (|| {
        let mal = || Fallo::new("incorrect_usage", USO);
        let (mut pedido, mut carpeta) = (Pedido::default(), None);
        let mut resto = args[1..].iter();
        while let Some(a) = resto.next() {
            match (orden, a.to_str()) {
                (_, Some("--json")) => {}
                ("setup", Some("--yes")) => pedido.si = true,
                ("setup", Some("--bambu")) => {
                    let r = PathBuf::from(resto.next().ok_or_else(mal)?);
                    pedido.bambu = Some(std::path::absolute(&r).unwrap_or(r));
                }
                ("example", _) if carpeta.is_none() && !a.to_string_lossy().starts_with('-') => {
                    carpeta = Some(PathBuf::from(a));
                }
                _ => return Err(mal()),
            }
        }
        match orden {
            "setup" => {
                let mut voz = Voz::new(json);
                let i = preparar(&mut voz, &pedido)?;
                let texto = despues(&Datos::del_entorno()?, &i);
                Ok((
                    0,
                    serde_json::json!({"step": "ready", "text": texto, "installed": i}),
                    texto,
                ))
            }
            "doctor" => {
                let r = revisar();
                Ok((i32::from(!r.todo), r.a_json(), r.en_llano()))
            }
            "uninstall" => quitar().map(|t| (0, serde_json::json!({"text": t}), t)),
            _ => ejemplo(&carpeta.ok_or_else(mal)?).map(|t| (0, serde_json::json!({"text": t}), t)),
        }
    })();
    let (codigo, valor, texto) = hecho.unwrap_or_else(|f: Fallo| {
        let v = serde_json::json!({"error": f.codigo, "text": f.texto});
        (f.salida(), v, f.texto)
    });
    // Si quien lee ya se ha ido (`talos doctor | head`), se sale con su código igual.
    let _ = if json {
        writeln!(std::io::stdout(), "{valor}")
    } else if valor.get("error").is_some() {
        writeln!(std::io::stderr(), "{texto}")
    } else {
        writeln!(std::io::stdout(), "{}", texto.trim_end())
    };
    Some(codigo)
}

/// El fichero de ejecutores: `--executors <path>`, `TALOS_EXECUTORS` o, en el paquete, el que generó `talos setup`.
/// Su contenido, o por qué no se pudo leer.
fn leer_ejecutores(ruta: Option<PathBuf>) -> Result<Vec<u8>, String> {
    let dada = ruta.or_else(|| {
        std::env::var_os("TALOS_EXECUTORS")
            .filter(|v| !v.is_empty())
            .map(PathBuf::from)
    });
    let r = match dada {
        Some(r) => r,
        None => serie::ejecutores()?,
    };
    leer_acotado(&r, EJECUTORES_MAX, true)
        .map_err(|e| format!("{} could not be read: {e}", r.display()))
}

/// Las declaraciones de serie más las de `TALOS_EXTRA_COMMANDS`.
fn catalogo() -> Result<talos_contrato::Catalogo, Respuesta> {
    let extra = std::env::var_os("TALOS_EXTRA_COMMANDS")
        .filter(|v| !v.is_empty())
        .map(PathBuf::from);
    ordenes::catalogo(extra.as_deref())
}

/// Los argumentos de una orden: JSON estricto (sin claves repetidas ni números con pérdida, B6).
fn leer_argumentos(ruta: &OsString) -> Result<serde_json::Value, Respuesta> {
    let invalidos = |m: String| Respuesta::error("invalid_arguments", m);
    let bytes = if ruta == "-" {
        leer_hasta(std::io::stdin(), PETICION_MAX).map_err(|e| {
            invalidos(format!(
                "The arguments could not be read from standard input: {e}"
            ))
        })?
    } else {
        leer_acotado(std::path::Path::new(ruta), PETICION_MAX, true).map_err(|e| {
            invalidos(format!(
                "The arguments {} could not be read: {e}",
                PathBuf::from(ruta).display()
            ))
        })?
    };
    let texto = std::str::from_utf8(&bytes)
        .map_err(|_| invalidos("The arguments are not UTF-8 text.".into()))?;
    let valor = serde_json::from_str(texto)
        .map_err(|e| invalidos(format!("The arguments are not valid JSON: {e}")))?;
    talos_contrato::estricto::comprobar(texto)
        .map_err(|e| invalidos(format!("In the arguments, {e}.")))?;
    Ok(valor)
}

/// `talos <command> <arguments.json | -> [--wait S] [--until-done] [--retry] [--executors <path>]`.
fn orden_generica(args: &[OsString]) -> Result<Respuesta, Respuesta> {
    let uso = || Respuesta::error("incorrect_usage", USO);
    let nombre = texto(&args[0])?;
    let mut argumentos: Option<&OsString> = None;
    let mut esperar = Duration::ZERO;
    let mut con_esperar = false;
    let mut hasta_acabar = false;
    let mut reintentar = false;
    let mut ejecutores: Option<PathBuf> = None;
    let mut resto = args[1..].iter();
    while let Some(a) = resto.next() {
        if a == "--wait" {
            esperar = leer_espera(resto.next().ok_or_else(uso)?)?;
            con_esperar = true;
        } else if a == "--until-done" {
            hasta_acabar = true;
        } else if a == "--retry" {
            reintentar = true;
        } else if a == "--executors" {
            ejecutores = Some(PathBuf::from(resto.next().ok_or_else(uso)?));
        } else if argumentos.is_none() && !a.to_string_lossy().starts_with("--") {
            argumentos = Some(a);
        } else {
            return Err(uso());
        }
    }
    if con_esperar && hasta_acabar {
        return Err(Respuesta::error(
            "incorrect_usage",
            "--wait and --until-done do not go together: one waits at most S seconds, the other until the receipt.",
        ));
    }
    let argumentos = argumentos.ok_or_else(uso)?;
    let cat = catalogo()?;
    if cat.buscar(nombre).is_none() {
        // El mismo error que da `llamar`, sin leer antes los argumentos.
        let here = CarpetaBase::abrir(Path::new(".")).ok();
        return Ok(or_old_project(
            ordenes::no_declarada(&cat, nombre),
            here.as_ref(),
        ));
    }
    let valor = leer_argumentos(argumentos)?;
    let n = nucleo()?;
    let cwd = std::env::current_dir().map_err(|e| {
        Respuesta::error(
            "internal_failure",
            format!("There is no current folder: {e}"),
        )
    })?;
    Ok(ordenes::llamar(
        &n,
        &cat,
        Llamada {
            orden: nombre,
            argumentos: &valor,
            carpeta_base: &cwd,
            raices: None,
            ejecutores: leer_ejecutores(ejecutores),
            reintentar,
            esperar,
            hasta_acabar,
        },
    ))
}

/// `talos stages <project>` (D-096): solo lee. La carpeta de estado es la de las demás órdenes; si no existe no se
/// crea, y los recibos salen sin contrastar.
fn etapas(proyecto: PathBuf) -> Result<Respuesta, Respuesta> {
    let estado = carpeta_estado(|k| std::env::var_os(k))
        .map_err(|e| Respuesta::error("invalid_state_folder", e))?;
    let (carpeta, estado) = abrir_carpetas(&Config {
        proyecto,
        estado: estado.join("jobs").is_dir().then_some(estado),
        origenes: vec![],
        puerto: 0,
    })
    .map_err(|m| Respuesta::error("incorrect_usage", m))?;
    if let Some(said) = carpeta.old_project() {
        return Err(old_project::answer(said));
    }
    let catalogo = catalogo()?;
    let versiones = catalogo
        .ordenes()
        .iter()
        .map(|o| (o.declaracion.nombre.clone(), o.declaracion.version.clone()))
        .collect();
    let proyecto = Proyecto::new(carpeta, estado, versiones);
    let r = talos_ventana::etapas::estado(&proyecto, catalogo.ordenes());
    vaciar_registro(Duration::from_secs(1));
    r.map(Respuesta::Explicacion).map_err(|f| {
        Respuesta::error(
            "internal_failure",
            format!("The project folder cannot be read ({f:?})."),
        )
    })
}

/// `--wait S`: segundos de 0 a 30.
fn leer_espera(a: &OsString) -> Result<Duration, Respuesta> {
    let segundos: f64 = texto(a)?
        .parse()
        .map_err(|_| Respuesta::error("incorrect_usage", USO))?;
    if !(0.0..=ESPERA_MAX.as_secs_f64()).contains(&segundos) {
        return Err(Respuesta::error(
            "incorrect_usage",
            "--wait goes from 0 to 30 seconds.",
        ));
    }
    Ok(Duration::from_secs_f64(segundos))
}

fn ejecutar(args: &[OsString]) -> Respuesta {
    match intentar(args) {
        Ok(r) | Err(r) => r,
    }
}

fn intentar(args: &[OsString]) -> Result<Respuesta, Respuesta> {
    let uso = || Respuesta::error("incorrect_usage", USO);
    let orden = args.first().ok_or_else(uso)?;
    match texto(orden)? {
        "submit" => {
            let mut peticion: Option<&OsString> = None;
            let mut reintentar = false;
            let mut ejecutores: Option<PathBuf> = None;
            let mut resto = args[1..].iter();
            while let Some(a) = resto.next() {
                if a == "--executors" {
                    ejecutores = Some(PathBuf::from(resto.next().ok_or_else(uso)?));
                } else if a == "--retry" {
                    reintentar = true;
                } else if peticion.is_none() {
                    peticion = Some(a);
                } else {
                    return Err(uso());
                }
            }
            let peticion = peticion.ok_or_else(uso)?;
            // Con tope y solo ficheros regulares (B2): ni un FIFO cuelga ni /dev/zero llena la memoria.
            let bytes = if peticion == "-" {
                leer_hasta(std::io::stdin(), PETICION_MAX).map_err(|e| {
                    Respuesta::error(
                        "invalid_request",
                        format!("The request could not be read from standard input: {e}"),
                    )
                })?
            } else {
                leer_acotado(std::path::Path::new(peticion), PETICION_MAX, true).map_err(|e| {
                    Respuesta::error(
                        "invalid_request",
                        format!(
                            "The request {} could not be read: {e}",
                            PathBuf::from(peticion).display()
                        ),
                    )
                })?
            };
            let ejecutores = leer_ejecutores(ejecutores);
            let n = nucleo()?;
            let cwd = std::env::current_dir().map_err(|e| {
                Respuesta::error(
                    "internal_failure",
                    format!("There is no current folder: {e}"),
                )
            })?;
            Ok(lanzar(
                &n,
                Lanzamiento {
                    peticion: &bytes,
                    ejecutores,
                    cwd: &cwd,
                    base: None,
                    catalogo: &catalogo()?,
                    raices: None,
                    reintentar,
                },
            ))
        }
        "status" => {
            let mut id: Option<&str> = None;
            let mut esperar = Duration::ZERO;
            let mut resto = args[1..].iter();
            while let Some(a) = resto.next() {
                if a == "--wait" {
                    let s = texto(resto.next().ok_or_else(uso)?)?;
                    let segundos: f64 = s.parse().map_err(|_| uso())?;
                    if !(0.0..=ESPERA_MAX.as_secs_f64()).contains(&segundos) {
                        return Err(Respuesta::error(
                            "incorrect_usage",
                            "--wait goes from 0 to 30 seconds.",
                        ));
                    }
                    esperar = Duration::from_secs_f64(segundos);
                } else if id.is_none() {
                    id = Some(texto(a)?);
                } else {
                    return Err(uso());
                }
            }
            let id = id.ok_or_else(uso)?;
            Ok(consulta::estado(&nucleo()?, id, esperar))
        }
        "cancel" => {
            let [_, id] = args else { return Err(uso()) };
            Ok(consulta::cancelar(&nucleo()?, texto(id)?))
        }
        "explain" => {
            let mut orden: Option<&str> = None;
            let mut detalle: Option<&str> = None;
            let mut ejecutores: Option<PathBuf> = None;
            let mut resto = args[1..].iter();
            while let Some(a) = resto.next() {
                if a == "--executors" {
                    ejecutores = Some(PathBuf::from(resto.next().ok_or_else(uso)?));
                } else if a == "--detail" && detalle.is_none() {
                    detalle = Some(texto(resto.next().ok_or_else(uso)?)?);
                } else if orden.is_none() {
                    orden = Some(texto(a)?);
                } else {
                    return Err(uso());
                }
            }
            Ok(ordenes::explicar(
                &catalogo()?,
                &leer_ejecutores(ejecutores),
                orden,
                detalle,
            ))
        }
        "stages" => {
            let [_, proyecto] = args else {
                return Err(uso());
            };
            etapas(PathBuf::from(proyecto))
        }
        _ if args.len() >= 2 => orden_generica(args),
        _ => Err(uso()),
    }
}
