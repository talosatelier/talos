//! Lo que se mira del equipo: sitio en el disco, glibc, programas del PATH y quién usa una carpeta.

use std::ffi::{CStr, CString};
use std::os::unix::ffi::OsStrExt;
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

/// Los bytes que puede escribir quien llama en el disco de `ruta` (o de su primer antecesor que exista).
pub fn libre(ruta: &Path) -> std::io::Result<u64> {
    let dir = ruta
        .ancestors()
        .find(|d| d.exists())
        .unwrap_or(Path::new("/"));
    let c = CString::new(dir.as_os_str().as_bytes())?;
    // SAFETY: `statvfs` es una estructura de enteros y la llamada solo lee la cadena, que es nuestra.
    let (r, s) = unsafe {
        let mut s: libc::statvfs = std::mem::zeroed();
        (libc::statvfs(c.as_ptr(), &mut s), s)
    };
    if r != 0 {
        return Err(std::io::Error::last_os_error());
    }
    // Los dos campos son u64 en Linux x86_64, la única plataforma.
    Ok(s.f_bavail * s.f_frsize)
}

/// Manda al disco lo escrito en el sistema de ficheros de `dir`: antes de dar un nombre definitivo a una carpeta.
pub fn al_disco(dir: &Path) {
    use std::os::fd::AsRawFd;
    if let Ok(f) = std::fs::File::open(dir) {
        // SAFETY: descriptor abierto y nuestro.
        unsafe { libc::syncfs(f.as_raw_fd()) };
    }
}

pub fn glibc() -> Option<[u32; 2]> {
    // SAFETY: devuelve una cadena estática terminada en nulo.
    let v = unsafe { CStr::from_ptr(libc::gnu_get_libc_version()) };
    let mut p = v.to_str().ok()?.split('.').map(|n| n.parse().ok());
    Some([p.next()??, p.next()??])
}

pub fn es_ejecutable(ruta: &Path) -> bool {
    use std::os::unix::fs::PermissionsExt;
    std::fs::metadata(ruta).is_ok_and(|m| m.is_file() && m.permissions().mode() & 0o111 != 0)
}

pub fn en_el_path(nombre: &str) -> Option<PathBuf> {
    std::env::split_paths(&std::env::var_os("PATH")?)
        .filter(|d| d.is_absolute())
        .map(|d| d.join(nombre))
        .find(|r| es_ejecutable(r))
}

/// Los procesos (menos este) cuyo programa está dentro de `dir`: `(pid, programa)`.
pub fn en_uso(dir: &Path) -> Vec<(u32, PathBuf)> {
    let Ok(dir) = std::fs::canonicalize(dir) else {
        return vec![];
    };
    let Ok(proc) = std::fs::read_dir("/proc") else {
        return vec![];
    };
    proc.flatten()
        .filter_map(|e| {
            let pid: u32 = e.file_name().to_str()?.parse().ok()?;
            let exe = std::fs::read_link(e.path().join("exe")).ok()?;
            (pid != std::process::id() && exe.starts_with(&dir)).then_some((pid, exe))
        })
        .collect()
}

/// Si este proceso muere, el hijo también: un `talos preparar` matado no deja nada escribiendo por detrás.
pub fn morir_conmigo(c: &mut Command) -> &mut Command {
    // SAFETY: entre `fork` y `exec` solo se llama a `prctl`, que es segura ahí.
    unsafe {
        c.pre_exec(|| {
            libc::prctl(libc::PR_SET_PDEATHSIG, libc::SIGKILL);
            Ok(())
        })
    }
}

pub struct Dicho {
    pub bien: bool,
    pub salida: String,
    pub errores: String,
}

/// Corre la orden con tope de tiempo y recoge lo que dice. `Err` si no arranca o se pasa.
pub fn correr(c: &mut Command, tope: Duration) -> Result<Dicho, String> {
    let nombre = c.get_program().to_string_lossy().into_owned();
    let mut hijo = morir_conmigo(
        c.stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped()),
    )
    .spawn()
    .map_err(|e| format!("{nombre} does not start: {e}"))?;
    let leer = |f: Option<Box<dyn std::io::Read + Send>>| {
        std::thread::spawn(move || {
            let mut b = Vec::new();
            if let Some(mut f) = f {
                let _ = f.read_to_end(&mut b);
            }
            String::from_utf8_lossy(&b).into_owned()
        })
    };
    let salida = leer(hijo.stdout.take().map(|f| Box::new(f) as _));
    let errores = leer(hijo.stderr.take().map(|f| Box::new(f) as _));
    let fin = Instant::now() + tope;
    loop {
        match hijo.try_wait() {
            Ok(Some(s)) => {
                return Ok(Dicho {
                    bien: s.success(),
                    salida: salida.join().unwrap_or_default(),
                    errores: errores.join().unwrap_or_default(),
                })
            }
            Ok(None) if Instant::now() < fin => std::thread::sleep(Duration::from_millis(20)),
            _ => {
                let _ = hijo.kill();
                let _ = hijo.wait();
                return Err(format!("{nombre} did not finish in {} s", tope.as_secs()));
            }
        }
    }
}

/// Las últimas líneas con algo, en una.
pub fn final_de(texto: &str) -> String {
    let l: Vec<&str> = texto
        .lines()
        .map(str::trim)
        .filter(|l| !l.is_empty())
        .collect();
    l[l.len().saturating_sub(3)..].join(" · ")
}
