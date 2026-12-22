//! El proyecto que sirve el servidor: sus dos carpetas abiertas, las órdenes declaradas, la memoria de huellas y lo que
//! ya se ha dado a la página (identificadores de mallas y de recibos). Sin HTTP: cada ruta del contrato es una función
//! que devuelve el JSON de su respuesta o un [`Fallo`].

use std::cell::Cell;
use std::collections::{HashMap, HashSet};
use std::fmt;
use std::fs::File;
use std::io::{self, Seek, SeekFrom, Write};
use std::os::unix::fs::MetadataExt;
use std::sync::atomic::{AtomicU64, AtomicUsize, Ordering};
use std::sync::mpsc::{self, SyncSender};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::{Duration, Instant};

use serde::de::{DeserializeSeed, Deserializer, IgnoredAny, MapAccess, SeqAccess, Visitor};
use serde_json::{json, Value};

use crate::carpeta::Carpeta;
use crate::huellas::{Firma, Huella, Huellas};

pub const FORMATO_SALUD: &str = "talos-ventana-salud/1";

/// Por qué una ruta no tiene respuesta (§3).
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Fallo {
    /// 404 `no_existe`.
    NoExiste,
    /// 500 `proyecto_ilegible`: la carpeta del proyecto ha dejado de poder leerse.
    ProyectoIlegible,
    /// 500 `interno`, con el detalle para el registro (no para la respuesta).
    Interno(String),
}

/// Dónde está una malla que ya se ha dado a la página.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Ubicacion {
    /// Un sólido STL del proyecto (ruta relativa al proyecto).
    Proyecto(String),
    /// La malla de un trabajo de `medir`: `<estado>/trabajos/<id>/<ruta>`.
    Trabajo { id: String, ruta: String },
}

/// Un fichero de datos de una simulación que ya se ha dado a la página (§9.4): `simulaciones/<simulacion>/<fichero>`,
/// nombrado por el `simulacion.json` de huella `json_sha256`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DatoDado {
    pub simulacion: String,
    pub fichero: String,
    pub json_sha256: String,
    pub png: bool,
}

/// Por qué no se pudo leer un JSON del proyecto o del estado.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum NoSeLee {
    /// La ruta escrita no vale (absoluta, con `..`…), o sale de la carpeta por un enlace, o no es un fichero regular.
    RutaNoValida(String),
    /// No existe.
    NoExiste,
    /// Existe pero no se puede leer, pasa del tope o no es JSON.
    Ilegible(String),
    /// No cabe en lo que le queda a la petición ([`LECTURA_MAX`], §8.9).
    DemasiadoGrande,
}

impl NoSeLee {
    pub fn de_apertura(e: &io::Error) -> NoSeLee {
        match e.kind() {
            io::ErrorKind::NotFound | io::ErrorKind::NotADirectory => NoSeLee::NoExiste,
            io::ErrorKind::InvalidInput => NoSeLee::RutaNoValida(e.to_string()),
            _ => NoSeLee::Ilegible(e.to_string()),
        }
    }
}

/// Lo que una petición lee como mucho de los JSON del proyecto y del estado (§8.9): cada vez que usa uno cuenta su
/// tamaño, también si ya lo había leído con otro nombre.
pub const LECTURA_MAX: u64 = 64 << 20;

/// Lo que el servidor lee a la vez entre todas las peticiones (§8.12, final): cuatro peticiones con su tope entero.
/// Pasado, la petición que no cabe contesta 503 `ocupado`.
pub const LECTURA_GLOBAL_MAX: u64 = 4 * LECTURA_MAX;

/// Los bytes de JSON leídos y aún en memoria entre todas las peticiones, con su tope.
pub struct Bolsa {
    usados: AtomicU64,
    tope: u64,
}

/// La del servidor.
pub static BOLSA: Bolsa = Bolsa::nueva(LECTURA_GLOBAL_MAX);

impl Bolsa {
    pub const fn nueva(tope: u64) -> Bolsa {
        Bolsa {
            usados: AtomicU64::new(0),
            tope,
        }
    }

