//! De dónde sale el fichero de ejecutores cuando nadie lo da, y pasar de la copia del paquete a la instalada.

use std::os::unix::process::CommandExt;
use std::path::PathBuf;

use crate::datos::Datos;
use crate::paquete::Paquete;

/// Lo que dice un binario del repo, como siempre: ahí el fichero de ejecutores se da.
const FALTA: &str = "falta la ruta (opción --ejecutores o variable TALOS_EJECUTORES)";

/// El fichero de ejecutores que generó `talos preparar`, si el binario que corre es del paquete que está preparado.
pub fn ejecutores() -> Result<PathBuf, String> {
    let paquete = Paquete::propio()
        .map_err(|f| f.texto)?
        .ok_or_else(|| FALTA.to_string())?;
    let datos = Datos::del_entorno().map_err(|f| f.texto)?;
    match datos.leer_instalado() {
        None => Err("TALOS aún no está preparado en este equipo: ejecuta «talos preparar» (dice antes cuánto baja)".into()),
        Some(i) if i.paquete != paquete.ficha.id => Err(format!(
            "este TALOS ({} {}) no es el que se preparó ({} {}): ejecuta «talos preparar» con el nuevo para ponerlo al día",
            paquete.ficha.version, corto(&paquete.ficha.commit), i.version, corto(&i.commit)
        )),
        Some(_) => Ok(datos.ejecutores()),
    }
}

pub fn corto(commit: &str) -> &str {
    commit.get(..8).unwrap_or(commit)
}

/// Si este binario es el del paquete (un AppImage montado en `/tmp/.mount_…`) y está preparado ese mismo paquete, sigue
/// con el de `programa/<id>`: los trabajos viven más que el montaje, y con el suyo se quedarían sin programa al
/// desmontarlo. No vuelve si cambia; si no toca o no se puede, vuelve y sigue el de ahora.
pub fn pasar_a_lo_instalado(nombre: &str) {
    let Ok(Some(p)) = Paquete::propio() else {
        return;
    };
    let Ok(datos) = Datos::del_entorno() else {
        return;
    };
    if datos
        .leer_instalado()
        .is_none_or(|i| i.paquete != p.ficha.id)
    {
        return;
    }
    let dir = datos.programa(&p.ficha.id);
    if std::fs::canonicalize(&dir).is_ok_and(|d| d != p.dir) && dir.join(nombre).is_file() {
        let _ = std::process::Command::new(dir.join(nombre))
            .args(std::env::args_os().skip(1))
            .exec();
    }
}
