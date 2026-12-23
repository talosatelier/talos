//! El servicio MCP: una herramienta por orden declarada con ejecutor, más `estado`, `cancelar` y `explicar`. La
//! lista se fija al arrancar y no cambia (D-007). Ninguna llamada espera más de 30 s (D-025).

use std::ffi::OsString;
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::time::Duration;

use rmcp::model::{
    CallToolRequestParams, CallToolResponse, CallToolResult, ContentBlock, Implementation,
    ListToolsResult, PaginatedRequestParams, ServerCapabilities, ServerConfig, Tool,
    ToolAnnotations,
};
use rmcp::service::{RequestContext, RoleServer};
use rmcp::transport::async_rw::AsyncRwTransport;
use rmcp::transport::stdio_pipes;
use rmcp::{ErrorData as McpError, ServerHandler, ServiceExt};
use serde_json::{json, Map, Value};

use talos_contrato::{Catalogo, Orden, FORMATO_RECIBO};
use talos_nucleo::consulta::{self, ESPERA_MAX};
use talos_nucleo::corto;
use talos_nucleo::disco::leer_acotado;
use talos_nucleo::lanzar::Raiz;
use talos_nucleo::ordenes::{self, Llamada, DETALLES};
use talos_nucleo::reloj::RelojSistema;
use talos_nucleo::rutas::{carpeta_estado, Rutas};
use talos_nucleo::trabajo::Respuesta;
use talos_nucleo::{Nucleo, EJECUTORES_MAX};

/// Las herramientas propias del adaptador, además de una por orden.
pub const FIJAS: [&str; 3] = ["estado", "cancelar", "explicar"];
/// `esperar_s` cuando no se da.
pub const ESPERA_POR_DEFECTO: Duration = Duration::from_secs(25);
/// Partes del recibo que se pueden pedir en una llamada.
const DETALLE_MAX: usize = 32;
/// Lo que se añade al estado «en curso» para el agente: cómo seguir.
pub const QUE_HACER: &str =
    "No receipt yet: call the estado tool with this id_trabajo (esperar_s up to 30). The job goes on even if the \
     client or this server closes.";

/// Lo que se lee al arrancar. Si algo no vale, no se sirve nada.
pub struct Config {
    catalogo: Catalogo,
    herramientas: Vec<Tool>,
    /// El fichero de ejecutores tal como se leyó al arrancar (D-033): no se vuelve a leer.
    ejecutores: Result<Vec<u8>, String>,
    raiz_estado: PathBuf,
    /// Las raíces permitidas, ya resueltas (D-029): toda `carpeta_base` tiene que quedar dentro de una.
    raices: Vec<Raiz>,
    /// La ruta de `systemd-run` al arrancar (D-039); `None` si no estaba en el PATH.
    systemd_run: Option<PathBuf>,
    /// La de `fusermount3` (o `fusermount`) al arrancar, con la que se desmonta lo que deja un trabajo (D-036).
    fusermount: Option<PathBuf>,
}

fn uso() -> Respuesta {
    Respuesta::error(
        "uso_incorrecto",
        "usage: talos-mcp [--ejecutores <path>] [--raiz <folder>]… (or TALOS_EJECUTORES); MCP server over stdio. \
         Without --raiz, the only allowed root is the folder it starts in.",
    )
}

/// Carpetas del sistema que no pueden ser (ni contener) una raíz: no son de ningún proyecto.
const SIN_RAIZ: [&str; 3] = ["/proc", "/sys", "/dev"];

/// Las raíces de `--raiz` (o la carpeta actual si no hay ninguna), resueltas. Una que no existe, que no es una
/// carpeta, que es `/` o que queda dentro de `/proc`, `/sys` o `/dev` no deja arrancar (D-029).
fn resolver_raices(dadas: Vec<PathBuf>) -> Result<Vec<Raiz>, Respuesta> {
    let dadas = if dadas.is_empty() {
        vec![std::env::current_dir().map_err(|e| {
            Respuesta::error(
                "uso_incorrecto",
                format!(
                    "Without --raiz, the root is the current folder, and it cannot be read: {e}"
                ),
            )
        })?]
    } else {
        dadas
    };
    let mut raices = Vec::new();
    for dada in dadas {
        let mal = |por: String| {
            Respuesta::error(
                "uso_incorrecto",
                format!(
                    "The allowed root {} is not valid: {por}. A root is the folder of a project (--raiz <folder>).",
                    dada.display()
                ),
            )
        };
        let real = std::fs::canonicalize(&dada).map_err(|e| mal(format!("{e}")))?;
        if !real.is_dir() {
            return Err(mal("it is not a folder".into()));
        }
        if real == Path::new("/") || SIN_RAIZ.iter().any(|s| real.starts_with(s)) {
            return Err(mal(format!(
                "it resolves to {}, and it cannot be / or be inside {}",
                real.display(),
                SIN_RAIZ.join(", ")
            )));
        }
        // D-038: abierta ya; las carpetas base se abren bajando desde este descriptor.
        raices.push(Raiz::abrir(&dada).map_err(|e| mal(format!("it cannot be opened ({e})")))?);
    }
    Ok(raices)
}