    /// Bytes tomados ahora mismo.
    pub fn usados(&self) -> u64 {
        self.usados.load(Ordering::SeqCst)
    }

    /// `n` bytes de la bolsa, si caben; se devuelven al soltar la reserva. Si no caben, la petición de este hilo
    /// queda marcada como [ocupada](ocupado_en_este_hilo).
    fn tomar(&'static self, n: u64) -> Option<Reserva> {
        let mut u = self.usados.load(Ordering::SeqCst);
        let tomado = loop {
            let Some(t) = u.checked_add(n).filter(|t| *t <= self.tope) else {
                break false;
            };
            match self
                .usados
                .compare_exchange_weak(u, t, Ordering::SeqCst, Ordering::SeqCst)
            {
                Ok(_) => break true,
                Err(ahora) => u = ahora,
            }
        };
        if !tomado {
            OCUPADO.with(|o| o.set(true));
            return None;
        }
        Some(Reserva { bolsa: self, n })
    }
}

/// Bytes tomados de una [`Bolsa`]; vuelven a ella al soltarse.
pub struct Reserva {
    bolsa: &'static Bolsa,
    n: u64,
}

impl Reserva {
    fn vacia(bolsa: &'static Bolsa) -> Reserva {
        Reserva { bolsa, n: 0 }
    }

    /// Junta `otra` a esta: vuelven juntas a la bolsa.
    fn juntar(&mut self, mut otra: Reserva) {
        self.n += std::mem::take(&mut otra.n);
    }
}

impl Drop for Reserva {
    fn drop(&mut self) {
        self.bolsa.usados.fetch_sub(self.n, Ordering::SeqCst);
    }
}

thread_local! {
    /// La petición de este hilo no cupo en la [`Bolsa`]: contesta 503 `ocupado` (cada conexión tiene su hilo).
    static OCUPADO: Cell<bool> = const { Cell::new(false) };
}

/// Empieza una petición en este hilo: aún no ha chocado con la [`Bolsa`].
pub fn empezar_peticion() {
    OCUPADO.with(|o| o.set(false));
}

/// `true` si algo de la petición de este hilo no cupo en la [`Bolsa`] (y entonces lo que haya salido no vale).
pub fn ocupado_en_este_hilo() -> bool {
    OCUPADO.with(Cell::get)
}

/// Un JSON leído en una petición: sus bytes (aún sin comprobar que son JSON), su huella y su fichero (dispositivo,
/// inodo).
pub struct Leido {
    pub clave: (u64, u64),
    pub bytes: Vec<u8>,
    pub sha256: String,
}

impl Leido {
    /// Su valor (todo el árbol). `Ilegible` si no es JSON.
    pub fn valor(&self) -> Result<Value, NoSeLee> {
        serde_json::from_slice(&self.bytes)
            .map_err(|e| NoSeLee::Ilegible(format!("no es JSON: {e}")))
    }

    /// Comprueba que es JSON (lo mismo que [`Leido::valor`]) sin montar el árbol.
    pub fn comprobar(&self) -> Result<(), NoSeLee> {
        let mut d = serde_json::Deserializer::from_slice(&self.bytes);
        Comprobar
            .deserialize(&mut d)
            .and_then(|()| d.end())
            .map_err(|e| NoSeLee::Ilegible(format!("no es JSON: {e}")))
    }
}

/// Lo leído en una petición (§8.9): un fichero (dispositivo e inodo) se lee una vez aunque se nombre de varias formas,
/// y entre todos los usos no se pasa de su tope ([`LECTURA_MAX`]). Se crea una por petición y se suelta al acabarla.
pub struct Lectura {
    vistos: HashMap<(u64, u64), Arc<Leido>>,
    /// La firma de cada fichero leído, de antes de leerlo (para la memoria de formas únicas, [`Huellas::canon`]).
    firmas: HashMap<(u64, u64), Firma>,
    usados: u64,
    tope: u64,
    /// Veces que se ha leído un fichero del disco (para las pruebas).
    pub del_disco: usize,
    /// `simulacion.json` montados enteros (su valor y sus tramos) en esta petición (para las pruebas).
    pub montados: usize,
    bolsa: &'static Bolsa,
    /// Lo que tiene tomado de la bolsa lo que se queda esta petición; vuelve al soltarla.
    reserva: Reserva,
}

