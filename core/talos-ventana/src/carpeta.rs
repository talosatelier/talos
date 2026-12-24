//! Una carpeta abierta al arrancar (`--project`, `--state`): todo lo que se lee de ella baja desde su descriptor,
//! sin volver a resolver su ruta (D-029, D-030), con `talos_nucleo::disco::abrir_bajo`.

use std::ffi::OsString;
use std::fs::{File, FileType, OpenOptions};
use std::io;
use std::os::fd::AsRawFd;
use std::os::unix::fs::{MetadataExt, OpenOptionsExt};
use std::path::{Path, PathBuf};

pub struct Carpeta {
    dir: File,
    /// La ruta resuelta al abrirla (para mostrarla; no se usa para abrir nada).
    pub ruta: PathBuf,
}

/// Una entrada de una carpeta: su nombre y su tipo, sin seguir enlaces.
pub struct Entrada {
    pub nombre: OsString,
    pub tipo: FileType,
}

impl Carpeta {
    /// Resuelve `ruta` y abre la carpeta (`O_PATH | O_DIRECTORY`). Lo que no existe o no es una carpeta: `Err`.
    pub fn abrir(ruta: &Path) -> io::Result<Carpeta> {
        let ruta = std::fs::canonicalize(ruta)?;
        let dir = abrir_carpeta(&ruta)?;
        Ok(Carpeta { dir, ruta })
    }

    /// What to say if it is a project of before ([`talos_nucleo::old_project`]).
    pub fn old_project(&self) -> Option<String> {
        talos_nucleo::old_project::in_folder(&self.dir, &self.ruta)
    }

    /// Un fichero regular que queda debajo (D-030). `InvalidInput` = no se admite (sale de la carpeta, es un enlace
    /// mágico, no es un fichero regular); otro error = no existe o no se puede leer.
    pub fn abrir_fichero(&self, rel: &str) -> io::Result<File> {
        talos_nucleo::disco::abrir_bajo(&self.dir, rel)
    }

    /// Una subcarpeta que queda debajo (`""` = la propia carpeta).
    pub fn abrir_subcarpeta(&self, rel: &str) -> io::Result<Carpeta> {
        let dir = talos_nucleo::disco::abrir_carpeta_bajo(&self.dir, rel)?;
        let ruta = match rel {
            "" | "." => self.ruta.clone(),
            _ => self.ruta.join(rel),
        };
        Ok(Carpeta { dir, ruta })
    }

    /// Las entradas de la carpeta (sin `.` ni `..`), leídas por su descriptor (`/proc/self/fd/N`), sin seguir enlaces.
    pub fn listar(&self) -> io::Result<Vec<Entrada>> {
        let mut entradas = Vec::new();
        for e in std::fs::read_dir(format!("/proc/self/fd/{}", self.dir.as_raw_fd()))? {
            let e = e?;
            entradas.push(Entrada {
                nombre: e.file_name(),
                tipo: e.file_type()?,
            });
        }
        Ok(entradas)
    }

    /// Metadatos de una entrada de esta carpeta, sin seguir enlaces (`fstatat` sobre el descriptor de la lista).
    pub fn listar_con_metadatos(&self) -> io::Result<Vec<(Entrada, std::fs::Metadata)>> {
        let mut entradas = Vec::new();
        for e in std::fs::read_dir(format!("/proc/self/fd/{}", self.dir.as_raw_fd()))? {
            let e = e?;
            let Ok(m) = e.metadata() else {
                continue; // se borró entre listar y mirar: no está
            };
            entradas.push((
                Entrada {
                    nombre: e.file_name(),
                    tipo: m.file_type(),
                },
                m,
            ));
        }
        Ok(entradas)
    }

    /// Metadatos de lo que hay en `rel` debajo (`""` = la propia carpeta), sin seguir el último enlace. Solo para
    /// vigilar (no se lee nada): va por la ruta `/proc/self/fd/N/rel`, que sigue los enlaces de en medio.
    pub fn metadatos(&self, rel: &str) -> io::Result<std::fs::Metadata> {
        if rel.is_empty() {
            return self.dir.metadata();
        }
        std::fs::symlink_metadata(format!("/proc/self/fd/{}/{rel}", self.dir.as_raw_fd()))
    }

    /// `false` si la carpeta ya no se puede leer: borrada (sin enlaces) o sin permiso para listarla.
    pub fn viva(&self) -> bool {
        match self.dir.metadata() {
            Ok(m) if m.nlink() > 0 => {
                std::fs::read_dir(format!("/proc/self/fd/{}", self.dir.as_raw_fd())).is_ok()
            }
            _ => false,
        }
    }
}

fn abrir_carpeta(ruta: &Path) -> io::Result<File> {
    OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_PATH | libc::O_DIRECTORY | libc::O_CLOEXEC)
        .open(ruta)
}

#[cfg(test)]
mod pruebas {
    use super::*;

    fn temporal(nombre: &str) -> PathBuf {
        let d = std::env::temp_dir().join(format!(
            "talos-ventana-carpeta-{nombre}-{}",
            std::process::id()
        ));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(&d).unwrap();
        d
    }

    #[test]
    fn lo_que_se_abre_baja_desde_la_carpeta_y_no_sale_por_un_enlace() {
        use std::io::Read;
        let d = temporal("download");
        let base = d.join("base");
        std::fs::create_dir_all(base.join("sub")).unwrap();
        std::fs::write(base.join("sub/a.json"), b"dentro").unwrap();
        std::fs::write(d.join("fuera.json"), b"fuera").unwrap();
        std::os::unix::fs::symlink("../fuera.json", base.join("sale.json")).unwrap();
        std::os::unix::fs::symlink(d.join("fuera.json"), base.join("absoluto.json")).unwrap();
        std::os::unix::fs::symlink("sub/a.json", base.join("dentro.json")).unwrap();
        let c = Carpeta::abrir(&base).unwrap();
        let mut t = String::new();
        c.abrir_fichero("dentro.json")
            .unwrap()
            .read_to_string(&mut t)
            .unwrap();
        assert_eq!(t, "dentro");
        for mala in ["sale.json", "absoluto.json", "../fuera.json", "sub"] {
            let e = c.abrir_fichero(mala).map(|_| ()).unwrap_err();
            assert_eq!(e.kind(), io::ErrorKind::InvalidInput, "{mala}: {e}");
        }
        let nombres: Vec<String> = c
            .abrir_subcarpeta("sub")
            .unwrap()
            .listar()
            .unwrap()
            .into_iter()
            .map(|e| e.nombre.to_string_lossy().into_owned())
            .collect();
        assert_eq!(nombres, ["a.json"]);
        assert!(c.viva());
        std::fs::remove_dir_all(&d).unwrap();
        assert!(!c.viva(), "borrada tenía que dejar de estar viva");
    }
}
