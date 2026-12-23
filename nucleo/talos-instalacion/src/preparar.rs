//! `talos preparar`, `talos quitar` y `talos ejemplo`.

use std::io::{BufRead, IsTerminal, Write};
use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::{Duration, Instant};

use serde_json::{json, Value};
use talos_nucleo::disco::{
    abrir_para_cerrojo, escribir_atomico, intentar_cerrojo, sincronizar_carpeta,
};

use crate::bajar::{es_la_fijada, sitio, Bajador};
use crate::datos::{interprete_en, Datos, Instalado, FORMATO_INSTALADO};
use crate::entorno::Entorno;
use crate::paquete::Paquete;
use crate::serie::corto;
use crate::sistema::{al_disco, correr, en_uso, es_ejecutable, final_de, glibc, libre};
use crate::{del_disco, Fallo};

/// Lo que se deja libre de más: lo que escribe `pip` mientras monta y un respiro para el equipo.
const MARGEN: u64 = 300 << 20;
/// Montar las ruedas tarda ~40 s en un disco rápido; en uno lento, mucho más.
const TOPE_MONTAR: Duration = Duration::from_secs(1800);
const PLANTILLA_EJECUTORES: &str = "trabajadores/ejecutores.ejemplo.json";
/// El guion que arranca a los trabajadores instalados (trabajadores/correr.py).
pub const CORRER: &str = "trabajadores/correr.py";
const EJEMPLO: &str = "instalacion/ejemplo/hacer.py";

/// Cómo se cuenta lo que va pasando: en llano por la salida de errores o, con `--json`, una línea JSON por paso
/// (`talos-preparar/1`) por la estándar.
pub struct Voz {
    pub json: bool,
    ultimo: Option<Instant>,
}

impl Voz {
    pub fn new(json: bool) -> Voz {
        Voz { json, ultimo: None }
    }

    pub fn paso(&mut self, paso: &str, texto: &str, mas: Value) {
        self.ultimo = None;
        if self.json {
            let mut l = json!({"formato": "talos-preparar/1", "paso": paso, "texto": texto});
            if let (Some(l), Value::Object(mas)) = (l.as_object_mut(), mas) {
                l.extend(mas);
            }
            // Si quien lee se ha ido, se acaba igual.
            let _ = writeln!(std::io::stdout(), "{l}");
        } else {
            eprintln!("{texto}");
        }
    }

    fn avance(&mut self, hecho: u64, de: u64) {
        if self
            .ultimo
            .is_some_and(|t| t.elapsed() < Duration::from_millis(500))
        {
            return;
        }
        let texto = format!("  {} of {}", mb(hecho), mb(de));
        if self.json {
            self.paso("bajando", &texto, json!({"hecho": hecho, "de": de}));
        } else if std::io::stderr().is_terminal() {
            eprint!("\r{texto}   ");
            let _ = std::io::stderr().flush();
        }
        self.ultimo = Some(Instant::now());
    }
}

/// Megas o gigas de mil, como los cuentan el navegador y el gestor de ficheros.
pub fn mb(b: u64) -> String {
    if b >= 1_000_000_000 {
        format!("{:.1} GB", b as f64 / 1e9)
    } else {
        format!("{} MB", b.div_ceil(1_000_000))
    }
}

#[derive(Debug, Default)]
pub struct Pedido {
    /// La ruta de Bambu Studio; `None` deja la que hubiera.
    pub bambu: Option<PathBuf>,
    /// El permiso, dado de antemano.
    pub si: bool,
}

/// El paquete del binario que corre, o por qué esta orden no vale aquí.
pub fn paquete_propio() -> Result<Paquete, Fallo> {
    Paquete::propio()?.ok_or_else(|| {
        Fallo::new(
            "sin_paquete",
            "This program is standalone (built in the repo), it does not come in a TALOS package: there is nothing \
             to set up. In the repo, the environment is set up with `bash trabajadores/probar.sh --solo-montar`.",
        )
    })
}

