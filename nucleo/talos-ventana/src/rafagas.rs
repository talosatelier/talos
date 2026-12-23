//! Cambios en el proyecto (§4.7): se mira el proyecto entero cada [`SONDEO`] (salvo carpetas ocultas y
//! `__pycache__`), se juntan los ficheros creados, cambiados o borrados en ráfagas y cada ráfaga sale en un solo
//! evento. Sin dependencias ni código inseguro: se compara una foto de los metadatos con la anterior. El reloj se da
//! desde fuera (`Instant`): las pruebas lo mueven a mano.
//!
//! Plazos (§4.7: como mucho 300 ms tras el último cambio y nunca más de 2 s tras el primero): un cambio se ve como
//! mucho una espera después y la ráfaga se cierra en el primer sondeo sin cambios nuevos ([`TRANQUILO`] es menos que
//! un sondeo). Con una ráfaga abierta o un proyecto pequeño se hace una foto cada [`SONDEO`] (100 ms). Sin cambios y
//! con un proyecto grande, la foto entera se espacia para no gastar más del 5 % de un núcleo (§8.7,
//! [`siguiente_espera`]) y entre foto y foto cada sondeo mira solo las señales baratas
//! ([`Vigilancia::toca_foto`]): las carpetas (algo creado, borrado o renombrado dentro) y los ficheros más recientes.
//! **Límite** (DUDAS-servidor D4): un fichero en reposo que cambia en su sitio se ve en la foto que toca: con ~10 000
//! ficheros, hasta ~0,8 s (medido). Una ráfaga que no para se corta a [`RAFAGA_MAX`] desde el primer cambio visto.

use std::collections::{BTreeSet, HashMap};
use std::os::unix::fs::MetadataExt;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{self, Receiver, Sender};
use std::sync::Mutex;
use std::time::{Duration, Instant, SystemTime};

use crate::carpeta::Carpeta;

pub const SONDEO: Duration = Duration::from_millis(100);
pub const TRANQUILO: Duration = Duration::from_millis(90);
pub const RAFAGA_MAX: Duration = Duration::from_millis(1700);
/// Ficheros como mucho en una foto, y carpetas de hondo: de ahí no se mira más (y se dice en el registro, una vez).
const FICHEROS_MAX: usize = 200_000;
const HONDURA_MAX: usize = 64;

/// Una ráfaga de cambios que se va llenando.
#[derive(Default)]
pub struct Rafaga {
    pendientes: BTreeSet<String>,
    primera: Option<Instant>,
    ultima: Option<Instant>,
}

impl Rafaga {
    /// Anota los cambios vistos en `ahora` (sin cambios, nada).
    pub fn anotar(&mut self, ahora: Instant, rutas: Vec<String>) {
        if rutas.is_empty() {
            return;
        }
        self.pendientes.extend(rutas);
        self.primera.get_or_insert(ahora);
        self.ultima = Some(ahora);
    }

    /// Si la ráfaga está cerrada en `ahora` (tranquila desde el último cambio, o demasiado larga), sus rutas.
    pub fn cerrada(&mut self, ahora: Instant) -> Option<Vec<String>> {
        let (primera, ultima) = (self.primera?, self.ultima?);
        if ahora.saturating_duration_since(ultima) >= TRANQUILO
            || ahora.saturating_duration_since(primera) >= RAFAGA_MAX
        {
            self.primera = None;
            self.ultima = None;
            return Some(std::mem::take(&mut self.pendientes).into_iter().collect());
        }
        None
    }

    pub fn vaciar(&mut self) {
        *self = Rafaga::default();
    }

    /// `true` si hay cambios esperando a que la ráfaga se cierre.
    pub fn abierta(&self) -> bool {
        self.primera.is_some()
    }
}

/// Lo que se mira de cada fichero para saber si cambió.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Marca {
    bytes: u64,
    mtime: (i64, i64),
    ctime: (i64, i64),
    inodo: u64,
}

impl Marca {
    fn de(m: &std::fs::Metadata) -> Marca {
        Marca {
            bytes: m.size(),
            mtime: (m.mtime(), m.mtime_nsec()),
            ctime: (m.ctime(), m.ctime_nsec()),
            inodo: m.ino(),
        }
    }
}

/// Foto de los ficheros del proyecto (rutas relativas, `/` como separador).
pub type Foto = HashMap<String, Marca>;
/// Las carpetas que mira la foto, con su marca de antes de listarlas (`""` = la del proyecto).
pub type Carpetas = Vec<(String, Marca)>;

/// Hace la foto del proyecto: todo lo que no es carpeta, sin entrar en carpetas ocultas, `__pycache__` ni enlaces.
pub fn foto(c: &Carpeta) -> Foto {
    foto_y_carpetas(c).0
}

/// La foto y las carpetas que ha mirado. La marca de cada carpeta se toma antes de listarla: lo que cambie dentro
/// después la cambia.
pub fn foto_y_carpetas(c: &Carpeta) -> (Foto, Carpetas) {
    let mut f = Foto::new();
    let mut carpetas = Carpetas::new();
    if let Ok(m) = c.metadatos("") {
        carpetas.push((String::new(), Marca::de(&m)));
    }
    recorrer(c, "", 0, &mut f, &mut carpetas);
    (f, carpetas)
}

