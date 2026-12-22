//! `talos supervisar` (interno): espera turno, corre el trabajador con su tope y escribe el recibo.
//!
//! Vive mientras vive el trabajo y tiene el cerrojo de cierre todo ese tiempo: si muere, el sistema suelta el
//! cerrojo y el siguiente `estado` cierra el trabajo como `caida`.

use std::ffi::OsString;
use std::fs::{File, OpenOptions};
use std::io::{self, Read, Seek, SeekFrom, Write};
use std::os::fd::{AsRawFd, FromRawFd};
use std::os::unix::ffi::OsStrExt;
use std::os::unix::fs::{FileExt, MetadataExt};
use std::os::unix::process::{CommandExt, ExitStatusExt};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, ExitStatus, Stdio};
use std::time::{Duration, Instant};

use talos_contrato::{Progreso, Trabajo};

use crate::disco::{
    abrir_para_cerrojo, abrir_regular, anadir_linea, es_sin_espacio, escribir_atomico, hay_sitio,
    intentar_cerrojo, poner_cloexec,
};
use crate::ejecutores::Ejecutor;
use crate::grupo::{arranque_de, avisar_grupo, matar_grupo, Grupo};
use crate::recibos::CodigoNucleo;
use crate::reloj::RelojSistema;
use crate::rutas::{Rutas, RutasTrabajo};
use crate::trabajo::{CierrePendiente, EstadoInterno, Fase};
use crate::{
    escribir_cierre_reservado, leer_estado, leer_trabajo, recibo_publicado, reservar_cierre, Nucleo,
};

const PASO: Duration = Duration::from_millis(50);
const CADA_LATIDO: Duration = Duration::from_secs(1);
const LINEA_PROGRESO_MAX: usize = 64 * 1024;
/// Cada cuánto se reintenta escribir con el disco lleno.
const ESPERA_SITIO: Duration = Duration::from_millis(200);
/// Sitio que tiene que haber para no achacar un fallo al disco lleno.
const SITIO_MINIMO: i64 = 64 * 1024;
/// Tras salir el trabajador, lo más que se copia del progreso; si queda más, se salta al final.
const PROGRESO_FINAL_MAX: u64 = 1 << 20;

/// Corre el supervisor de un trabajo. Devuelve el código de salida del proceso.
pub fn supervisar(n: &Nucleo, id: &str, fd_cierre: Option<i32>, sin_tope: bool) -> i32 {
    let rt = n.rutas.trabajo(id);
    let cierre = match tomar_cierre(&rt, fd_cierre) {
        Ok(Some(c)) => c,
        Ok(None) => {
            n.registrar(
                &rt,
                "aviso",
                "otro proceso tiene el cerrojo de cierre: este supervisor sobra y sale",
            );
            return 3;
        }
        Err(e) => {
            n.registrar(
                &rt,
                "error",
                &format!("supervisor sin cerrojo de cierre: {e}"),
            );
            return 3;
        }
    };
    let mut estado = match leer_estado(&rt) {
        Ok(e) => e,
        Err(e) => {
            n.registrar(
                &rt,
                "error",
                &format!("estado.json ilegible al arrancar el supervisor: {e}"),
            );
            return 3;
        }
    };
    if let Ok(Some(_)) = recibo_publicado(&rt, &estado) {
        return 0;
    }
    if let Err(e) = reservar_cierre(&rt) {
        n.registrar(
            &rt,
            "aviso",
            &format!("no se pudo reservar cierre.reserva: {e}"),
        );
    }
    let pid = std::process::id() as i32;
    estado.pid_supervisor = Some(pid);
    estado.arranque_supervisor = arranque_de(pid);
    estado.fase = Fase::EnCola;
    estado.sin_tope = sin_tope;
    estado.latido_ms = Some(n.reloj.ahora().unix_ms);
    estado.latido_monotono_ms = Some(n.reloj.monotono_ms());
    if let Err(e) = n.guardar_estado(&rt, &estado) {
        n.registrar(
            &rt,
            "error",
            &format!("no se pudo escribir estado.json: {e}"),
        );
    }
    let mut s = Supervisor {
        n,
        rt,
        estado,
        ultimo_latido: Instant::now(),
        _cierre: cierre,
        espacio: None,
        fin_espera_sitio: None,
    };
    s.correr();
    0
}

/// Adopta el cerrojo heredado de `lanzar` (mismo fichero, ya cogido) o, si no hay, intenta cogerlo.
fn tomar_cierre(rt: &RutasTrabajo, fd: Option<i32>) -> io::Result<Option<File>> {
    if let Some(fd) = fd {
        let disco = std::fs::metadata(&rt.cierre)?;
        // SAFETY: `fstat` solo escribe en `st`, que es nuestro; el descriptor puede no existir y entonces falla.
        let mut st: libc::stat = unsafe { std::mem::zeroed() };
        if unsafe { libc::fstat(fd, &mut st) } == 0
            && st.st_dev == disco.dev()
            && st.st_ino == disco.ino()
        {
            poner_cloexec(fd, true)?;
            // SAFETY: el descriptor está abierto, es el cerrojo de este trabajo y desde aquí es solo nuestro.
            let f = unsafe { File::from_raw_fd(fd) };
            return Ok(if intentar_cerrojo(&f)? { Some(f) } else { None });
        }
    }
    let f = abrir_para_cerrojo(&rt.cierre)?;
    Ok(if intentar_cerrojo(&f)? { Some(f) } else { None })
}

