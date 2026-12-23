//! Escrituras que o están enteras o no están, y cerrojos de fichero.

use std::fs::{File, OpenOptions};
use std::io::{self, Write};
use std::os::fd::AsRawFd;
use std::path::Path;
use std::sync::atomic::{AtomicU64, Ordering};

static SECUENCIA: AtomicU64 = AtomicU64::new(0);

fn nombre_temporal(destino: &Path) -> std::path::PathBuf {
    let n = SECUENCIA.fetch_add(1, Ordering::Relaxed);
    let nombre = destino
        .file_name()
        .map(|n| n.to_string_lossy().into_owned())
        .unwrap_or_default();
    destino.with_file_name(format!(".{nombre}.tmp-{}-{n}", std::process::id()))
}

/// Escribe `contenido` en un temporal junto a `destino`. Si falla a medias (disco lleno), no deja el temporal.
pub fn escribir_temporal(
    destino: &Path,
    contenido: &[u8],
    sincronizar: bool,
) -> io::Result<std::path::PathBuf> {
    let tmp = nombre_temporal(destino);
    let mut f = OpenOptions::new().write(true).create_new(true).open(&tmp)?;
    let escrito = f
        .write_all(contenido)
        .and_then(|()| if sincronizar { f.sync_all() } else { Ok(()) });
    if let Err(e) = escrito {
        drop(f);
        let _ = std::fs::remove_file(&tmp);
        return Err(e);
    }
    Ok(tmp)
}

pub fn sincronizar_carpeta(fichero: &Path) {
    if let Some(dir) = fichero.parent() {
        if let Ok(d) = File::open(dir) {
            let _ = d.sync_all();
        }
    }
}

/// Fichero temporal + cambio de nombre: quien lee ve el contenido viejo o el nuevo, nunca uno a medias.
pub fn escribir_atomico(destino: &Path, contenido: &[u8]) -> io::Result<()> {
    let tmp = escribir_temporal(destino, contenido, false)?;
    std::fs::rename(&tmp, destino).inspect_err(|_| {
        let _ = std::fs::remove_file(&tmp);
    })
}

/// Como [`escribir_atomico`], pero si `destino` ya existe no lo toca y devuelve `Ok(false)`: gana el primero.
/// Con `fsync` del fichero y de la carpeta, porque es lo que no se puede perder (el recibo).
pub fn publicar_sin_reemplazar(destino: &Path, contenido: &[u8]) -> io::Result<bool> {
    let tmp = escribir_temporal(destino, contenido, true)?;
    let resultado = std::fs::hard_link(&tmp, destino);
    let _ = std::fs::remove_file(&tmp);
    match resultado {
        Ok(()) => {
            sincronizar_carpeta(destino);
            Ok(true)
        }
        Err(e) if e.kind() == io::ErrorKind::AlreadyExists => Ok(false),
        Err(e) => Err(e),
    }
}

/// Cerrojo exclusivo sin esperar (`flock`). `Ok(false)` si lo tiene otro.
pub fn intentar_cerrojo(f: &File) -> io::Result<bool> {
    // SAFETY: `flock` sobre un descriptor abierto que es nuestro.
    let r = unsafe { libc::flock(f.as_raw_fd(), libc::LOCK_EX | libc::LOCK_NB) };
    if r == 0 {
        return Ok(true);
    }
    let e = io::Error::last_os_error();
    if e.raw_os_error() == Some(libc::EWOULDBLOCK) {
        Ok(false)
    } else {
        Err(e)
    }
}

pub fn abrir_para_cerrojo(ruta: &Path) -> io::Result<File> {
    OpenOptions::new()
        .read(true)
        .write(true)
        .create(true)
        .truncate(false)
        .open(ruta)
}

/// Marca o desmarca «cerrar al hacer exec» en un descriptor.
pub fn poner_cloexec(fd: i32, cerrar: bool) -> io::Result<()> {
    // SAFETY: `fcntl` con F_GETFD/F_SETFD no toca memoria.
    unsafe {
        let banderas = libc::fcntl(fd, libc::F_GETFD);
        if banderas < 0 {
            return Err(io::Error::last_os_error());
        }
        let nuevas = if cerrar {
            banderas | libc::FD_CLOEXEC
        } else {
            banderas & !libc::FD_CLOEXEC
        };
        if libc::fcntl(fd, libc::F_SETFD, nuevas) < 0 {
            return Err(io::Error::last_os_error());
        }
    }
    Ok(())
}

