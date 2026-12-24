//! La capa HTTP, fina: lee la cabecera de la petición (`httparse`), aplica [`crate::acceso`], llama al dominio y
//! escribe la respuesta. Una petición por conexión (`Connection: close`). Nada de lo que hay aquí decide qué se sirve.

use std::io::{self, Read, Write};
use std::net::{Shutdown, TcpStream};
use std::panic::AssertUnwindSafe;
use std::sync::atomic::AtomicUsize;
use std::sync::mpsc::{Receiver, RecvTimeoutError};
use std::sync::Arc;
use std::time::{Duration, Instant};

use serde_json::{json, Value};
use sha2::{Digest, Sha256};

use crate::acceso::{decodificar, Acceso, Cabeceras, Decision};
use crate::arranque::Plaza;
use crate::proyecto::{registrar, Fallo, Leido, Proyecto, Respuesta};
use crate::rafagas::Difusor;
use crate::{conjuntos, recibos, simulaciones};

pub const FORMATO_ERROR: &str = "talos-ventana-error/1";
/// La cabecera de una petición no puede pasar de esto (16 KiB) ni de [`CABECERAS_MAX`] líneas.
pub const CABECERA_MAX: usize = 16 * 1024;
pub const CABECERAS_MAX: usize = 64;
/// Lo más que se espera, en total desde que se acepta la conexión, a que llegue la cabecera (§8.8).
pub const ESPERA_LECTURA: Duration = Duration::from_secs(10);
/// Lo más que se espera a que el otro lado lea algo de la respuesta: un cliente que no lee suelta su plaza a los 30 s.
pub const ESPERA_ESCRITURA: Duration = Duration::from_secs(30);
/// Sin plaza libre, lo más que se espera a la cabecera para saber a qué origen se le puede enseñar el 503.
pub const ESPERA_OCUPADO: Duration = Duration::from_millis(500);
/// `event: latido` cada tanto (§4.7).
pub const LATIDO: Duration = Duration::from_secs(15);
/// Oyentes de eventos a la vez; tienen su propio tope y no gastan plazas de las demás rutas (§8.8).
pub const OYENTES_MAX: usize = 8;
/// Cada cuánto mira un oyente si el otro lado se ha ido (sin esperar al latido).
pub const MIRAR_SI_SE_FUE: Duration = Duration::from_millis(250);
/// Tras contestar, lo que se lee como mucho de lo que el otro lado siga mandando, ya sin plaza (§8.13): en total.
pub const DRENAJE_PLAZO: Duration = Duration::from_secs(1);
pub const DRENAJE_BYTES: usize = 64 * 1024;
/// Conexiones drenándose a la vez como mucho; si no queda sitio, se cierra sin drenar.
pub const DRENAJES_MAX: usize = 64;
static DRENANDO: AtomicUsize = AtomicUsize::new(0);

pub struct Servidor {
    pub proyecto: Proyecto,
    pub difusor: Difusor,
    pub acceso: Acceso,
    pub latido: Duration,
    /// Oyentes de eventos ahora mismo (tope [`OYENTES_MAX`]).
    pub oyentes: AtomicUsize,
}

/// Una petición ya leída (solo la cabecera: el cuerpo no se lee nunca).
#[derive(Debug)]
pub struct Peticion {
    pub metodo: String,
    pub objetivo: String,
    pub cabeceras: Cabeceras,
}

enum Analisis {
    Completa(Peticion),
    Falta,
    Mal,
}

fn analizar(buf: &[u8]) -> Analisis {
    let mut cabeceras = [httparse::EMPTY_HEADER; CABECERAS_MAX];
    let mut p = httparse::Request::new(&mut cabeceras);
    match p.parse(buf) {
        Ok(httparse::Status::Complete(_)) => {
            let (Some(metodo), Some(objetivo)) = (p.method, p.path) else {
                return Analisis::Mal;
            };
            Analisis::Completa(Peticion {
                metodo: metodo.to_string(),
                objetivo: objetivo.to_string(),
                cabeceras: p
                    .headers
                    .iter()
                    .map(|h| (h.name.to_ascii_lowercase(), h.value.to_vec()))
                    .collect(),
            })
        }
        Ok(httparse::Status::Partial) => Analisis::Falta,
        Err(_) => Analisis::Mal,
    }
}

/// Lee la cabecera de una petición HTTP/1.x. `Ok(None)`: la conexión se cerró antes, no es HTTP o es demasiado
/// grande (se cierra sin responder).
pub fn leer_peticion(r: &mut impl Read) -> io::Result<Option<Peticion>> {
    let mut buf = Vec::with_capacity(2048);
    let mut trozo = [0u8; 2048];
    loop {
        let n = match r.read(&mut trozo) {
            Ok(0) => return Ok(None),
            Ok(n) => n,
            Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
            Err(e) => return Err(e),
        };
        buf.extend_from_slice(&trozo[..n]);
        match analizar(&buf) {
            Analisis::Completa(p) => return Ok(Some(p)),
            Analisis::Mal => return Ok(None),
            Analisis::Falta if buf.len() > CABECERA_MAX => return Ok(None),
            Analisis::Falta => {}
        }
    }
}