struct Supervisor<'a> {
    n: &'a Nucleo,
    rt: RutasTrabajo,
    estado: EstadoInterno,
    ultimo_latido: Instant,
    _cierre: File,
    /// `espacio.lock` cogido: mientras, el disco está lleno y quien pregunte ve `sin_espacio` (A2).
    espacio: Option<File>,
    /// Hasta cuándo se espera sitio para cerrar (se fija en el primer fallo por disco lleno).
    fin_espera_sitio: Option<Instant>,
}

enum Motivo {
    Cancelado,
    Tiempo,
}

impl Supervisor<'_> {
    fn registrar(&self, nivel: &str, mensaje: &str) {
        self.n.registrar(&self.rt, nivel, mensaje);
    }

    fn guardar(&mut self) {
        self.estado.latido_ms = Some(self.n.reloj.ahora().unix_ms);
        self.estado.latido_monotono_ms = Some(self.n.reloj.monotono_ms());
        self.ultimo_latido = Instant::now();
        match self.n.guardar_estado(&self.rt, &self.estado) {
            Ok(()) => self.quitar_sin_espacio(),
            Err(e) if es_sin_espacio(&e) => self.marcar_sin_espacio(),
            Err(e) => self.registrar("aviso", &format!("no se pudo escribir estado.json: {e}")),
        }
    }

    /// Coge `espacio.lock` (no necesita sitio): así `estado` dice `sin_espacio` y no toma el latido parado por un
    /// supervisor colgado.
    fn marcar_sin_espacio(&mut self) {
        if self.espacio.is_none() {
            if let Ok(f) = OpenOptions::new().read(true).open(&self.rt.espacio) {
                if let Ok(true) = intentar_cerrojo(&f) {
                    self.espacio = Some(f);
                }
            }
        }
    }

    fn quitar_sin_espacio(&mut self) {
        if self.espacio.take().is_some() {
            self.registrar("info", "vuelve a haber sitio en el disco");
        }
    }

    /// Repite `op` mientras falle por disco lleno, con `espacio.lock` cogido. Otros errores vuelven enseguida. La
    /// espera tiene tope (`espera_sitio_max`, contado desde el primer fallo y común a todo el cierre): al vencer
    /// devuelve el error de disco lleno y el supervisor sale; el siguiente `estado` publica lo anotado.
    fn con_espacio<T>(&mut self, mut op: impl FnMut(&mut Self) -> io::Result<T>) -> io::Result<T> {
        loop {
            match op(self) {
                Ok(v) => {
                    self.quitar_sin_espacio();
                    return Ok(v);
                }
                Err(e) if es_sin_espacio(&e) => {
                    self.marcar_sin_espacio();
                    let fin = *self
                        .fin_espera_sitio
                        .get_or_insert_with(|| Instant::now() + self.n.espera_sitio_max);
                    if Instant::now() >= fin {
                        return Err(e);
                    }
                    std::thread::sleep(ESPERA_SITIO.min(fin - Instant::now()));
                }
                Err(e) => return Err(e),
            }
        }
    }

    fn latir(&mut self) {
        if self.ultimo_latido.elapsed() >= CADA_LATIDO {
            self.guardar();
        }
    }

    fn cerrar_con(&mut self, trabajo: &Trabajo, codigo: CodigoNucleo, mensaje: String) {
        self.cerrar_pendiente(trabajo, CierrePendiente::nucleo(codigo, mensaje));
    }

    /// Anota cómo acabó y publica el recibo. Con el disco lleno no se rinde: espera a que haya sitio (A2).
    fn cerrar_pendiente(&mut self, trabajo: &Trabajo, cp: CierrePendiente) {
        // Primero en el hueco reservado, que no necesita sitio: si el disco está lleno y la espera vence (o alguien
        // mata al supervisor mientras espera), quien cierre después lo encuentra ahí.
        if let Err(e) = escribir_cierre_reservado(&self.rt, &cp) {
            self.registrar("aviso", &format!("no se pudo escribir cierre.reserva: {e}"));
        }
        self.estado.cierre_pendiente = Some(cp.clone());
        if let Err(e) = self.con_espacio(|s| s.n.guardar_estado(&s.rt, &s.estado)) {
            self.registrar("error", &format!("no se pudo anotar el cierre: {e}"));
        }
        let recibo = self
            .n
            .recibo_pendiente(&self.rt, &self.estado, trabajo, &cp);
        if let Err(e) = self.con_espacio(|s| s.n.cerrar(&s.rt, &mut s.estado, &recibo, None)) {
            self.registrar("error", &format!("no se pudo publicar el recibo: {e}"));
        }
    }

    fn correr(&mut self) {
        let trabajo = match leer_trabajo(&self.rt) {
            Ok(t) if t.id_trabajo == self.estado.id_trabajo => t,
            Ok(_) => {
                self.registrar("error", "peticion.json es de otro trabajo");
                return self.cerrar_sin_trabajo();
            }
            Err(e) => {
                self.registrar("error", &format!("peticion.json ilegible: {e}"));
                return self.cerrar_sin_trabajo();
            }
        };
        let Some(ejecutor) = self.estado.ejecutor.clone() else {
            let m = format!(
                "La orden «{}» no está en el fichero de ejecutores.",
                self.estado.orden
            );
            return self.cerrar_con(&trabajo, CodigoNucleo::OrdenDesconocida, m);
        };

        let grupo = if self.estado.sin_tope {
            None
        } else {
            match Grupo::preparar(ejecutor.memoria_max_mb) {
                Ok(g) => {
                    self.estado.grupo = Some(g.ambito.to_string_lossy().into_owned());
                    if let Err(e) =
                        escribir_atomico(&self.rt.ambito, g.ambito.as_os_str().as_bytes())
                    {
                        self.registrar("aviso", &format!("no se pudo escribir ambito: {e}"));
                    }
                    Some(g)
                }
                Err(e) if self.estado.permitir_sin_tope => {
                    self.registrar(
                        "aviso",
                        &format!("sin tope de memoria (permitir_sin_tope): {e}"),
                    );
                    self.estado.sin_tope = true;
                    None
                }
                Err(e) => {
                    self.registrar(
                        "error",
                        &format!("no se pudo poner el tope de memoria: {e}"),
                    );
                    let m = format!(
                        "No se pudo poner el tope de memoria de {} MiB en este equipo.",
                        ejecutor.memoria_max_mb
                    );
                    return self.cerrar_con(&trabajo, CodigoNucleo::TopeNoDisponible, m);
                }
            }
        };
        self.guardar();

        // Turno: N ficheros con cerrojo; el primero libre es nuestro hasta que salga el proceso.
        let (turno, cerrojo_turno) = loop {
            if self.rt.cancelar.exists() {
                return self.cerrar_con(
                    &trabajo,
                    CodigoNucleo::Cancelado,
                    "Se canceló antes de empezar.".into(),
                );
            }
            match self.buscar_turno() {
                Ok(Some(t)) => break t,
                Ok(None) => {}
                Err(e) => self.registrar("aviso", &format!("no se pudo mirar los turnos: {e}")),
            }
            self.latir();
            std::thread::sleep(PASO);
        };
        self.estado.turno = Some(turno);

        // La guardia tiene también el turno: si el supervisor muere, mata el grupo del trabajo y solo después
        // suelta el turno (M1).
        let guardia = grupo
            .as_ref()
            .and_then(|g| self.soltar_guardia(g, &cerrojo_turno));
        let inicio = Instant::now();
        self.estado.corriendo_monotono_ms = Some(self.n.reloj.monotono_ms());
        // D-041 (H4): con guardia, si muere el supervisor el trabajador recibe SIGTERM (no SIGKILL) y la guardia le da
        // la gracia antes de matar `trabajo/`. Sin guardia (sin tope, o no arrancó) no hay quien remate: SIGKILL.
        let muerte_del_padre = match guardia {
            Some(_) => libc::SIGTERM,
            None => libc::SIGKILL,
        };
        let (mut hijo, mut volcado) =
            match self.arrancar_trabajador(&ejecutor, grupo.as_ref(), muerte_del_padre) {
                Ok(h) => h,
                Err(e) => {
                    self.registrar(
                        "error",
                        &format!("no se pudo arrancar {:?}: {e}", ejecutor.argv),
                    );
                    let m = format!(
                        "No se pudo arrancar el trabajador de la orden «{}».",
                        self.estado.orden
                    );
                    return self.cerrar_con(&trabajo, CodigoNucleo::Caida, m);
                }
            };
        let pid = hijo.id() as i32;
        self.estado.pid_trabajador = Some(pid);
        self.estado.arranque_trabajador = arranque_de(pid);
        self.estado.fase = Fase::Corriendo;
        self.guardar();
        self.registrar(
            "info",
            &format!("trabajador {pid} arrancado en el turno {turno}"),
        );

        let mut relevo = Relevo::new(self.rt.salida_progreso(), self.rt.progreso.clone());
        let limite = Duration::from_secs(ejecutor.tiempo_max_s);
        let mut motivo: Option<Motivo> = None;
        // D-036: al parar (cancelar, tiempo), SIGTERM y una gracia; pasada, se mata lo que quede.
        let mut fin_gracia: Option<Instant> = None;
        let mut rematado = false;
        let mut ultima_copia = Instant::now();
        let salida = loop {
            match hijo.try_wait() {
                Ok(Some(st)) => {
                    // D-041 (H1): `cancelar` deja la marca ANTES de mandar SIGTERM. Si está al salir el trabajador, el
                    // núcleo lo paró: cierra `cancelado` aunque haya escrito un recibo en la gracia (se queda en
                    // `salida/`, sin publicar).
                    if motivo.is_none() && self.rt.cancelar.exists() {
                        motivo = Some(Motivo::Cancelado);
                        // El SIGTERM ya lo mandó `cancelar`: lo que quede del grupo tiene su gracia (abajo).
                        fin_gracia.get_or_insert_with(|| Instant::now() + self.n.gracia);
                    }
                    break Some(st);
                }
                Ok(None) => {}
                Err(e) => {
                    self.registrar("error", &format!("no se pudo esperar al trabajador: {e}"));
                    self.matar(pid, grupo.as_ref());
                    break esperar(&mut hijo);
                }
            }
            if ultima_copia.elapsed() >= PASO {
                relevo.copiar(self.n, &self.rt);
                ultima_copia = Instant::now();
            }
            self.latir();
            if motivo.is_none() && self.rt.cancelar.exists() {
                motivo = Some(Motivo::Cancelado);
            }
            if motivo.is_none() && inicio.elapsed() > limite {
                motivo = Some(Motivo::Tiempo);
            }
            if motivo.is_some() && fin_gracia.is_none() {
                self.avisar(pid, grupo.as_ref());
                fin_gracia = Some(Instant::now() + self.n.gracia);
            }
            if fin_gracia.is_some_and(|f| !rematado && Instant::now() >= f) {
                self.registrar(
                    "aviso",
                    &format!(
                        "el trabajador sigue vivo tras {} s de gracia: se le mata",
                        self.n.gracia.as_secs()
                    ),
                );
                self.matar(pid, grupo.as_ref());
                rematado = true;
            }
            // Espera como mucho un paso, pero despierta en cuanto el trabajador escribe por su salida.
            volcado.esperar(PASO);
        };
        // Salió el trabajador: lo que quede del grupo (nietos que recibieron SIGTERM) tiene lo que queda de gracia.
        if let (Some(f), Some(g), false) = (fin_gracia, &grupo, rematado) {
            while crate::grupo::poblado(&g.trabajo) && Instant::now() < f {
                volcado.esperar(PASO);
            }
        }
        let segundos = inicio.elapsed().as_secs_f64();
        relevo.terminar(self.n, &self.rt);
        // Lo que quede del trabajo (nietos) muere aquí: el trabajo acabó.
        let muertes_memoria = grupo.as_ref().map(|g| g.muertes_por_memoria()).unwrap_or(0);
        match &grupo {
            Some(g) => {
                if let Err(e) = g.vaciar(Duration::from_secs(5)) {
                    self.registrar("aviso", &e);
                }
            }
            None => self.matar(pid, None),
        }
        // Con el grupo vacío ya no queda nadie que escriba: lo que quede en la tubería, y el final guardado.
        volcado.terminar();
        if let Some((mut g, mut aviso)) = guardia {
            // Fin normal: la guardia sale sin tocar nada.
            let _ = aviso.write_all(b"1");
            drop(aviso);
            let fin = Instant::now() + Duration::from_secs(2);
            while matches!(g.try_wait(), Ok(None)) && Instant::now() < fin {
                std::thread::sleep(Duration::from_millis(5));
            }
        }
        // El trabajo ya no corre: el turno queda libre aunque publicar tenga que esperar sitio en el disco.
        drop(cerrojo_turno);
        self.registrar(
            "info",
            &format!("trabajador {pid} acabó: {}", describir(salida)),
        );

        let (codigo, mensaje) = match (motivo, salida) {
            (Some(Motivo::Tiempo), _) => (
                CodigoNucleo::TiempoAgotado,
                format!(
                    "El trabajo pasó de su tiempo máximo de {} s y se paró.",
                    ejecutor.tiempo_max_s
                ),
            ),
            (Some(Motivo::Cancelado), _) => (
                CodigoNucleo::Cancelado,
                "Se canceló mientras corría.".into(),
            ),
            (None, Some(st)) if self.rt.cancelar.exists() && !st.success() => (
                CodigoNucleo::Cancelado,
                "Se canceló mientras corría.".into(),
            ),
            _ if muertes_memoria > 0 => (
                CodigoNucleo::Memoria,
                format!(
                    "El trabajo pasó del tope de memoria de {} MiB y el sistema lo paró.",
                    ejecutor.memoria_max_mb
                ),
            ),
            (None, Some(st)) if st.signal().is_some() => (
                CodigoNucleo::Caida,
                format!(
                    "El trabajador murió por la señal {} sin recibo.",
                    st.signal().unwrap_or(0)
                ),
            ),
            (None, Some(st)) if !st.success() => (
                CodigoNucleo::Caida,
                format!(
                    "El trabajador salió con código {} sin recibo válido.",
                    st.code().unwrap_or(-1)
                ),
            ),
            (None, None) => (
                CodigoNucleo::Caida,
                "Se perdió la pista del trabajador.".into(),
            ),
            (None, Some(_)) => {
                let datos = self.estado.datos_cierre(&trabajo, &self.rt.dir);
                match self.n.recibo_del_trabajador(&self.rt, &datos, segundos) {
                    Ok(_) => {
                        return self
                            .cerrar_pendiente(&trabajo, CierrePendiente::trabajador(segundos))
                    }
                    Err(par) => par,
                }
            }
        };
        // Si falló con el disco lleno, el fallo no es del trabajo: se dice (y se puede reintentar).
        let (codigo, mensaje) =
            if matches!(codigo, CodigoNucleo::Caida | CodigoNucleo::ReciboInvalido)
                && !hay_sitio(&self.rt.dir, SITIO_MINIMO)
            {
                self.marcar_sin_espacio();
                (
                    CodigoNucleo::SinEspacio,
                    format!(
                    "El disco de la carpeta de estado se llenó mientras corría el trabajo ({}).",
                    mensaje.trim_end_matches('.')
                ),
                )
            } else {
                (codigo, mensaje)
            };
        self.cerrar_con(&trabajo, codigo, mensaje);
    }

    /// Sin `peticion.json` legible no hay entradas ni umbrales que poner: el recibo va con los suyos vacíos.
    fn cerrar_sin_trabajo(&mut self) {
        let vacio = Trabajo {
            formato: talos_contrato::FORMATO_TRABAJO.into(),
            id_trabajo: self.estado.id_trabajo.clone(),
            carpeta_base: self.estado.carpeta_base.clone(),
            orden: self.estado.orden.clone(),
            version_orden: self.estado.version_orden.clone(),
            entradas: vec![],
            umbrales: Default::default(),
            parametros: Default::default(),
        };
        let m = "La petición guardada del trabajo está dañada y no se puede leer.".to_string();
        self.cerrar_con(&vacio, CodigoNucleo::TrabajoDanado, m);
    }

    fn buscar_turno(&self) -> io::Result<Option<(u32, File)>> {
        std::fs::create_dir_all(self.n.rutas.turnos())?;
        for k in 0..self.estado.turnos {
            let f = abrir_para_cerrojo(&self.n.rutas.turno(k))?;
            if intentar_cerrojo(&f)? {
                return Ok(Some((k, f)));
            }
        }
        Ok(None)
    }

    /// `talos guardia`: hereda el turno y la lectura de una tubería cuyo otro extremo solo tiene el supervisor.
    /// Si lee «1», fin normal; si lee el final (el supervisor murió), mata `trabajo/` y espera a que se vacíe.
    fn soltar_guardia(&self, grupo: &Grupo, turno: &File) -> Option<(Child, File)> {
        let (lectura, escritura) = tubo().ok()?;
        let (fd_lectura, fd_turno) = (lectura.as_raw_fd(), turno.as_raw_fd());
        // D-037: del binario que corre (en el hijo, `/proc/self/exe` es el del supervisor), no de su ruta.
        let mut cmd = Command::new("/proc/self/exe");
        cmd.arg("guardia")
            .arg("--grupo")
            .arg(&grupo.trabajo)
            .arg("--fd-tubo")
            .arg(fd_lectura.to_string())
            .arg("--gracia-ms")
            .arg(self.n.gracia.as_millis().to_string())
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null());
        // SAFETY: entre fork y exec solo `fcntl`, segura tras fork.
        unsafe {
            cmd.pre_exec(move || {
                poner_cloexec(fd_lectura, false)?;
                poner_cloexec(fd_turno, false)
            });
        }
        match cmd.spawn() {
            Ok(h) => Some((h, escritura)),
            Err(e) => {
                self.registrar("aviso", &format!("no arrancó la guardia del turno: {e}"));
                None
            }
        }
    }

    /// Arranca el trabajador con su salida estándar y de errores por una tubería que vuelca [`Volcado`] en
    /// `registro.log` con tope (M5).
    fn arrancar_trabajador(
        &self,
        ejecutor: &Ejecutor,
        grupo: Option<&Grupo>,
        muerte_del_padre: i32,
    ) -> io::Result<(Child, Volcado)> {
        let argv = &ejecutor.argv;
        match std::fs::create_dir(&self.rt.tmp) {
            Err(e) if e.kind() != io::ErrorKind::AlreadyExists => return Err(e),
            _ => {}
        }
        let (lectura, escritura) = tubo()?;
        let volcado = Volcado::new(
            lectura,
            &self.rt,
            self.estado.registro_max_mb.saturating_mul(1 << 20),
        )?;
        let mut cmd = Command::new(&argv[0]);
        cmd.args(&argv[1..])
            .arg(&self.rt.peticion)
            .arg(&self.rt.salida)
            .current_dir(&self.rt.salida)
            .stdin(Stdio::null())
            .stdout(escritura.try_clone()?)
            .stderr(escritura)
            .process_group(0)
            // Entorno mínimo más la lista blanca de la orden (M6): ni tokens ni el bus de la sesión.
            .env_clear()
            .envs(std::env::vars_os().filter(|(k, _)| {
                let k = k.to_string_lossy();
                matches!(k.as_ref(), "PATH" | "HOME" | "LANG" | "TZ")
                    || k.starts_with("LC_")
                    || ejecutor.entorno.iter().any(|p| *p == k)
            }))
            // Sus temporales, en la carpeta del trabajo: se borran al cerrarlo (no llenan /tmp de quien lanza).
            .env("TMPDIR", &self.rt.tmp);
        let supervisor = std::process::id() as i32;
        // SAFETY: entre fork y exec solo `prctl` y `getppid`, seguras tras fork.
        unsafe {
            cmd.pre_exec(move || {
                // Si muere el supervisor, muere el trabajador (M1). Si ya había muerto, no arranca.
                if libc::prctl(libc::PR_SET_PDEATHSIG, muerte_del_padre) != 0 {
                    return Err(io::Error::last_os_error());
                }
                if libc::getppid() != supervisor {
                    return Err(io::Error::other("el supervisor ya no está"));
                }
                Ok(())
            });
        }
        if let Some(g) = grupo {
            let procs = g.procs_trabajo();
            // SAFETY: entre fork y exec solo `open`, `write` y `close`, seguras tras fork.
            unsafe {
                cmd.pre_exec(move || {
                    let fd = libc::open(procs.as_ptr(), libc::O_WRONLY | libc::O_CLOEXEC);
                    if fd < 0 {
                        return Err(io::Error::last_os_error());
                    }
                    let escrito = libc::write(fd, b"0".as_ptr().cast(), 1);
                    let error = io::Error::last_os_error();
                    libc::close(fd);
                    if escrito != 1 {
                        return Err(error);
                    }
                    Ok(())
                });
            }
        }
        // `cmd` se suelta al volver: así la tubería solo queda abierta para escribir en el trabajador.
        Ok((cmd.spawn()?, volcado))
    }

    /// D-036, primer tiempo: SIGTERM a todo lo del trabajo (con grupo de control, a cada proceso de `trabajo/`; sin él,
    /// al grupo de procesos del trabajador).
    fn avisar(&self, pid: i32, grupo: Option<&Grupo>) {
        match grupo {
            Some(g) => avisar_grupo(&g.trabajo),
            // SAFETY: `kill` no toca memoria.
            None => unsafe {
                libc::kill(-pid, libc::SIGTERM);
            },
        }
    }

    fn matar(&self, pid: i32, grupo: Option<&Grupo>) {
        match grupo {
            Some(g) => {
                if let Err(e) = matar_grupo(&g.trabajo) {
                    self.registrar(
                        "error",
                        &format!("no se pudo matar el grupo del trabajo: {e}"),
                    );
                }
            }
            // Sin grupo de control solo se llega al grupo de procesos: un nieto con `setsid` se escapa.
            // SAFETY: `kill` no toca memoria.
            None => unsafe {
                libc::kill(-pid, libc::SIGKILL);
            },
        }
    }
}