impl Default for Lectura {
    fn default() -> Lectura {
        Lectura::con_tope(LECTURA_MAX)
    }
}

impl Lectura {
    pub fn con_tope(tope: u64) -> Lectura {
        Lectura::con_topes(tope, &BOLSA)
    }

    /// Con su tope y el de otra bolsa (para las pruebas).
    pub fn con_topes(tope: u64, bolsa: &'static Bolsa) -> Lectura {
        Lectura {
            vistos: HashMap::new(),
            firmas: HashMap::new(),
            usados: 0,
            tope,
            del_disco: 0,
            montados: 0,
            bolsa,
            reserva: Reserva::vacia(bolsa),
        }
    }

    /// Una reserva vacía de la bolsa de esta petición.
    pub fn reserva_vacia(&self) -> Reserva {
        Reserva::vacia(self.bolsa)
    }

    /// `n` bytes más de la bolsa para esta petición; `DemasiadoGrande` (y la petición, ocupada) si no caben.
    fn reservar(&mut self, n: u64) -> Result<(), NoSeLee> {
        let r = self.bolsa.tomar(n).ok_or(NoSeLee::DemasiadoGrande)?;
        self.reserva.juntar(r);
        Ok(())
    }

    fn gastar(&mut self, n: u64) -> Result<(), NoSeLee> {
        if self.usados.saturating_add(n) > self.tope {
            return Err(NoSeLee::DemasiadoGrande);
        }
        self.usados += n;
        Ok(())
    }

    /// La firma que tenía un fichero leído en esta petición antes de leerlo.
    pub fn firma(&self, clave: (u64, u64)) -> Option<Firma> {
        self.firmas.get(&clave).copied()
    }

    /// Lo que le queda a la petición de su tope.
    pub fn queda(&self) -> u64 {
        self.tope.saturating_sub(self.usados)
    }

    /// Lee `rel` sin quedárselo ni contarlo para el tope de la petición (§8.12: para saber de qué conjunto es un recibo
    /// hay que leerlo; solo cuenta lo que se adopta con [`Lectura::adoptar`]). Con el tope de [`crate::JSON_MAX`] por
    /// fichero. Si `ya` dice que ese fichero (dispositivo, inodo) ya se miró, no se vuelve a leer.
    pub fn de_paso(
        &mut self,
        carpeta: &Carpeta,
        rel: &str,
        ya: impl Fn(&(u64, u64)) -> bool,
    ) -> Result<DePaso, NoSeLee> {
        let f = carpeta
            .abrir_fichero(rel)
            .map_err(|e| NoSeLee::de_apertura(&e))?;
        let m = f.metadata().map_err(|e| NoSeLee::Ilegible(e.to_string()))?;
        let clave = (m.dev(), m.ino());
        if ya(&clave) {
            return Ok(DePaso::Ya(clave));
        }
        if let Some(l) = self.vistos.get(&clave) {
            return Ok(DePaso::Leido(l.clone(), Reserva::vacia(self.bolsa)));
        }
        if m.len() > crate::JSON_MAX {
            return Err(demasiado_para_un_json());
        }
        let mut reserva = self.bolsa.tomar(m.len()).ok_or(NoSeLee::DemasiadoGrande)?;
        self.del_disco += 1;
        self.firmas.insert(clave, Firma::de(&m));
        let bytes = talos_nucleo::disco::leer_hasta(f, crate::JSON_MAX).map_err(|e| {
            if e.kind() == io::ErrorKind::FileTooLarge {
                demasiado_para_un_json()
            } else {
                NoSeLee::Ilegible(e.to_string())
            }
        })?;
        let crecio = (bytes.len() as u64).saturating_sub(m.len());
        reserva.juntar(self.bolsa.tomar(crecio).ok_or(NoSeLee::DemasiadoGrande)?);
        Ok(DePaso::Leido(
            Arc::new(Leido {
                clave,
                sha256: talos_contrato::sha256_hex(&bytes),
                bytes,
            }),
            reserva,
        ))
    }