impl Config {
    pub fn cargar(args: &[OsString]) -> Result<Config, Respuesta> {
        let mut ejecutores: Option<OsString> = None;
        let mut raices: Vec<PathBuf> = vec![];
        let mut resto = args.iter();
        while let Some(a) = resto.next() {
            if a == "--ejecutores" && ejecutores.is_none() {
                ejecutores = Some(resto.next().cloned().ok_or_else(uso)?);
            } else if a == "--raiz" {
                raices.push(PathBuf::from(resto.next().ok_or_else(uso)?));
            } else {
                return Err(uso());
            }
        }
        let abiertas = resolver_raices(raices)?;
        let raices: Vec<PathBuf> = abiertas.iter().map(|r| r.ruta.clone()).collect();
        sin_home_en_las_raices(&raices)?;
        path_fuera_de_las_raices(&raices)?;
        // Los textos con los que se nombra cada raíz (como se dio y resuelta), para las comprobaciones de D-039 (3).
        let textos: Vec<String> = abiertas
            .iter()
            .flat_map(|r| [r.dada.clone(), r.ruta.clone()])
            .filter_map(|p| p.to_str().map(String::from))
            .collect();
        entorno_del_servidor_fuera_de_las_raices(&raices, &textos)?;
        // `systemd-run` se ejecuta por la ruta que tenía al arrancar, comprobada (D-039).
        let systemd_run = match buscar_en_el_path("systemd-run") {
            Some(ruta) => {
                fuera_de_las_raices(&ruta, &raices).map_err(|por| {
                    Respuesta::error(
                        "uso_incorrecto",
                        format!(
                            "systemd-run ({}): {por}. Start with --raiz <project folder>.",
                            ruta.display()
                        ),
                    )
                })?;
                Some(ruta)
            }
            None => None,
        };
        // D-036: con lo que se desmonta lo que deja un trabajo, igual que `systemd-run`.
        let fusermount =
            match buscar_en_el_path("fusermount3").or_else(|| buscar_en_el_path("fusermount")) {
                Some(ruta) => {
                    fuera_de_las_raices(&ruta, &raices).map_err(|por| {
                        Respuesta::error(
                            "uso_incorrecto",
                            format!(
                                "{}: {por}. Start with --raiz <project folder>.",
                                ruta.display()
                            ),
                        )
                    })?;
                    Some(ruta)
                }
                None => None,
            };
        let exe = std::env::current_exe().map_err(|e| {
            Respuesta::error(
                "fallo_interno",
                format!("The location of the talos-mcp binary is unknown: {e}"),
            )
        })?;
        fuera_de_las_raices(&exe, &raices).map_err(|por| {
            Respuesta::error(
                "uso_incorrecto",
                format!(
                    "The server's binary {}: {por}. Whoever writes there would change what the server runs. Install \
                     it outside the project, or start with --raiz <project folder> without the binary inside.",
                    exe.display()
                ),
            )
        })?;
        let raiz_estado = carpeta_estado(|k| std::env::var_os(k))
            .map_err(|e| Respuesta::error("carpeta_estado_invalida", e))?;
        // Si aún no existe, se mira su primer antecesor que exista: es donde se creará.
        let existente = primer_antecesor_que_existe(&raiz_estado);
        fuera_de_las_raices(existente, &raices).map_err(|por| {
            Respuesta::error(
                "carpeta_estado_invalida",
                format!(
                    "The state folder {} (checked at {}): {por}. Whoever writes there could forge receipts and \
                     change what the server runs. Set TALOS_ESTADO to a folder outside the project (the default is \
                     ~/.local/state/talos), or start with --raiz <project folder>.",
                    raiz_estado.display(),
                    existente.display()
                ),
            )
        })?;
        // D-039 (2): y al revés, ninguna raíz dentro de la carpeta de estado (si ya existe).
        if let Ok(estado_real) = std::fs::canonicalize(&raiz_estado) {
            if let Some(raiz) = raices.iter().find(|r| r.starts_with(&estado_real)) {
                return Err(Respuesta::error(
                    "carpeta_estado_invalida",
                    format!(
                        "The state folder {} (resolved, {}) contains the allowed root {}: whoever writes in the root \
                         would write in the state (receipts, what the server runs). Put the root outside the state \
                         folder (--raiz <project folder>) or set TALOS_ESTADO to another folder.",
                        raiz_estado.display(),
                        estado_real.display(),
                        raiz.display()
                    ),
                ));
            }
        }
        let ejecutores = ejecutores
            .or_else(|| std::env::var_os("TALOS_EJECUTORES").filter(|v| !v.is_empty()))
            .map(PathBuf::from)
            .map_or_else(talos_instalacion::serie::ejecutores, Ok)
            .map_err(|por| {
                Respuesta::error(
                    "ejecutores_invalidos",
                    format!("Invalid executors file: {por}."),
                )
            })?;
        fuera_de_las_raices(&ejecutores, &raices).map_err(|por| {
            Respuesta::error(
                "ejecutores_invalidos",
                format!(
                    "Invalid executors file for the MCP server, {}: {por}.",
                    ejecutores.display()
                ),
            )
        })?;
        // D-033: se lee una vez; lo que se cambie después no cuenta hasta reiniciar el servidor.
        let bytes_ejecutores = leer(&ejecutores);
        let mut ej = ordenes::leer_ejecutores(&bytes_ejecutores)?;
        for (orden, ejecutor) in ej.ordenes.iter_mut() {
            let resuelto = argv_fuera_de_las_raices(&ejecutor.argv, &raices, &textos, &raiz_estado)
                .and_then(|r| {
                    entorno_fuera_de_las_raices(&ejecutor.entorno, &raices, &textos).map(|()| r)
                })
                .map_err(|por| {
                Respuesta::error(
                    "ejecutores_invalidos",
                    format!(
                        "Invalid executors file for the MCP server: in the argv of `{orden}`, {por}. What a command \
                         runs goes outside the roots (or start with --raiz <project folder> without that inside)."
                    ),
                )
            })?;
            // D-039: el programa buscado en el PATH se ejecuta por la ruta que tenía al arrancar.
            if let Some(ruta) = resuelto.as_deref().and_then(Path::to_str) {
                ejecutor.argv[0] = ruta.to_string();
            }
        }
        let bytes_ejecutores =
            Ok(serde_json::to_vec(&ej).expect("the executors always convert to JSON"));
        let extra = std::env::var_os("TALOS_ORDENES_EXTRA")
            .filter(|v| !v.is_empty())
            .map(PathBuf::from);
        if let Some(dir) = &extra {
            fuera_de_las_raices(dir, &raices).map_err(|por| {
                Respuesta::error(
                    "declaraciones_invalidas",
                    format!(
                        "The TALOS_ORDENES_EXTRA folder {} is not valid for the MCP server: {por}.",
                        dir.display()
                    ),
                )
            })?;
        }
        let catalogo = ordenes::catalogo(extra.as_deref())?;
        let mut herramientas: Vec<Tool> = ordenes::para_mcp(&catalogo, &ej, FIJAS.len())?
            .ordenes
            .into_iter()
            .map(|o| herramienta_de_orden(o, &raices))
            .collect();
        herramientas.extend(herramientas_fijas());
        Ok(Config {
            catalogo,
            herramientas,
            ejecutores: bytes_ejecutores,
            raiz_estado,
            raices: abiertas,
            systemd_run,
            fusermount,
        })
    }

