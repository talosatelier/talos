//! `talos revisar`: qué está, qué falta y qué se puede hacer sin ello. Solo mira. `talos-revision/1`
//! (contratos/nucleo/revision.schema.json), y lo mismo en llano.

use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::Duration;

use serde::Serialize;
use serde_json::{json, Value};
use talos_nucleo::rutas::{carpeta_estado, problema_carpeta_estado};

use crate::datos::{Datos, Instalado};
use crate::paquete::Paquete;
use crate::preparar::CORRER;
use crate::serie::corto;
use crate::sistema::{correr, en_el_path, es_ejecutable, final_de};

pub const FORMATO_REVISION: &str = "talos-revision/1";
pub const BAMBU_URL: &str = "https://github.com/bambulab/BambuStudio/releases";
pub const ORCA_URL: &str = "https://github.com/OrcaSlicer/OrcaSlicer/releases";
pub const CLAUDE_URL: &str = "https://code.claude.com/docs/en/setup";

/// Las órdenes y lo que necesita cada una (id de `Cosa`). Todas, además, lo de `COMUN`.
const COMUN: [&str; 4] = ["preparado", "programas", "tope_memoria", "estado"];
const ORDENES: [(&str, &str, &[&str]); 5] = [
    ("se_imprime", "ver si una pieza se imprime", &["laminador"]),
    ("medir", "medir una pieza", &[]),
    ("encaja", "ver si el conjunto encaja y se monta", &[]),
    ("simula", "ver si se sostiene", &[]),
    ("aguanta", "ver si aguanta", &[]),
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
    Bien,
    Falta,
    Mal,
}

#[derive(Debug, Clone, Serialize)]
pub struct Cosa {
    pub id: &'static str,
    pub nombre: &'static str,
    pub como: Como,
    /// Hace falta para alguna de las cinco pruebas. Lo que no, es para otra cosa, y `texto` lo dice.
    pub para_las_pruebas: bool,
    pub texto: String,
    /// Qué hacer, si hay algo que hacer.
    pub que_hacer: Option<String>,
    /// De dónde se baja, si es un programa aparte.
    pub direccion: Option<&'static str>,
}

#[derive(Debug, Clone, Serialize)]
pub struct Orden {
    pub orden: &'static str,
    pub para: &'static str,
    pub se_puede: bool,
    /// Los `id` de lo que le falta.
    pub falta: Vec<String>,
}