/// `true` si el error es de disco lleno (o cuota agotada).
pub fn es_sin_espacio(e: &io::Error) -> bool {
    matches!(e.raw_os_error(), Some(libc::ENOSPC) | Some(libc::EDQUOT))
        || e.kind() == io::ErrorKind::StorageFull
}

/// `true` si en la carpeta caben `bytes` más (se reserva un temporal con `posix_fallocate` y se borra).
pub fn hay_sitio(dir: &Path, bytes: i64) -> bool {
    let tmp = dir.join(format!(".sitio-{}", std::process::id()));
    match OpenOptions::new().write(true).create_new(true).open(&tmp) {
        Err(e) => !es_sin_espacio(&e),
        Ok(f) => {
            // SAFETY: `posix_fallocate` sobre un descriptor nuestro; devuelve el error, no toca memoria.
            let r = unsafe { libc::posix_fallocate(f.as_raw_fd(), 0, bytes) };
            drop(f);
            let _ = std::fs::remove_file(&tmp);
            r != libc::ENOSPC && r != libc::EDQUOT
        }
    }
}

/// `true` si otro proceso tiene ahora el cerrojo del fichero (que no se crea si no existe).
pub fn cerrojo_cogido_por_otro(ruta: &Path) -> bool {
    match OpenOptions::new().read(true).open(ruta) {
        Ok(f) => matches!(intentar_cerrojo(&f), Ok(false)),
        Err(_) => false,
    }
}

/// Abre para leer sin bloquear (un FIFO no cuelga) y exige un fichero regular. Con `seguir_enlaces = false`, un
/// enlace simbólico en el último componente se rechaza: es lo que se usa con todo lo que escribe el trabajador.
pub fn abrir_regular(ruta: &Path, seguir_enlaces: bool) -> io::Result<File> {
    use std::os::unix::fs::OpenOptionsExt;
    let mut banderas = libc::O_NONBLOCK | libc::O_CLOEXEC;
    if !seguir_enlaces {
        banderas |= libc::O_NOFOLLOW;
    }
    let f = OpenOptions::new()
        .read(true)
        .custom_flags(banderas)
        .open(ruta)
        .map_err(|e| {
            if e.raw_os_error() == Some(libc::ELOOP) {
                io::Error::new(
                    io::ErrorKind::InvalidInput,
                    "it is a symbolic link and is not followed",
                )
            } else {
                e
            }
        })?;
    exigir_regular(f)
}

/// El descriptor ya abierto tiene que ser un fichero regular (`fstat`); si no, `InvalidInput` con qué es.
fn exigir_regular(f: File) -> io::Result<File> {
    use std::os::unix::fs::FileTypeExt;
    let tipo = f.metadata()?.file_type();
    if !tipo.is_file() {
        let que = if tipo.is_dir() {
            "a folder"
        } else if tipo.is_fifo() {
            "a FIFO"
        } else if tipo.is_char_device() || tipo.is_block_device() {
            "a device"
        } else {
            "something that is not a regular file"
        };
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            format!("it is {que}, not a regular file"),
        ));
    }
    Ok(f)
}

fn no_admitida(que: &str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidInput, que.to_string())
}

/// Veces que se repite `openat2` si el núcleo avisa de una carrera (`EAGAIN`) antes de rendirse.
const REINTENTOS_OPENAT2: usize = 32;

/// Abre para leer la entrada `ruta` (relativa) bajando desde la carpeta `base` ya abierta, sin salir de ella
/// (D-030): con `openat2(RESOLVE_BENEATH | RESOLVE_NO_MAGICLINKS)`, que sigue los enlaces que quedan dentro; si el
/// sistema no tiene `openat2` (o lo bloquea un filtro), componente a componente con `O_NOFOLLOW`, y entonces ningún
/// enlace vale. Lo abierto tiene que ser un fichero regular (`fstat` del descriptor). `InvalidInput` = no se admite
/// (sale de la base, es un enlace sin `openat2`, no es un fichero regular); otro error = no existe o no se puede leer.
pub fn abrir_bajo(base: &File, ruta: &str) -> io::Result<File> {
    let f = match abrir_bajo_openat2(base, ruta, false) {
        Err(e) if matches!(e.raw_os_error(), Some(libc::ENOSYS) | Some(libc::EPERM)) => {
            abrir_bajo_por_componentes(base, ruta, false)?
        }
        otro => otro?,
    };
    exigir_regular(f)
}