fn frase(estado: u16) -> &'static str {
    match estado {
        200 => "OK",
        204 => "No Content",
        401 => "Unauthorized",
        403 => "Forbidden",
        404 => "Not Found",
        405 => "Method Not Allowed",
        503 => "Service Unavailable",
        _ => "Internal Server Error",
    }
}

/// La cabecera de una respuesta. `largo`: `None` = hasta que se cierre la conexión (eventos).
fn cabecera(
    estado: u16,
    tipo: Option<&str>,
    largo: Option<u64>,
    origen: Option<&str>,
    extra: &[(&str, &str)],
) -> String {
    let mut c = format!("HTTP/1.1 {estado} {}\r\n", frase(estado));
    if let Some(t) = tipo {
        c.push_str(&format!("Content-Type: {t}\r\n"));
    }
    if let Some(n) = largo {
        c.push_str(&format!("Content-Length: {n}\r\n"));
    }
    if let Some(o) = origen {
        c.push_str(&format!("Access-Control-Allow-Origin: {o}\r\n"));
    }
    for (k, v) in extra {
        c.push_str(&format!("{k}: {v}\r\n"));
    }
    c.push_str("Vary: Origin\r\nX-Content-Type-Options: nosniff\r\nConnection: close\r\n\r\n");
    c
}

fn escribir_json(w: &mut impl Write, estado: u16, origen: Option<&str>, v: &Value) -> u16 {
    escribir_cuerpo(w, estado, origen, serde_json::to_vec(v))
}

/// El JSON de una respuesta con sus trozos tal cual (§8.5): se escribe `valor` y, en el camino de cada trozo, los
/// bytes de su fichero en vez del `null` que hay ahí.
pub fn cuerpo_de(r: &Respuesta) -> serde_json::Result<Vec<u8>> {
    let mut salida = Vec::new();
    escribir_con_crudos(&r.valor, &r.crudos, &mut Vec::new(), &mut salida)?;
    Ok(salida)
}

fn escribir_con_crudos(
    v: &Value,
    crudos: &[(Vec<String>, Arc<Leido>)],
    camino: &mut Vec<String>,
    salida: &mut Vec<u8>,
) -> serde_json::Result<()> {
    if let Some((_, l)) = crudos.iter().find(|(c, _)| c == camino) {
        salida.extend_from_slice(&l.bytes);
        return Ok(());
    }
    match v {
        Value::Object(m) if crudos.iter().any(|(c, _)| c.starts_with(camino)) => {
            salida.push(b'{');
            for (i, (k, x)) in m.iter().enumerate() {
                if i > 0 {
                    salida.push(b',');
                }
                serde_json::to_writer(&mut *salida, k)?;
                salida.push(b':');
                camino.push(k.clone());
                escribir_con_crudos(x, crudos, camino, salida)?;
                camino.pop();
            }
            salida.push(b'}');
            Ok(())
        }
        _ => serde_json::to_writer(&mut *salida, v),
    }
}

fn escribir_cuerpo(
    w: &mut impl Write,
    estado: u16,
    origen: Option<&str>,
    cuerpo: serde_json::Result<Vec<u8>>,
) -> u16 {
    let cuerpo = cuerpo.unwrap_or_else(|e| {
        registrar(&format!("an answer could not be converted to JSON: {e}"));
        br#"{"formato":"talos-ventana-error/1","codigo":"interno","texto":"Something failed inside the server."}"#
            .to_vec()
    });
    let mut extra = vec![("Cache-Control", "no-store")];
    if estado == 401 {
        extra.push(("WWW-Authenticate", "Bearer"));
    }
    if estado == 405 {
        extra.push(("Allow", "GET, OPTIONS"));
    }
    let c = cabecera(
        estado,
        Some("application/json"),
        Some(cuerpo.len() as u64),
        origen,
        &extra,
    );
    let _ = w
        .write_all(c.as_bytes())
        .and_then(|()| w.write_all(&cuerpo));
    estado
}

fn texto_de(codigo: &str) -> &'static str {
    match codigo {
        "host_no_permitido" => "This request is not addressed to this local server: it is not served.",
        "origen_no_permitido" => "This page is not allowed to read this server.",
        "sin_clave" => {
            "This session's key is missing or wrong. It goes in the Authorization header, never in the address."
        }
        "no_existe" => "It does not exist, or it has changed since it was given: ask for the list again.",
        "metodo_no_permitido" => "This server only reads: it only accepts GET (and OPTIONS).",
        "proyecto_ilegible" => "The project folder can no longer be read.",
        "ocupado" => "The server is handling too many connections: try again in a moment.",
        _ => "Something failed inside the server; the details are in its log.",
    }
}

pub fn cuerpo_de_error(codigo: &str) -> Value {
    json!({ "formato": FORMATO_ERROR, "codigo": codigo, "texto": texto_de(codigo) })
}