    /// Cuenta para el tope un fichero leído [de paso](Lectura::de_paso) (§8.9: cada uso cuenta) y se lo queda para el
    /// resto de la petición, con lo que tomó de la bolsa. `DemasiadoGrande` si no cabe.
    pub fn adoptar(&mut self, leido: &Arc<Leido>, reserva: Reserva) -> Result<Arc<Leido>, NoSeLee> {
        self.gastar(leido.bytes.len() as u64)?;
        self.reserva.juntar(reserva);
        Ok(self
            .vistos
            .entry(leido.clave)
            .or_insert_with(|| leido.clone())
            .clone())
    }

    /// Lee `rel` de `carpeta` (ya comprobada o dada por el propio servidor), con el tope de [`crate::JSON_MAX`] por
    /// fichero y lo que le quede a la petición.
    pub fn leer(&mut self, carpeta: &Carpeta, rel: &str) -> Result<Arc<Leido>, NoSeLee> {
        let f = carpeta
            .abrir_fichero(rel)
            .map_err(|e| NoSeLee::de_apertura(&e))?;
        let m = f.metadata().map_err(|e| NoSeLee::Ilegible(e.to_string()))?;
        let clave = (m.dev(), m.ino());
        if let Some(l) = self.vistos.get(&clave).cloned() {
            self.gastar(l.bytes.len() as u64)?;
            return Ok(l);
        }
        if m.len() > crate::JSON_MAX {
            return Err(demasiado_para_un_json());
        }
        self.gastar(m.len())?;
        self.reservar(m.len())?;
        self.del_disco += 1;
        self.firmas.insert(clave, Firma::de(&m));
        let bytes = talos_nucleo::disco::leer_hasta(f, crate::JSON_MAX).map_err(|e| {
            if e.kind() == io::ErrorKind::FileTooLarge {
                demasiado_para_un_json()
            } else {
                NoSeLee::Ilegible(e.to_string())
            }
        })?;
        // Si creció entre mirarlo y leerlo, cuenta lo que se leyó de más.
        let crecio = (bytes.len() as u64).saturating_sub(m.len());
        self.gastar(crecio)?;
        self.reservar(crecio)?;
        let l = Arc::new(Leido {
            clave,
            sha256: talos_contrato::sha256_hex(&bytes),
            bytes,
        });
        self.vistos.insert(clave, l.clone());
        Ok(l)
    }
}

/// Lo que da [`Lectura::de_paso`].
pub enum DePaso {
    /// Ese fichero (dispositivo, inodo) ya se había mirado: no se ha vuelto a leer.
    Ya((u64, u64)),
    /// Leído, con lo que tomó de la bolsa mientras se tenga.
    Leido(Arc<Leido>, Reserva),
}

fn demasiado_para_un_json() -> NoSeLee {
    NoSeLee::Ilegible(format!("pasa de {} MiB", crate::JSON_MAX >> 20))
}

/// Recorre un JSON entero sin guardar nada (como lo leería [`Value`]: mismos topes y mismos errores).
struct Comprobar;

impl<'de> DeserializeSeed<'de> for Comprobar {
    type Value = ();
    fn deserialize<D: Deserializer<'de>>(self, d: D) -> Result<(), D::Error> {
        d.deserialize_any(Comprobar)
    }
}

impl<'de> Visitor<'de> for Comprobar {
    type Value = ();

    fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str("un valor JSON")
    }
    fn visit_bool<E>(self, _: bool) -> Result<(), E> {
        Ok(())
    }
    fn visit_i64<E>(self, _: i64) -> Result<(), E> {
        Ok(())
    }
    fn visit_u64<E>(self, _: u64) -> Result<(), E> {
        Ok(())
    }
    fn visit_f64<E>(self, _: f64) -> Result<(), E> {
        Ok(())
    }
    fn visit_str<E>(self, _: &str) -> Result<(), E> {
        Ok(())
    }
    fn visit_unit<E>(self) -> Result<(), E> {
        Ok(())
    }
    fn visit_seq<A: SeqAccess<'de>>(self, mut s: A) -> Result<(), A::Error> {
        while s.next_element_seed(Comprobar)?.is_some() {}
        Ok(())
    }
    fn visit_map<A: MapAccess<'de>>(self, mut m: A) -> Result<(), A::Error> {
        while m.next_key::<IgnoredAny>()?.is_some() {
            m.next_value_seed(Comprobar)?;
        }
        Ok(())
    }
}

