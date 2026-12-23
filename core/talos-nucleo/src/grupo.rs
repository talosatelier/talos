//! Tope de memoria con un grupo de control v2 delegado.
//!
//! `lanzar` arranca el supervisor dentro de su propio ámbito de systemd (`systemd-run --user --scope
//! -p Delegate=yes`). Dentro, el supervisor se mueve a `sup/` y el trabajador nace en `trabajo/`, que lleva el tope.
//! Así `memory.events` dice si murió por memoria y `cgroup.kill` mata también a los nietos que se escapan con `setsid`.

use std::ffi::CString;
use std::io;
use std::os::unix::ffi::OsStrExt;
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};

const RAIZ_CGROUP: &str = "/sys/fs/cgroup";

#[derive(Debug, Clone)]
pub struct Grupo {
    /// El ámbito `talos-….scope` del supervisor.
    pub ambito: PathBuf,
    /// `<ámbito>/trabajo`, donde nace el trabajador.
    pub trabajo: PathBuf,
}

/// Carpeta del grupo de control v2 de este proceso.
pub fn grupo_propio() -> io::Result<PathBuf> {
    let texto = std::fs::read_to_string("/proc/self/cgroup")?;
    let ruta = texto
        .lines()
        .find_map(|l| l.strip_prefix("0::"))
        .ok_or_else(|| {
            io::Error::other(
                "there is no control group v2 (the 0:: line is missing from /proc/self/cgroup)",
            )
        })?;
    Ok(PathBuf::from(RAIZ_CGROUP).join(ruta.trim_start_matches('/')))
}

fn escribir(ruta: &Path, texto: &str) -> Result<(), String> {
    std::fs::write(ruta, texto)
        .map_err(|e| format!("could not write “{texto}” to {}: {e}", ruta.display()))
}

impl Grupo {
    /// Prepara `sup/` y `trabajo/` dentro del ámbito propio y pone el tope. Solo actúa sobre un ámbito
    /// `talos-*.scope`: nunca toca el grupo de control de otro programa.
    pub fn preparar(memoria_max_mb: u64) -> Result<Grupo, String> {
        let ambito = grupo_propio().map_err(|e| e.to_string())?;
        let nombre = ambito
            .file_name()
            .map(|n| n.to_string_lossy().into_owned())
            .unwrap_or_default();
        if !(nombre.starts_with("talos-") && nombre.ends_with(".scope")) {
            return Err(format!(
                "the supervisor is not in a talos-*.scope scope but in {}",
                ambito.display()
            ));
        }
        let controladores =
            std::fs::read_to_string(ambito.join("cgroup.controllers")).map_err(|e| {
                format!(
                    "the controllers of {} cannot be read: {e}",
                    ambito.display()
                )
            })?;
        for c in ["memory", "pids"] {
            if !controladores.split_whitespace().any(|x| x == c) {
                return Err(format!(
                    "the controller “{c}” is not delegated in {}",
                    ambito.display()
                ));
            }
        }
        let sup = ambito.join("sup");
        let trabajo = ambito.join("trabajo");
        for d in [&sup, &trabajo] {
            match std::fs::create_dir(d) {
                Ok(()) => {}
                Err(e) if e.kind() == io::ErrorKind::AlreadyExists => {}
                Err(e) => return Err(format!("could not create {}: {e}", d.display())),
            }
        }
        escribir(&sup.join("cgroup.procs"), &std::process::id().to_string())?;
        escribir(&ambito.join("cgroup.subtree_control"), "+memory +pids")?;
        escribir(
            &trabajo.join("memory.max"),
            &(memoria_max_mb.saturating_mul(1 << 20)).to_string(),
        )?;
        if trabajo.join("memory.swap.max").exists() {
            escribir(&trabajo.join("memory.swap.max"), "0")?;
        }
        escribir(&trabajo.join("memory.oom.group"), "1")?;
        Ok(Grupo { ambito, trabajo })
    }