fn escribir_error(w: &mut impl Write, estado: u16, codigo: &str, origen: Option<&str>) -> u16 {
    escribir_json(w, estado, origen, &cuerpo_de_error(codigo))
}

fn escribir_fallo(w: &mut impl Write, f: Fallo, origen: Option<&str>) -> u16 {
    match f {
        Fallo::NoExiste => escribir_error(w, 404, "no_existe", origen),
        Fallo::ProyectoIlegible => escribir_error(w, 500, "proyecto_ilegible", origen),
        Fallo::Interno(detalle) => {
            registrar(&format!("internal failure: {detalle}"));
            escribir_error(w, 500, "interno", origen)
        }
    }
}

/// `conjunto=<id>` de la consulta, si viene una sola vez.
fn conjunto_de_la_consulta(consulta: &str) -> Option<&str> {
    let mut valores = consulta
        .split('&')
        .filter_map(|par| par.strip_prefix("conjunto="));
    let v = valores.next()?;
    valores.next().is_none().then_some(v)
}

/// El método para el registro: solo los de HTTP (§8.11: la clave puede venir como método).
fn metodo_para_el_registro(m: &str) -> &str {
    const CONOCIDOS: [&str; 9] = [
        "GET", "HEAD", "POST", "PUT", "DELETE", "OPTIONS", "PATCH", "CONNECT", "TRACE",
    ];
    if CONOCIDOS.contains(&m) {
        m
    } else {
        "(other method)"
    }
}

/// Lo que se apunta en el registro de una dirección: la ruta decodificada y sin la consulta, y nada si lleva la clave
/// o un trozo de ella (§8.11): codificada con `%xx`, en mayúsculas o partida en segmentos. Un trozo es cualquier
/// tramo de 8 hexadecimales de la clave entre los hexadecimales de la ruta, juntos (sin lo que los separa).
fn para_el_registro(objetivo: &str, clave: &str) -> String {
    let ruta = objetivo.split('?').next().unwrap_or("");
    let ruta = String::from_utf8_lossy(&decodificar(ruta)).into_owned();
    let hex: String = ruta
        .to_ascii_lowercase()
        .chars()
        .filter(char::is_ascii_hexdigit)
        .collect();
    let con_trozo = hex.len() >= 8
        && (0..=hex.len() - 8).any(|i| hex.is_char_boundary(i) && clave.contains(&hex[i..i + 8]));
    if con_trozo
        || decodificar(objetivo)
            .to_ascii_lowercase()
            .windows(clave.len())
            .any(|w| w == clave.as_bytes())
    {
        return "(address with the key or part of it: not logged)".into();
    }
    ruta.chars()
        .take(200)
        .map(|c| if c.is_control() { '\u{fffd}' } else { c })
        .collect()
}

/// La conexión por la que sale la respuesta, con lo que ya se ha escrito (para saber si un pánico la dejó sin
/// empezar), el origen permitido de la petición (para que la página pueda leer un error) y la plaza que ocupa.
pub struct Salida<'a> {
    pub conexion: TcpStream,
    pub escritos: u64,
    pub origen: Option<String>,
    /// La plaza de las rutas que no son eventos: un oyente la suelta al empezar.
    pub plaza: Option<Plaza<'a>>,
    /// Hasta cuándo puede tardar en salir lo que se escribe (§8.8): cada escritura que el sistema acepta entera lo
    /// alarga [`ESPERA_ESCRITURA`]. Un cliente que no lee no lo alarga aunque el sistema acepte un poco de vez en
    /// cuando, así que no retiene su plaza más de eso.
    pub plazo: Instant,
}

impl Write for Salida<'_> {
    fn write(&mut self, b: &[u8]) -> io::Result<usize> {
        let queda = self.plazo.saturating_duration_since(Instant::now());
        if queda.is_zero() {
            return Err(io::ErrorKind::TimedOut.into());
        }
        self.conexion.set_write_timeout(Some(queda))?;
        let n = self.conexion.write(b)?;
        self.escritos += n as u64;
        if n == b.len() {
            self.plazo = Instant::now() + ESPERA_ESCRITURA;
        }
        Ok(n)
    }
    fn flush(&mut self) -> io::Result<()> {
        self.conexion.flush()
    }
}

/// Lectura con plazo total: cada lectura espera como mucho lo que queda hasta `fin` (§8.8: la cabecera tiene 10 s en
/// total, no 10 s por trozo).
struct ConPlazo<'a> {
    conexion: &'a TcpStream,
    fin: Instant,
}

impl Read for ConPlazo<'_> {
    fn read(&mut self, b: &mut [u8]) -> io::Result<usize> {
        let queda = self.fin.saturating_duration_since(Instant::now());
        if queda.is_zero() {
            return Err(io::ErrorKind::TimedOut.into());
        }
        self.conexion.set_read_timeout(Some(queda))?;
        let mut c = self.conexion;
        c.read(b)
    }
}