/// Una respuesta JSON con trozos que salen tal cual del disco (§4.3 `conjunto` y `fichas`, §4.5 `recibo`; §8.5: sus
/// números con sus cifras): en `valor` van como `null` y en `crudos`, su camino de claves y el fichero leído (ya
/// comprobado que es JSON).
#[derive(Default)]
pub struct Respuesta {
    pub valor: Value,
    pub crudos: Vec<(Vec<String>, Arc<Leido>)>,
}

impl From<Value> for Respuesta {
    fn from(valor: Value) -> Respuesta {
        Respuesta {
            valor,
            crudos: Vec::new(),
        }
    }
}

/// Una malla lista para servir: el fichero abierto (al principio) y los bytes que se comprobó que tienen la huella.
pub struct MallaAbierta {
    pub fichero: File,
    pub bytes: u64,
}

pub struct Proyecto {
    pub carpeta: Carpeta,
    pub estado: Option<Carpeta>,
    /// (orden, versión) de las órdenes declaradas, leídas al arrancar.
    pub ordenes: Vec<(String, String)>,
    pub huellas: Huellas,
    mallas: Mutex<HashMap<String, Vec<Ubicacion>>>,
    recibos: Mutex<HashMap<String, Vec<String>>>,
    /// Los ficheros de datos de simulaciones dados a la página (§9.4), aparte de las mallas: no se cruzan.
    datos: Mutex<HashMap<String, Vec<DatoDado>>>,
    /// Lo que ya se ha dicho una vez en el registro desde el arranque (§7.10).
    dicho: Mutex<HashSet<String>>,
}

/// Líneas del registro a la espera de escribirse, como mucho: con el registro atascado, las demás se pierden.
const REGISTRO_COLA: usize = 1024;
static REGISTRO: OnceLock<SyncSender<String>> = OnceLock::new();
/// Líneas aceptadas que el hilo del registro aún no ha terminado de escribir.
static REGISTRO_PENDIENTES: AtomicUsize = AtomicUsize::new(0);

/// Una línea en el registro (stderr). Nunca lleva la clave. Nunca espera ni entra en pánico (§8.1): la escribe un
/// hilo aparte, y si el registro está roto (nadie lee la tubería) o atascado, la línea se pierde. Nada de lo que hace
/// el servidor, ni salir ni contestar, depende de poder escribirla.
pub fn registrar(mensaje: &str) {
    let tx = REGISTRO.get_or_init(|| {
        let (tx, rx) = mpsc::sync_channel::<String>(REGISTRO_COLA);
        // Si el hilo no se puede abrir, `rx` se suelta con el cierre y cada envío falla: las líneas se pierden.
        let _ = std::thread::Builder::new()
            .name("registro".into())
            .spawn(move || {
                for linea in rx {
                    let _ = std::io::stderr().write_all(linea.as_bytes());
                    REGISTRO_PENDIENTES.fetch_sub(1, Ordering::SeqCst);
                }
            });
        tx
    });
    REGISTRO_PENDIENTES.fetch_add(1, Ordering::SeqCst);
    if tx.try_send(format!("talos-ventana: {mensaje}\n")).is_err() {
        REGISTRO_PENDIENTES.fetch_sub(1, Ordering::SeqCst);
    }
}

/// Espera, como mucho `plazo`, a que el registro haya escrito lo que tiene pendiente (antes de salir).
pub fn vaciar_registro(plazo: Duration) {
    let fin = Instant::now() + plazo;
    while REGISTRO_PENDIENTES.load(Ordering::SeqCst) > 0 && Instant::now() < fin {
        std::thread::sleep(Duration::from_millis(2));
    }
}