/// Como [`abrir_bajo`], pero para una carpeta (`O_PATH | O_DIRECTORY`): la carpeta base de una llamada bajo el
/// descriptor de su raíz (D-038). `""` o `"."` es la propia raíz. `InvalidInput` = sale por un enlace (o, sin
/// `openat2`, pasa por uno); otro error = no existe, no es una carpeta o no se puede abrir.
pub fn abrir_carpeta_bajo(base: &File, ruta: &str) -> io::Result<File> {
    let ruta = if ruta.is_empty() { "." } else { ruta };
    match abrir_bajo_openat2(base, ruta, true) {
        Err(e) if matches!(e.raw_os_error(), Some(libc::ENOSYS) | Some(libc::EPERM)) => {
            abrir_bajo_por_componentes(base, ruta, true)
        }
        otro => otro,
    }
}

fn ruta_c(ruta: &str) -> io::Result<std::ffi::CString> {
    std::ffi::CString::new(ruta).map_err(|_| {
        io::Error::new(
            io::ErrorKind::InvalidFilename,
            "the path contains a null byte",
        )
    })
}

fn abrir_bajo_openat2(base: &File, ruta: &str, carpeta: bool) -> io::Result<File> {
    use std::os::fd::FromRawFd;
    let c = ruta_c(ruta)?;
    // SAFETY: `open_how` es un struct C de enteros: con ceros es válido (sin modo ni banderas).
    let mut how: libc::open_how = unsafe { std::mem::zeroed() };
    how.flags = if carpeta {
        (libc::O_PATH | libc::O_DIRECTORY | libc::O_CLOEXEC) as u64
    } else {
        (libc::O_RDONLY | libc::O_NONBLOCK | libc::O_CLOEXEC | libc::O_NOCTTY) as u64
    };
    how.resolve = libc::RESOLVE_BENEATH | libc::RESOLVE_NO_MAGICLINKS;
    for _ in 0..REINTENTOS_OPENAT2 {
        // SAFETY: `openat2` con un descriptor nuestro, una ruta terminada en nulo y `how` de su tamaño.
        let fd = unsafe {
            libc::syscall(
                libc::SYS_openat2,
                base.as_raw_fd(),
                c.as_ptr(),
                &how as *const libc::open_how,
                std::mem::size_of::<libc::open_how>(),
            )
        };
        if fd >= 0 {
            // SAFETY: el descriptor lo acaba de abrir `openat2` y no es de nadie más.
            return Ok(unsafe { File::from_raw_fd(fd as i32) });
        }
        let e = io::Error::last_os_error();
        match e.raw_os_error() {
            Some(libc::EAGAIN) | Some(libc::EINTR) => continue,
            Some(libc::EXDEV) => {
                return Err(no_admitida(
                    "it leaves the base folder (through a symbolic link that points outside or to an absolute path)",
                ))
            }
            Some(libc::ELOOP) => {
                return Err(no_admitida(
                    "it goes through too many symbolic links or through a /proc link",
                ))
            }
            _ => return Err(e),
        }
    }
    Err(no_admitida(
        "it changes while being opened (the system reported a race when resolving it)",
    ))
}