/// Ya se ha dicho en el registro que se llegó a [`FICHEROS_MAX`] o a [`HONDURA_MAX`] (se dice una vez).
static DICHO_FICHEROS: AtomicBool = AtomicBool::new(false);
static DICHO_HONDURA: AtomicBool = AtomicBool::new(false);

fn decir_una_vez(dicho: &AtomicBool, mensaje: &str) {
    if !dicho.swap(true, Ordering::SeqCst) {
        crate::proyecto::registrar(mensaje);
    }
}

fn recorrer(c: &Carpeta, rel: &str, hondura: usize, f: &mut Foto, carpetas: &mut Carpetas) {
    if hondura > HONDURA_MAX {
        decir_una_vez(
            &DICHO_HONDURA,
            &format!("there are folders more than {HONDURA_MAX} deep: what is further down is not watched"),
        );
        return;
    }
    if f.len() >= FICHEROS_MAX {
        decir_una_vez(
            &DICHO_FICHEROS,
            &format!("the project has more than {FICHEROS_MAX} files: the rest are not watched"),
        );
        return;
    }
    let Ok(entradas) = c.listar_con_metadatos() else {
        return;
    };
    for (e, m) in entradas {
        let Some(nombre) = e.nombre.to_str() else {
            continue;
        };
        let ruta = if rel.is_empty() {
            nombre.to_string()
        } else {
            format!("{rel}/{nombre}")
        };
        if e.tipo.is_dir() {
            if nombre.starts_with('.') || nombre == "__pycache__" {
                continue;
            }
            if let Ok(sub) = c.abrir_subcarpeta(nombre) {
                carpetas.push((ruta.clone(), Marca::de(&m)));
                recorrer(&sub, &ruta, hondura + 1, f, carpetas);
            }
        } else if f.len() < FICHEROS_MAX {
            f.insert(ruta, Marca::de(&m));
        } else {
            decir_una_vez(
                &DICHO_FICHEROS,
                &format!(
                    "the project has more than {FICHEROS_MAX} files: the rest are not watched"
                ),
            );
        }
    }
}

/// Las rutas creadas, cambiadas o borradas entre dos fotos.
pub fn cambios(antes: &Foto, ahora: &Foto) -> Vec<String> {
    let mut c: Vec<String> = ahora
        .iter()
        .filter(|(r, m)| antes.get(*r) != Some(m))
        .map(|(r, _)| r.clone())
        .chain(antes.keys().filter(|r| !ahora.contains_key(*r)).cloned())
        .collect();
    c.sort();
    c
}

/// Reparte cada ráfaga cerrada a quien escucha `eventos`.
/// Quien escucha: (número, canal).
type Lista = Vec<(u64, Sender<Vec<String>>)>;

#[derive(Default)]
pub struct Difusor {
    /// (último número dado, quien escucha).
    suscriptores: Mutex<(u64, Lista)>,
}

/// Se da de baja sola al soltarse.
pub struct Suscripcion<'a> {
    difusor: &'a Difusor,
    id: u64,
    pub recibir: Receiver<Vec<String>>,
}

impl Drop for Suscripcion<'_> {
    fn drop(&mut self) {
        let mut s = self
            .difusor
            .suscriptores
            .lock()
            .unwrap_or_else(|e| e.into_inner());
        s.1.retain(|(id, _)| *id != self.id);
    }
}

impl Difusor {
    pub fn new() -> Difusor {
        Difusor::default()
    }

    pub fn suscribir(&self) -> Suscripcion<'_> {
        let (tx, rx) = mpsc::channel();
        let mut s = self.suscriptores.lock().unwrap_or_else(|e| e.into_inner());
        s.0 += 1;
        let id = s.0;
        s.1.push((id, tx));
        Suscripcion {
            difusor: self,
            id,
            recibir: rx,
        }
    }

    pub fn cuantos(&self) -> usize {
        self.suscriptores
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .1
            .len()
    }

    pub fn enviar(&self, rutas: &[String]) {
        let mut s = self.suscriptores.lock().unwrap_or_else(|e| e.into_inner());
        s.1.retain(|(_, tx)| tx.send(rutas.to_vec()).is_ok());
    }
}