impl Proyecto {
    pub fn new(
        carpeta: Carpeta,
        estado: Option<Carpeta>,
        ordenes: Vec<(String, String)>,
    ) -> Proyecto {
        Proyecto {
            carpeta,
            estado,
            ordenes,
            huellas: Huellas::new(),
            mallas: Mutex::new(HashMap::new()),
            recibos: Mutex::new(HashMap::new()),
            datos: Mutex::new(HashMap::new()),
            dicho: Mutex::new(HashSet::new()),
        }
    }

    /// [`registrar`], pero solo la primera vez desde el arranque (§7.10: «una vez por arranque y fichero»).
    pub fn registrar_una_vez(&self, mensaje: &str) {
        let nuevo = self
            .dicho
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .insert(mensaje.to_string());
        if nuevo {
            registrar(mensaje);
        }
    }

    /// La versión de hoy de una orden declarada.
    pub fn version_hoy(&self, orden: &str) -> Option<&str> {
        self.ordenes
            .iter()
            .find(|(o, _)| o == orden)
            .map(|(_, v)| v.as_str())
    }

    /// §4.1.
    pub fn salud(&self) -> Value {
        let nombre = self
            .carpeta
            .ruta
            .file_name()
            .map(|n| n.to_string_lossy().into_owned())
            .unwrap_or_default();
        let estado = match &self.estado {
            Some(e) => json!({ "carpeta": e.ruta.to_string_lossy() }),
            None => Value::Null,
        };
        let ordenes: Vec<Value> = self
            .ordenes
            .iter()
            .map(|(o, v)| json!({ "orden": o, "version": v }))
            .collect();
        json!({
            "formato": FORMATO_SALUD,
            "version": crate::VERSION,
            "proyecto": { "nombre": nombre, "carpeta": self.carpeta.ruta.to_string_lossy() },
            "estado": estado,
            "ordenes": ordenes,
        })
    }

    /// `Err(ProyectoIlegible)` si la carpeta del proyecto ya no se puede leer.
    pub fn comprobar_viva(&self) -> Result<(), Fallo> {
        if self.carpeta.viva() {
            Ok(())
        } else {
            registrar("la carpeta del proyecto ya no se puede leer (borrada o sin permiso)");
            Err(Fallo::ProyectoIlegible)
        }
    }

    /// La huella de hoy de un fichero del proyecto, por una ruta escrita en un fichero del proyecto (sin confianza):
    /// `None` si la ruta no vale, no existe, sale del proyecto o no se puede leer.
    pub fn huella_hoy(&self, ruta: &str) -> Option<Huella> {
        if !crate::es_ruta_aceptable(ruta) {
            return None;
        }
        let mut f = self.carpeta.abrir_fichero(ruta).ok()?;
        self.huellas.de(&mut f).ok()
    }

    /// Anota que se ha dado a la página la malla `id`, que está en `u`.
    pub fn dar_malla(&self, id: &str, u: Ubicacion) {
        let mut m = self.mallas.lock().unwrap_or_else(|e| e.into_inner());
        let lista = m.entry(id.to_string()).or_default();
        if !lista.contains(&u) {
            lista.push(u);
        }
    }

    /// Anota que se ha dado a la página el recibo `id` (huella del fichero), que está en `ruta`.
    pub fn dar_recibo(&self, id: &str, ruta: &str) {
        let mut m = self.recibos.lock().unwrap_or_else(|e| e.into_inner());
        let lista = m.entry(id.to_string()).or_default();
        if !lista.iter().any(|r| r == ruta) {
            lista.push(ruta.to_string());
        }
    }

    /// Las rutas en las que se dio el recibo `id` (vacío si nunca se dio).
    pub fn rutas_del_recibo(&self, id: &str) -> Vec<String> {
        let m = self.recibos.lock().unwrap_or_else(|e| e.into_inner());
        m.get(id).cloned().unwrap_or_default()
    }

