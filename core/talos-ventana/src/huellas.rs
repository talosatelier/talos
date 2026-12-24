//! Huellas (sha256 en hexadecimal minúscula de los bytes, §3) de ficheros ya abiertos, con memoria (§8.2): una huella
//! se guarda solo si, cuando se calculó, el fichero llevaba al menos [`REPOSO`] sin tocarse (fechas de modificación y
//! de cambio) y no cambió mientras se leía; se reutiliza solo si desde entonces no han cambiado su tamaño, sus fechas
//! ni su inodo. Un fichero tocado hace menos se vuelve a leer en cada petición.
//!
//! Por qué el minuto: hay escrituras que cambian el contenido sin mover las fechas (una página de un `mmap` que ya
//! estaba sucia; dos escrituras del mismo tamaño en el mismo tic del reloj del núcleo, ~1-4 ms). Pasan justo después
//! de tocar el fichero, no un minuto después. **Límite conocido** (§8.2, se dice y no se arregla): una escritura que
//! cambie el contenido sin mover tamaño ni fechas pasado ese minuto no se ve hasta el siguiente cambio de fechas o un
//! reinicio. La fecha de cambio (`ctime`) no se puede poner a mano.

use std::collections::HashMap;
use std::fs::{File, Metadata};
use std::io::{self, Read, Seek, SeekFrom};
use std::os::unix::fs::MetadataExt;
use std::sync::Mutex;
use std::time::{Duration, SystemTime};

use sha2::{Digest, Sha256};

/// Entradas como mucho en la memoria; al pasar, se vacía (es solo para no repetir trabajo).
const GUARDADAS_MAX: usize = 100_000;
/// Lo que tiene que llevar un fichero sin tocarse para que su huella se guarde (§8.2).
pub const REPOSO: Duration = Duration::from_secs(60);

/// Lo que tiene que seguir igual para no volver a leer un fichero.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Firma {
    pub bytes: u64,
    mtime: (i64, i64),
    ctime: (i64, i64),
}

impl Firma {
    pub fn de(m: &Metadata) -> Firma {
        Firma {
            bytes: m.size(),
            mtime: (m.mtime(), m.mtime_nsec()),
            ctime: (m.ctime(), m.ctime_nsec()),
        }
    }

    /// `true` si en `ahora` sus dos fechas tienen al menos [`REPOSO`]. Una fecha en el futuro (reloj que va hacia
    /// atrás, otro equipo) no está en reposo.
    pub fn en_reposo(&self, ahora: SystemTime) -> bool {
        en_reposo(self.mtime, ahora) && en_reposo(self.ctime, ahora)
    }
}

/// `true` si la fecha `(segundos, nanosegundos)` desde 1970 es posterior a `ahora`.
pub fn futura(fecha: (i64, i64), ahora: SystemTime) -> bool {
    let ahora_ns = match ahora.duration_since(SystemTime::UNIX_EPOCH) {
        Ok(d) => d.as_nanos() as i128,
        Err(e) => -(e.duration().as_nanos() as i128),
    };
    i128::from(fecha.0) * 1_000_000_000 + i128::from(fecha.1) > ahora_ns
}

/// `true` si la fecha `(segundos, nanosegundos)` desde 1970 tiene al menos [`REPOSO`] en `ahora`.
pub fn en_reposo(fecha: (i64, i64), ahora: SystemTime) -> bool {
    let Ok(ahora) = ahora.duration_since(SystemTime::UNIX_EPOCH) else {
        return false;
    };
    let ahora_ns = i128::from(ahora.as_secs()) * 1_000_000_000 + i128::from(ahora.subsec_nanos());
    let fecha_ns = i128::from(fecha.0) * 1_000_000_000 + i128::from(fecha.1);
    ahora_ns - fecha_ns >= REPOSO.as_nanos() as i128
}

/// Formas únicas guardadas como mucho ([`Huellas::canon`]); al pasar, se vacía (solo es para no repetir trabajo).
const CANONES_MAX: usize = 10_000;

/// Una forma única guardada: la firma del fichero, la huella de los bytes de los que se calculó y la forma.
type CanonGuardado = (Firma, String, Option<[u8; 32]>);