/// Los ficheros de hasta este tamaño tocados en el último minuto ([`crate::huellas::REPOSO`]) se vigilan también por
/// su contenido (§8.2): hay escrituras que no mueven las fechas.
pub const CONTENIDO_MAX: u64 = 8 << 20;
/// Cada cuánto se vuelve a leer, como mucho, uno de esos ficheros: con el sondeo y el cierre de la ráfaga, su evento
/// sale antes de 2 s.
pub const RELECTURA: Duration = Duration::from_secs(1);
/// Ficheros recientes que se releen como mucho en un paso (cada uno cuesta abrirlo aunque esté vacío).
pub const RELECTURA_FICHEROS_POR_PASO: usize = 256;
/// Sin cambios, el vigilante gasta como mucho un 5 % de un núcleo (§8.7): un 4 % en fotos enteras (una foto que costó
/// `c` no se repite hasta pasados 25 `c` desde que empezó) y un 1 % en señales ([`SENAL_POR_COSTE`]).
const ESPERA_POR_COSTE: u32 = 25;
/// Lo más que se espera entre dos fotos enteras, cueste lo que cueste la foto: con proyectos de más de ~80 000
/// ficheros (una foto de más de 80 ms) se pasa del 5 %, que §8.7 solo pide hasta 10 000; a cambio, lo que cambia en su
/// sitio sin dar señal no espera más de esto (más lo que tarden dos fotos).
pub const FOTO_MAX: Duration = Duration::from_millis(1500);
/// Tras mirar las señales, que costaron `c`, se espera 99 `c` (y nunca menos de un sondeo)…
pub const SENAL_POR_COSTE: u32 = 99;
/// …ni más que esto: con muchas carpetas mirarlas cuesta (con 10 000 carpetas, 99 veces el coste pasaba de 2,5 s) y un
/// fichero nuevo tiene que dar su evento en 1,5 s (medido con 10 000 carpetas: ~0,7 s y un 11 % de un núcleo).
pub const SENAL_MAX: Duration = Duration::from_millis(1000);
/// Ficheros recientes que se miran en cada sondeo entre dos fotos (los de fecha más nueva).
pub const CALIENTES_MAX: usize = 256;
/// Grano de las fechas del disco (holgado): un cambio en el mismo grano que otro puede no moverlas.
pub const GRANO: Duration = Duration::from_millis(50);

/// `true` si la fecha más nueva de `m` está a menos de un [`GRANO`] de `reloj` (antes o después).
fn en_el_grano(m: &Marca, reloj: SystemTime) -> bool {
    let ns = |(s, n): (i64, i64)| i128::from(s) * 1_000_000_000 + i128::from(n);
    let ahora = match reloj.duration_since(SystemTime::UNIX_EPOCH) {
        Ok(d) => d.as_nanos() as i128,
        Err(e) => -(e.duration().as_nanos() as i128),
    };
    (ns(m.mtime.max(m.ctime)) - ahora).abs() < GRANO.as_nanos() as i128
}

/// Cuánto después de empezar una foto toca la siguiente aunque no haya señal (§8.7): con una ráfaga abierta, un
/// [`SONDEO`] (para cerrarla a su tiempo); sin ella, lo que haga falta para no pasar del 4 % de un núcleo, entre un
/// sondeo y [`FOTO_MAX`]. Con proyectos pequeños es siempre un sondeo; con ~10 000 ficheros (una foto de ~20 ms,
/// medido) se alarga a ~0,5 s.
pub fn siguiente_espera(coste: Duration, rafaga_abierta: bool) -> Duration {
    if rafaga_abierta {
        SONDEO
    } else {
        (coste * ESPERA_POR_COSTE).clamp(SONDEO, FOTO_MAX)
    }
}

/// Cuánto se espera tras mirar las señales, que costaron `coste`, si no tocaba foto: 99 veces el coste, entre un
/// [`SONDEO`] y [`SENAL_MAX`], y nunca más allá de la próxima foto (`proxima_foto`, que no pasa de [`FOTO_MAX`]).
pub fn espera_tras_senales(
    coste: Duration,
    ahora: Instant,
    proxima_foto: Option<Instant>,
) -> Duration {
    let espera = (coste * SENAL_POR_COSTE).clamp(SONDEO, SENAL_MAX);
    match proxima_foto {
        Some(t) => espera.min(t.saturating_duration_since(ahora)),
        None => Duration::ZERO,
    }
}

/// Bytes que se leen como mucho en un paso para mirar contenidos; lo que no cabe, en los pasos siguientes (los que
/// llevan más sin leerse, antes). Con muchos megas recién tocados, el plazo de 2 s se alarga.
pub const RELECTURA_POR_PASO: u64 = 8 << 20;

/// Lo último que se leyó de un fichero reciente.
struct Contenido {
    marca: Marca,
    huella: Option<String>,
    leido: Instant,
}

/// Lo que el vigilante recuerda entre pasos.
#[derive(Default)]
pub struct Vigilancia {
    /// La foto del paso anterior (`None`: nadie escuchaba).
    pub anterior: Option<Foto>,
    pub rafaga: Rafaga,
    contenidos: HashMap<String, Contenido>,
    /// Lo que se mira entre dos fotos: las carpetas de la última y sus ficheros más recientes, con su marca.
    carpetas: Carpetas,
    calientes: Vec<(String, Marca)>,
    /// Cuándo toca la próxima foto aunque no haya señal (`None`: ya).
    pub proxima_foto: Option<Instant>,
    /// La última foto tiene una carpeta o un fichero caliente cambiado en el mismo [`GRANO`]: no se fía de sus marcas.
    dudosa: bool,
    futuros: Futuros,
}