    pub fn nombres(&self) -> Vec<&str> {
        self.herramientas.iter().map(|t| t.name.as_ref()).collect()
    }
}

/// D-033: lo que configura qué ejecuta el servidor (el fichero de ejecutores y `TALOS_ORDENES_EXTRA`) va con ruta
/// absoluta y fuera de las raíces permitidas, donde escribe el agente. Se mira la ruta resuelta y también la carpeta
/// en la que está (un enlace dentro de una raíz no vale aunque apunte fuera). `Err` dice por qué.
fn fuera_de_las_raices(ruta: &Path, raices: &[PathBuf]) -> Result<(), String> {
    if !ruta.is_absolute() {
        return Err("it has to be an absolute path".into());
    }
    let resuelta =
        std::fs::canonicalize(ruta).map_err(|e| format!("it cannot be resolved ({e})"))?;
    let carpeta = ruta
        .parent()
        .and_then(|p| std::fs::canonicalize(p).ok())
        .unwrap_or_else(|| resuelta.clone());
    for raiz in raices {
        if resuelta.starts_with(raiz) || carpeta.starts_with(raiz) {
            return Err(format!(
                "it is inside the allowed root {} (where the caller writes): it has to be outside the roots",
                raiz.display()
            ));
        }
    }
    // T1: también cada enlace de la cadena, salto a salto (el servidor la vuelve a seguir en cada uso).
    for enlace in enlaces_de_la_cadena(ruta)? {
        if let Some(raiz) = raices.iter().find(|r| enlace.starts_with(r)) {
            return Err(format!(
                "it goes through the link {}, which is inside the allowed root {} (where the caller writes and could \
                 redirect it): no link in the chain can be inside a root",
                enlace.display(),
                raiz.display()
            ));
        }
    }
    Ok(())
}

/// Dónde está (ya resuelto lo de antes) cada enlace simbólico que se sigue para llegar de `ruta` (absoluta) a su
/// destino, en orden, como lo resolvería el sistema. Lo que no existe se toma tal cual. Más de 40 saltos: error.
fn enlaces_de_la_cadena(ruta: &Path) -> Result<Vec<PathBuf>, String> {
    use std::collections::VecDeque;
    use std::path::Component;
    fn trozos(p: &Path) -> impl Iterator<Item = OsString> + '_ {
        p.components().filter_map(|c| match c {
            Component::Normal(s) => Some(s.to_os_string()),
            Component::ParentDir => Some("..".into()),
            _ => None,
        })
    }
    let mut hecho = PathBuf::from("/");
    let mut quedan: VecDeque<OsString> = trozos(ruta).collect();
    let mut enlaces = vec![];
    while let Some(trozo) = quedan.pop_front() {
        if trozo == ".." {
            hecho.pop();
            continue;
        }
        let siguiente = hecho.join(&trozo);
        match std::fs::symlink_metadata(&siguiente) {
            Ok(m) if m.file_type().is_symlink() => {
                if enlaces.len() >= 40 {
                    return Err("it has more than 40 chained links".into());
                }
                let destino = std::fs::read_link(&siguiente).map_err(|e| {
                    format!("the link {} cannot be read ({e})", siguiente.display())
                })?;
                enlaces.push(siguiente);
                if destino.is_absolute() {
                    hecho = PathBuf::from("/");
                }
                for t in trozos(&destino).collect::<Vec<_>>().into_iter().rev() {
                    quedan.push_front(t);
                }
            }
            _ => hecho = siguiente,
        }
    }
    Ok(enlaces)
}