#[derive(Default)]
pub struct Huellas {
    guardadas: Mutex<HashMap<(u64, u64), (Firma, String)>>,
    canones: Mutex<HashMap<(u64, u64), CanonGuardado>>,
    /// Ficheros con alguna fecha del futuro: su firma y cuándo se vio así por primera vez (§8.14).
    futuros: Mutex<HashMap<(u64, u64), (Firma, SystemTime)>>,
}

/// La huella de un fichero y su tamaño en bytes.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Huella {
    pub sha256: String,
    pub bytes: u64,
}

impl Huellas {
    pub fn new() -> Huellas {
        Huellas::default()
    }

    /// La huella de `f` (lee desde el principio).
    pub fn de(&self, f: &mut File) -> io::Result<Huella> {
        self.de_en(f, SystemTime::now(), || {})
    }

    /// [`Huellas::de`] con el reloj dado y `tras_leer` corrido entre la lectura y la segunda mirada a las fechas (las
    /// pruebas cambian ahí el fichero). La huella se guarda solo si el fichero estaba en reposo en `ahora` y no
    /// cambió mientras se leía.
    pub fn de_en(
        &self,
        f: &mut File,
        ahora: SystemTime,
        tras_leer: impl FnOnce(),
    ) -> io::Result<Huella> {
        let antes = f.metadata()?;
        let clave = (antes.dev(), antes.ino());
        let firma = Firma::de(&antes);
        if let Some(sha256) = self.guardada(clave, firma) {
            return Ok(Huella {
                sha256,
                bytes: firma.bytes,
            });
        }
        f.seek(SeekFrom::Start(0))?;
        let sha256 = sha256_de(f)?;
        tras_leer();
        // Se guarda con las fechas de después de leer: si el fichero cambió mientras se leía, la huella leída no es la
        // de esas fechas y no se puede guardar.
        let despues = Firma::de(&f.metadata()?);
        if despues == firma && self.reposa(clave, despues, ahora) {
            let mut g = self.guardadas.lock().unwrap_or_else(|e| e.into_inner());
            if g.len() >= GUARDADAS_MAX {
                g.clear();
            }
            g.insert(clave, (despues, sha256.clone()));
        }
        Ok(Huella {
            sha256,
            bytes: firma.bytes,
        })
    }

    /// Huellas guardadas ahora mismo.
    pub fn cuantas(&self) -> usize {
        self.guardadas
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .len()
    }

    /// La forma única para el cotejo ([`crate::cotejo::canonico`]) de `bytes`, los de un JSON de huella `sha256` leído
    /// del fichero `clave` (dispositivo, inodo), que tenía la firma `firma` antes de leerlo. Se calcula una vez: se
    /// guarda con la regla de §8.2 (el fichero llevaba un minuto sin tocarse) y se reutiliza solo si la firma **y** la
    /// huella de los bytes son las mismas, así que nunca da la forma de otros bytes.
    pub fn canon(
        &self,
        clave: (u64, u64),
        firma: Firma,
        sha256: &str,
        bytes: &[u8],
    ) -> Option<[u8; 32]> {
        self.canon_en(clave, firma, sha256, bytes, SystemTime::now())
    }

    /// [`Huellas::canon`] con el reloj dado.
    pub fn canon_en(
        &self,
        clave: (u64, u64),
        firma: Firma,
        sha256: &str,
        bytes: &[u8],
        ahora: SystemTime,
    ) -> Option<[u8; 32]> {
        {
            let g = self.canones.lock().unwrap_or_else(|e| e.into_inner());
            if let Some((f, s, c)) = g.get(&clave) {
                if *f == firma && s == sha256 {
                    return *c;
                }
            }
        }
        let c = crate::cotejo::canonico(bytes);
        if self.reposa(clave, firma, ahora) {
            let mut g = self.canones.lock().unwrap_or_else(|e| e.into_inner());
            if g.len() >= CANONES_MAX {
                g.clear();
            }
            g.insert(clave, (firma, sha256.to_string(), c));
        }
        c
    }