/// La huella de un fichero del proyecto para vigilar su contenido (`None` si no se puede leer).
pub type LeerHuella<'a> = dyn FnMut(&Carpeta, &str) -> Option<String> + 'a;

/// La de verdad: sha256 de lo que haya (como mucho [`CONTENIDO_MAX`] + 1 bytes).
pub fn huella_de_contenido(c: &Carpeta, ruta: &str) -> Option<String> {
    use std::io::Read;
    let f = c.abrir_fichero(ruta).ok()?;
    crate::huellas::sha256_de(&mut f.take(CONTENIDO_MAX + 1)).ok()
}

/// Ficheros con alguna fecha del futuro: su marca y cuándo se vieron así por primera vez (§8.14).
type Futuros = HashMap<String, (Marca, Instant)>;

/// `true` si `m` tiene alguna fecha posterior a `reloj`.
fn del_futuro(m: &Marca, reloj: SystemTime) -> bool {
    crate::huellas::futura(m.mtime, reloj) || crate::huellas::futura(m.ctime, reloj)
}

/// `true` si alguna de sus dos fechas es de hace menos de [`crate::huellas::REPOSO`]; una del futuro, solo durante
/// [`crate::huellas::REPOSO`] desde que se vio así por primera vez (§8.14).
fn reciente(futuros: &Futuros, ruta: &str, m: &Marca, ahora: Instant, reloj: SystemTime) -> bool {
    use crate::huellas::{en_reposo, futura, REPOSO};
    let quieta = |f| futura(f, reloj) || en_reposo(f, reloj);
    if !(quieta(m.mtime) && quieta(m.ctime)) {
        return true;
    }
    del_futuro(m, reloj)
        && futuros
            .get(ruta)
            .is_none_or(|(mf, desde)| mf != m || ahora.saturating_duration_since(*desde) < REPOSO)
}

impl Vigilancia {
    /// `true` si toca una foto entera: la primera, con una ráfaga abierta, llegada la hora o con alguna señal (una
    /// carpeta o un fichero reciente de la última foto cuya marca ya no es la misma).
    pub fn toca_foto(&self, c: &Carpeta, ahora: Instant) -> bool {
        if self.anterior.is_none()
            || self.rafaga.abierta()
            || self.dudosa
            || self.proxima_foto.is_none_or(|t| ahora >= t)
        {
            return true;
        }
        self.carpetas
            .iter()
            .chain(&self.calientes)
            .any(|(rel, m)| c.metadatos(rel).map(|x| Marca::de(&x)).ok() != Some(*m))
    }

    /// Los ficheros recientes de `nueva` cuyo contenido ha cambiado sin que cambiaran sus metadatos. De paso, toma la
    /// huella de partida de los que acaban de cambiar o de hacerse recientes y olvida los que ya no lo son.
    fn contenidos_cambiados(
        &mut self,
        c: &Carpeta,
        nueva: &Foto,
        ahora: Instant,
        reloj: SystemTime,
        leer: &mut LeerHuella<'_>,
    ) -> Vec<String> {
        let futuros = &self.futuros;
        self.contenidos.retain(|ruta, _| {
            nueva.get(ruta).is_some_and(|m| {
                m.bytes <= CONTENIDO_MAX && reciente(futuros, ruta, m, ahora, reloj)
            })
        });
        // (sin leer desde, ruta, ¿es de partida?): primero las de partida, luego las que llevan más sin leerse.
        let mut toca: Vec<(Option<Instant>, &String)> = Vec::new();
        for (ruta, m) in nueva {
            if m.bytes > CONTENIDO_MAX || !reciente(&self.futuros, ruta, m, ahora, reloj) {
                continue;
            }
            match self.contenidos.get(ruta) {
                Some(ct) if ct.marca == *m => {
                    if ahora.saturating_duration_since(ct.leido) >= RELECTURA {
                        toca.push((Some(ct.leido), ruta));
                    }
                }
                _ => toca.push((None, ruta)),
            }
        }
        toca.sort();
        let mut cambiados = Vec::new();
        let mut leidos = 0u64;
        for (n, (desde, ruta)) in toca.into_iter().enumerate() {
            if leidos >= RELECTURA_POR_PASO || n >= RELECTURA_FICHEROS_POR_PASO {
                break;
            }
            let m = nueva[ruta];
            leidos += m.bytes.max(1);
            let huella = leer(c, ruta);
            match self.contenidos.get_mut(ruta) {
                Some(ct) if desde.is_some() => {
                    if huella != ct.huella {
                        cambiados.push(ruta.clone());
                        ct.huella = huella;
                    }
                    ct.leido = ahora;
                }
                _ => {
                    self.contenidos.insert(
                        ruta.clone(),
                        Contenido {
                            marca: m,
                            huella,
                            leido: ahora,
                        },
                    );
                }
            }
        }
        cambiados
    }
}