#[derive(Debug, Clone, Serialize)]
pub struct Revision {
    pub formato: &'static str,
    pub version: Option<String>,
    pub commit: Option<String>,
    pub carpeta_datos: Option<PathBuf>,
    /// Las cinco pruebas se pueden correr.
    pub todo: bool,
    pub cosas: Vec<Cosa>,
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
const PREPARA: &str = "Ejecuta «talos preparar» (dice antes cuánto baja y cuánto ocupa).";

fn preparado(datos: Option<&Datos>, paquete: Option<&Paquete>, i: Option<&Instalado>) -> Mirado {
    let (Some(datos), Some(i)) = (datos, i) else {
        return Err((
            Como::Falta,
            "El Python de TALOS con sus bibliotecas no está puesto en este equipo.".into(),
            PREPARA.into(),
        ));
    };
    if let Some(p) = paquete.filter(|p| p.ficha.id != i.paquete) {
        return Err((
            Como::Mal,
            format!(
                "Lo preparado es de otro TALOS ({} {}) y este es {} {}: hasta ponerlo al día no corre ninguna prueba.",
                i.version,
                corto(&i.commit),
                p.ficha.version,
                corto(&p.ficha.commit)
            ),
            "Ejecuta «talos preparar» con este TALOS: solo baja lo que haya cambiado.".into(),
        ));
    }
    if !es_ejecutable(&datos.interprete(&i.entorno)) || !datos.ejecutores().is_file() {
        return Err((
            Como::Mal,
            format!(
                "A la carpeta {} le falta parte de lo que puso «talos preparar».",
                datos.raiz.display()
            ),
            "Ejecuta «talos quitar» y después «talos preparar».".into(),
        ));
    }
    Ok(format!(
        "Python de TALOS y programas {} {} en {}.",
        i.version,
        corto(&i.commit),
        datos.raiz.display()
    ))
}

/// Lo que contesta `trabajadores/correr.py --revisar`: qué órdenes cargan y qué dice el laminador.
fn preguntar(datos: &Datos, i: &Instalado, bambu: Option<&str>) -> Result<Value, String> {
    let mut c = Command::new(datos.interprete(&i.entorno));
    c.arg("-s")
        .arg(datos.programa(&i.paquete).join(CORRER))
        .arg("--revisar")
        .env_remove("PYTHONPATH")
        .env_remove("PYTHONHOME");
    if let Some(b) = bambu {
        c.args(["--bambu", b]);
    }
    let d = correr(&mut c, Duration::from_secs(180))?;
    serde_json::from_str(&d.salida).map_err(|_| final_de(&format!("{}\n{}", d.salida, d.errores)))
}

fn programas(datos: &Datos, i: &Instalado, dicho: &Result<Value, String>) -> Mirado {
    let rehacer = "Ejecuta «talos quitar» y después «talos preparar».";
    let cambiados = match Paquete::leer(&datos.programa(&i.paquete)) {
        Ok(Some(p)) => p.cambiados(),
        _ => vec!["paquete.json".into()],
    };
    if !cambiados.is_empty() {
        let mas = if cambiados.len() > 3 {
            format!(" y {} más", cambiados.len() - 3)
        } else {
            String::new()
        };
        return Err((
            Como::Mal,
            format!(
                "Hay ficheros de TALOS que faltan o han cambiado: {}{mas}.",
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
                format!("El Python de TALOS no arranca: {e}"),
                rehacer.into(),
            ))
        }
    };
    let error = v["ordenes"]
        .as_object()
        .and_then(|o| o.iter().find_map(|(n, e)| Some((n, e.as_str()?))));
    let Some((orden, error)) = error else {
        return Ok("Los programas están enteros y las cinco pruebas cargan.".into());
    };
    // «libGL.so.1: cannot open shared object file: No such file or directory»
    if let Some((b, _)) = error.split_once(": cannot open shared object") {
        let b = b.rsplit(' ').next().unwrap_or(b);
        let que = match BIBLIOTECAS.iter().find(|(l, _)| *l == b) {
            Some((_, p)) => {
                format!("Instálala: sudo apt install {p} (pide administrador; en otro Linux el paquete se llama distinto).")
            }
            None => format!("Instala el paquete de tu Linux que trae {b}."),
        };
        return Err((
            Como::Falta,
            format!("Al equipo le falta la biblioteca {b}."),
            que,
        ));
    }
    Err((
        Como::Mal,
        format!("La prueba {orden} no carga: {error}"),
        rehacer.into(),
    ))
}

fn tope() -> Mirado {
    let que =
        "Abre sesión de escritorio normal, o por ssh con tu usuario (no con «su» ni «sudo»), en un Linux con systemd.";
    let mal = |t: String| (Como::Mal, t, que.to_string());
    let Some(p) = en_el_path("systemd-run") else {
        return Err(mal(
            "No hay systemd-run: sin él TALOS no puede poner tope de memoria a una prueba, y no la corre.".into(),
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
        Ok(d) if d.bien => Ok("Se puede poner tope de memoria a cada prueba.".into()),
        Ok(d) => Err(mal(format!(
            "No se puede poner tope de memoria a una prueba, y sin él no corre ({}).",
            final_de(&d.errores)
        ))),
        Err(e) => Err(mal(format!(
            "No se puede poner tope de memoria a una prueba, y sin él no corre ({e})."
        ))),
    }
}

fn estado() -> (Mirado, Option<PathBuf>) {
    let mal = |t: String| {
        (
            Como::Mal,
            t,
            "Elige otra con TALOS_ESTADO (ruta absoluta).".to_string(),
        )
    };
    match carpeta_estado(|k| std::env::var_os(k)) {
        Err(e) => (Err(mal(e)), None),
        Ok(r) => match problema_carpeta_estado(&r, true) {
            Some(p) => (Err(mal(p)), None),
            None => (
                Ok(format!("Los trabajos se guardan en {}.", r.display())),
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
                "Bambu Studio no arranca: al equipo le falta {}, que él no trae.",
                b.split(':').next().unwrap_or(b)
            ),
            format!("En Ubuntu 24.04: sudo apt install {PARA_BAMBU} (pide administrador)."),
        ),
        None => (
            Como::Mal,
            format!("Bambu Studio no arranca: {error}"),
            "Ábrelo una vez a mano desde una terminal y mira qué dice.".into(),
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
                "Parece que está en {}: talos preparar --bambu '{}'",
                r.display(),
                r.display()
            ),
            None => "Baja el AppImage para Linux, dale permiso de ejecución y dile a TALOS dónde está: talos preparar \
                     --bambu <ruta del AppImage>"
                .into(),
        };
        return Err((
            Como::Falta,
            "No se ha dicho dónde está Bambu Studio. Es un programa aparte: TALOS no lo baja ni lo trae.".into(),
            que,
        ));
    };
    if !es_ejecutable(Path::new(b)) {
        return Err((
            Como::Mal,
            format!("Bambu Studio no está en {b}, o no tiene permiso de ejecución."),
            "talos preparar --bambu <ruta del AppImage>".into(),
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
                format!("Bambu Studio no arranca con la carpeta de trabajos en {t}: no aguanta espacios, comillas ni letras con tilde o eñe en esa ruta."),
                "Pon TALOS_ESTADO con una ruta sin ellos (la de tus proyectos da igual).".into(),
            ));
        }
    }
    match dicho {
        Some(Ok(v)) => match (v["bambu"]["version"].as_str(), v["bambu"]["error"].as_str()) {
            (Some(version), _) => Ok(format!("Bambu Studio {version} en {b}.")),
            (_, e) => Err(no_arranca_bambu(e.unwrap_or("no contesta"))),
        },
        _ => Ok(format!(
            "Bambu Studio en {b} (sin probar: TALOS no está preparado)."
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
    let mut cosas = vec![cosa("preparado", "Python de TALOS", puesto)];
    if let (Some(d), Some(i), Some(dicho)) = (&datos, &i, &dicho) {
        cosas.push(cosa("programas", "Programas", programas(d, i, dicho)));
    }
    cosas.push(cosa("tope_memoria", "Tope de memoria", tope()));
    let (mirado, estado) = estado();
    cosas.push(cosa("estado", "Carpeta de trabajos", mirado));
    cosas.push(Cosa {
        // Solo si hay que bajarlo: no si está apuntado o se ha visto.
        direccion: (bambu.is_none() && visto().is_none()).then_some(BAMBU_URL),
        ..cosa(
            "laminador",
            "Bambu Studio",
            laminador(bambu.as_deref(), dicho.as_ref(), estado.as_deref()),
        )
    });
    cosas.push(aparte(
        "orcaslicer",
        "OrcaSlicer",
        "orca-slicer",
        "No está en el PATH. Hoy ninguna prueba lo usa: no hace falta.",
        "Nada.",
        Some(ORCA_URL),
    ));
    cosas.push(aparte(
        "claude",
        "Claude Code",
        "claude",
        "No está en el PATH. No hace falta: la aplicación trae su propio agente; las pruebas corren sin él.",
        "Solo si quieres usar TALOS desde Claude Code (por MCP, «trae tu agente»).",
        Some(CLAUDE_URL),
    ));
    cosas.push(aparte(
        "bwrap",
        "bubblewrap",
        "bwrap",
        "No está. Solo hace falta para encerrar a un agente en la carpeta de su proyecto; las pruebas corren sin él.",
        "sudo apt install bubblewrap (pide administrador).",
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
            .unwrap_or_else(|e| json!({"formato": FORMATO_REVISION, "error": e.to_string()}))
    }

    pub fn en_llano(&self) -> String {
        let mut t = format!(
            "TALOS {} {}\n\nLo que hay\n",
            self.version.as_deref().unwrap_or("(sin paquete)"),
            self.commit.as_deref().map(corto).unwrap_or("")
        );
        for c in &self.cosas {
            let como = match (&c.como, c.para_las_pruebas) {
                (Como::Bien, _) => "bien ",
                (Como::Falta, true) => "FALTA",
                (Como::Mal, true) => "MAL  ",
                (_, false) => "no   ",
            };
            t.push_str(&format!("  {como}  {}: {}\n", c.nombre, c.texto));
            if let Some(q) = &c.que_hacer {
                if c.como != Como::Bien && q != "Nada." {
                    t.push_str(&format!("         → {q}\n"));
                }
            }
            if let (Some(d), true) = (c.direccion, c.como != Como::Bien) {
                t.push_str(&format!("         → Se baja de {d}\n"));
            }
        }
        t.push_str("\nLo que se puede hacer ya\n");
        for o in &self.ordenes {
            let nombres: Vec<&str> = o
                .falta
                .iter()
                .filter_map(|id| self.cosas.iter().find(|c| c.id == id).map(|c| c.nombre))
                .collect();
            t.push_str(&if o.se_puede {
                format!("  sí     {} ({})\n", o.orden, o.para)
            } else {
                format!(
                    "  NO     {} ({}): falta {}\n",
                    o.orden,
                    o.para,
                    nombres.join(", ")
                )
            });
        }
        t
    }
}