fn comprobar_bambu(ruta: &Path) -> Result<String, Fallo> {
    let mal = |por: &str| {
        Fallo::new(
            "bambu_no_vale",
            format!("Bambu Studio at {}: {por}", ruta.display()),
        )
    };
    let texto = ruta
        .to_str()
        .ok_or_else(|| mal("the path is not UTF-8 text."))?;
    if !ruta.is_absolute() {
        return Err(mal("the full path is needed, starting from “/”."));
    }
    if !ruta.is_file() {
        return Err(mal("there is no file there."));
    }
    if !es_ejecutable(ruta) {
        return Err(mal(&format!(
            "it has no execute permission. Give it with: chmod +x '{texto}'"
        )));
    }
    Ok(texto.to_string())
}

fn permiso(voz: &Voz, si: bool) -> Result<(), Fallo> {
    if si {
        return Ok(());
    }
    if voz.json || !std::io::stdin().is_terminal() {
        return Err(Fallo::new(
            "falta_permiso",
            "Nothing has been downloaded or changed: to go on, repeat the command with --si.",
        ));
    }
    eprint!("Continue? [y/N] ");
    let _ = std::io::stderr().flush();
    let mut r = String::new();
    let _ = std::io::stdin().lock().read_line(&mut r);
    if ["y", "yes", "s", "si", "sí"].contains(&r.trim().to_lowercase().as_str()) {
        Ok(())
    } else {
        Err(Fallo::new(
            "falta_permiso",
            "All right: nothing has been downloaded or changed.",
        ))
    }
}

/// `talos preparar`. Se puede cortar y repetir; con todo al día no toca la red.
pub fn preparar(voz: &mut Voz, pedido: &Pedido) -> Result<Instalado, Fallo> {
    let paquete = paquete_propio()?;
    let entorno = Entorno::leer(&paquete.dir)?;
    let datos = Datos::del_entorno()?;
    let bambu = pedido.bambu.as_deref().map(comprobar_bambu).transpose()?;
    let antes = datos.leer_instalado();
    let nuevo = Instalado {
        formato: FORMATO_INSTALADO.into(),
        paquete: paquete.ficha.id.clone(),
        version: paquete.ficha.version.clone(),
        commit: paquete.ficha.commit.clone(),
        entorno: entorno.id.clone(),
        bambu: bambu.or_else(|| antes.as_ref().and_then(|a| a.bambu.clone())),
    };
    let falta_python = !es_ejecutable(&datos.interprete(&entorno.id));
    let falta_programa = !datos.programa(&nuevo.paquete).is_dir();
    if !falta_python && !falta_programa && antes.as_ref() == Some(&nuevo) {
        voz.paso(
            "nada",
            "TALOS is already set up: there is nothing to download.",
            json!({}),
        );
        return Ok(nuevo);
    }
    if falta_python {
        pedir_y_mirar(voz, pedido, &datos, &entorno, antes.is_some())?;
    }

    datos.crear()?;
    let cerrojo = abrir_para_cerrojo(&datos.cerrojo())
        .map_err(|e| del_disco("The data folder cannot be used", &e))?;
    if !intentar_cerrojo(&cerrojo).map_err(|e| del_disco("The lock cannot be taken", &e))? {
        return Err(Fallo::new(
            "ya_en_marcha",
            "Another `talos preparar` is already running: wait for it to finish.",
        ));
    }
    // Por si lo acabó el otro mientras se contestaba.
    if !es_ejecutable(&datos.interprete(&entorno.id)) {
        let bajador = Bajador::buscar()?;
        bajar_todo(voz, &datos, &entorno, &bajador)?;
        montar_python(voz, &datos, &entorno)?;
    }
    if !datos.programa(&nuevo.paquete).is_dir() {
        montar_programa(voz, &datos, &paquete, &entorno)?;
    }
    escribir_instalado(&datos, &paquete, &nuevo)?;
    recoger(&datos, &nuevo);
    Ok(nuevo)
}

