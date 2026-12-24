//! `talos doctor`: qué está, qué falta y qué se puede hacer sin ello. Solo mira. `talos-doctor/1`
//! (contracts/core/doctor.schema.json), y lo mismo en llano.

use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::Duration;

use serde::Serialize;
use serde_json::{json, Value};
use talos_nucleo::rutas::{carpeta_estado, problema_carpeta_estado};

use crate::datos::{old_variable, Datos, Instalado};
use crate::paquete::Paquete;
use crate::preparar::CORRER;
use crate::serie::corto;
use crate::sistema::{correr, en_el_path, es_ejecutable, final_de};

pub const FORMATO_REVISION: &str = "talos-doctor/1";
pub const BAMBU_URL: &str = "https://github.com/bambulab/BambuStudio/releases";
pub const ORCA_URL: &str = "https://github.com/OrcaSlicer/OrcaSlicer/releases";
pub const CLAUDE_URL: &str = "https://code.claude.com/docs/en/setup";

/// Las órdenes y lo que necesita cada una (id de `Cosa`). Todas, además, lo de `COMUN`.
const COMUN: [&str; 4] = ["setup", "programs", "memory_limit", "state_folder"];
const ORDENES: [(&str, &str, &[&str]); 5] = [
    ("prints", "see whether a part prints", &["slicer"]),
    ("measure", "measure a part", &[]),
    (
        "fits",
        "see whether the assembly fits and can be put together",
        &[],
    ),
    ("simulate", "see whether it stays up", &[]),
    ("holds", "see whether it holds", &[]),
];

/// De qué paquete de Ubuntu y Debian sale cada biblioteca que piden las ruedas y no traen dentro.
const BIBLIOTECAS: [(&str, &str); 5] = [
    ("libGL.so.1", "libgl1"),
    ("libX11.so.6", "libx11-6"),
    ("libXrender.so.1", "libxrender1"),
    ("libexpat.so.1", "libexpat1"),
    ("libstdc++.so.6", "libstdc++6"),
];

#[derive(Debug, Clone, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Como {
    #[serde(rename = "ok")]
    Bien,
    #[serde(rename = "missing")]
    Falta,
    #[serde(rename = "broken")]
    Mal,
}

#[derive(Debug, Clone, Serialize)]
pub struct Cosa {
    pub id: &'static str,
    #[serde(rename = "name")]
    pub nombre: &'static str,
    #[serde(rename = "condition")]
    pub como: Como,
    /// Hace falta para alguna de las cinco pruebas. Lo que no, es para otra cosa, y `texto` lo dice.
    #[serde(rename = "needed_for_checks")]
    pub para_las_pruebas: bool,
    #[serde(rename = "text")]
    pub texto: String,
    /// Qué hacer, si hay algo que hacer.
    #[serde(rename = "what_to_do")]
    pub que_hacer: Option<String>,
    /// De dónde se baja, si es un programa aparte.
    #[serde(rename = "download_url")]
    pub direccion: Option<&'static str>,
}

#[derive(Debug, Clone, Serialize)]
pub struct Orden {
    #[serde(rename = "command")]
    pub orden: &'static str,
    #[serde(rename = "purpose")]
    pub para: &'static str,
    #[serde(rename = "possible")]
    pub se_puede: bool,
    /// Los `id` de lo que le falta.
    #[serde(rename = "missing")]
    pub falta: Vec<String>,
}

#[derive(Debug, Clone, Serialize)]
pub struct Revision {
    #[serde(rename = "format")]
    pub formato: &'static str,
    pub version: Option<String>,
    pub commit: Option<String>,
    #[serde(rename = "data_folder")]
    pub carpeta_datos: Option<PathBuf>,
    /// Las cinco pruebas se pueden correr.
    #[serde(rename = "all_possible")]
    pub todo: bool,
    #[serde(rename = "items")]
    pub cosas: Vec<Cosa>,
    #[serde(rename = "commands")]
    pub ordenes: Vec<Orden>,
}