/// D-037: ninguna raíz puede contener el `HOME` del servidor, que heredan los trabajadores (configuración y código
/// que cargan solos, como el sitio de usuario de Python).
fn sin_home_en_las_raices(raices: &[PathBuf]) -> Result<(), Respuesta> {
    let Some(home) = std::env::var_os("HOME").filter(|h| !h.is_empty()) else {
        return Ok(());
    };
    let dado = PathBuf::from(&home);
    let resuelto = std::fs::canonicalize(&dado).unwrap_or_else(|_| dado.clone());
    match raices.iter().find(|r| resuelto.starts_with(r) || dado.starts_with(r)) {
        Some(raiz) => Err(Respuesta::error(
            "uso_incorrecto",
            format!(
                "The allowed root {} contains the server's HOME ({}): that is where the configuration and code that \
                 the server and the workers load are. Start with --raiz <project folder>.",
                raiz.display(),
                dado.display()
            ),
        )),
        None => Ok(()),
    }
}

/// La propia ruta si existe; si no, su primer antecesor que exista (donde se crearía).
fn primer_antecesor_que_existe(ruta: &Path) -> &Path {
    let mut existente = ruta;
    while std::fs::symlink_metadata(existente).is_err() {
        match existente.parent() {
            Some(p) => existente = p,
            None => break,
        }
    }
    existente
}

/// Quita `.` y resuelve `..` sobre el texto (sin tocar el disco).
fn normalizar(ruta: &Path) -> PathBuf {
    use std::path::Component;
    let mut n = PathBuf::new();
    for c in ruta.components() {
        match c {
            Component::ParentDir => {
                n.pop();
            }
            Component::CurDir => {}
            otro => n.push(otro),
        }
    }
    n
}

/// D-037: el programa de un ejecutor y cada argumento que sea una ruta, fuera de las raíces. Sin `/`, el programa se
/// busca en el PATH del servidor (que es el del trabajador), y las carpetas del PATH que se miran antes de
/// encontrarlo también tienen que quedar fuera (un fichero puesto después en una de ellas ganaría). Una ruta relativa
/// va relativa a la carpeta de salida del trabajo (`<estado>/trabajos/<id>/salida`): si sale de ella, se mira donde
/// cae. Una ruta que aún no existe se mira por su primer antecesor que exista (donde se podría crear).
fn argv_fuera_de_las_raices(
    argv: &[String],
    raices: &[PathBuf],
    textos: &[String],
    raiz_estado: &Path,
) -> Result<Option<PathBuf>, String> {
    let programa = argv.first().map(String::as_str).unwrap_or_default();
    let mut resuelto = None;
    if !programa.contains('/') {
        let candidato = buscar_en_el_path(programa).ok_or_else(|| {
            format!(
                "the program “{programa}” is not on the server's PATH: there is no way to check where it is"
            )
        })?;
        fuera_de_las_raices(&candidato, raices)
            .map_err(|e| format!("the program “{programa}” ({}): {e}", candidato.display()))?;
        resuelto = Some(candidato);
    }
    let salida = raiz_estado.join("trabajos").join("<id>").join("salida");
    for (i, arg) in argv.iter().enumerate() {
        // D-039 (3), contra descuidos: un argumento que nombra una raíz como texto (`--guion=<raíz>/w.py`,
        // `-c "…<raíz>/…"`). Lo que el argv manda hacer no se interpreta (límite de D-039).
        if let Some(raiz) = nombra_una_raiz(arg, textos) {
            return Err(format!("“{arg}” names the allowed root {raiz}"));
        }
        if !arg.contains('/') {
            continue;
        }
        if i == 0 && !arg.starts_with('/') {
            return Err(format!(
                "the program “{arg}” is a relative path (it would be looked up from each job's output folder): it \
                 has to be absolute or a name on the PATH"
            ));
        }
        let ruta = normalizar(&salida.join(arg));
        if ruta.starts_with(&salida) {
            continue;
        }
        if i == 0 && std::fs::symlink_metadata(&ruta).is_err() {
            return Err(format!("the program “{arg}” does not exist"));
        }
        fuera_de_las_raices(primer_antecesor_que_existe(&ruta), raices)
            .map_err(|e| format!("“{arg}” ({}): {e}", ruta.display()))?;
    }
    Ok(resuelto)
}

/// La raíz que `texto` nombra (su ruta seguida de fin, «/» o algo que no puede seguir un nombre de carpeta), si nombra
/// alguna: `<raíz>x` no es la raíz.
fn nombra_una_raiz<'a>(texto: &str, raices: &'a [String]) -> Option<&'a str> {
    raices.iter().map(String::as_str).find(|raiz| {
        texto.match_indices(raiz).any(|(i, _)| {
            texto[i + raiz.len()..]
                .chars()
                .next()
                .is_none_or(|c| !(c.is_alphanumeric() || matches!(c, '_' | '-' | '.')))
        })
    })
}