    /// Formas únicas guardadas ahora mismo.
    pub fn canones(&self) -> usize {
        self.canones.lock().unwrap_or_else(|e| e.into_inner()).len()
    }

    /// `true` si lo calculado del fichero `clave` con la firma `firma` se puede guardar en `ahora` (§8.2): sus fechas
    /// llevan un minuto quietas. Una fecha del futuro cuenta como recién tocada solo durante [`REPOSO`] desde que se
    /// vio así por primera vez (§8.14).
    fn reposa(&self, clave: (u64, u64), firma: Firma, ahora: SystemTime) -> bool {
        if firma.en_reposo(ahora) {
            return true;
        }
        let quieta = |f| futura(f, ahora) || en_reposo(f, ahora);
        if !(quieta(firma.mtime) && quieta(firma.ctime)) {
            return false;
        }
        let mut g = self.futuros.lock().unwrap_or_else(|e| e.into_inner());
        if g.len() >= GUARDADAS_MAX {
            g.clear();
        }
        let (f, desde) = g.entry(clave).or_insert((firma, ahora));
        if *f != firma {
            *f = firma;
            *desde = ahora;
        }
        ahora.duration_since(*desde).is_ok_and(|d| d >= REPOSO)
    }

    fn guardada(&self, clave: (u64, u64), firma: Firma) -> Option<String> {
        let g = self.guardadas.lock().unwrap_or_else(|e| e.into_inner());
        g.get(&clave)
            .filter(|(f, _)| *f == firma)
            .map(|(_, s)| s.clone())
    }
}

/// sha256 de lo que queda por leer de `r`, por trozos (no carga el fichero entero).
pub fn sha256_de(r: &mut impl Read) -> io::Result<String> {
    let mut h = Sha256::new();
    let mut trozo = vec![0u8; 1 << 16];
    loop {
        let n = match r.read(&mut trozo) {
            Ok(0) => break,
            Ok(n) => n,
            Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
            Err(e) => return Err(e),
        };
        h.update(&trozo[..n]);
    }
    Ok(talos_contrato::hex(&h.finalize()))
}

#[cfg(test)]
mod pruebas {
    use super::*;
    use std::io::Write;