fn esperar(hijo: &mut Child) -> Option<ExitStatus> {
    hijo.wait().ok()
}

fn describir(st: Option<ExitStatus>) -> String {
    match st {
        Some(st) => match (st.code(), st.signal()) {
            (Some(c), _) => format!("código {c}"),
            (_, Some(s)) => format!("señal {s}"),
            _ => "sin código".into(),
        },
        None => "sin estado de salida".into(),
    }
}

/// Copia las líneas de progreso del trabajador a `progreso.jsonl` del trabajo, validadas y con la hora.
struct Relevo {
    origen: PathBuf,
    destino: PathBuf,
    leido: u64,
    pendiente: Vec<u8>,
    /// No es un fichero regular (FIFO, enlace…): no se vuelve a intentar.
    descartado: bool,
    /// Se cortó una línea larga o se saltó al final: lo que haya hasta el próximo salto de línea no vale.
    saltar_hasta_linea: bool,
}

impl Relevo {
    fn new(origen: PathBuf, destino: PathBuf) -> Relevo {
        Relevo {
            origen,
            destino,
            leido: 0,
            pendiente: Vec::new(),
            descartado: false,
            saltar_hasta_linea: false,
        }
    }

    fn copiar(&mut self, n: &Nucleo, rt: &RutasTrabajo) {
        if self.descartado {
            return;
        }
        let mut f = match abrir_regular(&self.origen, false) {
            Ok(f) => f,
            Err(e) if e.kind() == io::ErrorKind::NotFound => return,
            Err(e) => {
                n.registrar(
                    rt,
                    "aviso",
                    &format!("salida/progreso.jsonl no se lee: {e}"),
                );
                self.descartado = true;
                return;
            }
        };
        if f.seek(SeekFrom::Start(self.leido)).is_err() {
            return;
        }
        let mut nuevo = Vec::new();
        let Ok(leidos) = Read::by_ref(&mut f).take(1 << 20).read_to_end(&mut nuevo) else {
            return;
        };
        self.leido += leidos as u64;
        self.pendiente.extend_from_slice(&nuevo);
        while let Some(fin) = self.pendiente.iter().position(|b| *b == b'\n') {
            let linea: Vec<u8> = self.pendiente.drain(..=fin).collect();
            let linea = &linea[..linea.len() - 1];
            if linea.iter().all(u8::is_ascii_whitespace) {
                continue;
            }
            match serde_json::from_slice::<Progreso>(linea) {
                Ok(mut p) => {
                    p.t = Some(n.reloj.ahora().iso8601());
                    let texto =
                        serde_json::to_string(&p).expect("el progreso siempre se pasa a JSON");
                    if let Err(e) = anadir_linea(&self.destino, &texto) {
                        n.registrar(rt, "aviso", &format!("no se pudo copiar el progreso: {e}"));
                    }
                }
                Err(e) => n.registrar(rt, "aviso", &format!("línea de progreso ignorada: {e}")),
            }
        }
        if self.pendiente.len() > LINEA_PROGRESO_MAX {
            n.registrar(rt, "aviso", "línea de progreso de más de 64 KiB ignorada");
            self.pendiente.clear();
            self.saltar_hasta_linea = true;
        }
        if self.saltar_hasta_linea {
            match self.pendiente.iter().position(|b| *b == b'\n') {
                Some(fin) => {
                    self.pendiente.drain(..=fin);
                    self.saltar_hasta_linea = false;
                }
                None => self.pendiente.clear(),
            }
        }
    }