fn cosa(id: &'static str, nombre: &'static str, r: Result<String, (Como, String, String)>) -> Cosa {
    let (como, texto, que_hacer) = match r {
        Ok(t) => (Como::Bien, t, None),
        Err((c, t, q)) => (c, t, Some(q)),
    };
    Cosa {
        id,
        nombre,
        como,
        para_las_pruebas: true,
        texto,
        que_hacer,
        direccion: None,
    }
}

type Mirado = Result<String, (Como, String, String)>;
const PREPARA: &str =
    "Run `talos setup` (it first says how much it downloads and how much space it takes).";

fn preparado(datos: Option<&Datos>, paquete: Option<&Paquete>, i: Option<&Instalado>) -> Mirado {
    let (Some(datos), Some(i)) = (datos, i) else {
        return Err((
            Como::Falta,
            "The TALOS Python with its libraries is not installed on this computer.".into(),
            PREPARA.into(),
        ));
    };
    if let Some(p) = paquete.filter(|p| p.ficha.id != i.paquete) {
        return Err((
            Como::Mal,
            format!(
                "What is set up is from another TALOS ({} {}) and this one is {} {}: no check runs until it is \
                 brought up to date.",
                i.version,
                corto(&i.commit),
                p.ficha.version,
                corto(&p.ficha.commit)
            ),
            "Run `talos setup` with this TALOS: it only downloads what has changed.".into(),
        ));
    }
    if !es_ejecutable(&datos.interprete(&i.entorno)) || !datos.ejecutores().is_file() {
        return Err((
            Como::Mal,
            format!(
                "The folder {} is missing part of what `talos setup` put there.",
                datos.raiz.display()
            ),
            "Run `talos uninstall` and then `talos setup`.".into(),
        ));
    }
    Ok(format!(
        "TALOS Python and programs {} {} in {}.",
        i.version,
        corto(&i.commit),
        datos.raiz.display()
    ))
}

/// Lo que contesta `workers/correr.py --doctor`: qué órdenes cargan y qué dice el laminador.
fn preguntar(datos: &Datos, i: &Instalado, bambu: Option<&str>) -> Result<Value, String> {
    let mut c = Command::new(datos.interprete(&i.entorno));
    c.arg("-s")
        .arg(datos.programa(&i.paquete).join(CORRER))
        .arg("--doctor")
        .env_remove("PYTHONPATH")
        .env_remove("PYTHONHOME");
    if let Some(b) = bambu {
        c.args(["--bambu", b]);
    }
    let d = correr(&mut c, Duration::from_secs(180))?;
    serde_json::from_str(&d.salida).map_err(|_| final_de(&format!("{}\n{}", d.salida, d.errores)))
}

fn programas(datos: &Datos, i: &Instalado, dicho: &Result<Value, String>) -> Mirado {
    let rehacer = "Run `talos uninstall` and then `talos setup`.";
    let cambiados = match Paquete::leer(&datos.programa(&i.paquete)) {
        Ok(Some(p)) => p.cambiados(),
        _ => vec!["talos-package.json".into()],
    };
    if !cambiados.is_empty() {
        let mas = if cambiados.len() > 3 {
            format!(" and {} more", cambiados.len() - 3)
        } else {
            String::new()
        };
        return Err((
            Como::Mal,
            format!(
                "Some TALOS files are missing or have changed: {}{mas}.",
                cambiados[..cambiados.len().min(3)].join(", ")
            ),
            rehacer.into(),
        ));
    }
    let v = match dicho {
        Ok(v) => v,
        Err(e) => {
            return Err((
                Como::Mal,
                format!("The TALOS Python does not start: {e}"),
                rehacer.into(),
            ))
        }
    };
    let error = v["commands"]
        .as_object()
        .and_then(|o| o.iter().find_map(|(n, e)| Some((n, e.as_str()?))));
    let Some((orden, error)) = error else {
        return Ok("The programs are complete and the five checks load.".into());
    };
    // «libGL.so.1: cannot open shared object file: No such file or directory»
    if let Some((b, _)) = error.split_once(": cannot open shared object") {
        let b = b.rsplit(' ').next().unwrap_or(b);
        let que = match BIBLIOTECAS.iter().find(|(l, _)| *l == b) {
            Some((_, p)) => {
                format!("Install it: sudo apt install {p} (asks for administrator rights; on another Linux the \
                         package has a different name).")
            }
            None => format!("Install your Linux's package that provides {b}."),
        };
        return Err((
            Como::Falta,
            format!("This computer is missing the library {b}."),
            que,
        ));
    }
    Err((
        Como::Mal,
        format!("The check {orden} does not load: {error}"),
        rehacer.into(),
    ))
}