/// Atiende una conexión: una petición y su respuesta. Un pánico en cualquier punto de la respuesta no deja la
/// petición sin contestar: si aún no se había escrito nada, sale un 500 `interno`; si ya se había empezado, se corta.
/// `plaza`: la que ocupa la conexión; se suelta al acabar (o al pasar a ser oyente de eventos).
pub fn atender(s: &Servidor, conexion: TcpStream, plaza: Option<Plaza<'_>>) {
    crate::proyecto::empezar_peticion();
    let fin = Instant::now() + ESPERA_LECTURA;
    let _ = conexion.set_nodelay(true);
    let p = match leer_peticion(&mut ConPlazo {
        conexion: &conexion,
        fin,
    }) {
        Ok(Some(p)) => p,
        Ok(None) => {
            registrar(
                "a request that is not HTTP/1.x or is over 16 KiB: closing without answering",
            );
            return;
        }
        Err(_) => return,
    };
    let mut salida = Salida {
        conexion,
        escritos: 0,
        origen: None,
        plaza,
        plazo: Instant::now() + ESPERA_ESCRITURA,
    };
    let estado = match std::panic::catch_unwind(AssertUnwindSafe(|| responder(s, &p, &mut salida)))
    {
        Ok(estado) => estado,
        Err(_) if salida.escritos == 0 => {
            let origen = salida.origen.clone();
            escribir_error(&mut salida, 500, "interno", origen.as_deref())
        }
        Err(_) => {
            registrar("panic halfway through an answer: cutting it off");
            500
        }
    };
    registrar(&format!(
        "{} {} → {estado}",
        metodo_para_el_registro(&p.metodo),
        para_el_registro(&p.objetivo, &s.acceso.clave)
    ));
    // La plaza vuelve al acabar de contestar: lo que el otro lado siga mandando no la retiene (§8.13).
    drop(salida.plaza.take());
    cerrar(salida.conexion);
}

/// Sin plaza libre (§8.8): 503 `ocupado` y se cierra. Se espera poco a la cabecera ([`ESPERA_OCUPADO`]), solo para
/// saber si trae un origen permitido (y que la página pueda leer el 503); si no llega a tiempo, el 503 sale sin él.
/// `portero`: la plaza de quien contesta el 503; vuelve al acabar de contestar, como en [`atender`].
pub fn ocupado(s: &Servidor, conexion: TcpStream, portero: Option<Plaza<'_>>) {
    let _ = conexion.set_nodelay(true);
    let p = leer_peticion(&mut ConPlazo {
        conexion: &conexion,
        fin: Instant::now() + ESPERA_OCUPADO,
    });
    let origen = match p {
        Ok(Some(p)) => match s.acceso.decidir(&p.metodo, &p.objetivo, &p.cabeceras) {
            Decision::Atender { origen }
            | Decision::Preflight { origen }
            | Decision::Rechazar { origen, .. } => origen,
        },
        _ => None,
    };
    let mut salida = Salida {
        conexion,
        escritos: 0,
        origen: None,
        plaza: None,
        plazo: Instant::now() + Duration::from_secs(1),
    };
    escribir_error(&mut salida, 503, "ocupado", origen.as_deref());
    registrar("no free slot: 503 ocupado");
    drop(portero);
    cerrar(salida.conexion);
}

/// Cierra sin cortar la respuesta: si el otro lado mandó un cuerpo que no se ha leído, cerrar sin leerlo haría que el
/// sistema mandase un RST y el otro lado podría perder la respuesta. Se lee lo que sobre como mucho
/// [`DRENAJE_PLAZO`] y [`DRENAJE_BYTES`] en total (§8.13), sin plaza; con [`DRENAJES_MAX`] drenándose ya, se cierra
/// sin más.
fn cerrar(mut conexion: TcpStream) {
    let _ = conexion.flush();
    let _ = conexion.shutdown(Shutdown::Write);
    let Some(_drenaje) = Plaza::tomar(&DRENANDO, DRENAJES_MAX) else {
        return;
    };
    drenar(&mut conexion);
}

/// Lee lo que sobre de `conexion`, como mucho [`DRENAJE_PLAZO`] y [`DRENAJE_BYTES`] en total. Cuánto leyó.
fn drenar(conexion: &mut TcpStream) -> usize {
    let fin = Instant::now() + DRENAJE_PLAZO;
    let mut sobra = [0u8; 8192];
    let mut leidos = 0;
    while leidos < DRENAJE_BYTES {
        let queda = fin.saturating_duration_since(Instant::now());
        if queda.is_zero() || conexion.set_read_timeout(Some(queda)).is_err() {
            break;
        }
        match conexion.read(&mut sobra) {
            Ok(0) | Err(_) => break,
            Ok(n) => leidos += n,
        }
    }
    leidos
}