/// Todo lo que se puede saber antes de empezar: plataforma, cuánto es, si cabe, si hay red y si la persona quiere.
fn pedir_y_mirar(
    voz: &mut Voz,
    pedido: &Pedido,
    datos: &Datos,
    entorno: &Entorno,
    actualiza: bool,
) -> Result<(), Fallo> {
    if glibc().is_none_or(|v| v < entorno.glibc_min) {
        return Err(Fallo::new(
            "equipo_no_vale",
            format!(
                "This Linux is too old: it needs glibc {}.{} or later (Ubuntu 22.04 or later).",
                entorno.glibc_min[0], entorno.glibc_min[1]
            ),
        ));
    }
    let bajado: u64 = entorno
        .descargas()
        .filter(|d| {
            std::fs::metadata(datos.descargas().join(&d.fichero)).is_ok_and(|m| m.len() == d.bytes)
        })
        .map(|d| d.bytes)
        .sum();
    let (baja, ocupa) = (entorno.bytes() - bajado, entorno.ocupa_bytes);
    let hace_falta = baja + ocupa + MARGEN;
    let hay = libre(&datos.raiz).map_err(|e| del_disco("The disk cannot be checked", &e))?;
    let mut texto = format!(
        "TALOS needs {} Python with its calculation libraries (Python {} and {} packages, from {} and {}).\n\
         \x20 Download:  {}{}\n\
         \x20 On disk:   {} in {}\n\
         \x20 It needs {} free while it is being set up; there is {}.\n\
         It does not ask for administrator rights, does not touch the computer's Python and is removed with `talos \
         quitar`.",
        if actualiza {
            "another version of its"
        } else {
            "its own"
        },
        entorno.python.version,
        entorno.ruedas.len(),
        sitio(&entorno.python.url),
        entorno
            .ruedas
            .first()
            .map(|r| sitio(&r.url))
            .unwrap_or("-"),
        mb(baja),
        if bajado > 0 {
            format!(" ({} already there from before)", mb(bajado))
        } else {
            String::new()
        },
        mb(ocupa),
        datos.raiz.display(),
        mb(hace_falta),
        mb(hay),
    );
    if hay < hace_falta {
        texto.push_str("\nIt does not fit.");
    }
    voz.paso(
        "plan",
        &texto,
        json!({"baja_bytes": baja, "ocupa_bytes": ocupa, "hace_falta_bytes": hace_falta, "libre_bytes": hay,
               "carpeta": datos.raiz}),
    );
    if hay < hace_falta {
        return Err(Fallo::new(
            "sin_sitio",
            format!(
                "Nothing has started: {} are missing on the disk of {}. Make room, or set TALOS_DATOS to another \
                 disk (and leave it set for good).",
                mb(hace_falta - hay),
                datos.raiz.display()
            ),
        ));
    }
    if baja > 0 {
        let b = Bajador::buscar()?;
        for url in [&entorno.python]
            .into_iter()
            .chain(entorno.ruedas.first())
            .map(|d| &d.url)
        {
            b.contesta(url)?;
        }
    }
    permiso(voz, pedido.si)
}

fn bajar_todo(
    voz: &mut Voz,
    datos: &Datos,
    entorno: &Entorno,
    bajador: &Bajador,
) -> Result<(), Fallo> {
    let carpeta = datos.descargas();
    std::fs::create_dir_all(&carpeta)
        .map_err(|e| del_disco("What is downloaded cannot be saved", &e))?;
    let total = entorno.bytes();
    voz.paso("bajar", "Downloading…", json!({"de": total}));
    let mut hecho = 0;
    for d in entorno.descargas() {
        if !es_la_fijada(d, &carpeta.join(&d.fichero)) {
            bajador.bajar(d, &carpeta, |b| voz.avance(hecho + b, total))?;
        }
        hecho += d.bytes;
        voz.avance(hecho, total);
    }
    voz.paso(
        "bajado",
        &format!(
            "{}Downloaded and checked: {}.",
            if voz.json { "" } else { "\r" },
            mb(total)
        ),
        json!({}),
    );
    Ok(())
}