    /// Tras salir el trabajador: si queda mucho sin copiar se salta al final (se anota cuánto), para que la última
    /// línea llegue siempre sin copiar megas (B5). Una última línea sin salto final también vale.
    fn terminar(&mut self, n: &Nucleo, rt: &RutasTrabajo) {
        if let Ok(f) = abrir_regular(&self.origen, false) {
            let largo = f.metadata().map(|m| m.len()).unwrap_or(0);
            if largo.saturating_sub(self.leido) > PROGRESO_FINAL_MAX {
                let desde = largo - LINEA_PROGRESO_MAX as u64;
                n.registrar(
                    rt,
                    "aviso",
                    &format!(
                        "progreso: se saltan {} bytes para copiar solo el final",
                        desde - self.leido
                    ),
                );
                self.leido = desde;
                self.pendiente.clear();
                self.saltar_hasta_linea = true;
            }
        }
        for _ in 0..((PROGRESO_FINAL_MAX >> 20) + 2) {
            let antes = self.leido;
            self.copiar(n, rt);
            if self.leido == antes {
                break;
            }
        }
        if !self.pendiente.is_empty() && !self.saltar_hasta_linea {
            self.pendiente.push(b'\n');
            self.copiar(n, rt);
        }
    }
}

/// `talos guardia --grupo <ámbito>/trabajo --fd-tubo <n> [--gracia-ms <n>]` (interno, ver `soltar_guardia`).
pub fn guardia(grupo: &Path, fd_tubo: i32, gracia: Duration) -> i32 {
    let nombre_ok = grupo.file_name().is_some_and(|n| n == "trabajo")
        && grupo
            .parent()
            .and_then(|p| p.file_name())
            .and_then(|n| n.to_str())
            .is_some_and(|n| n.starts_with("talos-") && n.ends_with(".scope"));
    if !nombre_ok {
        return 3;
    }
    if poner_cloexec(fd_tubo, true).is_err() {
        return 3;
    }
    // SAFETY: el descriptor lo heredó de su supervisor y desde aquí es solo nuestro.
    let mut tubo = unsafe { File::from_raw_fd(fd_tubo) };
    let mut b = [0u8; 1];
    loop {
        match tubo.read(&mut b) {
            Ok(1) => return 0,
            Err(e) if e.kind() == io::ErrorKind::Interrupted => {}
            _ => break,
        }
    }
    // D-041 (H4): como todo cierre sin supervisor, en dos tiempos. La guardia sigue en `sup/`, fuera de lo que mata.
    let _ = crate::grupo::parar_grupo(
        grupo,
        Instant::now() + gracia.min(crate::GRACIA_MAX),
        Duration::from_secs(10),
    );
    0
}