fn responder(s: &Servidor, p: &Peticion, w: &mut Salida) -> u16 {
    let decision = s.acceso.decidir(&p.metodo, &p.objetivo, &p.cabeceras);
    if let Decision::Atender { origen } | Decision::Rechazar { origen, .. } = &decision {
        w.origen.clone_from(origen);
    }
    match decision {
        Decision::Rechazar {
            estado,
            codigo,
            origen,
        } => escribir_error(w, estado, codigo, origen.as_deref()),
        Decision::Preflight { origen } => {
            let c = cabecera(
                204,
                None,
                Some(0),
                origen.as_deref(),
                &[
                    ("Access-Control-Allow-Headers", "authorization"),
                    ("Access-Control-Allow-Methods", "GET"),
                    ("Cache-Control", "no-store"),
                ],
            );
            let _ = w.write_all(c.as_bytes());
            204
        }
        Decision::Atender { origen } => rutas(s, p, w, origen.as_deref()),
    }
}

fn rutas(s: &Servidor, p: &Peticion, w: &mut Salida, origen: Option<&str>) -> u16 {
    let (ruta, consulta) = p
        .objetivo
        .split_once('?')
        .unwrap_or((p.objetivo.as_str(), ""));
    if ruta == "/api/v1/eventos" {
        return eventos(s, w, origen);
    }
    if let Some(id) = ruta.strip_prefix("/api/v1/mallas/") {
        return malla(s, w, origen, id);
    }
    if let Some(id) = ruta.strip_prefix("/api/v1/datos/") {
        return datos(s, w, origen, id);
    }
    let pr = &s.proyecto;
    let r = std::panic::catch_unwind(AssertUnwindSafe(|| match ruta {
        "/api/v1/salud" => Ok(Respuesta::from(pr.salud())),
        "/api/v1/proyecto" => conjuntos::lista(pr).map(Respuesta::from),
        "/api/v1/recibos" => match conjunto_de_la_consulta(consulta) {
            Some(id) => conjuntos::recibos_de(pr, id).map(Respuesta::from),
            None => Err(Fallo::NoExiste),
        },
        "/api/v1/simulaciones" => match conjunto_de_la_consulta(consulta) {
            Some(id) => simulaciones::lista(pr, id),
            None => Err(Fallo::NoExiste),
        },
        _ => {
            if let Some(id) = ruta.strip_prefix("/api/v1/conjuntos/") {
                conjuntos::uno(pr, id)
            } else if let Some(id) = ruta.strip_prefix("/api/v1/recibos/") {
                recibos::uno(pr, id)
            } else {
                Err(Fallo::NoExiste)
            }
        }
    }));
    match r {
        // Algo no cupo en lo que lee el servidor a la vez (§8.12): lo que haya salido no vale.
        _ if crate::proyecto::ocupado_en_este_hilo() => {
            registrar("what all the requests are reading at once reached its limit: 503 ocupado");
            escribir_error(w, 503, "ocupado", origen)
        }
        Ok(Ok(v)) => escribir_cuerpo(w, 200, origen, cuerpo_de(&v)),
        Ok(Err(f)) => escribir_fallo(w, f, origen),
        Err(_) => escribir_fallo(w, Fallo::Interno("panic while serving".into()), origen),
    }
}

fn malla(s: &Servidor, w: &mut Salida, origen: Option<&str>, id: &str) -> u16 {
    let mut m = match s.proyecto.malla(id) {
        Ok(m) => m,
        Err(f) => return escribir_fallo(w, f, origen),
    };
    // `id` ya son 64 hexadecimales (lo comprobó `malla`): no puede romper la cabecera.
    let etiqueta = format!("\"{id}\"");
    let c = cabecera(
        200,
        Some("model/stl"),
        Some(m.bytes),
        origen,
        &[
            ("ETag", etiqueta.as_str()),
            ("Cache-Control", "private, max-age=31536000, immutable"),
        ],
    );
    if w.write_all(c.as_bytes()).is_ok() {
        if let Err(e) = enviar_comprobando(&mut m.fichero, m.bytes, id, w) {
            registrar(&format!("the mesh {id} was not sent whole: {e}"));
        }
    }
    200
}

/// §9.4: los bytes de un fichero de datos de una simulación, con las mismas reglas que las mallas.
fn datos(s: &Servidor, w: &mut Salida, origen: Option<&str>, id: &str) -> u16 {
    let mut d = match simulaciones::dato(&s.proyecto, id) {
        Ok(d) => d,
        Err(f) => return escribir_fallo(w, f, origen),
    };
    // `id` ya son 64 hexadecimales (lo comprobó `dato`): no puede romper la cabecera.
    let etiqueta = format!("\"{id}\"");
    let c = cabecera(
        200,
        Some(d.tipo),
        Some(d.bytes),
        origen,
        &[
            ("ETag", etiqueta.as_str()),
            ("Cache-Control", "private, max-age=31536000, immutable"),
        ],
    );
    if w.write_all(c.as_bytes()).is_ok() {
        if let Err(e) = enviar_comprobando(&mut d.fichero, d.bytes, id, w) {
            registrar(&format!("the data {id} were not sent whole: {e}"));
        }
    }
    200
}