/// Una carpeta nueva y vacía con nombre `.parcial` (lo que quedara de un intento cortado se borra).
fn parcial(final_: &Path) -> Result<PathBuf, Fallo> {
    let mut nombre = final_.as_os_str().to_owned();
    nombre.push(".parcial");
    let p = PathBuf::from(nombre);
    if p.exists() {
        std::fs::remove_dir_all(&p)
            .map_err(|e| del_disco("A previous attempt cannot be deleted", &e))?;
    }
    std::fs::create_dir_all(&p).map_err(|e| del_disco("The folder cannot be created", &e))?;
    Ok(p)
}

fn publicar(parcial: &Path, final_: &Path) -> Result<(), Fallo> {
    al_disco(parcial);
    std::fs::rename(parcial, final_)
        .map_err(|e| del_disco("What was set up could not be given its final name", &e))?;
    sincronizar_carpeta(final_);
    Ok(())
}

/// Corre un paso del montaje. Si falla con el disco lleno, lo dice así y no con lo que dijera el programa.
fn montar(datos: &Datos, que: &str, c: &mut Command) -> Result<(), Fallo> {
    let d = correr(c, TOPE_MONTAR).map_err(|e| Fallo::new("no_se_monta", format!("{que}: {e}")))?;
    if d.bien {
        return Ok(());
    }
    let dicho = final_de(&format!("{}\n{}", d.salida, d.errores));
    if libre(&datos.raiz).is_ok_and(|l| l < 16 << 20) || dicho.contains("No space left") {
        return Err(Fallo::new(
            "sin_sitio",
            format!("{que}: the disk filled up. Make room and repeat the command: what was already downloaded is \
                     reused."),
        ));
    }
    Err(Fallo::new("no_se_monta", format!("{que}: {dicho}")))
}

fn montar_python(voz: &mut Voz, datos: &Datos, entorno: &Entorno) -> Result<(), Fallo> {
    voz.paso(
        "montar",
        "Setting up (one or two minutes; longer on a slow disk)…",
        json!({}),
    );
    let disco = |e: std::io::Error| del_disco("Setting up the environment", &e);
    let final_ = datos.python(&entorno.id);
    let p = parcial(&final_)?;
    let descargas = datos.descargas();
    montar(
        datos,
        "The downloaded Python could not be opened",
        Command::new("tar")
            .arg("-xzf")
            .arg(descargas.join(&entorno.python.fichero))
            .arg("-C")
            .arg(&p),
    )?;
    let requisitos = p.join("requisitos.txt");
    std::fs::write(&requisitos, entorno.requisitos()).map_err(disco)?;
    let tmp = p.join("tmp");
    std::fs::create_dir(&tmp).map_err(disco)?;
    // Sin red (todo está ya bajado y comprobado), con las huellas otra vez y sin nada de la configuración de la
    // persona (PIP_*, PYTHON*, ~/.config/pip).
    montar(
        datos,
        "The libraries could not be installed",
        Command::new(interprete_en(&p))
            .args([
                "-I",
                "-m",
                "pip",
                "--isolated",
                "--disable-pip-version-check",
                "--no-input",
                "install",
            ])
            .args([
                "--quiet",
                "--no-index",
                "--no-deps",
                "--no-cache-dir",
                "--require-hashes",
            ])
            .args([
                "--only-binary",
                ":all:",
                "--root-user-action",
                "ignore",
                "--find-links",
            ])
            .arg(&descargas)
            .arg("-r")
            .arg(&requisitos)
            .env_clear()
            .env("PATH", "/usr/bin:/bin")
            .env("LANG", "C.UTF-8")
            .env("HOME", &tmp)
            .env("TMPDIR", &tmp),
    )?;
    std::fs::remove_dir_all(&tmp).map_err(disco)?;
    if final_.exists() {
        // Está pero no arrancaba (si no, no se habría llegado aquí).
        std::fs::remove_dir_all(&final_).map_err(disco)?;
    }
    publicar(&p, &final_)
}