fn tope() -> Mirado {
    let que =
        "Open a normal desktop session, or go in over ssh as your user (not with su or sudo), on a Linux with \
         systemd.";
    let mal = |t: String| (Como::Mal, t, que.to_string());
    let Some(p) = en_el_path("systemd-run") else {
        return Err(mal(
            "There is no systemd-run: without it TALOS cannot put a memory limit on a check, and does not run it.".into(),
        ));
    };
    let mut c = Command::new(p);
    c.args([
        "--user",
        "--scope",
        "-q",
        "-p",
        "Delegate=yes",
        "--",
        "true",
    ]);
    match correr(&mut c, Duration::from_secs(15)) {
        Ok(d) if d.bien => Ok("A memory limit can be put on each check.".into()),
        Ok(d) => Err(mal(format!(
            "A memory limit cannot be put on a check, and without one it does not run ({}).",
            final_de(&d.errores)
        ))),
        Err(e) => Err(mal(format!(
            "A memory limit cannot be put on a check, and without one it does not run ({e})."
        ))),
    }
}

fn estado() -> (Mirado, Option<PathBuf>) {
    let mal = |t: String| {
        (
            Como::Mal,
            t,
            "Choose another one with TALOS_STATE (absolute path).".to_string(),
        )
    };
    match carpeta_estado(|k| std::env::var_os(k)) {
        Err(e) => (Err(mal(e)), None),
        Ok(r) => match problema_carpeta_estado(&r, true) {
            Some(p) => (Err(mal(p)), None),
            None => (
                Ok(format!("The jobs are kept in {}.", r.display())),
                Some(r),
            ),
        },
    }
}

/// Bambu Studio donde lo suele dejar el navegador, para proponerlo.
fn visto() -> Option<PathBuf> {
    let casa = PathBuf::from(std::env::var_os("HOME")?);
    [
        "Applications",
        "Aplicaciones",
        "Descargas",
        "Downloads",
        "bin",
        "Escritorio",
        "Desktop",
        "",
    ]
    .iter()
    .flat_map(|d| std::fs::read_dir(casa.join(d)).into_iter().flatten())
    .flatten()
    .map(|e| e.path())
    .find(|r| {
        let n = r
            .file_name()
            .unwrap_or_default()
            .to_string_lossy()
            .to_lowercase();
        n.contains("bambu") && n.ends_with(".appimage")
    })
}

/// Su AppImage no trae todo lo que usa: a un Ubuntu sin escritorio le faltan estas (visto en un 24.04 de servidor).
const PARA_BAMBU: &str =
    "libwebkit2gtk-4.1-0 libgstreamer-plugins-base1.0-0 libegl1 libglu1-mesa libosmesa6";

fn no_arranca_bambu(error: &str) -> (Como, String, String) {
    match error.split_once("error while loading shared libraries: ") {
        Some((_, b)) => (
            Como::Falta,
            format!(
                "Bambu Studio does not start: this computer is missing {}, which it does not bring.",
                b.split(':').next().unwrap_or(b)
            ),
            format!("On Ubuntu 24.04: sudo apt install {PARA_BAMBU} (asks for administrator rights)."),
        ),
        None => (
            Como::Mal,
            format!("Bambu Studio does not start: {error}"),
            "Open it once by hand from a terminal and see what it says.".into(),
        ),
    }
}