/// Manda los `bytes` primeros bytes de `f` comprobando su sha256 por el camino (§8.3): el último trozo solo sale si la
/// huella de todo lo leído es `id`; si no, la respuesta se corta antes de acabar y se devuelve el error.
pub fn enviar_comprobando(
    f: &mut impl Read,
    bytes: u64,
    id: &str,
    w: &mut impl Write,
) -> io::Result<()> {
    let mut f = f.take(bytes);
    let mut h = Sha256::new();
    let mut trozo = vec![0u8; 1 << 16];
    // Lo último leído, aún sin mandar: sale cuando se sabe que no es el final o cuando la huella cuadra.
    let mut retenido: Vec<u8> = Vec::with_capacity(1 << 16);
    let mut leidos = 0u64;
    loop {
        let n = match f.read(&mut trozo) {
            Ok(0) => break,
            Ok(n) => n,
            Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
            Err(e) => return Err(e),
        };
        h.update(&trozo[..n]);
        leidos += n as u64;
        w.write_all(&retenido)?;
        retenido.clear();
        retenido.extend_from_slice(&trozo[..n]);
    }
    let huella = talos_contrato::hex(&h.finalize());
    if leidos != bytes || huella != id {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            format!("the file has changed ({leidos} bytes, sha256 {huella}): cutting it off"),
        ));
    }
    w.write_all(&retenido)
}

fn eventos(s: &Servidor, w: &mut Salida, origen: Option<&str>) -> u16 {
    let Some(_oyente) = Plaza::tomar(&s.oyentes, OYENTES_MAX) else {
        return escribir_error(w, 503, "ocupado", origen);
    };
    // Un oyente no gasta plaza de las demás rutas.
    w.plaza = None;
    let suscripcion = s.difusor.suscribir();
    let c = cabecera(
        200,
        Some("text/event-stream"),
        None,
        origen,
        &[("Cache-Control", "no-store")],
    );
    // Para saber si el otro lado se ha ido sin esperar a que falle una escritura (con el latido, hasta 15 s).
    let mirar = w.conexion.try_clone().ok();
    if let Some(m) = &mirar {
        let _ = m.set_read_timeout(Some(Duration::from_millis(1)));
    }
    if w.write_all(c.as_bytes()).is_ok() {
        let _ = emitir(w, &suscripcion.recibir, s.latido, || {
            mirar.as_ref().is_some_and(se_fue)
        });
    }
    200
}

/// `true` si el otro lado ha cerrado la conexión (o se ha roto). Lo que mande después de la petición se tira.
fn se_fue(c: &TcpStream) -> bool {
    let mut sobra = [0u8; 512];
    let mut c = c;
    match c.read(&mut sobra) {
        Ok(0) => true,
        Ok(_) => false,
        Err(e) => !matches!(
            e.kind(),
            io::ErrorKind::WouldBlock | io::ErrorKind::TimedOut | io::ErrorKind::Interrupted
        ),
    }
}

/// Escribe los eventos de §4.7 hasta que el otro lado se va (falla una escritura o `se_fue`, que se mira cada
/// [`MIRAR_SI_SE_FUE`]) o se cierra el canal: cada ráfaga como `event: cambio` y, sin nada que decir,
/// `event: latido` cada `latido`.
pub fn emitir(
    w: &mut impl Write,
    rx: &Receiver<Vec<String>>,
    latido: Duration,
    mut se_fue: impl FnMut() -> bool,
) -> io::Result<()> {
    w.write_all(b": talos-ventana\n\n")?;
    w.flush()?;
    let mut siguiente = Instant::now() + latido;
    loop {
        let espera = siguiente
            .saturating_duration_since(Instant::now())
            .min(MIRAR_SI_SE_FUE);
        match rx.recv_timeout(espera) {
            Ok(rutas) => {
                let datos = json!({ "rutas": rutas });
                write!(w, "event: cambio\ndata: {datos}\n\n")?;
            }
            Err(RecvTimeoutError::Timeout) if Instant::now() >= siguiente => {
                w.write_all(b"event: latido\ndata: {}\n\n")?;
                siguiente = (siguiente + latido).max(Instant::now());
            }
            Err(RecvTimeoutError::Timeout) => {
                if se_fue() {
                    return Ok(());
                }
                continue;
            }
            Err(RecvTimeoutError::Disconnected) => return Ok(()),
        }
        w.flush()?;
    }
}

#[cfg(test)]
mod pruebas {
    use super::*;

    /// Una conexión por la que el otro lado manda lo que haga `mandar`, y el lado del servidor.
    fn par(mandar: impl FnOnce(TcpStream) + Send + 'static) -> TcpStream {
        let oyente = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
        let puerto = oyente.local_addr().unwrap().port();
        std::thread::spawn(move || mandar(TcpStream::connect(("127.0.0.1", puerto)).unwrap()));
        oyente.accept().unwrap().0
    }