/// Tubería de nombre propio con los dos extremos marcados «cerrar al hacer exec».
pub fn tubo() -> io::Result<(File, File)> {
    let mut fds = [0i32; 2];
    // SAFETY: `pipe2` escribe dos descriptores en `fds`, que es nuestro.
    if unsafe { libc::pipe2(fds.as_mut_ptr(), libc::O_CLOEXEC) } != 0 {
        return Err(io::Error::last_os_error());
    }
    // SAFETY: los dos descriptores acaban de abrirse y solo son nuestros.
    Ok(unsafe { (File::from_raw_fd(fds[0]), File::from_raw_fd(fds[1])) })
}

/// Vuelca la salida del trabajador (tubería) en `registro.log` con tope: la primera mitad del tope va directa;
/// el resto, a `registro.cola`, que se escribe en círculo con la otra mitad. Al acabar se añade al registro lo que
/// quedó en la cola, en orden, con cuántos bytes se cortaron. La memoria del supervisor no crece con la salida.
struct Volcado {
    tubo: Option<File>,
    registro: Option<File>,
    ruta_cola: PathBuf,
    cola: Option<File>,
    cabeza_max: u64,
    cola_max: u64,
    en_cabeza: u64,
    en_cola: u64,
    tope: u64,
    bloque: Vec<u8>,
}