    /// Ruta de `trabajo/cgroup.procs`, lista para el hijo: escribir «0» ahí mete al que escribe.
    pub fn procs_trabajo(&self) -> CString {
        CString::new(self.trabajo.join("cgroup.procs").as_os_str().as_bytes())
            .expect("path with no null bytes")
    }

    /// Cuántos procesos del trabajo ha matado el sistema por memoria.
    pub fn muertes_por_memoria(&self) -> u64 {
        let texto = std::fs::read_to_string(self.trabajo.join("memory.events")).unwrap_or_default();
        texto
            .lines()
            .filter_map(|l| l.split_once(' '))
            .filter(|(k, _)| *k == "oom_kill" || *k == "oom_group_kill")
            .filter_map(|(_, v)| v.trim().parse::<u64>().ok())
            .max()
            .unwrap_or(0)
    }

    /// Mata todo lo que quede en `trabajo/`, espera a que se vacíe y lo borra.
    pub fn vaciar(&self, espera: Duration) -> Result<(), String> {
        matar_grupo(&self.trabajo).map_err(|e| e.to_string())?;
        let fin = Instant::now() + espera;
        while poblado(&self.trabajo) {
            if Instant::now() > fin {
                return Err(format!(
                    "{} still has processes after killing them",
                    self.trabajo.display()
                ));
            }
            std::thread::sleep(Duration::from_millis(10));
        }
        let _ = std::fs::remove_dir(&self.trabajo);
        Ok(())
    }
}

/// `true` si el grupo (o un subgrupo) tiene procesos vivos.
pub fn poblado(grupo: &Path) -> bool {
    std::fs::read_to_string(grupo.join("cgroup.events"))
        .map(|t| t.lines().any(|l| l.trim() == "populated 1"))
        .unwrap_or(false)
}

/// Mata con SIGKILL todo lo que haya en un grupo de control, nietos incluidos. Si no existe, no hay nada que matar.
pub fn matar_grupo(grupo: &Path) -> io::Result<()> {
    if !grupo.exists() {
        return Ok(());
    }
    match std::fs::write(grupo.join("cgroup.kill"), "1") {
        Ok(()) => Ok(()),
        Err(e) if e.kind() == io::ErrorKind::NotFound => {
            // Núcleos anteriores a 5.14: proceso a proceso.
            let procs = std::fs::read_to_string(grupo.join("cgroup.procs")).unwrap_or_default();
            for pid in procs.lines().filter_map(|l| l.trim().parse::<i32>().ok()) {
                // SAFETY: `kill` no toca memoria.
                unsafe { libc::kill(pid, libc::SIGKILL) };
            }
            Ok(())
        }
        Err(e) => Err(e),
    }
}

/// Los procesos de un grupo de control y de todos sus subgrupos (`cgroup.procs` de cada uno).
fn procesos(grupo: &Path) -> Vec<i32> {
    let mut pids: Vec<i32> = std::fs::read_to_string(grupo.join("cgroup.procs"))
        .unwrap_or_default()
        .lines()
        .filter_map(|l| l.trim().parse().ok())
        .collect();
    if let Ok(hijos) = std::fs::read_dir(grupo) {
        for h in hijos.flatten() {
            if h.file_type().is_ok_and(|t| t.is_dir()) {
                pids.extend(procesos(&h.path()));
            }
        }
    }
    pids
}

/// D-036, primer tiempo: SIGTERM a cada proceso del grupo y de sus subgrupos (el grupo de procesos del trabajador y
/// también los nietos que se fueron a otra sesión: así un montaje FUSE de un nieto se puede desmontar él solo).
pub fn avisar_grupo(grupo: &Path) {
    for pid in procesos(grupo) {
        // SAFETY: `kill` no toca memoria.
        unsafe { libc::kill(pid, libc::SIGTERM) };
    }
}

/// D-036: para un grupo en dos tiempos. SIGTERM, espera hasta `fin_gracia` a que se vacíe (si se vacía antes, no
/// espera más) y, si sigue con procesos, `cgroup.kill` y espera como mucho `espera` a que se vacíe.
pub fn parar_grupo(grupo: &Path, fin_gracia: Instant, espera: Duration) -> io::Result<()> {
    if !grupo.exists() {
        return Ok(());
    }
    avisar_grupo(grupo);
    while poblado(grupo) && Instant::now() < fin_gracia {
        std::thread::sleep(Duration::from_millis(10));
    }
    if poblado(grupo) {
        matar_y_esperar(grupo, espera)?;
    }
    Ok(())
}