/// El camino de reserva sin `openat2`: cada carpeta con `O_PATH | O_DIRECTORY | O_NOFOLLOW` y el fichero con
/// `O_NOFOLLOW`, cada uno bajando del anterior. Ningún enlace vale, tampoco uno que quede dentro.
fn abrir_bajo_por_componentes(base: &File, ruta: &str, carpeta: bool) -> io::Result<File> {
    use std::os::fd::FromRawFd;
    let partes: Vec<&str> = ruta
        .split('/')
        .filter(|p| !p.is_empty() && *p != ".")
        .collect();
    let Some((ultima, carpetas)) = partes.split_last() else {
        if carpeta {
            return base.try_clone();
        }
        return Err(no_admitida("it is the base folder, not a regular file"));
    };
    let abrir = |dir: &File, parte: &str, banderas: i32| -> io::Result<File> {
        if parte == ".." {
            return Err(no_admitida("it leaves the base folder (`..`)"));
        }
        let c = ruta_c(parte)?;
        // SAFETY: `openat` con un descriptor nuestro y una ruta terminada en nulo.
        let fd = unsafe { libc::openat(dir.as_raw_fd(), c.as_ptr(), banderas) };
        if fd >= 0 {
            // SAFETY: el descriptor lo acaba de abrir `openat` y no es de nadie más.
            return Ok(unsafe { File::from_raw_fd(fd) });
        }
        let e = io::Error::last_os_error();
        if matches!(e.raw_os_error(), Some(libc::ELOOP) | Some(libc::ENOTDIR))
            && es_enlace_en(dir, &c)
        {
            return Err(no_admitida(
                "it goes through a symbolic link (this system has no openat2: none are followed)",
            ));
        }
        Err(e)
    };
    let mut actual: Option<File> = None;
    for parte in carpetas {
        let dir = actual.as_ref().unwrap_or(base);
        let siguiente = abrir(
            dir,
            parte,
            libc::O_PATH | libc::O_DIRECTORY | libc::O_NOFOLLOW | libc::O_CLOEXEC,
        )?;
        actual = Some(siguiente);
    }
    abrir(
        actual.as_ref().unwrap_or(base),
        ultima,
        if carpeta {
            libc::O_PATH | libc::O_DIRECTORY | libc::O_NOFOLLOW | libc::O_CLOEXEC
        } else {
            libc::O_RDONLY | libc::O_NONBLOCK | libc::O_NOFOLLOW | libc::O_CLOEXEC | libc::O_NOCTTY
        },
    )
}

/// `true` si `nombre` dentro de `dir` es un enlace simbólico (sin seguirlo).
fn es_enlace_en(dir: &File, nombre: &std::ffi::CStr) -> bool {
    // SAFETY: `fstatat` solo escribe en `st`, que es nuestro.
    let mut st: libc::stat = unsafe { std::mem::zeroed() };
    let r = unsafe {
        libc::fstatat(
            dir.as_raw_fd(),
            nombre.as_ptr(),
            &mut st,
            libc::AT_SYMLINK_NOFOLLOW,
        )
    };
    r == 0 && (st.st_mode & libc::S_IFMT) == libc::S_IFLNK
}

/// Lee entero un fichero regular de como mucho `max` bytes (ver [`abrir_regular`]). Más grande: `FileTooLarge`.
pub fn leer_acotado(ruta: &Path, max: u64, seguir_enlaces: bool) -> io::Result<Vec<u8>> {
    let f = abrir_regular(ruta, seguir_enlaces)?;
    leer_hasta(f, max)
}

/// Lee de `r` como mucho `max` bytes; si hay más, `FileTooLarge` (nunca carga más de `max + 1`).
pub fn leer_hasta(r: impl io::Read, max: u64) -> io::Result<Vec<u8>> {
    use std::io::Read;
    let mut bytes = Vec::new();
    r.take(max.saturating_add(1)).read_to_end(&mut bytes)?;
    if bytes.len() as u64 > max {
        return Err(io::Error::new(
            io::ErrorKind::FileTooLarge,
            format!("it is over {max} bytes"),
        ));
    }
    Ok(bytes)
}

/// Añade una línea al final de un fichero (abierto en modo `append`).
pub fn anadir_linea(ruta: &Path, linea: &str) -> io::Result<()> {
    let mut f = OpenOptions::new().create(true).append(true).open(ruta)?;
    f.write_all(format!("{linea}\n").as_bytes())
}