impl Volcado {
    fn new(tubo: File, rt: &RutasTrabajo, tope: u64) -> io::Result<Volcado> {
        // SAFETY: `fcntl` con F_GETFL/F_SETFL sobre un descriptor nuestro.
        unsafe {
            let banderas = libc::fcntl(tubo.as_raw_fd(), libc::F_GETFL);
            libc::fcntl(tubo.as_raw_fd(), libc::F_SETFL, banderas | libc::O_NONBLOCK);
        }
        let registro = OpenOptions::new()
            .create(true)
            .append(true)
            .open(&rt.registro)?;
        let cabeza_max = tope / 2;
        Ok(Volcado {
            tubo: Some(tubo),
            registro: Some(registro),
            ruta_cola: rt.dir.join("registro.cola"),
            cola: None,
            cabeza_max,
            cola_max: (tope - cabeza_max).max(1),
            en_cabeza: 0,
            en_cola: 0,
            tope,
            bloque: vec![0u8; 1 << 16],
        })
    }

    /// Espera como mucho `paso` a que haya algo que leer y vacía la tubería.
    fn esperar(&mut self, paso: Duration) {
        let Some(t) = &self.tubo else {
            std::thread::sleep(paso);
            return;
        };
        let mut pfd = libc::pollfd {
            fd: t.as_raw_fd(),
            events: libc::POLLIN,
            revents: 0,
        };
        // SAFETY: `poll` sobre un `pollfd` nuestro.
        unsafe { libc::poll(&mut pfd, 1, paso.as_millis() as i32) };
        self.vaciar();
    }