/// `true` si `ruta` es el ámbito de systemd de ESTE trabajo y cuelga del usuario (M2):
/// `/sys/fs/cgroup/…/user@<uid>.service/…/talos-<id[..16]>-<n>-<n>.scope`, sin `.` ni `..`. Cualquier otra ruta
/// (la raíz, `user@….service`, el ámbito de otro trabajo o de otro programa) no se toca.
pub fn es_ambito_del_trabajo(ruta: &Path, id: &str) -> bool {
    use std::path::Component;
    // SAFETY: `getuid` no puede fallar ni toca memoria.
    let usuario = format!("user@{}.service", unsafe { libc::getuid() });
    let limpia = ruta
        .components()
        .all(|c| matches!(c, Component::RootDir | Component::Normal(_)));
    let del_usuario = ruta.components().any(|c| c.as_os_str() == usuario.as_str());
    let nombre = ruta
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or_default();
    let de_este = id.len() >= 16
        && nombre
            .strip_prefix(&format!("talos-{}-", &id[..16]))
            .and_then(|r| r.strip_suffix(".scope"))
            .and_then(|r| r.split_once('-'))
            .is_some_and(|(a, b)| {
                !a.is_empty()
                    && !b.is_empty()
                    && a.bytes().all(|x| x.is_ascii_digit())
                    && b.bytes().all(|x| x.is_ascii_digit())
            });
    limpia && ruta.starts_with(RAIZ_CGROUP) && del_usuario && de_este
}

/// Mata el grupo y espera (como mucho `espera`) a que se vacíe.
pub fn matar_y_esperar(grupo: &Path, espera: Duration) -> io::Result<()> {
    matar_grupo(grupo)?;
    let fin = Instant::now() + espera;
    while poblado(grupo) && Instant::now() < fin {
        std::thread::sleep(Duration::from_millis(10));
    }
    Ok(())
}

/// Instante de arranque de un proceso (campo 22 de `/proc/<pid>/stat`), para no confundirlo con otro que reuse el pid.
pub fn arranque_de(pid: i32) -> Option<u64> {
    let texto = std::fs::read_to_string(format!("/proc/{pid}/stat")).ok()?;
    let tras_nombre = &texto[texto.rfind(')')? + 1..];
    let campos: Vec<&str> = tras_nombre.split_whitespace().collect();
    // Tras el nombre empiezan en el campo 3 (estado): el 22 es el índice 19.
    let estado = campos.first()?;
    if *estado == "Z" || *estado == "X" {
        return None;
    }
    campos.get(19)?.parse().ok()
}

/// D-041 (H3): el grupo de procesos `pgid` es el del trabajador que arrancó en `arranque`, viva o no su líder: si en
/// `/proc/<pgid>` hay un proceso (vivo o zombi), tiene que ser ese; si no hay ninguno, el número no se ha vuelto a dar
/// mientras quede algún miembro del grupo (el núcleo no reutiliza un pid que es el grupo de alguien).
pub fn grupo_de_procesos_del_trabajador(pgid: i32, arranque: u64) -> bool {
    match std::fs::read_to_string(format!("/proc/{pgid}/stat")) {
        Err(_) => true,
        Ok(texto) => {
            texto.rfind(')').and_then(|i| {
                texto[i + 1..]
                    .split_whitespace()
                    .nth(19)?
                    .parse::<u64>()
                    .ok()
            }) == Some(arranque)
        }
    }
}

/// `true` si queda algún proceso (también un zombi) en el grupo de procesos `pgid`.
pub fn grupo_de_procesos_poblado(pgid: i32) -> bool {
    // SAFETY: la señal 0 no se entrega; `kill` no toca memoria.
    unsafe { libc::kill(-pgid, 0) == 0 }
}