/// Los puntos de montaje de `mountinfo` (el texto de `/proc/self/mountinfo`) que quedan en `carpeta` o debajo, con
/// su tipo, del más hondo al menos (así se desmonta primero lo de dentro). Un punto montado dos veces sale dos veces.
pub fn montajes_bajo(mountinfo: &str, carpeta: &Path) -> Vec<(std::path::PathBuf, String)> {
    use std::os::unix::ffi::OsStringExt;
    let mut montajes: Vec<(std::path::PathBuf, String)> = mountinfo
        .lines()
        .filter_map(|l| {
            let campos: Vec<&str> = l.split(' ').collect();
            let punto = std::ffi::OsString::from_vec(desescapar_mountinfo(campos.get(4)?));
            // Tras los campos opcionales va «-» y luego el tipo.
            let guion = campos.iter().skip(6).position(|c| *c == "-")? + 6;
            Some((punto.into(), campos.get(guion + 1)?.to_string()))
        })
        .filter(|(p, _): &(std::path::PathBuf, String)| p.starts_with(carpeta))
        .collect();
    montajes.sort_by_key(|(p, _)| std::cmp::Reverse(p.components().count()));
    montajes
}

/// `\ooo` (octal) de `mountinfo` a su byte: así vienen el espacio, el tabulador, el salto de línea y la barra inversa.
fn desescapar_mountinfo(campo: &str) -> Vec<u8> {
    let b = campo.as_bytes();
    let mut fuera = Vec::with_capacity(b.len());
    let mut i = 0;
    while i < b.len() {
        let octal = b
            .get(i + 1..i + 4)
            .filter(|o| o.iter().all(|c| (b'0'..=b'7').contains(c)));
        match (b[i], octal) {
            (b'\\', Some(o)) => {
                fuera.push(o.iter().fold(0u8, |n, c| n.wrapping_mul(8) + (c - b'0')));
                i += 4;
            }
            (c, _) => {
                fuera.push(c);
                i += 1;
            }
        }
    }
    fuera
}

#[cfg(test)]
mod pruebas {
    use super::*;

    /// D-036 (2): los montajes bajo la carpeta de un trabajo, de un `mountinfo` de ejemplo (sin FUSE de verdad: eso lo
    /// prueba `fallos.rs`). La carpeta hermana con el mismo prefijo no cuenta; los escapes se deshacen.
    #[test]
    fn los_montajes_bajo_una_carpeta_salen_de_mountinfo_del_mas_hondo_al_menos() {
        let t = "/e/trabajos/abc";
        let mountinfo = format!(
            "29 1 259:4 / / rw,relatime shared:1 - ext4 /dev/nvme0n1p4 rw\n\
             5684 29 0:123 / {t}/salida/montaje ro,nosuid,nodev,relatime shared:1034 - fuse.talosprueba talosprueba ro,user_id=1000\n\
             5685 5684 0:124 / {t}/salida/montaje/dentro rw shared:9 master:3 - fuse.otro otro rw\n\
             5686 29 0:125 / {t}/tmp/con\\040espacio rw - tmpfs tmpfs rw\n\
             5687 29 0:126 / /e/trabajos/abcd/salida rw - fuse.x x rw\n\
             5688 29 0:127 / /e/trabajos rw - tmpfs tmpfs rw\n"
        );
        let m = montajes_bajo(&mountinfo, Path::new(t));
        let rutas: Vec<String> = m.iter().map(|(p, _)| p.display().to_string()).collect();
        assert_eq!(
            rutas,
            [
                format!("{t}/salida/montaje/dentro"),
                format!("{t}/salida/montaje"),
                format!("{t}/tmp/con espacio"),
            ]
        );
        assert_eq!(m[0].1, "fuse.otro");
        assert_eq!(m[1].1, "fuse.talosprueba");
        assert_eq!(m[2].1, "tmpfs");
        assert!(montajes_bajo("basura\n\n1 2 3\n", Path::new(t)).is_empty());
        assert_eq!(desescapar_mountinfo("a\\134b\\011c\\0"), b"a\\b\tc\\0");
    }