fn montar_programa(
    voz: &mut Voz,
    datos: &Datos,
    paquete: &Paquete,
    entorno: &Entorno,
) -> Result<(), Fallo> {
    voz.paso("programa", "Copying the TALOS programs…", json!({}));
    let final_ = datos.programa(&paquete.ficha.id);
    let p = parcial(&final_)?;
    paquete.copiar_a(&p)?;
    // Los .pyc, ya hechos: si no, los escribiría el primer trabajo.
    montar(
        datos,
        "The workers could not be set up",
        Command::new(datos.interprete(&entorno.id))
            .args(["-I", "-m", "compileall", "-q"])
            .arg(p.join("trabajadores/talos_trabajadores"))
            .env_clear()
            .env("PATH", "/usr/bin:/bin"),
    )?;
    publicar(&p, &final_)
}

/// El fichero de ejecutores: el del paquete, con cada orden apuntando a lo instalado.
fn ejecutores(
    plantilla: &[u8],
    python: &str,
    correr: &str,
    bambu: Option<&str>,
) -> Result<Value, String> {
    let mut v: Value = serde_json::from_slice(plantilla).map_err(|e| e.to_string())?;
    let ordenes = v["ordenes"].as_object_mut().ok_or("`ordenes` is missing")?;
    for (orden, e) in ordenes {
        let mut argv = vec![python, "-s", correr];
        if orden == "se_imprime" {
            if let Some(b) = bambu {
                argv.extend(["--bambu", b]);
                e["entorno"] = json!([]);
            }
        }
        argv.push(orden);
        e["argv"] = json!(argv);
    }
    Ok(v)
}

fn escribir_instalado(datos: &Datos, paquete: &Paquete, nuevo: &Instalado) -> Result<(), Fallo> {
    let disco = |e: std::io::Error| del_disco("What was installed could not be recorded", &e);
    let programa = datos.programa(&nuevo.paquete);
    let texto = |r: &Path| r.to_string_lossy().into_owned();
    let plantilla = std::fs::read(programa.join(PLANTILLA_EJECUTORES)).map_err(disco)?;
    let ej = ejecutores(
        &plantilla,
        &texto(&datos.interprete(&nuevo.entorno)),
        &texto(&programa.join(CORRER)),
        nuevo.bambu.as_deref(),
    )
    .map_err(|e| {
        Fallo::new(
            "paquete_danado",
            format!(
                "{} is not valid ({e})",
                paquete.dir.join(PLANTILLA_EJECUTORES).display()
            ),
        )
    })?;
    // Mientras se cambia, no hay nada listo: un corte aquí no deja los ejecutores de uno con la ficha de otro.
    match std::fs::remove_file(datos.instalado()) {
        Err(e) if e.kind() != std::io::ErrorKind::NotFound => return Err(disco(e)),
        _ => {}
    }
    let json = |v: &Value| {
        serde_json::to_vec_pretty(v)
            .map(|mut b| {
                b.push(b'\n');
                b
            })
            .expect("a Value always converts to JSON")
    };
    escribir_atomico(&datos.ejecutores(), &json(&ej)).map_err(disco)?;
    std::fs::create_dir_all(datos.bin()).map_err(disco)?;
    for (enlace, dentro) in datos.enlaces() {
        let tmp = enlace.with_extension("tmp");
        let _ = std::fs::remove_file(&tmp);
        std::os::unix::fs::symlink(programa.join(dentro), &tmp)
            .and_then(|()| std::fs::rename(&tmp, &enlace))
            .map_err(disco)?;
    }
    let ficha = serde_json::to_value(nuevo).expect("an Instalado always converts to JSON");
    escribir_atomico(&datos.instalado(), &json(&ficha)).map_err(disco)?;
    al_disco(&datos.raiz);
    Ok(())
}