    /// Lee lo que haya sin bloquear (como mucho 8 MiB por vuelta). Con EOF suelta la tubería.
    fn vaciar(&mut self) {
        for _ in 0..128 {
            let Some(t) = self.tubo.as_mut() else { return };
            match t.read(&mut self.bloque) {
                Ok(0) => {
                    self.tubo = None;
                    return;
                }
                Ok(k) => {
                    let trozo = std::mem::take(&mut self.bloque);
                    self.guardar(&trozo[..k]);
                    self.bloque = trozo;
                }
                Err(e) if e.kind() == io::ErrorKind::Interrupted => {}
                Err(_) => return,
            }
        }
    }

    fn guardar(&mut self, mut trozo: &[u8]) {
        if self.en_cabeza < self.cabeza_max {
            let k = trozo.len().min((self.cabeza_max - self.en_cabeza) as usize);
            if let Some(r) = self.registro.as_mut() {
                let _ = r.write_all(&trozo[..k]);
            }
            self.en_cabeza += k as u64;
            trozo = &trozo[k..];
        }
        if trozo.is_empty() {
            return;
        }
        if self.cola.is_none() {
            self.cola = OpenOptions::new()
                .read(true)
                .write(true)
                .create(true)
                .truncate(true)
                .open(&self.ruta_cola)
                .ok();
        }
        let Some(c) = &self.cola else { return };
        while !trozo.is_empty() {
            let pos = self.en_cola % self.cola_max;
            let k = trozo.len().min((self.cola_max - pos) as usize);
            let _ = c.write_all_at(&trozo[..k], pos);
            self.en_cola += k as u64;
            trozo = &trozo[k..];
        }
    }

