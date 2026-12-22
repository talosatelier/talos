//! Dónde vive cada cosa en disco. El disco es la cola (D-013).

use std::ffi::OsString;
use std::path::{Path, PathBuf};

/// `$TALOS_ESTADO`, o `$XDG_STATE_HOME/talos`, o `~/.local/state/talos`.
///
/// `TALOS_ESTADO` relativa es un error (B8): cada carpeta desde la que se lanzara tendría su propia cola y sus
/// propios turnos. `XDG_STATE_HOME` relativa se ignora, como pide la especificación XDG. `Err` lleva el mensaje para
/// quien lanza (código `carpeta_estado_invalida`).
pub fn carpeta_estado(var: impl Fn(&str) -> Option<OsString>) -> Result<PathBuf, String> {
    let no_vacia = |nombre: &str| var(nombre).filter(|v| !v.is_empty()).map(PathBuf::from);
    if let Some(ruta) = no_vacia("TALOS_ESTADO") {
        if ruta.is_absolute() {
            return Ok(ruta);
        }
        return Err(format!(
            "TALOS_ESTADO=«{}» es una ruta relativa: cada carpeta desde la que se lanzara tendría su propia cola y \
             sus propios turnos. Pon una ruta absoluta fuera de la carpeta del proyecto (por ejemplo \
             TALOS_ESTADO=\"$HOME/.local/state/talos\"; dentro, el servidor MCP no arranca) o quita la variable para \
             usar $XDG_STATE_HOME/talos o ~/.local/state/talos.",
            ruta.display()
        ));
    }
    if let Some(ruta) = no_vacia("XDG_STATE_HOME").filter(|r| r.is_absolute()) {
        return Ok(ruta.join("talos"));
    }
    if let Some(casa) = no_vacia("HOME").filter(|r| r.is_absolute()) {
        return Ok(casa.join(".local/state/talos"));
    }
    Err(
        "No hay carpeta de estado: faltan TALOS_ESTADO, XDG_STATE_HOME y HOME (o no son absolutas). Pon \
         TALOS_ESTADO con la ruta absoluta de una carpeta donde guardar los trabajos."
            .into(),
    )
}

/// Por qué la carpeta de estado no sirve, dicho para quien la tiene que arreglar (B9), o `None` si no se ve nada
/// raro. `escribir`: además, que se pueda escribir en ella (para `lanzar`; `estado` solo lee).
pub fn problema_carpeta_estado(raiz: &Path, escribir: bool) -> Option<String> {
    let r = raiz.display();
    let otra = "o elige otra con TALOS_ESTADO (ruta absoluta)";
    match std::fs::symlink_metadata(raiz) {
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => None,
        Err(e) => Some(format!(
            "La carpeta de estado {r} no se puede mirar ({e}): revisa los permisos de las carpetas que la contienen \
             {otra}."
        )),
        Ok(m) if m.file_type().is_symlink() && std::fs::metadata(raiz).is_err() => {
            let destino = std::fs::read_link(raiz)
                .map(|d| d.display().to_string())
                .unwrap_or_default();
            Some(format!(
                "La carpeta de estado {r} es un enlace simbólico roto (apunta a «{destino}», que no existe): crea la \
                 carpeta a la que apunta, borra el enlace para que TALOS la cree, {otra}."
            ))
        }
        Ok(_) if !raiz.is_dir() => Some(format!(
            "La carpeta de estado {r} existe pero es un fichero, no una carpeta: muévelo o bórralo para que TALOS \
             cree ahí la carpeta, {otra}."
        )),
        Ok(_) if escribir && !se_puede_escribir(raiz) => Some(format!(
            "No tienes permiso de escritura en la carpeta de estado {r}: dale permiso (chmod u+rwx), {otra}."
        )),
        Ok(_) => None,
    }
}

fn se_puede_escribir(dir: &Path) -> bool {
    use std::os::unix::ffi::OsStrExt;
    let Ok(c) = std::ffi::CString::new(dir.as_os_str().as_bytes()) else {
        return false;
    };
    // SAFETY: `access` solo lee la cadena terminada en nulo, que es nuestra.
    unsafe { libc::access(c.as_ptr(), libc::W_OK | libc::X_OK) == 0 }
}

#[derive(Debug, Clone)]
pub struct Rutas {
    pub raiz: PathBuf,
}