fn laminador(
    bambu: Option<&str>,
    dicho: Option<&Result<Value, String>>,
    estado: Option<&Path>,
) -> Mirado {
    let Some(b) = bambu else {
        let que = match visto() {
            Some(r) => format!(
                "It seems to be at {}: talos setup --bambu '{}'",
                r.display(),
                r.display()
            ),
            None => "Download the AppImage for Linux, give it execute permission and tell TALOS where it is: talos \
                     setup --bambu <path of the AppImage>"
                .into(),
        };
        return Err((
            Como::Falta,
            "TALOS has not been told where Bambu Studio is. It is a separate program: TALOS neither downloads it nor \
             ships it.".into(),
            que,
        ));
    };
    if !es_ejecutable(Path::new(b)) {
        return Err((
            Como::Mal,
            format!("Bambu Studio is not at {b}, or has no execute permission."),
            "talos setup --bambu <path of the AppImage>".into(),
        ));
    }
    // Lo mismo que mira `laminado/bambu.py` (NO_AGUANTA), en la carpeta donde corren los trabajos.
    if let Some(r) = estado {
        let t = r.to_string_lossy();
        if t.chars()
            .any(|c| !c.is_ascii() || c.is_whitespace() || "'\"\\:;".contains(c))
        {
            return Err((
                Como::Mal,
                format!("Bambu Studio does not start with the jobs folder at {t}: it cannot handle spaces, quotes or \
                         letters with accents or ñ in that path."),
                "Set TALOS_STATE to a path without them (the path of your projects does not matter).".into(),
            ));
        }
    }
    match dicho {
        Some(Ok(v)) => match (v["bambu"]["version"].as_str(), v["bambu"]["error"].as_str()) {
            (Some(version), _) => Ok(format!("Bambu Studio {version} at {b}.")),
            (_, e) => Err(no_arranca_bambu(e.unwrap_or("it does not answer"))),
        },
        _ => Ok(format!(
            "Bambu Studio at {b} (not tried: TALOS is not set up)."
        )),
    }
}

fn aparte(
    id: &'static str,
    nombre: &'static str,
    programa: &str,
    sin: &str,
    que: &str,
    direccion: Option<&'static str>,
) -> Cosa {
    let r = match en_el_path(programa) {
        Some(p) => Ok(p.display().to_string()),
        None => Err((Como::Falta, sin.to_string(), que.to_string())),
    };
    Cosa {
        para_las_pruebas: false,
        direccion,
        ..cosa(id, nombre, r)
    }
}