/// Borra lo bajado y lo de otras versiones que nadie esté usando (lo que se use se va la próxima vez).
fn recoger(datos: &Datos, nuevo: &Instalado) {
    let _ = std::fs::remove_dir_all(datos.descargas());
    let otros = |dir: PathBuf, queda: &str| -> Vec<PathBuf> {
        std::fs::read_dir(dir)
            .into_iter()
            .flatten()
            .flatten()
            .filter(|e| e.file_name().to_str() != Some(queda))
            .map(|e| e.path())
            .collect()
    };
    let (en_marcha, programas): (Vec<PathBuf>, Vec<PathBuf>) =
        otros(datos.programas(), &nuevo.paquete)
            .into_iter()
            .partition(|p| !en_uso(p).is_empty());
    // Un talos-mcp viejo en marcha lanzará más trabajos con su Python, aunque ahora no tenga ninguno.
    let pythones = if en_marcha.is_empty() {
        otros(datos.pythones(), &nuevo.entorno)
    } else {
        vec![]
    };
    for p in programas.into_iter().chain(pythones) {
        if en_uso(&p).is_empty() {
            let _ = std::fs::remove_dir_all(p);
        }
    }
}

/// `talos quitar`: lo que puso `preparar` y nada más. Devuelve lo que se ha quitado, en llano.
pub fn quitar() -> Result<String, Fallo> {
    let datos = Datos::del_entorno()?;
    let quedan = "Your projects, the stored jobs (~/.local/state/talos) and the app's settings are not touched.";
    if !datos.raiz.exists() {
        return Ok(format!(
            "There was nothing to remove in {}. {quedan}",
            datos.raiz.display()
        ));
    }
    if !datos.marca().is_file() {
        return Err(datos.no_es_de_talos());
    }
    let disco = |e: std::io::Error| {
        del_disco(
            &format!("{} could not be removed", datos.raiz.display()),
            &e,
        )
    };
    let cerrojo = abrir_para_cerrojo(&datos.cerrojo()).map_err(disco)?;
    if !intentar_cerrojo(&cerrojo).map_err(disco)? {
        return Err(Fallo::new(
            "ya_en_marcha",
            "A `talos preparar` is running: wait for it to finish, or stop it.",
        ));
    }
    let usan = en_uso(&datos.raiz);
    if !usan.is_empty() {
        let quien: Vec<String> = usan
            .iter()
            .map(|(p, e)| {
                format!(
                    "{} ({p})",
                    e.file_name().unwrap_or_default().to_string_lossy()
                )
            })
            .collect();
        return Err(Fallo::new(
            "en_uso",
            format!(
                "Something from TALOS is running: {}. Wait for it to finish, or close the agent that uses it, and \
                 repeat.",
                quien.join(", ")
            ),
        ));
    }
    // `instalado.json` lo primero: un corte a medias no deja nada que parezca listo. La marca, lo último.
    let enlaces = datos.enlaces().map(|(enlace, _)| enlace);
    for f in [datos.instalado(), datos.ejecutores()]
        .into_iter()
        .chain(enlaces)
    {
        match std::fs::remove_file(f) {
            Err(e) if e.kind() != std::io::ErrorKind::NotFound => return Err(disco(e)),
            _ => {}
        }
    }
    for d in [
        datos.programas(),
        datos.pythones(),
        datos.descargas(),
        datos.bin(),
    ] {
        match std::fs::remove_dir_all(d) {
            Err(e) if e.kind() != std::io::ErrorKind::NotFound => return Err(disco(e)),
            _ => {}
        }
    }
    let _ = std::fs::remove_file(datos.cerrojo());
    std::fs::remove_file(datos.marca()).map_err(disco)?;
    let resto = match std::fs::remove_dir(&datos.raiz) {
        Ok(()) => String::new(),
        Err(_) => {
            " Something that is not from TALOS is left inside: it has not been touched.".into()
        }
    };
    Ok(format!(
        "Removed: {}.{resto} {quedan}",
        datos.raiz.display()
    ))
}