/// Los ficheros de un trabajo: `trabajos/<id>/…`.
#[derive(Debug, Clone)]
pub struct RutasTrabajo {
    pub dir: PathBuf,
    pub peticion: PathBuf,
    pub estado: PathBuf,
    pub progreso: PathBuf,
    pub registro: PathBuf,
    pub recibo: PathBuf,
    /// Cerrojo que tiene el supervisor mientras vive. Quien lo coge con el trabajo sin recibo, lo cierra.
    pub cierre: PathBuf,
    /// Marca de «cancelar» que deja `talos cancelar`.
    pub cancelar: PathBuf,
    /// Cerrojo que coge el supervisor mientras no puede escribir por disco lleno (no necesita sitio).
    pub espacio: PathBuf,
    /// Carpeta del trabajador: escribe ahí su `recibo.json` y su `progreso.jsonl`.
    pub salida: PathBuf,
    /// Copias de solo lectura de las entradas, tal y como se pesaron: la carpeta base del trabajador.
    pub entradas: PathBuf,
    /// `TMPDIR` del trabajador (un laminador escribe ahí decenas de MB). Se borra al cerrar el trabajo.
    pub tmp: PathBuf,
    /// Hueco reservado al arrancar el supervisor para anotar cómo acabó sin necesitar sitio nuevo (disco lleno).
    pub reserva: PathBuf,
    /// Ruta del ámbito del supervisor, aparte de `estado.json`: si este se daña, quien cierra sabe qué parar (B1).
    pub ambito: PathBuf,
}

impl RutasTrabajo {
    pub fn en(dir: PathBuf) -> RutasTrabajo {
        RutasTrabajo {
            peticion: dir.join("peticion.json"),
            estado: dir.join("estado.json"),
            progreso: dir.join("progreso.jsonl"),
            registro: dir.join("registro.log"),
            recibo: dir.join("recibo.json"),
            cierre: dir.join("cierre.lock"),
            cancelar: dir.join("cancelar"),
            espacio: dir.join("espacio.lock"),
            salida: dir.join("salida"),
            entradas: dir.join("entradas"),
            tmp: dir.join("tmp"),
            reserva: dir.join("cierre.reserva"),
            ambito: dir.join("ambito"),
            dir,
        }
    }

    pub fn salida_recibo(&self) -> PathBuf {
        self.salida.join("recibo.json")
    }

    pub fn salida_progreso(&self) -> PathBuf {
        self.salida.join("progreso.jsonl")
    }
}

impl Rutas {
    pub fn new(raiz: PathBuf) -> Rutas {
        Rutas { raiz }
    }

    pub fn trabajos(&self) -> PathBuf {
        self.raiz.join("trabajos")
    }

    pub fn trabajo(&self, id: &str) -> RutasTrabajo {
        RutasTrabajo::en(self.trabajos().join(id))
    }

    pub fn turnos(&self) -> PathBuf {
        self.raiz.join("turnos")
    }

    pub fn turno(&self, k: u32) -> PathBuf {
        self.turnos().join(format!("turno-{k}.lock"))
    }
}

#[cfg(test)]
mod pruebas {
    use super::*;
    use std::collections::HashMap;

    fn con(vars: &[(&str, &str)]) -> impl Fn(&str) -> Option<OsString> {
        let mapa: HashMap<String, OsString> = vars
            .iter()
            .map(|(k, v)| (k.to_string(), OsString::from(v)))
            .collect();
        move |k| mapa.get(k).cloned()
    }

    #[test]
    fn talos_estado_manda_sobre_xdg_y_home() {
        let r = carpeta_estado(con(&[
            ("TALOS_ESTADO", "/e"),
            ("XDG_STATE_HOME", "/x"),
            ("HOME", "/h"),
        ]));
        assert_eq!(r.unwrap(), PathBuf::from("/e"));
    }

    #[test]
    fn talos_estado_relativa_es_un_error_que_dice_que_poner() {
        for relativa in ["est", "./est", "../est", "~/est"] {
            let e = carpeta_estado(con(&[("TALOS_ESTADO", relativa), ("HOME", "/h")])).unwrap_err();
            assert!(e.contains(relativa) && e.contains("ruta absoluta"), "{e}");
            // R1: el ejemplo no puede llevarla dentro del proyecto (la raíz de serie del servidor MCP).
            assert!(!e.contains("$PWD"), "{e}");
        }
    }

    #[test]
    fn sin_talos_estado_va_a_xdg_y_si_no_a_home() {
        let r = carpeta_estado(con(&[("XDG_STATE_HOME", "/x"), ("HOME", "/h")]));
        assert_eq!(r.unwrap(), PathBuf::from("/x/talos"));
        let r = carpeta_estado(con(&[("XDG_STATE_HOME", "relativa"), ("HOME", "/h")]));
        assert_eq!(r.unwrap(), PathBuf::from("/h/.local/state/talos"));
        let r = carpeta_estado(con(&[("TALOS_ESTADO", ""), ("HOME", "/h")]));
        assert_eq!(r.unwrap(), PathBuf::from("/h/.local/state/talos"));
    }

    #[test]
    fn sin_ninguna_variable_es_un_error_no_un_panico() {
        assert!(carpeta_estado(con(&[])).is_err());
    }
}