/// Un paso del vigilante: con alguien escuchando, foto nueva, cambios (de metadatos y, en los ficheros recientes, de
/// contenido) a la ráfaga y, si se cerró, al difusor. Sin nadie, no se mira el disco (y la próxima foto es la de
/// partida). `reloj`: la hora de verdad, para saber qué ficheros son recientes.
pub fn paso(
    c: &Carpeta,
    difusor: &Difusor,
    v: &mut Vigilancia,
    ahora: Instant,
    reloj: SystemTime,
    leer: &mut LeerHuella<'_>,
) {
    if difusor.cuantos() == 0 {
        *v = Vigilancia::default();
        return;
    }
    let (nueva, carpetas) = foto_y_carpetas(c);
    v.futuros
        .retain(|r, (m, _)| nueva.get(r) == Some(m) && del_futuro(m, reloj));
    for (r, m) in &nueva {
        if del_futuro(m, reloj) && !v.futuros.contains_key(r) {
            v.futuros.insert(r.clone(), (*m, ahora));
        }
    }
    let mut calientes: Vec<(String, Marca)> = nueva
        .iter()
        .filter(|(r, m)| reciente(&v.futuros, r, m, ahora, reloj))
        .map(|(r, m)| (r.clone(), *m))
        .collect();
    calientes.sort_by_key(|(_, m)| std::cmp::Reverse(m.mtime.max(m.ctime)));
    calientes.truncate(CALIENTES_MAX);
    v.dudosa = carpetas
        .iter()
        .chain(&calientes)
        .any(|(_, m)| en_el_grano(m, reloj));
    v.carpetas = carpetas;
    v.calientes = calientes;
    let mut cambiadas = match v.anterior.as_ref() {
        Some(a) => cambios(a, &nueva),
        None => Vec::new(),
    };
    let de_contenido = v.contenidos_cambiados(c, &nueva, ahora, reloj, leer);
    cambiadas.extend(de_contenido);
    v.rafaga.anotar(ahora, cambiadas);
    v.anterior = Some(nueva);
    if let Some(rutas) = v.rafaga.cerrada(ahora) {
        difusor.enviar(&rutas);
    }
}

/// El vigilante, para siempre (corre en su propio hilo): un [`ciclo`] tras otro.
pub fn vigilar(c: &Carpeta, difusor: &Difusor) -> ! {
    let mut v = Vigilancia::default();
    let mut espera = SONDEO;
    loop {
        std::thread::sleep(espera);
        espera = ciclo(c, difusor, &mut v);
    }
}

/// Un ciclo del vigilante: una foto entera si toca ([`Vigilancia::toca_foto`]) y si no, solo las señales. Devuelve
/// lo que hay que esperar hasta el siguiente.
pub fn ciclo(c: &Carpeta, difusor: &Difusor, v: &mut Vigilancia) -> Duration {
    let inicio = Instant::now();
    if v.toca_foto(c, inicio) {
        paso(
            c,
            difusor,
            v,
            inicio,
            SystemTime::now(),
            &mut huella_de_contenido,
        );
        v.proxima_foto = Some(inicio + siguiente_espera(inicio.elapsed(), v.rafaga.abierta()));
        SONDEO
    } else {
        espera_tras_senales(inicio.elapsed(), Instant::now(), v.proxima_foto)
    }
}

#[cfg(test)]
mod pruebas {
    use super::*;

    fn ms(n: u64) -> Duration {
        Duration::from_millis(n)
    }

    #[test]
    fn tres_cambios_seguidos_salen_en_una_sola_rafaga_cuando_para() {
        let t0 = Instant::now();
        let mut r = Rafaga::default();
        r.anotar(t0, vec!["a".into(), "b".into()]);
        assert_eq!(r.cerrada(t0 + ms(50)), None);
        r.anotar(t0 + ms(100), vec!["c".into(), "a".into()]);
        assert_eq!(r.cerrada(t0 + ms(150)), None);
        assert_eq!(
            r.cerrada(t0 + ms(200)),
            Some(vec!["a".into(), "b".into(), "c".into()])
        );
        assert_eq!(r.cerrada(t0 + ms(300)), None, "una ráfaga sale una vez");
    }

    #[test]
    fn una_rafaga_que_no_para_se_corta_antes_de_dos_segundos_desde_el_primero() {
        // Cada sondeo ve un cambio nuevo y mira la ráfaga en el mismo instante (lo que hace `paso`).
        let t0 = Instant::now();
        let mut r = Rafaga::default();
        let mut t = 0;
        let salida = loop {
            r.anotar(t0 + ms(t), vec![format!("f{t}")]);
            if let Some(s) = r.cerrada(t0 + ms(t)) {
                break s;
            }
            t += 100;
        };
        // Visto el primero en t0 (como mucho un sondeo después de pasar), se corta a 1,7 s: < 2 s desde el cambio.
        assert_eq!(t, 1700);
        assert_eq!(salida.len(), 18);
    }