    /// Anota que se ha dado a la página el fichero de datos `id` de una simulación válida.
    pub fn dar_dato(&self, id: &str, d: DatoDado) {
        let mut m = self.datos.lock().unwrap_or_else(|e| e.into_inner());
        let lista = m.entry(id.to_string()).or_default();
        if !lista.contains(&d) {
            lista.push(d);
        }
    }

    /// Dónde se dio el fichero de datos `id` (vacío si nunca se dio).
    pub fn datos_dados(&self, id: &str) -> Vec<DatoDado> {
        let m = self.datos.lock().unwrap_or_else(|e| e.into_inner());
        m.get(id).cloned().unwrap_or_default()
    }

    /// Abre la carpeta de un trabajo (`<estado>/trabajos/<id>`); `id` ya comprobado (64 hexadecimales).
    pub fn carpeta_de_trabajo(&self, id: &str) -> io::Result<Carpeta> {
        let estado = self
            .estado
            .as_ref()
            .ok_or_else(|| io::Error::new(io::ErrorKind::NotFound, "sin carpeta de estado"))?;
        estado.abrir_subcarpeta(&format!("trabajos/{id}"))
    }

    fn abrir_ubicacion(&self, u: &Ubicacion) -> io::Result<File> {
        match u {
            Ubicacion::Proyecto(ruta) => self.carpeta.abrir_fichero(ruta),
            Ubicacion::Trabajo { id, ruta } => self.carpeta_de_trabajo(id)?.abrir_fichero(ruta),
        }
    }

    /// §4.6: la malla `id`, solo si se dio en una respuesta de §4.3 y el fichero sigue teniendo esa huella.
    pub fn malla(&self, id: &str) -> Result<MallaAbierta, Fallo> {
        if !talos_contrato::es_id_valido(id) {
            return Err(Fallo::NoExiste);
        }
        let ubicaciones = {
            let m = self.mallas.lock().unwrap_or_else(|e| e.into_inner());
            m.get(id).cloned().unwrap_or_default()
        };
        for u in &ubicaciones {
            let Ok(mut f) = self.abrir_ubicacion(u) else {
                continue;
            };
            let Ok(h) = self.huellas.de(&mut f) else {
                continue;
            };
            if h.sha256 == id && f.seek(SeekFrom::Start(0)).is_ok() {
                return Ok(MallaAbierta {
                    fichero: f,
                    bytes: h.bytes,
                });
            }
        }
        if !ubicaciones.is_empty() {
            registrar(&format!(
                "la malla {id} ya no tiene esa huella en ninguna de sus ubicaciones"
            ));
        }
        Err(Fallo::NoExiste)
    }
}

#[cfg(test)]
mod pruebas {
    use super::*;

    fn carpeta(nombre: &str) -> (std::path::PathBuf, Carpeta) {
        let d = std::env::temp_dir().join(format!(
            "talos-ventana-lectura-{nombre}-{}",
            std::process::id()
        ));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(d.join("sub")).unwrap();
        let c = Carpeta::abrir(&d).unwrap();
        (d, c)
    }

    #[test]
    fn un_fichero_con_varios_nombres_se_lee_del_disco_una_vez_por_peticion() {
        let (d, c) = carpeta("alias");
        std::fs::write(d.join("sub/a.json"), b"[1,2,3]").unwrap();
        std::fs::hard_link(d.join("sub/a.json"), d.join("b.json")).unwrap();
        let mut l = Lectura::default();
        let a = l.leer(&c, "sub/a.json").unwrap();
        for otro in ["./sub/a.json", "sub/./a.json", "b.json"] {
            let o = l.leer(&c, otro).unwrap();
            assert!(Arc::ptr_eq(&a, &o), "{otro}");
        }
        assert_eq!(l.del_disco, 1);
        // Otra petición lo vuelve a leer.
        let mut otra = Lectura::default();
        otra.leer(&c, "b.json").unwrap();
        assert_eq!(otra.del_disco, 1);
        std::fs::remove_dir_all(&d).unwrap();
    }