/// `talos ejemplo <carpeta>`: deja el proyecto de ejemplo en una carpeta nueva (o vacía).
pub fn ejemplo(carpeta: &Path) -> Result<String, Fallo> {
    let paquete = paquete_propio()?;
    let datos = Datos::del_entorno()?;
    let i = datos
        .leer_instalado()
        .filter(|i| i.paquete == paquete.ficha.id)
        .ok_or_else(|| {
            Fallo::new(
                "sin_preparar",
                "TALOS has to be set up on this computer first: `talos preparar`.",
            )
        })?;
    let mut c = Command::new(datos.interprete(&i.entorno));
    c.arg("-s")
        .arg(datos.programa(&i.paquete).join(EJEMPLO))
        .arg("--salida")
        .arg(carpeta)
        .env_remove("PYTHONPATH")
        .env_remove("PYTHONHOME");
    if let Some(b) = &i.bambu {
        c.args(["--bambu", b]);
    }
    let d = correr(&mut c, Duration::from_secs(600)).map_err(|e| Fallo::new("ejemplo", e))?;
    if d.bien {
        Ok(d.salida.trim_end().to_string())
    } else {
        Err(Fallo::new(
            "ejemplo",
            format!("The example was not made: {}", final_de(&d.errores)),
        ))
    }
}

/// Lo que se dice al acabar de preparar.
pub fn despues(datos: &Datos, i: &Instalado) -> String {
    let bin = datos.bin().display().to_string();
    format!(
        "Ready: TALOS {} ({}).\n\
         \x20 To call it `talos` from any terminal:  export PATH='{bin}':\"$PATH\"\n\
         \x20 For an agent, over MCP:  claude mcp add talos -- '{bin}/talos-mcp' --raiz '<project folder>'\n\
         \x20 and link its skill, '{}/habilidad', as .claude/skills/talos inside the project\n\
         \x20 What can be done now and what is missing:  talos revisar\n\
         \x20 An example project:  talos ejemplo '<new folder>'",
        i.version,
        corto(&i.commit),
        datos.raiz.display(),
    )
}

#[cfg(test)]
mod pruebas {
    use super::*;

    #[test]
    fn los_ejecutores_apuntan_a_lo_instalado_y_conservan_topes_y_versiones() {
        let plantilla = std::fs::read(
            Path::new(env!("CARGO_MANIFEST_DIR"))
                .join("../..")
                .join(PLANTILLA_EJECUTORES),
        )
        .unwrap();
        let antes: Value = serde_json::from_slice(&plantilla).unwrap();
        let v = ejecutores(
            &plantilla,
            "/d ñ/python",
            "/d ñ/correr.py",
            Some("/b/Bambu.AppImage"),
        )
        .unwrap();
        for (orden, e) in v["ordenes"].as_object().unwrap() {
            let a = &antes["ordenes"][orden];
            for campo in ["version", "memoria_max_mb", "tiempo_max_s"] {
                assert_eq!(e[campo], a[campo], "{orden}.{campo}");
            }
            let argv = if orden == "se_imprime" {
                json!([
                    "/d ñ/python",
                    "-s",
                    "/d ñ/correr.py",
                    "--bambu",
                    "/b/Bambu.AppImage",
                    orden
                ])
            } else {
                json!(["/d ñ/python", "-s", "/d ñ/correr.py", orden])
            };
            assert_eq!(e["argv"], argv);
        }
        // Sin Bambu Studio apuntado, sigue valiendo la variable de quien llama.
        let sin = ejecutores(&plantilla, "/p", "/c", None).unwrap();
        assert_eq!(
            sin["ordenes"]["se_imprime"]["entorno"],
            json!(["BAMBU_APPIMAGE"])
        );
        let bytes = serde_json::to_vec(&sin).unwrap();
        talos_nucleo::ejecutores::Ejecutores::leer(&bytes).unwrap();
    }

    #[test]
    fn los_megas_se_dicen_en_llano() {
        assert_eq!(mb(415_749_477), "416 MB");
        assert_eq!(mb(1_480_000_000), "1.5 GB");
        assert_eq!(mb(1), "1 MB");
    }
}