/// D-039 (3): las variables que un ejecutor pasa al trabajador (`entorno`), con el valor que tienen en el entorno del
/// servidor, no pueden nombrar una raíz: ni como texto ni con una ruta absoluta que resuelva dentro (T2: un alias de
/// fuera que apunta a la raíz).
fn entorno_fuera_de_las_raices(
    entorno: &[String],
    raices: &[PathBuf],
    textos: &[String],
) -> Result<(), String> {
    for nombre in entorno {
        let Some(valor) = std::env::var_os(nombre) else {
            continue;
        };
        let valor = valor.to_string_lossy();
        if let Some(raiz) = nombra_una_raiz(&valor, textos) {
            return Err(format!(
                "the variable {nombre} of its environment is “{valor}” and names the allowed root {raiz}"
            ));
        }
        for trozo in valor.split([':', ' ']).filter(|t| t.starts_with('/')) {
            fuera_de_las_raices(primer_antecesor_que_existe(Path::new(trozo)), raices).map_err(
                |e| {
                    format!(
                        "the variable {nombre} of its environment is “{valor}”, and {trozo}: {e}"
                    )
                },
            )?;
        }
    }
    Ok(())
}

/// D-039 (3): `LD_PRELOAD`, `LD_LIBRARY_PATH`, `LD_AUDIT` (T2) y `PYTHONPATH` del servidor (las heredan el supervisor
/// y, la última, el trabajador si su ejecutor la pide) no pueden nombrar nada de dentro de una raíz: ni como texto ni
/// una ruta absoluta que resuelva dentro.
fn entorno_del_servidor_fuera_de_las_raices(
    raices: &[PathBuf],
    textos: &[String],
) -> Result<(), Respuesta> {
    for nombre in ["LD_PRELOAD", "LD_LIBRARY_PATH", "LD_AUDIT", "PYTHONPATH"] {
        let Some(valor) = std::env::var_os(nombre) else {
            continue;
        };
        let valor = valor.to_string_lossy().into_owned();
        let mal = |por: String| {
            Respuesta::error(
                "uso_incorrecto",
                format!(
                    "The server's {nombre} is “{valor}”, and {por}. It would load code from where the agent writes. \
                     Remove it from the environment the server starts with, or start with --raiz <project folder> \
                     without that inside."
                ),
            )
        };
        if let Some(raiz) = nombra_una_raiz(&valor, textos) {
            return Err(mal(format!("it names the allowed root {raiz}")));
        }
        for trozo in valor.split([':', ' ']).filter(|t| t.starts_with('/')) {
            fuera_de_las_raices(primer_antecesor_que_existe(Path::new(trozo)), raices)
                .map_err(|e| mal(format!("{trozo}: {e}")))?;
        }
    }
    Ok(())
}

/// El primer `<carpeta del PATH>/<programa>` ejecutable, como lo buscaría `execvp` (sin resolver enlaces: el nombre
/// con el que se ejecuta no cambia). Solo carpetas absolutas: las demás no dejan arrancar (D-039).
fn buscar_en_el_path(programa: &str) -> Option<PathBuf> {
    let path = std::env::var_os("PATH")?;
    std::env::split_paths(&path)
        .filter(|d| d.is_absolute())
        .map(|d| d.join(programa))
        .find(|c| es_ejecutable(c))
}

/// D-039 (1): ninguna carpeta del PATH del servidor —que heredan el supervisor y el trabajador— puede quedar dentro de
/// una raíz (resuelta, o su primer antecesor que exista si no existe), y una entrada vacía o relativa no vale: lo que
/// el servidor y los trabajadores ejecutan por su nombre saldría de donde escribe el agente.
fn path_fuera_de_las_raices(raices: &[PathBuf]) -> Result<(), Respuesta> {
    let Some(path) = std::env::var_os("PATH") else {
        return Ok(());
    };
    let lista = raices
        .iter()
        .map(|r| r.display().to_string())
        .collect::<Vec<_>>()
        .join(", ");
    for dir in std::env::split_paths(&path) {
        if !dir.is_absolute() {
            return Err(Respuesta::error(
                "uso_incorrecto",
                format!(
                    "The entry “{}” of the server's PATH is empty or relative: it would be looked up from each job's \
                     folder and there is no way to check that it is outside the allowed roots ({lista}). Remove it \
                     from the PATH the server starts with.",
                    dir.display()
                ),
            ));
        }
        fuera_de_las_raices(primer_antecesor_que_existe(&dir), raices).map_err(|por| {
            Respuesta::error(
                "uso_incorrecto",
                format!(
                    "The folder {} of the server's PATH: {por}. What the server and the workers run by name \
                     (systemd-run, the interpreter of a “#!/usr/bin/env …”) would come from there. Remove it from \
                     the PATH (e.g. deactivate the project's virtual environment) or start with --raiz <project \
                     folder>.",
                    dir.display()
                ),
            )
        })?;
    }
    Ok(())
}

fn es_ejecutable(ruta: &Path) -> bool {
    use std::os::unix::fs::PermissionsExt;
    std::fs::metadata(ruta).is_ok_and(|m| m.is_file() && m.permissions().mode() & 0o111 != 0)
}

/// El fichero de ejecutores, con tope; solo al arrancar (D-033).
fn leer(ruta: &Path) -> Result<Vec<u8>, String> {
    leer_acotado(ruta, EJECUTORES_MAX, true)
        .map_err(|e| format!("{} could not be read: {e}", ruta.display()))
}