    #[test]
    fn la_foto_ve_creados_cambiados_y_borrados_y_no_mira_carpetas_ocultas() {
        let d = std::env::temp_dir().join(format!("talos-ventana-foto-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(d.join("sub")).unwrap();
        std::fs::create_dir_all(d.join(".git")).unwrap();
        std::fs::create_dir_all(d.join("cad/__pycache__")).unwrap();
        std::fs::write(d.join("a.json"), b"1").unwrap();
        std::fs::write(d.join("sub/b.step"), b"1").unwrap();
        std::fs::write(d.join("borrar.txt"), b"1").unwrap();
        let c = Carpeta::abrir(&d).unwrap();
        let antes = foto(&c);
        std::thread::sleep(ms(20));
        std::fs::write(d.join("a.json"), b"2").unwrap();
        std::fs::write(d.join("sub/nuevo.json"), b"1").unwrap();
        std::fs::remove_file(d.join("borrar.txt")).unwrap();
        std::fs::write(d.join(".git/index"), b"x").unwrap();
        std::fs::write(d.join("cad/__pycache__/m.pyc"), b"x").unwrap();
        let despues = foto(&c);
        assert_eq!(
            cambios(&antes, &despues),
            ["a.json", "borrar.txt", "sub/nuevo.json"]
        );
        std::fs::remove_dir_all(&d).unwrap();
    }

    #[test]
    fn sin_nadie_escuchando_no_se_mira_el_disco_y_al_llegar_alguien_parte_de_cero() {
        let d = std::env::temp_dir().join(format!("talos-ventana-paso-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(&d).unwrap();
        let c = Carpeta::abrir(&d).unwrap();
        let difusor = Difusor::new();
        let mut v = Vigilancia::default();
        let t0 = Instant::now();
        let reloj = SystemTime::now();
        let mut leer = huella_de_contenido;
        paso(&c, &difusor, &mut v, t0, reloj, &mut leer);
        assert!(v.anterior.is_none());
        let s = difusor.suscribir();
        paso(&c, &difusor, &mut v, t0 + ms(100), reloj, &mut leer);
        std::fs::write(d.join("x.json"), b"1").unwrap();
        std::fs::write(d.join("y.json"), b"1").unwrap();
        paso(&c, &difusor, &mut v, t0 + ms(200), reloj, &mut leer);
        assert!(s.recibir.try_recv().is_err(), "aún no ha parado");
        paso(&c, &difusor, &mut v, t0 + ms(300), reloj, &mut leer);
        assert_eq!(
            s.recibir.try_recv().unwrap(),
            vec!["x.json".to_string(), "y.json".to_string()]
        );
        drop(s);
        assert_eq!(difusor.cuantos(), 0);
        std::fs::remove_dir_all(&d).unwrap();
    }

    #[test]
    fn un_fichero_reciente_que_cambia_de_contenido_sin_cambiar_sus_fechas_da_su_evento_antes_de_dos_segundos(
    ) {
        let d =
            std::env::temp_dir().join(format!("talos-ventana-contenido-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(&d).unwrap();
        std::fs::write(d.join("pieza.step"), b"ISO-10303-21;").unwrap();
        std::fs::write(d.join("otra.step"), b"ISO-10303-21;").unwrap();
        let c = Carpeta::abrir(&d).unwrap();
        let difusor = Difusor::new();
        let s = difusor.suscribir();
        let mut v = Vigilancia::default();
        // El disco no se toca: lo que cambia es lo que se lee (como un `mmap` sobre una página ya sucia, que no mueve
        // las fechas).
        let contenido = std::cell::Cell::new("primero");
        let leidos = std::cell::Cell::new(0usize);
        let mut leer = |_: &Carpeta, ruta: &str| {
            leidos.set(leidos.get() + 1);
            Some(format!("{ruta}:{}", contenido.get()))
        };
        let t0 = Instant::now();
        let reloj = SystemTime::now();
        paso(&c, &difusor, &mut v, t0, reloj, &mut leer);
        let cambio = t0 + ms(150);
        contenido.set("segundo");
        let mut t = 100;
        let llego = loop {
            paso(&c, &difusor, &mut v, t0 + ms(t), reloj, &mut leer);
            if let Ok(rutas) = s.recibir.try_recv() {
                break Some((t, rutas));
            }
            if t > 3000 {
                break None;
            }
            t += 100;
        };
        let (t, rutas) =
            llego.expect("ningún evento por un cambio de contenido sin cambio de fechas");
        assert_eq!(rutas, ["otra.step", "pieza.step"]);
        assert!(
            (t0 + ms(t)).duration_since(cambio) <= Duration::from_secs(2),
            "llegó a los {t} ms"
        );
        // Un día después, ninguno es reciente: no se vuelven a leer.
        let leidos_antes = leidos.get();
        let manana = reloj + Duration::from_secs(86_400);
        paso(&c, &difusor, &mut v, t0 + ms(t + 1000), manana, &mut leer);
        paso(&c, &difusor, &mut v, t0 + ms(t + 2100), manana, &mut leer);
        assert_eq!(leidos.get(), leidos_antes);
        std::fs::remove_dir_all(&d).unwrap();
    }

    #[test]
    fn un_fichero_con_fecha_del_futuro_se_relee_solo_el_primer_minuto_desde_que_se_ve_asi() {
        let d = std::env::temp_dir().join(format!("talos-ventana-futuro-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(&d).unwrap();
        std::fs::write(d.join("pieza.stl"), b"solid a").unwrap();
        let reloj = SystemTime::now();
        std::fs::File::options()
            .write(true)
            .open(d.join("pieza.stl"))
            .unwrap()
            .set_modified(reloj + Duration::from_secs(2 * 86_400))
            .unwrap();
        let c = Carpeta::abrir(&d).unwrap();
        let difusor = Difusor::new();
        let _s = difusor.suscribir();
        let mut v = Vigilancia::default();
        let leidos = std::cell::Cell::new(0usize);
        let mut leer = |_: &Carpeta, _: &str| {
            leidos.set(leidos.get() + 1);
            Some(String::new())
        };
        // Un minuto después de escribirlo (la fecha de estado ya en reposo) se ve por primera vez: reciente.
        let (t0, reloj) = (Instant::now(), reloj + Duration::from_secs(61));
        paso(&c, &difusor, &mut v, t0, reloj, &mut leer);
        paso(&c, &difusor, &mut v, t0 + ms(1100), reloj, &mut leer);
        assert_eq!(leidos.get(), 2, "en su primer minuto se relee");
        // Un minuto después de verlo así, ya no.
        let tarde = Duration::from_secs(61);
        paso(&c, &difusor, &mut v, t0 + tarde, reloj + tarde, &mut leer);
        paso(
            &c,
            &difusor,
            &mut v,
            t0 + tarde + ms(1100),
            reloj + tarde,
            &mut leer,
        );
        assert_eq!(leidos.get(), 2, "pasado el minuto no se relee");
        assert!(v.calientes.is_empty());
        std::fs::remove_dir_all(&d).unwrap();
    }

    #[test]
    fn sin_cambios_el_vigilante_no_gasta_mas_del_cinco_por_ciento_y_con_una_rafaga_abierta_mira_cada_sondeo(
    ) {
        // Un paso de 20 ms (10 000 ficheros, medido): la siguiente espera, al menos 19 veces eso.
        assert!(siguiente_espera(Duration::from_millis(20), false) >= Duration::from_millis(380));
        assert_eq!(siguiente_espera(Duration::from_millis(1), false), SONDEO);
        // Con proyectos enormes (una foto de 0,6 s con 200 000 ficheros), nunca más de FOTO_MAX entre fotos: lo que
        // cambia en su sitio sale antes de ~2 s más dos fotos, aunque se pase del 5 % (§8.7 solo lo pide hasta
        // 10 000 ficheros).
        assert_eq!(
            siguiente_espera(Duration::from_millis(600), false),
            FOTO_MAX
        );
        assert!(FOTO_MAX <= Duration::from_secs(2));
        // Con una ráfaga abierta se cierra a su tiempo aunque el paso sea caro.
        assert_eq!(siguiente_espera(Duration::from_millis(20), true), SONDEO);
        let mut r = Rafaga::default();
        assert!(!r.abierta());
        r.anotar(Instant::now(), vec!["a".into()]);
        assert!(r.abierta());
    }

    #[test]
    fn tras_mirar_las_senales_se_espera_en_proporcion_a_su_coste_con_tope_y_sin_pasar_de_la_proxima_foto(
    ) {
        let t0 = Instant::now();
        let lejos = Some(t0 + Duration::from_secs(10));
        // Barato: un sondeo. Caro: 99 veces el coste (1 % de un núcleo)…
        assert_eq!(espera_tras_senales(ms(0), t0, lejos), SONDEO);
        assert_eq!(espera_tras_senales(ms(3), t0, lejos), ms(297));
        // …pero nunca más que SENAL_MAX (con 10 000 carpetas, serían ~3 s sin ver un fichero nuevo).
        assert_eq!(espera_tras_senales(ms(30), t0, lejos), SENAL_MAX);
        assert!(SENAL_MAX <= ms(1000));
        // Y nunca más allá de la próxima foto (FOTO_MAX manda).
        assert_eq!(espera_tras_senales(ms(3), t0, Some(t0 + ms(120))), ms(120));
        assert_eq!(
            espera_tras_senales(ms(3), t0 + ms(200), Some(t0 + ms(120))),
            ms(0)
        );
    }

    #[test]
    fn el_vigilante_espera_tras_mirar_las_senales_en_proporcion_a_lo_que_le_costaron() {
        // 3 000 carpetas: mirarlas cuesta más de 1 ms, así que tras mirarlas se espera más de un sondeo.
        let d = std::env::temp_dir().join(format!("talos-ventana-ciclo-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        for i in 0..3000 {
            std::fs::create_dir_all(d.join(format!("g{}", i / 100)).join(format!("d{i}"))).unwrap();
        }
        std::thread::sleep(GRANO * 2);
        let c = Carpeta::abrir(&d).unwrap();
        let difusor = Difusor::new();
        let _s = difusor.suscribir();
        let mut v = Vigilancia::default();
        assert_eq!(ciclo(&c, &difusor, &mut v), SONDEO, "la primera foto");
        v.proxima_foto = Some(Instant::now() + Duration::from_secs(10));
        let espera = ciclo(&c, &difusor, &mut v);
        assert!(espera > SONDEO && espera <= SENAL_MAX, "{espera:?}");
        std::fs::remove_dir_all(&d).unwrap();
    }

    #[test]
    fn la_relectura_de_contenidos_tiene_tope_de_ficheros_por_paso() {
        let d = std::env::temp_dir().join(format!("talos-ventana-tope-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(&d).unwrap();
        for i in 0..(RELECTURA_FICHEROS_POR_PASO * 3) {
            std::fs::write(d.join(format!("{i}.json")), b"1").unwrap();
        }
        let c = Carpeta::abrir(&d).unwrap();
        let difusor = Difusor::new();
        let _s = difusor.suscribir();
        let mut v = Vigilancia::default();
        let leidos = std::cell::Cell::new(0usize);
        let mut leer = |_: &Carpeta, _: &str| {
            leidos.set(leidos.get() + 1);
            Some(String::new())
        };
        paso(
            &c,
            &difusor,
            &mut v,
            Instant::now(),
            SystemTime::now(),
            &mut leer,
        );
        assert_eq!(leidos.get(), RELECTURA_FICHEROS_POR_PASO);
        std::fs::remove_dir_all(&d).unwrap();
    }

    #[test]
    fn entre_dos_fotos_una_carpeta_o_un_fichero_reciente_que_cambian_piden_foto_y_lo_demas_espera_a_la_suya(
    ) {
        let d = std::env::temp_dir().join(format!("talos-ventana-senal-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(d.join("sub")).unwrap();
        std::fs::write(d.join("sub/viejo.json"), b"1").unwrap();
        std::fs::write(d.join("nuevo.json"), b"1").unwrap();
        let c = Carpeta::abrir(&d).unwrap();
        let difusor = Difusor::new();
        let _s = difusor.suscribir();
        let mut leer = |_: &Carpeta, _: &str| Some(String::new());
        let t0 = Instant::now();
        let mut v = Vigilancia::default();
        assert!(v.toca_foto(&c, t0), "la primera foto");
        // `viejo.json` parece en reposo (el reloj va dos minutos adelantado) y `nuevo.json`, no: se le da una fecha
        // de cambio de hace un segundo.
        let reloj = SystemTime::now() + Duration::from_secs(120);
        std::fs::File::options()
            .write(true)
            .open(d.join("nuevo.json"))
            .unwrap()
            .set_modified(reloj - Duration::from_secs(1))
            .unwrap();
        paso(&c, &difusor, &mut v, t0, reloj, &mut leer);
        v.proxima_foto = Some(t0 + Duration::from_secs(10));
        assert!(!v.toca_foto(&c, t0 + ms(100)), "sin cambios, sin foto");
        // Un fichero en reposo que cambia en su sitio no da señal: lo ve la foto que toca (límite de §8.7).
        std::fs::write(d.join("sub/viejo.json"), b"22").unwrap();
        assert!(!v.toca_foto(&c, t0 + ms(200)));
        assert!(
            v.toca_foto(&c, t0 + Duration::from_secs(10)),
            "la foto que toca"
        );
        paso(&c, &difusor, &mut v, t0 + ms(300), reloj, &mut leer);
        v.rafaga.vaciar();
        v.proxima_foto = Some(t0 + Duration::from_secs(10));
        assert!(!v.toca_foto(&c, t0 + ms(400)));
        // Un fichero reciente que cambia en su sitio sí, y algo creado en una subcarpeta también.
        std::fs::write(d.join("nuevo.json"), b"22").unwrap();
        assert!(v.toca_foto(&c, t0 + ms(500)), "fichero reciente");
        paso(&c, &difusor, &mut v, t0 + ms(500), reloj, &mut leer);
        v.rafaga.vaciar();
        v.proxima_foto = Some(t0 + Duration::from_secs(10));
        assert!(!v.toca_foto(&c, t0 + ms(600)));
        std::thread::sleep(GRANO);
        std::fs::write(d.join("sub/otro.json"), b"1").unwrap();
        assert!(v.toca_foto(&c, t0 + ms(700)), "creado en una subcarpeta");
        // Una foto hecha en el mismo grano de reloj que un cambio no se fía de su marca (lo que cambie justo después
        // puede no moverla): la vuelta siguiente, foto.
        paso(
            &c,
            &difusor,
            &mut v,
            t0 + ms(800),
            SystemTime::now(),
            &mut leer,
        );
        v.rafaga.vaciar();
        v.proxima_foto = Some(t0 + Duration::from_secs(10));
        assert!(
            v.toca_foto(&c, t0 + ms(900)),
            "foto en el grano de un cambio"
        );
        std::fs::remove_dir_all(&d).unwrap();
    }
}