pub fn revisar() -> Revision {
    let paquete = Paquete::propio().ok().flatten();
    let datos = Datos::del_entorno().ok();
    let i = datos.as_ref().and_then(Datos::leer_instalado);
    let bambu = i
        .as_ref()
        .and_then(|i| i.bambu.clone())
        .or_else(|| std::env::var("BAMBU_APPIMAGE").ok())
        .filter(|b| !b.is_empty());

    let puesto = preparado(datos.as_ref(), paquete.as_ref(), i.as_ref());
    let dicho = match (&datos, &i) {
        (Some(d), Some(i)) if puesto.is_ok() => Some(preguntar(d, i, bambu.as_deref())),
        _ => None,
    };
    let mut cosas = vec![cosa("setup", "TALOS Python", puesto)];
    if let Some(old) = old_variable(|k| std::env::var_os(k)) {
        cosas.push(Cosa {
            para_las_pruebas: false,
            ..cosa(
                "old_data_variable",
                "Data folder of the beta",
                Err((Como::Mal, old.text, old.what_to_do)),
            )
        });
    }
    if let (Some(d), Some(i), Some(dicho)) = (&datos, &i, &dicho) {
        cosas.push(cosa("programs", "Programs", programas(d, i, dicho)));
    }
    cosas.push(cosa("memory_limit", "Memory limit", tope()));
    let (mirado, estado) = estado();
    cosas.push(cosa("state_folder", "Jobs folder", mirado));
    cosas.push(Cosa {
        // Solo si hay que bajarlo: no si está apuntado o se ha visto.
        direccion: (bambu.is_none() && visto().is_none()).then_some(BAMBU_URL),
        ..cosa(
            "slicer",
            "Bambu Studio",
            laminador(bambu.as_deref(), dicho.as_ref(), estado.as_deref()),
        )
    });
    cosas.push(aparte(
        "orcaslicer",
        "OrcaSlicer",
        "orca-slicer",
        "It is not on the PATH. No check uses it today: it is not needed.",
        "Nothing.",
        Some(ORCA_URL),
    ));
    cosas.push(aparte(
        "claude",
        "Claude Code",
        "claude",
        "It is not on the PATH. It is not needed: the app has its own agent; the checks run without it.",
        "Only if you want to use TALOS from Claude Code (over MCP, “bring your own agent”).",
        Some(CLAUDE_URL),
    ));
    cosas.push(aparte(
        "bwrap",
        "bubblewrap",
        "bwrap",
        "It is not there. It is only needed to confine an agent to its project folder; the checks run without it.",
        "sudo apt install bubblewrap (asks for administrator rights).",
        None,
    ));

    let mal = |id: &str| cosas.iter().any(|c| c.id == id && c.como != Como::Bien);
    let ordenes: Vec<Orden> = ORDENES
        .iter()
        .map(|(orden, para, suyo)| {
            let falta: Vec<String> = COMUN
                .iter()
                .chain(suyo.iter())
                .filter(|id| mal(id))
                .map(|id| id.to_string())
                .collect();
            Orden {
                orden,
                para,
                se_puede: falta.is_empty(),
                falta,
            }
        })
        .collect();
    let (version, commit) = match (&paquete, &i) {
        (Some(p), _) => (Some(p.ficha.version.clone()), Some(p.ficha.commit.clone())),
        (None, Some(i)) => (Some(i.version.clone()), Some(i.commit.clone())),
        _ => (None, None),
    };
    Revision {
        formato: FORMATO_REVISION,
        version,
        commit,
        carpeta_datos: datos.map(|d| d.raiz),
        todo: ordenes.iter().all(|o| o.se_puede),
        cosas,
        ordenes,
    }
}

impl Revision {
    pub fn a_json(&self) -> Value {
        serde_json::to_value(self)
            .unwrap_or_else(|e| json!({"format": FORMATO_REVISION, "error": e.to_string()}))
    }

    pub fn en_llano(&self) -> String {
        let mut t = format!(
            "TALOS {} {}\n\nWhat there is\n",
            self.version.as_deref().unwrap_or("(no package)"),
            self.commit.as_deref().map(corto).unwrap_or("")
        );
        for c in &self.cosas {
            let como = match (&c.como, c.para_las_pruebas) {
                (Como::Bien, _) => "ok     ",
                (Como::Falta, true) => "MISSING",
                (Como::Mal, true) => "BAD    ",
                (_, false) => "no     ",
            };
            t.push_str(&format!("  {como}  {}: {}\n", c.nombre, c.texto));
            if let Some(q) = &c.que_hacer {
                if c.como != Como::Bien && q != "Nothing." {
                    t.push_str(&format!("           → {q}\n"));
                }
            }
            if let (Some(d), true) = (c.direccion, c.como != Como::Bien) {
                t.push_str(&format!("           → Download it from {d}\n"));
            }
        }
        t.push_str("\nWhat can be done now\n");
        for o in &self.ordenes {
            let nombres: Vec<&str> = o
                .falta
                .iter()
                .filter_map(|id| self.cosas.iter().find(|c| c.id == id).map(|c| c.nombre))
                .collect();
            t.push_str(&if o.se_puede {
                format!("  yes    {} ({})\n", o.orden, o.para)
            } else {
                format!(
                    "  NO     {} ({}): missing {}\n",
                    o.orden,
                    o.para,
                    nombres.join(", ")
                )
            });
        }
        t
    }
}