fn objeto(v: Value) -> Arc<Map<String, Value>> {
    match v {
        Value::Object(m) => Arc::new(m),
        _ => Arc::new(Map::new()),
    }
}

fn campo_esperar() -> Value {
    json!({ "type": "number", "minimum": 0, "maximum": ESPERA_MAX.as_secs(), "default": ESPERA_POR_DEFECTO.as_secs(),
            "description": "How long to wait for the receipt, in seconds (0–30). If it has not finished, it comes \
                            back in progress with its id_trabajo, and you carry on with the estado tool." })
}

fn campo_id() -> Value {
    json!({ "type": "string", "pattern": "^[0-9a-f]{64}$",
            "description": "The id_trabajo the command returned." })
}

/// La herramienta de una orden: nombre, descripción y entrada de su declaración, más los campos del adaptador.
fn herramienta_de_orden(o: &Orden, raices: &[PathBuf]) -> Tool {
    let d = &o.declaracion;
    let mut esquema = d.entrada.as_object().cloned().unwrap_or_default();
    let propiedades = esquema.entry("properties").or_insert_with(|| json!({}));
    if let Value::Object(p) = propiedades {
        p.insert(
            "carpeta_base".into(),
            json!({ "type": "string",
                    "description": format!("Absolute folder that the paths in the file fields are relative to. It \
                                            has to be inside an allowed root of this server: {}.", raices.iter().map(|r| r.display().to_string())
                                                        .collect::<Vec<_>>().join(", ")) }),
        );
        p.insert("esperar_s".into(), campo_esperar());
        p.insert(
            "reintentar".into(),
            json!({ "type": "boolean", "default": false,
                    "description": "Run again a job that the core closed with a code that allows it (memoria, caida, \
                                    tiempo_agotado, cancelado…); with any other stored receipt it is an error." }),
        );
    }
    let requeridos = esquema.entry("required").or_insert_with(|| json!([]));
    if let Value::Array(r) = requeridos {
        r.push(json!("carpeta_base"));
    }
    let anotaciones = ToolAnnotations::new()
        .read_only(d.marcas.solo_lectura)
        .idempotent(d.marcas.idempotente)
        .open_world(false);
    Tool::new(
        d.nombre.clone(),
        d.descripcion.clone(),
        objeto(Value::Object(esquema)),
    )
    .with_annotations(anotaciones)
}

/// `detalle` de `estado`: las partes del recibo que se quieren enteras (D-098).
fn campo_detalle() -> Value {
    json!({ "type": ["string", "array"], "items": { "type": "string" }, "minItems": 1, "maxItems": DETALLE_MAX,
            "description": "The parts of the receipt you want whole, with the names in its al_detalle \
                            (`datos.uniones`, `umbrales`; from a long list, a range: `datos.uniones.0-39`). `todo`: \
                            the whole receipt." })
}

fn herramientas_fijas() -> Vec<Tool> {
    let solo_lectura = || ToolAnnotations::new().read_only(true).open_world(false);
    vec![
        Tool::new(
            "estado",
            "State of a job launched by a command: its short receipt if it has finished; if not, it waits at most \
             esperar_s (up to 30) and comes back in progress, with the latest progress. With detalle, the requested \
             parts of the receipt, whole.",
            objeto(json!({ "type": "object", "additionalProperties": false, "required": ["id_trabajo"],
                           "properties": { "id_trabajo": campo_id(), "esperar_s": campo_esperar(),
                                           "detalle": campo_detalle() } })),
        )
        .with_annotations(solo_lectura().idempotent(true)),
        Tool::new(
            "cancelar",
            "Cancels a job (queued or running) and returns its `cancelado` receipt, or the one it already had.",
            objeto(json!({ "type": "object", "additionalProperties": false, "required": ["id_trabajo"],
                           "properties": { "id_trabajo": campo_id() } })),
        )
        .with_annotations(
            ToolAnnotations::new()
                .read_only(false)
                .destructive(false)
                .idempotent(true)
                .open_world(false),
        ),
        Tool::new(
            "explicar",
            "Without orden: the commands that can be called. With orden: what is needed to call it (fields, which \
             ones are files, the codes it can end with). With detalle, one whole part.",
            objeto(json!({ "type": "object", "additionalProperties": false,
                           "properties": {
                               "orden": { "type": "string",
                                   "description": "Name of the command (as in the list of tools)." },
                               "detalle": { "type": "string", "enum": DETALLES,
                                   "description": "codigos: those of the command, with their sentence and what would \
                                                   make it work. datos: what each field of its receipt's datos is. \
                                                   conjunto: the fields of the assembly file it reads. \
                                                   codigos_nucleo: those common to all commands (orden is not \
                                                   needed)." } } })),
        )
        .with_annotations(solo_lectura().idempotent(true)),
    ]
}

#[derive(Clone)]
pub struct Servidor {
    config: Arc<Config>,
}

fn invalidos(mensaje: String) -> Respuesta {
    Respuesta::error("argumentos_invalidos", mensaje)
}