    #[test]
    fn lo_que_sobra_tras_contestar_se_lee_como_mucho_un_segundo_y_64_kib_en_total() {
        // Un byte cada 100 ms sin parar: ningún `read` espera más de 100 ms, pero en total se para al segundo.
        let mut c = par(|mut c| {
            for _ in 0..50 {
                if c.write_all(b"x").is_err() {
                    return;
                }
                std::thread::sleep(Duration::from_millis(100));
            }
        });
        let t0 = Instant::now();
        let n = drenar(&mut c);
        let t = t0.elapsed();
        assert!(
            t >= Duration::from_secs(1) && t < Duration::from_secs(2),
            "{t:?}"
        );
        assert!(n > 0 && n < 20, "{n}");
        // Mucho y deprisa: se para en 64 KiB.
        let mut c = par(|mut c| {
            let _ = c.write_all(&vec![b'y'; 4 << 20]);
        });
        let n = drenar(&mut c);
        assert!((64 * 1024..(64 + 8) * 1024).contains(&n), "{n}");
    }

    #[test]
    fn la_cabecera_se_lee_entera_y_lo_que_no_es_http_o_es_enorme_no() {
        let mut bien: &[u8] =
            b"GET /api/v1/salud?x=1 HTTP/1.1\r\nHost: 127.0.0.1:1\r\nX-A: b\r\n\r\ncuerpo";
        let p = leer_peticion(&mut bien).unwrap().unwrap();
        assert_eq!(
            (p.metodo.as_str(), p.objetivo.as_str()),
            ("GET", "/api/v1/salud?x=1")
        );
        assert_eq!(
            p.cabeceras,
            vec![
                ("host".to_string(), b"127.0.0.1:1".to_vec()),
                ("x-a".to_string(), b"b".to_vec())
            ]
        );
        let mut basura: &[u8] = b"\x00\x01 basura\r\n\r\n";
        assert!(leer_peticion(&mut basura).unwrap().is_none());
        let enorme = format!("GET / HTTP/1.1\r\nX: {}\r\n", "a".repeat(CABECERA_MAX));
        assert!(leer_peticion(&mut enorme.as_bytes()).unwrap().is_none());
        let mut cortada: &[u8] = b"GET / HTTP/1.1\r\nHost: a\r\n";
        assert!(leer_peticion(&mut cortada).unwrap().is_none());
        let muchas: String = std::iter::once("GET / HTTP/1.1\r\n".to_string())
            .chain((0..=CABECERAS_MAX).map(|i| format!("X-{i}: v\r\n")))
            .chain(std::iter::once("\r\n".to_string()))
            .collect();
        assert!(leer_peticion(&mut muchas.as_bytes()).unwrap().is_none());
    }

    #[test]
    fn el_conjunto_de_la_consulta_tiene_que_venir_una_sola_vez() {
        assert_eq!(conjunto_de_la_consulta("conjunto=pata"), Some("pata"));
        assert_eq!(conjunto_de_la_consulta("x=1&conjunto=pata"), Some("pata"));
        assert_eq!(conjunto_de_la_consulta("conjunto=a&conjunto=b"), None);
        assert_eq!(conjunto_de_la_consulta(""), None);
    }

    #[test]
    fn el_registro_no_apunta_la_consulta_ni_nada_con_la_clave() {
        assert_eq!(
            para_el_registro("/api/v1/recibos?conjunto=x", "k".repeat(64).as_str()),
            "/api/v1/recibos"
        );
        let clave = "a".repeat(64);
        assert!(!para_el_registro(&format!("/x?clave={clave}"), &clave).contains(&clave));
        // Ni en la ruta, ni en mayúsculas.
        let en_ruta = para_el_registro(&format!("/api/v1/{}", clave.to_ascii_uppercase()), &clave);
        assert!(!en_ruta.to_ascii_lowercase().contains(&clave), "{en_ruta}");
    }

    #[test]
    fn el_registro_no_apunta_la_clave_codificada_partida_ni_como_metodo() {
        let clave = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
        let codificada: String = clave.bytes().map(|b| format!("%{b:02x}")).collect();
        let trozos: Vec<&str> = (0..clave.len())
            .step_by(7)
            .map(|i| &clave[i..(i + 7).min(clave.len())])
            .collect();
        for objetivo in [
            format!("/api/v1/{codificada}"),
            format!("/api/v1/conjuntos/{}/{}", &clave[..32], &clave[32..]),
            format!("/api/v1/{}", trozos.join("/")),
            format!("/api/v1/{}-x", clave[..10].to_ascii_uppercase()),
        ] {
            let r = para_el_registro(&objetivo, clave);
            let solo_hex: String = r
                .to_ascii_lowercase()
                .chars()
                .filter(char::is_ascii_hexdigit)
                .collect();
            assert!(
                !(0..clave.len() - 8).any(|i| solo_hex.contains(&clave[i..i + 8])),
                "{objetivo} → {r}"
            );
        }
        // Lo de siempre sigue saliendo.
        assert_eq!(
            para_el_registro("/api/v1/conjuntos/pata_colgando", clave),
            "/api/v1/conjuntos/pata_colgando"
        );
        let id = "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08";
        assert_eq!(
            para_el_registro(&format!("/api/v1/mallas/{id}"), clave),
            format!("/api/v1/mallas/{id}")
        );
        assert_eq!(metodo_para_el_registro(clave), "(other method)");
        assert_eq!(metodo_para_el_registro("GET"), "GET");
    }