    #[test]
    fn cada_uso_cuenta_para_el_tope_y_lo_que_no_cabe_es_demasiado_grande() {
        let (d, c) = carpeta("tope");
        std::fs::write(d.join("a.json"), b"[1,2,3]").unwrap(); // 7 bytes
        std::fs::write(d.join("b.json"), b"{}").unwrap(); // 2 bytes
        let mut l = Lectura::con_tope(16);
        l.leer(&c, "a.json").unwrap();
        l.leer(&c, "./a.json").unwrap();
        assert_eq!(l.leer(&c, "a.json").err(), Some(NoSeLee::DemasiadoGrande));
        // Lo que aún cabe, sí.
        l.leer(&c, "b.json").unwrap();
        assert_eq!(l.leer(&c, "b.json").err(), Some(NoSeLee::DemasiadoGrande));
        std::fs::remove_dir_all(&d).unwrap();
    }

    #[test]
    fn lo_leido_a_la_vez_entre_peticiones_tiene_tope_y_vuelve_a_la_bolsa_al_acabar_cada_una() {
        let (d, c) = carpeta("bolsa");
        std::fs::write(d.join("a.json"), b"[1,2,3,4,5]").unwrap(); // 11 bytes
        let bolsa: &'static Bolsa = Box::leak(Box::new(Bolsa::nueva(16)));
        let mut l1 = Lectura::con_topes(LECTURA_MAX, bolsa);
        l1.leer(&c, "a.json").unwrap();
        assert_eq!(bolsa.usados(), 11);
        assert!(!ocupado_en_este_hilo());
        // Otra petición, a la vez, en su hilo: no cabe y queda ocupada (503); esta no.
        let c2 = Carpeta::abrir(&d).unwrap();
        let (r, ocupada) = std::thread::spawn(move || {
            empezar_peticion();
            let mut l2 = Lectura::con_topes(LECTURA_MAX, bolsa);
            (l2.leer(&c2, "a.json").err(), ocupado_en_este_hilo())
        })
        .join()
        .unwrap();
        assert_eq!(r, Some(NoSeLee::DemasiadoGrande));
        assert!(ocupada);
        assert!(!ocupado_en_este_hilo());
        assert_eq!(bolsa.usados(), 11);
        drop(l1);
        assert_eq!(bolsa.usados(), 0);
        // Lo leído de paso tiene su parte mientras se tiene; al adoptarlo, pasa a la petición.
        let mut l3 = Lectura::con_topes(LECTURA_MAX, bolsa);
        let DePaso::Leido(j, reserva) = l3.de_paso(&c, "a.json", |_| false).unwrap() else {
            panic!("tenía que leerlo");
        };
        assert_eq!(bolsa.usados(), 11);
        drop(reserva);
        assert_eq!(bolsa.usados(), 0);
        let DePaso::Leido(_, reserva) = l3.de_paso(&c, "a.json", |_| false).unwrap() else {
            panic!("tenía que leerlo");
        };
        l3.adoptar(&j, reserva).unwrap();
        assert_eq!(bolsa.usados(), 11);
        drop(l3);
        assert_eq!(bolsa.usados(), 0);
        std::fs::remove_dir_all(&d).unwrap();
    }

    #[test]
    fn comprobar_rechaza_lo_mismo_que_leer_el_valor() {
        for (texto, bien) in [
            (&b"{\"a\":[1,2.5,null,true,\"x\"]}"[..], true),
            (b"{\"a\":1e400}", false),
            (b"{\"a\":", false),
            (b"[1] [2]", false),
            (b"\"\\ud800\"", false),
        ] {
            let l = Leido {
                clave: (0, 0),
                bytes: texto.to_vec(),
                sha256: String::new(),
            };
            assert_eq!(
                l.comprobar().is_ok(),
                bien,
                "{}",
                String::from_utf8_lossy(texto)
            );
            assert_eq!(
                l.valor().is_ok(),
                bien,
                "{}",
                String::from_utf8_lossy(texto)
            );
        }
        let hondo = format!("{}{}", "[".repeat(200), "]".repeat(200));
        let l = Leido {
            clave: (0, 0),
            bytes: hondo.into_bytes(),
            sha256: String::new(),
        };
        assert!(l.comprobar().is_err() && l.valor().is_err());
    }
}