/// `esperar_s`: un número de 0 a 30; si falta, [`ESPERA_POR_DEFECTO`].
fn leer_esperar(v: Option<&Value>) -> Result<Duration, Respuesta> {
    match v {
        None => Ok(ESPERA_POR_DEFECTO),
        Some(n) => match n.as_f64() {
            Some(s) if (0.0..=ESPERA_MAX.as_secs_f64()).contains(&s) => {
                Ok(Duration::from_secs_f64(s))
            }
            _ => Err(invalidos(format!(
                "The field `esperar_s` is {n} and has to be a number from 0 to 30."
            ))),
        },
    }
}

/// `detalle` de `estado`: un nombre o una lista de nombres; `None` si falta.
fn leer_detalle(v: Option<&Value>) -> Result<Option<Vec<String>>, Respuesta> {
    let Some(v) = v else { return Ok(None) };
    let nombres = match v {
        Value::String(s) => Some(vec![s.clone()]),
        Value::Array(l) if (1..=DETALLE_MAX).contains(&l.len()) => {
            l.iter().map(|x| x.as_str().map(String::from)).collect()
        }
        _ => None,
    };
    nombres.map(Some).ok_or_else(|| {
        invalidos(format!(
            "The field `detalle` is {v} and has to be the name of a part of the receipt, or a list of 1 to \
             {DETALLE_MAX} names."
        ))
    })
}

/// Los argumentos de una herramienta fija: solo los campos que admite.
fn solo_campos(args: &Map<String, Value>, admitidos: &[&str]) -> Result<(), Respuesta> {
    match args.keys().find(|k| !admitidos.contains(&k.as_str())) {
        Some(k) => Err(invalidos(format!(
            "The field `{k}` does not belong to this tool: it accepts {}.",
            admitidos.join(", ")
        ))),
        None => Ok(()),
    }
}

fn texto_obligatorio<'a>(args: &'a Map<String, Value>, campo: &str) -> Result<&'a str, Respuesta> {
    match args.get(campo) {
        Some(Value::String(s)) => Ok(s),
        Some(otro) => Err(invalidos(format!(
            "The field `{campo}` is {otro} and has to be text."
        ))),
        None => Err(invalidos(format!(
            "The field `{campo}` is required and is missing."
        ))),
    }
}

impl Servidor {
    pub fn new(config: Config) -> Servidor {
        Servidor {
            config: Arc::new(config),
        }
    }

    fn nucleo(&self) -> Nucleo {
        let mut n = Nucleo::new(
            Rutas::new(self.config.raiz_estado.clone()),
            Box::new(RelojSistema),
        );
        if let Some(s) = std::env::var("TALOS_LATIDO_MAX_S")
            .ok()
            .and_then(|s| s.parse::<u64>().ok())
        {
            n.latido_max = Duration::from_secs(s.max(1));
        }
        n.gracia = talos_nucleo::gracia_del_entorno();
        n.systemd_run = self.config.systemd_run.clone();
        n.fusermount = self.config.fusermount.clone();
        n
    }

    /// Atiende una llamada (bloquea, como mucho ~30 s). `None` si la herramienta no existe.
    fn atender(&self, nombre: &str, mut args: Map<String, Value>) -> Option<CallToolResult> {
        let c = &self.config;
        // Las partes del recibo que se piden enteras (solo con `estado`).
        let mut detalle = None;
        let r = match nombre {
            "estado" => (|| {
                solo_campos(&args, &["id_trabajo", "esperar_s", "detalle"])?;
                let id = texto_obligatorio(&args, "id_trabajo")?;
                let esperar = leer_esperar(args.get("esperar_s"))?;
                detalle = leer_detalle(args.get("detalle"))?;
                let n = self.nucleo();
                consulta::visible_desde(&n, id, &c.raices)?;
                Ok(consulta::estado(&n, id, esperar))
            })(),
            "cancelar" => (|| {
                solo_campos(&args, &["id_trabajo"])?;
                let id = texto_obligatorio(&args, "id_trabajo")?;
                let n = self.nucleo();
                consulta::visible_desde(&n, id, &c.raices)?;
                Ok(consulta::cancelar(&n, id))
            })(),
            "explicar" => (|| {
                solo_campos(&args, &["orden", "detalle"])?;
                let texto = |campo: &str| match args.get(campo) {
                    None => Ok(None),
                    Some(_) => texto_obligatorio(&args, campo).map(Some),
                };
                Ok(ordenes::explicar(
                    &c.catalogo,
                    &c.ejecutores,
                    texto("orden")?,
                    texto("detalle")?,
                ))
            })(),
            _ if c.herramientas.iter().any(|t| t.name == nombre) => (|| {
                let carpeta = PathBuf::from(texto_obligatorio(&args, "carpeta_base")?);
                let esperar = leer_esperar(args.get("esperar_s"))?;
                let reintentar = match args.get("reintentar") {
                    None => false,
                    Some(Value::Bool(b)) => *b,
                    Some(otro) => {
                        return Err(invalidos(format!(
                            "The field `reintentar` is {otro} and has to be true or false."
                        )))
                    }
                };
                for campo in ["carpeta_base", "esperar_s", "reintentar"] {
                    args.remove(campo);
                }
                Ok(ordenes::llamar(
                    &self.nucleo(),
                    &c.catalogo,
                    Llamada {
                        orden: nombre,
                        argumentos: &Value::Object(args.clone()),
                        carpeta_base: &carpeta,
                        raices: Some(&c.raices),
                        ejecutores: c.ejecutores.clone(),
                        reintentar,
                        esperar,
                        hasta_acabar: false,
                    },
                ))
            })(),
            _ => return None,
        };
        Some(self.resultado(r.unwrap_or_else(|e| e), detalle.as_deref()))
    }