    #[test]
    fn los_eventos_salen_con_su_forma_y_el_latido_llega_sin_cambios() {
        let (tx, rx) = std::sync::mpsc::channel();
        let hilo = std::thread::spawn(move || {
            let mut salida = Vec::new();
            emitir(&mut salida, &rx, Duration::from_millis(40), || false).unwrap();
            String::from_utf8(salida).unwrap()
        });
        std::thread::sleep(Duration::from_millis(130));
        tx.send(vec!["a.json".into(), "b c.step".into()]).unwrap();
        drop(tx);
        let texto = hilo.join().unwrap();
        assert!(texto.starts_with(": talos-ventana\n\n"), "{texto}");
        assert!(
            texto.matches("event: latido\ndata: {}\n\n").count() >= 2,
            "{texto}"
        );
        assert!(
            texto.ends_with("event: cambio\ndata: {\"rutas\":[\"a.json\",\"b c.step\"]}\n\n"),
            "{texto}"
        );
    }

    #[test]
    fn un_oyente_que_se_va_se_deja_de_atender_sin_esperar_al_latido() {
        let (fin_tx, fin_rx) = std::sync::mpsc::channel();
        // El hilo se queda colgado si `emitir` no mira `se_fue`: la prueba no lo espera.
        std::thread::spawn(move || {
            let (_tx, rx) = std::sync::mpsc::channel::<Vec<String>>();
            let mut miradas = 0;
            let mut salida = Vec::new();
            let r = emitir(&mut salida, &rx, Duration::from_secs(60), || {
                miradas += 1;
                miradas == 3
            });
            let _ = fin_tx.send((r.is_ok(), salida));
        });
        let (bien, salida) = fin_rx
            .recv_timeout(Duration::from_secs(5))
            .expect("el oyente que se fue sigue atendido");
        assert!(bien);
        assert_eq!(salida, b": talos-ventana\n\n");
    }

    /// Lee una cabecera que no acaba nunca, contando lo que se lee (a los 64 KiB da error, para no colgar la prueba).
    struct SinFin {
        leidos: usize,
    }

    impl Read for SinFin {
        fn read(&mut self, b: &mut [u8]) -> io::Result<usize> {
            if self.leidos > 64 * 1024 {
                return Err(io::Error::other("ya se han leído 64 KiB"));
            }
            let inicio = b"GET / HTTP/1.1\r\nX: ";
            for (i, x) in b.iter_mut().enumerate() {
                *x = inicio.get(self.leidos + i).copied().unwrap_or(b'a');
            }
            self.leidos += b.len();
            Ok(b.len())
        }
    }

    #[test]
    fn una_cabecera_que_no_acaba_se_deja_de_leer_pasados_16_kib() {
        let mut r = SinFin { leidos: 0 };
        assert!(matches!(leer_peticion(&mut r), Ok(None)));
        assert!(r.leidos <= CABECERA_MAX + 4096, "leyó {} bytes", r.leidos);
    }

    /// Escribe en memoria y cuenta las escrituras.
    #[derive(Default)]
    struct Recogida(Vec<u8>);

    impl Write for Recogida {
        fn write(&mut self, b: &[u8]) -> io::Result<usize> {
            self.0.extend_from_slice(b);
            Ok(b.len())
        }
        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }

    #[test]
    fn una_malla_sale_entera_solo_si_su_huella_es_la_pedida() {
        let bytes: Vec<u8> = (0..300_000u32).map(|i| (i % 251) as u8).collect();
        let id = crate::huellas::sha256_de(&mut bytes.as_slice()).unwrap();
        let mut w = Recogida::default();
        enviar_comprobando(&mut bytes.as_slice(), bytes.len() as u64, &id, &mut w).unwrap();
        assert_eq!(w.0, bytes);
        // Un byte cambiado: lo que sale es más corto que la malla y la respuesta queda cortada.
        let mut otra = bytes.clone();
        otra[299_000] ^= 1;
        let mut w = Recogida::default();
        assert!(enviar_comprobando(&mut otra.as_slice(), otra.len() as u64, &id, &mut w).is_err());
        assert!(w.0.len() < bytes.len(), "salió entera: {}", w.0.len());
        // Más corta de lo dicho: tampoco sale entera.
        let mut w = Recogida::default();
        let corta = &bytes[..200_000];
        assert!(enviar_comprobando(&mut &corta[..], bytes.len() as u64, &id, &mut w).is_err());
        assert!(w.0.len() < corta.len());
        // De un fichero que crece sin fin se manda solo lo dicho.
        let mut w = Recogida::default();
        let mut sin_fin = (&bytes[..]).chain(std::io::repeat(7));
        enviar_comprobando(&mut sin_fin, bytes.len() as u64, &id, &mut w).unwrap();
        assert_eq!(w.0, bytes);
    }
}