    #[test]
    fn la_huella_es_el_sha256_de_los_bytes_y_se_recalcula_si_el_fichero_cambia() {
        let d = std::env::temp_dir().join(format!("talos-ventana-huellas-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(&d).unwrap();
        let ruta = d.join("a.bin");
        std::fs::write(&ruta, b"abc").unwrap();
        let h = Huellas::new();
        let mut f = File::open(&ruta).unwrap();
        let primera = h.de(&mut f).unwrap();
        assert_eq!(
            primera.sha256,
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        );
        assert_eq!(primera.bytes, 3);
        // Mismo tamaño, otro contenido, y la fecha de modificación devuelta a la de antes: cambia ctime.
        let antes = std::fs::metadata(&ruta).unwrap().modified().unwrap();
        std::thread::sleep(std::time::Duration::from_millis(20));
        let mut w = std::fs::OpenOptions::new().write(true).open(&ruta).unwrap();
        w.write_all(b"abd").unwrap();
        w.set_modified(antes).unwrap();
        drop(w);
        let segunda = h.de(&mut f).unwrap();
        assert_eq!(segunda.sha256, talos_contrato::sha256_hex(b"abd"));
        std::fs::remove_dir_all(&d).unwrap();
    }

    fn temporal(nombre: &str) -> std::path::PathBuf {
        let d = std::env::temp_dir().join(format!(
            "talos-ventana-huellas-{nombre}-{}",
            std::process::id()
        ));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(&d).unwrap();
        d
    }

    /// Un reloj «dentro de un día»: lo recién escrito en la prueba ya lleva más de un minuto sin tocarse.
    fn manana() -> SystemTime {
        SystemTime::now() + std::time::Duration::from_secs(86_400)
    }

    #[test]
    fn una_fecha_de_modificacion_vieja_con_la_de_estado_reciente_no_se_guarda() {
        // `cp -p` o `rsync -t`: el contenido es nuevo, la fecha de modificación vieja y la de estado, de ahora.
        let d = temporal("cp-p");
        let ruta = d.join("pieza.stl");
        std::fs::write(&ruta, b"solid a").unwrap();
        let f = std::fs::File::options().write(true).open(&ruta).unwrap();
        f.set_modified(SystemTime::now() - std::time::Duration::from_secs(2 * 86_400))
            .unwrap();
        let h = Huellas::new();
        h.de(&mut std::fs::File::open(&ruta).unwrap()).unwrap();
        assert_eq!(h.cuantas(), 0);
        std::fs::remove_dir_all(&d).unwrap();
    }

    #[test]
    fn un_fichero_con_fecha_del_futuro_se_relee_solo_el_primer_minuto_desde_que_se_ve_asi() {
        let d = temporal("futuro");
        let ruta = d.join("pieza.stl");
        std::fs::write(&ruta, b"solid a").unwrap();
        let f = std::fs::File::options().write(true).open(&ruta).unwrap();
        f.set_modified(SystemTime::now() + std::time::Duration::from_secs(2 * 86_400))
            .unwrap();
        let h = Huellas::new();
        let abrir = || std::fs::File::open(&ruta).unwrap();
        // Un minuto después (la fecha de estado ya en reposo; la de modificación, aún del futuro): se ve así por
        // primera vez y no se guarda.
        let t1 = SystemTime::now() + std::time::Duration::from_secs(61);
        h.de_en(&mut abrir(), t1, || {}).unwrap();
        h.de_en(&mut abrir(), t1 + std::time::Duration::from_secs(59), || {})
            .unwrap();
        assert_eq!(h.cuantas(), 0);
        // Pasado un minuto desde que se vio así, se guarda como la de cualquier otro.
        h.de_en(&mut abrir(), t1 + std::time::Duration::from_secs(60), || {})
            .unwrap();
        assert_eq!(h.cuantas(), 1);
        // La forma única, igual.
        let m = std::fs::metadata(&ruta).unwrap();
        let (clave, firma) = ((m.dev(), m.ino()), Firma::de(&m));
        let otra = (clave.0, clave.1 ^ 1);
        h.canon_en(otra, firma, "x", b"{}", t1);
        assert_eq!(h.canones(), 0);
        h.canon_en(
            otra,
            firma,
            "x",
            b"{}",
            t1 + std::time::Duration::from_secs(60),
        );
        assert_eq!(h.canones(), 1);
        std::fs::remove_dir_all(&d).unwrap();
    }

    #[test]
    fn la_huella_de_un_fichero_tocado_hace_menos_de_un_minuto_no_se_guarda() {
        let d = temporal("reposo");
        let ruta = d.join("a.step");
        std::fs::write(&ruta, b"recien escrito").unwrap();
        let h = Huellas::new();
        let mut f = File::open(&ruta).unwrap();
        h.de(&mut f).unwrap();
        assert_eq!(
            h.cuantas(),
            0,
            "recién tocado: se vuelve a leer en cada petición"
        );
        // El mismo fichero, un día después sin tocarlo: ya se puede guardar.
        h.de_en(&mut f, manana(), || {}).unwrap();
        assert_eq!(h.cuantas(), 1);
        std::fs::remove_dir_all(&d).unwrap();
    }

    #[test]
    fn la_forma_unica_se_calcula_una_vez_y_nunca_vale_para_otros_bytes_con_la_misma_firma() {
        let d = temporal("canon");
        let ruta = d.join("receipt.json");
        let a = br#"{"b": 1, "a": [1, 2]}"#;
        std::fs::write(&ruta, a).unwrap();
        let m = std::fs::metadata(&ruta).unwrap();
        let (clave, firma) = ((m.dev(), m.ino()), Firma::de(&m));
        let h = Huellas::new();
        let sha_a = talos_contrato::sha256_hex(a);
        // Recién tocado: no se guarda.
        let c = h.canon_en(clave, firma, &sha_a, a, SystemTime::now());
        assert_eq!(c, crate::cotejo::canonico(a));
        assert_eq!(h.canones(), 0);
        // En reposo: se guarda, y con la misma firma y la misma huella no se vuelve a calcular (aquí, sin bytes).
        h.canon_en(clave, firma, &sha_a, a, manana());
        assert_eq!(h.canones(), 1);
        assert_eq!(h.canon_en(clave, firma, &sha_a, b"", manana()), c);
        // Otros bytes con la misma firma (una escritura por `mmap` que no mueve fechas): su propia forma.
        let b = br#"{"b": 2, "a": [1, 2]}"#;
        let sha_b = talos_contrato::sha256_hex(b);
        let cb = h.canon_en(clave, firma, &sha_b, b, manana());
        assert_eq!(cb, crate::cotejo::canonico(b));
        assert_ne!(cb, c);
        // Otro fichero (un `rename` encima: otro inodo) con los bytes de antes: tampoco toma la guardada a ciegas.
        let otro = (clave.0, clave.1 + 1);
        assert_eq!(h.canon_en(otro, firma, &sha_b, b, manana()), cb);
        std::fs::remove_dir_all(&d).unwrap();
    }

    #[test]
    fn la_huella_no_se_guarda_si_el_fichero_cambia_mientras_se_lee() {
        let d = temporal("mientras");
        let ruta = d.join("a.step");
        std::fs::write(&ruta, b"contenido viejo").unwrap();
        let h = Huellas::new();
        let mut f = File::open(&ruta).unwrap();
        // Se lee el contenido viejo y, antes de mirar otra vez sus fechas, alguien lo reescribe (mismo tamaño).
        let leida = h
            .de_en(&mut f, manana(), || {
                std::thread::sleep(std::time::Duration::from_millis(20));
                std::fs::write(&ruta, b"contenido nuev").unwrap();
            })
            .unwrap();
        assert_eq!(leida.sha256, talos_contrato::sha256_hex(b"contenido viejo"));
        // Si se hubiera guardado con las fechas nuevas, esto daría la huella vieja para siempre.
        let otra = h.de_en(&mut f, manana(), || {}).unwrap();
        assert_eq!(otra.sha256, talos_contrato::sha256_hex(b"contenido nuev"));
        std::fs::remove_dir_all(&d).unwrap();
    }

    #[test]
    fn dos_ficheros_con_el_mismo_tamano_y_las_mismas_fechas_no_comparten_huella() {
        let d = temporal("inodos");
        let (a, b) = (d.join("a.step"), d.join("b.step"));
        std::fs::write(&a, b"aaaa").unwrap();
        std::fs::write(&b, b"bbbb").unwrap();
        // Mismo tamaño y misma fecha de modificación; la de cambio (`ctime`) no se puede poner a mano, pero dos
        // cambios seguidos caen casi siempre en el mismo tic del reloj del núcleo: se reintenta hasta que coinciden.
        let fecha = SystemTime::UNIX_EPOCH + std::time::Duration::from_secs(1_700_000_000);
        let mut iguales = false;
        for _ in 0..200 {
            let fa = std::fs::OpenOptions::new().write(true).open(&a).unwrap();
            let fb = std::fs::OpenOptions::new().write(true).open(&b).unwrap();
            fa.set_modified(fecha).unwrap();
            fb.set_modified(fecha).unwrap();
            let (ma, mb) = (fa.metadata().unwrap(), fb.metadata().unwrap());
            if Firma::de(&ma) == Firma::de(&mb) && ma.dev() == mb.dev() {
                iguales = true;
                break;
            }
        }
        assert!(
            iguales,
            "no se consiguieron dos ficheros con la misma firma"
        );
        let h = Huellas::new();
        let ha = h
            .de_en(&mut File::open(&a).unwrap(), manana(), || {})
            .unwrap();
        let hb = h
            .de_en(&mut File::open(&b).unwrap(), manana(), || {})
            .unwrap();
        assert_eq!(ha.sha256, talos_contrato::sha256_hex(b"aaaa"));
        assert_eq!(
            hb.sha256,
            talos_contrato::sha256_hex(b"bbbb"),
            "otro inodo, otra huella"
        );
        std::fs::remove_dir_all(&d).unwrap();
    }
}