    /// El resultado MCP de una respuesta del núcleo. Un recibo, sea cual sea su veredicto, es una respuesta
    /// (`isError` falso) y va en corto, o las partes suyas que pide `detalle` (D-098); un error sin trabajo, `isError`
    /// verdadero. `structuredContent` es el JSON tal cual.
    fn resultado(&self, r: Respuesta, detalle: Option<&[String]>) -> CallToolResult {
        let (texto, error, v) = match &r {
            Respuesta::Recibo(recibo) => {
                let n = self.nucleo();
                match detalle {
                    None => (
                        recibo.mensaje.clone(),
                        false,
                        corto::en_corto(&n, &self.config.catalogo, recibo),
                    ),
                    Some(partes) => match corto::detalle(&n, recibo, partes) {
                        Ok(v) if v["formato"] == FORMATO_RECIBO => {
                            (recibo.mensaje.clone(), false, v)
                        }
                        Ok(v) => (v.to_string(), false, v),
                        Err(e) => return self.resultado(e, None),
                    },
                }
            }
            Respuesta::Estado(_) => {
                let mut v = r.a_json();
                v["que_hacer"] = QUE_HACER.into();
                (linea_de_estado(&v), false, v)
            }
            Respuesta::Explicacion(v) => (v.to_string(), false, v.clone()),
            Respuesta::Error { .. } => {
                let v = r.a_json();
                let texto = format!(
                    "{} {}",
                    v["mensaje"].as_str().unwrap_or_default(),
                    v["que_si_funcionaria"].as_str().unwrap_or_default()
                );
                (texto, true, v)
            }
        };
        let contenido = vec![ContentBlock::text(texto)];
        let mut res = if error {
            CallToolResult::error(contenido)
        } else {
            CallToolResult::success(contenido)
        };
        res.structured_content = Some(v);
        res
    }
}

/// Una línea con lo que dice el estado «en curso»: sale del JSON, no se redacta (D-012).
fn linea_de_estado(v: &Value) -> String {
    let mut linea = format!(
        "{}: id_trabajo {}",
        v["estado"].as_str().unwrap_or_default(),
        v["id_trabajo"].as_str().unwrap_or_default()
    );
    if let Some(p) = v["progreso"].as_object() {
        linea.push_str(&format!(
            "; progress {}/{}: {}",
            p["etapa"],
            p["de"],
            p["texto"].as_str().unwrap_or_default()
        ));
    }
    if let Some(m) = v["mensaje"].as_str() {
        linea.push_str(&format!("; {m}"));
    }
    linea.push_str(&format!(
        ". {}",
        v["que_hacer"].as_str().unwrap_or_default()
    ));
    linea
}

impl ServerHandler for Servidor {
    async fn call_tool(
        &self,
        request: CallToolRequestParams,
        _context: RequestContext<RoleServer>,
    ) -> Result<CallToolResponse, McpError> {
        let nombre = request.name.to_string();
        let args = request.arguments.unwrap_or_default();
        let yo = self.clone();
        let quien = nombre.clone();
        let r = tokio::task::spawn_blocking(move || yo.atender(&quien, args))
            .await
            .map_err(|e| McpError::internal_error(format!("the call crashed: {e}"), None))?;
        match r {
            Some(resultado) => Ok(resultado.into()),
            None => Err(McpError::invalid_params(
                format!(
                    "There is no tool “{nombre}”: there are {}.",
                    self.config.nombres().join(", ")
                ),
                None,
            )),
        }
    }

    async fn list_tools(
        &self,
        _request: Option<PaginatedRequestParams>,
        _context: RequestContext<RoleServer>,
    ) -> Result<ListToolsResult, McpError> {
        Ok(ListToolsResult::with_all_items(
            self.config.herramientas.clone(),
        ))
    }

    fn get_info(&self) -> ServerConfig {
        ServerConfig::new(ServerCapabilities::builder().enable_tools().build())
            .with_server_info(Implementation::new("talos", env!("CARGO_PKG_VERSION")))
            .with_instructions(
                "TALOS: each command tool launches a job in the TALOS queue and returns its short receipt: what does \
                 not pass, whole; al_detalle says what is missing, and it is asked for with estado and detalle. If \
                 it does not finish within esperar_s (up to 30 s), it comes back in progress with id_trabajo, and \
                 you carry on with estado. File paths are relative to carpeta_base, which is absolute and inside an \
                 allowed root (the description of carpeta_base says which). explicar, with the command you are going \
                 to call, gives its fields and the codes it can end with.",
            )
    }
}

/// Sirve por stdio hasta que el cliente cierra. Devuelve el código de salida.
pub async fn servir(config: Config) -> i32 {
    let (entrada, salida) = stdio_pipes();
    let transporte = AsyncRwTransport::new_server(entrada, salida);
    match Servidor::new(config).serve(transporte).await {
        Ok(servicio) => match servicio.waiting().await {
            Ok(_) => 0,
            Err(e) => {
                eprintln!("talos-mcp: the service ended badly: {e}");
                1
            }
        },
        Err(e) => {
            eprintln!("talos-mcp: the handshake failed: {e}");
            1
        }
    }
}