    fn carpeta(nombre: &str) -> std::path::PathBuf {
        let d = std::env::temp_dir().join(format!("talos-disco-{nombre}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(&d).unwrap();
        d
    }

    #[test]
    fn publicar_sin_reemplazar_deja_ganar_al_primero_y_no_deja_temporales() {
        let d = carpeta("publicar");
        let r = d.join("recibo.json");
        assert!(publicar_sin_reemplazar(&r, b"primero").unwrap());
        assert!(!publicar_sin_reemplazar(&r, b"segundo").unwrap());
        assert_eq!(std::fs::read(&r).unwrap(), b"primero");
        let restos: Vec<_> = std::fs::read_dir(&d).unwrap().collect();
        assert_eq!(restos.len(), 1, "quedan temporales: {restos:?}");
        std::fs::remove_dir_all(&d).unwrap();
    }

    #[test]
    fn escribir_atomico_sustituye_entero() {
        let d = carpeta("atomico");
        let r = d.join("estado.json");
        escribir_atomico(&r, b"uno").unwrap();
        escribir_atomico(&r, b"dos").unwrap();
        assert_eq!(std::fs::read(&r).unwrap(), b"dos");
        assert_eq!(std::fs::read_dir(&d).unwrap().count(), 1);
        std::fs::remove_dir_all(&d).unwrap();
    }

    type Abrir = dyn Fn(&File, &str) -> io::Result<File>;

    fn por_componentes(b: &File, r: &str) -> io::Result<File> {
        exigir_regular(abrir_bajo_por_componentes(b, r, false)?)
    }

    /// `base/sub/x.stl` (dentro) y `base/lnk` → carpeta de fuera con otro `x.stl`; un hilo intercambia sin parar `sub`
    /// y `lnk` con `renameat2(RENAME_EXCHANGE)` (la sonda s10b). Devuelve (abiertas, rechazadas); ninguna abierta
    /// puede ser la de fuera.
    fn carrera(nombre: &str, abrir: &Abrir, enlace_absoluto: bool) -> (usize, usize) {
        use std::io::Read;
        use std::sync::atomic::AtomicBool;
        use std::sync::Arc;
        let d = carpeta(nombre);
        let base = d.join("base");
        let fuera = d.join("fuera");
        std::fs::create_dir_all(base.join("sub")).unwrap();
        std::fs::create_dir_all(&fuera).unwrap();
        std::fs::write(base.join("sub/x.stl"), b"solid dentro").unwrap();
        std::fs::write(fuera.join("x.stl"), b"solid FUERA").unwrap();
        let destino = if enlace_absoluto {
            fuera.clone()
        } else {
            std::path::PathBuf::from("../fuera")
        };
        std::os::unix::fs::symlink(destino, base.join("lnk")).unwrap();
        let parar = Arc::new(AtomicBool::new(false));
        let (a, c) = (
            std::ffi::CString::new(base.join("sub").to_str().unwrap()).unwrap(),
            std::ffi::CString::new(base.join("lnk").to_str().unwrap()).unwrap(),
        );
        let p = parar.clone();
        let hilo = std::thread::spawn(move || {
            while !p.load(Ordering::Relaxed) {
                // SAFETY: `renameat2` con dos rutas terminadas en nulo que son nuestras.
                unsafe {
                    libc::renameat2(
                        libc::AT_FDCWD,
                        a.as_ptr(),
                        libc::AT_FDCWD,
                        c.as_ptr(),
                        libc::RENAME_EXCHANGE,
                    )
                };
            }
        });
        let dir = File::open(&base).unwrap();
        let (mut abiertas, mut rechazadas) = (0, 0);
        for _ in 0..20_000 {
            match abrir(&dir, "sub/x.stl") {
                Ok(mut f) => {
                    let mut t = String::new();
                    f.read_to_string(&mut t).unwrap();
                    assert_eq!(t, "solid dentro", "se abrió el fichero de fuera");
                    abiertas += 1;
                }
                Err(_) => rechazadas += 1,
            }
        }
        parar.store(true, Ordering::Relaxed);
        hilo.join().unwrap();
        std::fs::remove_dir_all(&d).unwrap();
        (abiertas, rechazadas)
    }

    #[test]
    fn la_carrera_de_un_enlace_cambiado_por_una_carpeta_nunca_abre_un_fichero_de_fuera() {
        for (nombre, abrir, absoluto) in [
            ("carrera-openat2", &abrir_bajo as &Abrir, false),
            ("carrera-openat2-abs", &abrir_bajo as &Abrir, true),
            ("carrera-reserva", &por_componentes as &Abrir, false),
            ("carrera-reserva-abs", &por_componentes as &Abrir, true),
        ] {
            let (abiertas, rechazadas) = carrera(nombre, abrir, absoluto);
            eprintln!("{nombre}: {abiertas} abiertas (dentro), {rechazadas} rechazadas");
            // Los dos estados se vieron: la carrera pasó de verdad.
            assert!(abiertas > 0 && rechazadas > 0, "{nombre}");
        }
    }

    #[test]
    fn abrir_bajo_la_base_sigue_enlaces_de_dentro_y_el_camino_de_reserva_ninguno() {
        use std::io::Read;
        let d = carpeta("bajo");
        let base = d.join("base");
        std::fs::create_dir_all(base.join("sub")).unwrap();
        std::fs::create_dir_all(d.join("fuera")).unwrap();
        std::fs::write(base.join("sub/x.stl"), b"solid dentro").unwrap();
        std::fs::write(d.join("fuera/x.stl"), b"solid fuera").unwrap();
        std::fs::write(base.join("f.stl"), b"solid f").unwrap();
        let enlace = |destino: &Path, nombre: &str| {
            std::os::unix::fs::symlink(destino, base.join(nombre)).unwrap()
        };
        enlace(Path::new("sub/x.stl"), "enlace_dentro");
        enlace(Path::new("sub"), "subenlace");
        enlace(&base.join("sub/x.stl"), "absoluto_dentro");
        enlace(Path::new("../fuera/x.stl"), "enlace_fuera");
        enlace(Path::new("/proc/self/environ"), "magico");
        let fifo = std::ffi::CString::new(base.join("tubo").to_str().unwrap()).unwrap();
        // SAFETY: `mkfifo` con una ruta terminada en nulo que es nuestra.
        assert_eq!(unsafe { libc::mkfifo(fifo.as_ptr(), 0o600) }, 0);
        let dir = File::open(&base).unwrap();
        let leer = |r: io::Result<File>| {
            let mut t = String::new();
            r.unwrap().read_to_string(&mut t).unwrap();
            t
        };
        // (ruta, con openat2, por componentes): Some(texto) = se abre; None = no se admite.
        let casos: [(&str, Option<&str>, Option<&str>); 11] = [
            ("f.stl", Some("solid f"), Some("solid f")),
            ("./sub//x.stl", Some("solid dentro"), Some("solid dentro")),
            ("enlace_dentro", Some("solid dentro"), None),
            ("subenlace/x.stl", Some("solid dentro"), None),
            // RESOLVE_BENEATH no deja pasar un enlace absoluto, aunque apunte dentro (nucleo/README.md).
            ("absoluto_dentro", None, None),
            ("enlace_fuera", None, None),
            ("magico", None, None),
            ("../fuera/x.stl", None, None),
            ("sub", None, None),
            ("tubo", None, None),
            (".", None, None),
        ];
        for (ruta, con_openat2, por_partes) in casos {
            for (camino, esperado, r) in [
                ("openat2", con_openat2, abrir_bajo(&dir, ruta)),
                ("reserva", por_partes, por_componentes(&dir, ruta)),
            ] {
                match esperado {
                    Some(t) => assert_eq!(leer(r), t, "{camino} {ruta}"),
                    None => assert_eq!(
                        r.map(|_| ()).unwrap_err().kind(),
                        io::ErrorKind::InvalidInput,
                        "{camino} {ruta}: tenía que ser «no admitida»"
                    ),
                }
            }
        }
        // Lo que no existe (o pasa por un fichero) no es «no admitida»: es ilegible.
        for ruta in ["no-existe.stl", "f.stl/x", "sub/no.stl", "a\0b"] {
            for (camino, r) in [
                ("openat2", abrir_bajo(&dir, ruta)),
                ("reserva", por_componentes(&dir, ruta)),
            ] {
                let e = r.map(|_| ()).unwrap_err();
                assert_ne!(
                    e.kind(),
                    io::ErrorKind::InvalidInput,
                    "{camino} {ruta}: {e}"
                );
            }
        }
        std::fs::remove_dir_all(&d).unwrap();
    }

    #[test]
    fn el_cerrojo_lo_tiene_uno_solo_hasta_que_lo_suelta() {
        let d = carpeta("cerrojo");
        let r = d.join("c.lock");
        let a = abrir_para_cerrojo(&r).unwrap();
        let b = abrir_para_cerrojo(&r).unwrap();
        assert!(intentar_cerrojo(&a).unwrap());
        assert!(!intentar_cerrojo(&b).unwrap());
        drop(a);
        assert!(intentar_cerrojo(&b).unwrap());
        std::fs::remove_dir_all(&d).unwrap();
    }
}