    /// Vacía la tubería hasta el final y añade al registro la cola en orden, con cuántos bytes se cortaron.
    fn terminar(&mut self) {
        while self.tubo.is_some() {
            let antes = (self.en_cabeza, self.en_cola);
            self.vaciar();
            if (self.en_cabeza, self.en_cola) == antes {
                break;
            }
        }
        self.tubo = None;
        let (Some(c), Some(r)) = (self.cola.take(), self.registro.as_mut()) else {
            return;
        };
        let guardado = self.en_cola.min(self.cola_max);
        let cortados = self.en_cola - guardado;
        if cortados > 0 {
            let _ = writeln!(
                r,
                "\n[talos] se cortaron {cortados} bytes de la salida del trabajador (tope registro_max_mb = {} MiB); \
                 sigue el final:",
                self.tope >> 20
            );
        }
        let inicio = if self.en_cola > self.cola_max {
            self.en_cola % self.cola_max
        } else {
            0
        };
        let mut hecho = 0u64;
        while hecho < guardado {
            let pos = (inicio + hecho) % self.cola_max;
            let k = (guardado - hecho)
                .min(self.cola_max - pos)
                .min(self.bloque.len() as u64) as usize;
            match c.read_at(&mut self.bloque[..k], pos) {
                Ok(0) | Err(_) => break,
                Ok(leidos) => {
                    let _ = r.write_all(&self.bloque[..leidos]);
                    hecho += leidos as u64;
                }
            }
        }
        drop(c);
        let _ = std::fs::remove_file(&self.ruta_cola);
    }
}

/// Las órdenes internas que sabe todo binario que suelta supervisores (`talos` y `talos-mcp`): `supervisar` y
/// `guardia`. `Some(código de salida)` si `args` es una de ellas.
pub fn orden_interna(args: &[OsString]) -> Option<i32> {
    match args.first().and_then(|a| a.to_str()) {
        Some("supervisar") => Some(orden_supervisar(&args[1..])),
        Some("guardia") => Some(orden_guardia(&args[1..])),
        _ => None,
    }
}

/// `talos guardia --grupo <ámbito>/trabajo --fd-tubo <n> [--gracia-ms <n>]`: la suelta el supervisor, no una persona.
fn orden_guardia(args: &[OsString]) -> i32 {
    let (Some("--grupo"), Some(grupo), Some("--fd-tubo"), Some(fd)) = (
        args.first().and_then(|a| a.to_str()),
        args.get(1),
        args.get(2).and_then(|a| a.to_str()),
        args.get(3)
            .and_then(|a| a.to_str())
            .and_then(|a| a.parse::<i32>().ok()),
    ) else {
        return 3;
    };
    // `--gracia-ms <n>` (D-041); sin ella, la de serie.
    let gracia = match (args.get(4).and_then(|a| a.to_str()), args.get(5)) {
        (None, _) => crate::GRACIA_POR_DEFECTO,
        (Some("--gracia-ms"), Some(ms)) => match ms.to_str().and_then(|m| m.parse::<u64>().ok()) {
            Some(ms) => Duration::from_millis(ms),
            None => return 3,
        },
        _ => return 3,
    };
    guardia(Path::new(grupo), fd, gracia)
}

/// `talos supervisar --estado <dir> --fd-cierre <n> [--fd-imagen <n>] [--sin-tope] [--fusermount <ruta>] <id>`: lo
/// lanza `lanzar` (desde `talos` o `talos-mcp`), no una persona. `--fd-imagen` es el descriptor del binario desde el
/// que se lanzó (D-037): se cierra enseguida para que no lo hereden la guardia ni el trabajador. `--fusermount`, la ruta
/// que resolvió el servidor al arrancar (D-036).
fn orden_supervisar(args: &[OsString]) -> i32 {
    let mut raiz: Option<PathBuf> = None;
    let mut fd: Option<i32> = None;
    let mut imagen: Option<i32> = None;
    let mut sin_tope = false;
    let mut fusermount: Option<PathBuf> = None;
    let mut id: Option<String> = None;
    let mut resto = args.iter();
    while let Some(a) = resto.next() {
        match a.to_str() {
            Some("--estado") => raiz = resto.next().map(PathBuf::from),
            Some("--fd-cierre") => {
                fd = resto
                    .next()
                    .and_then(|v| v.to_str())
                    .and_then(|v| v.parse().ok())
            }
            Some("--fd-imagen") => {
                imagen = resto
                    .next()
                    .and_then(|v| v.to_str())
                    .and_then(|v| v.parse().ok())
            }
            Some("--sin-tope") => sin_tope = true,
            Some("--fusermount") => fusermount = resto.next().map(PathBuf::from),
            Some(otro) if id.is_none() => id = Some(otro.to_string()),
            _ => return 3,
        }
    }
    if let Some(n) = imagen.filter(|n| *n > 2 && Some(*n) != fd) {
        // SAFETY: `close` de un descriptor heredado que no usa nadie más en este proceso.
        unsafe { libc::close(n) };
    }
    let (Some(raiz), Some(id)) = (raiz, id) else {
        return 3;
    };
    if !talos_contrato::es_id_valido(&id) {
        return 3;
    }
    let mut n = Nucleo::new(Rutas::new(raiz), Box::new(RelojSistema));
    if let Some(s) = std::env::var("TALOS_LATIDO_MAX_S")
        .ok()
        .and_then(|s| s.parse::<u64>().ok())
    {
        n.latido_max = Duration::from_secs(s.max(1));
    }
    if let Some(s) = std::env::var("TALOS_ESPERA_SITIO_MAX_S")
        .ok()
        .and_then(|s| s.parse::<u64>().ok())
    {
        n.espera_sitio_max = Duration::from_secs(s);
    }
    n.gracia = crate::gracia_del_entorno();
    n.fusermount = fusermount;
    supervisar(&n, &id, fd, sin_tope)
}