/// D-041 (H3): sin tope, para el grupo de procesos del trabajador en dos tiempos: SIGTERM, espera hasta `fin_gracia`
/// mientras quede alguien en el grupo y, si queda, SIGKILL al grupo entero, viva o no el líder.
pub fn parar_grupo_de_procesos(pgid: i32, arranque: u64, fin_gracia: Instant) {
    if !grupo_de_procesos_del_trabajador(pgid, arranque) {
        return;
    }
    // SAFETY: `kill` no toca memoria; el grupo es el del trabajador (comprobado arriba).
    unsafe { libc::kill(-pgid, libc::SIGTERM) };
    while grupo_de_procesos_poblado(pgid) && Instant::now() < fin_gracia {
        std::thread::sleep(Duration::from_millis(10));
    }
    if grupo_de_procesos_poblado(pgid) && grupo_de_procesos_del_trabajador(pgid, arranque) {
        // SAFETY: como arriba.
        unsafe { libc::kill(-pgid, libc::SIGKILL) };
    }
}

/// `true` si el proceso `pid` sigue vivo y es el mismo que arrancó en `arranque`.
pub fn sigue_vivo(pid: i32, arranque: u64) -> bool {
    arranque_de(pid) == Some(arranque)
}

#[cfg(test)]
mod pruebas {
    use super::*;

    #[test]
    fn el_arranque_del_proceso_propio_se_lee_y_es_estable() {
        let pid = std::process::id() as i32;
        let a = arranque_de(pid).expect("sin arranque propio");
        assert!(sigue_vivo(pid, a));
        assert!(!sigue_vivo(pid, a + 1));
    }

    #[test]
    fn solo_se_toca_el_ambito_del_propio_trabajo_y_del_usuario() {
        let id = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
        // SAFETY: `getuid` no puede fallar.
        let uid = unsafe { libc::getuid() };
        let base =
            format!("/sys/fs/cgroup/user.slice/user-{uid}.slice/user@{uid}.service/app.slice");
        assert!(es_ambito_del_trabajo(
            Path::new(&format!("{base}/talos-0123456789abcdef-77-123.scope")),
            id
        ));
        for mala in [
            "/sys/fs/cgroup".to_string(),
            "/sys/fs/cgroup/".to_string(),
            format!("/sys/fs/cgroup/user.slice/user-{uid}.slice/user@{uid}.service"),
            format!("{base}/talos-fedcba9876543210-77-123.scope"),
            format!("{base}/prueba-victima-1.scope"),
            format!("{base}/talos-0123456789abcdef-77-123.scope/.."),
            format!("{base}/../app.slice/talos-0123456789abcdef-77-123.scope"),
            format!("{base}/talos-0123456789abcdef-x-123.scope"),
            "/sys/fs/cgroup/user.slice/user-0.slice/user@0.service/app.slice/talos-0123456789abcdef-77-123.scope"
                .to_string(),
            "/tmp/talos-0123456789abcdef-77-123.scope".to_string(),
            "talos-0123456789abcdef-77-123.scope".to_string(),
        ] {
            if uid == 0 && mala.contains("user@0.service") {
                continue;
            }
            assert!(!es_ambito_del_trabajo(Path::new(&mala), id), "aceptó {mala}");
        }
    }

    #[test]
    fn un_pid_que_no_existe_no_sigue_vivo() {
        assert_eq!(arranque_de(i32::MAX), None);
    }

    #[test]
    fn preparar_fuera_de_un_ambito_talos_se_niega_sin_tocar_nada() {
        // Las pruebas corren en el grupo de la terminal, no en un ámbito talos-*.scope.
        let propio = grupo_propio().unwrap();
        let antes: Vec<_> = std::fs::read_dir(&propio)
            .unwrap()
            .map(|e| e.unwrap().file_name())
            .collect();
        let r = Grupo::preparar(10);
        assert!(r.is_err());
        let despues: Vec<_> = std::fs::read_dir(&propio)
            .unwrap()
            .map(|e| e.unwrap().file_name())
            .collect();
        assert_eq!(antes, despues);
    }
}
