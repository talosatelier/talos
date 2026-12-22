//! Cara B: el trabajo vive en un proceso aparte y su estado en el disco.
//!
//! `lanzar` escribe `trabajos/<id>/estado.json` en `en_cola` y arranca
//! `tarea-larga soltar …`, que arranca `tarea-larga trabajar …` en sesión
//! propia y sale al momento. El servidor recoge a `soltar`, así que el trabajo
//! queda huérfano (lo adopta init) y no es hijo del servidor: sobrevive a que
//! lo maten y nadie deja un zombi.

use std::fs::{self, File, OpenOptions};
use std::io::{self, Read, Write};
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Command, ExitCode, Stdio};
use std::time::{Duration, Instant};

use serde::{Deserialize, Serialize};
use serde_json::{Value, json};

use crate::registro::hora;

/// Tope de `estado(esperar_s)`: más de esto se recorta.
pub const ESPERA_MAXIMA_S: u64 = 30;
/// Tope de `segundos`, para que una cifra absurda no desborde los relojes.
pub const SEGUNDOS_MAXIMOS: u64 = 86_400;

pub const EN_COLA: &str = "en_cola";
pub const TRABAJANDO: &str = "trabajando";
pub const HECHO: &str = "hecho";
pub const FALLO: &str = "fallo";

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct EstadoTrabajo {
    pub id: String,
    pub estado: String,
    pub paso: u64,
    pub pasos: u64,
    pub inicio: Option<String>,
    pub actualizado: String,
    pub fin: Option<String>,
    pub pid: Option<u32>,
    pub resultado: Option<Value>,
}

impl EstadoTrabajo {
    pub fn terminado(&self) -> bool {
        self.estado == HECHO || self.estado == FALLO
    }
}

/// Segundos que `estado` espera de verdad para una espera pedida.
pub fn espera_aplicada(pedida_s: u64) -> u64 {
    pedida_s.min(ESPERA_MAXIMA_S)
}

/// Segundo, contado desde el inicio, en que acaba cada paso. El último puede ser más corto.
pub fn fin_de_cada_paso(segundos: u64, paso_s: u64) -> Vec<u64> {
    let pasos = segundos.div_ceil(paso_s);
    (1..=pasos).map(|k| (k * paso_s).min(segundos)).collect()
}

/// `Err` con el detalle si la duración pedida no vale.
pub fn validar_duracion(segundos: u64, paso_s: u64) -> Result<(), String> {
    if segundos == 0 || segundos > SEGUNDOS_MAXIMOS {
        return Err(format!("segundos debe estar entre 1 y {SEGUNDOS_MAXIMOS}; llegó {segundos}"));
    }
    if paso_s == 0 {
        return Err("paso_s debe ser al menos 1".into());
    }
    Ok(())
}

/// 16 cifras hexadecimales en minúscula, que es la única forma que acepta `estado`.
pub fn id_valido(id: &str) -> bool {
    id.len() == 16 && id.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

pub fn id_nuevo() -> io::Result<String> {
    let mut bytes = [0u8; 8];
    File::open("/dev/urandom")?.read_exact(&mut bytes)?;
    Ok(bytes.iter().map(|b| format!("{b:02x}")).collect())
}

pub fn carpeta_del_trabajo(estado: &Path, id: &str) -> PathBuf {
    estado.join("trabajos").join(id)
}

fn ruta_estado(estado: &Path, id: &str) -> PathBuf {
    carpeta_del_trabajo(estado, id).join("estado.json")
}

/// Escribe `estado.json` con fichero temporal + cambio de nombre: o está entero o no cambia.
pub fn escribir_estado(estado: &Path, e: &EstadoTrabajo) -> io::Result<()> {
    let destino = ruta_estado(estado, &e.id);
    let temporal = destino.with_file_name(format!(".estado.json.{}.tmp", std::process::id()));
    let mut fichero = File::create(&temporal)?;
    fichero.write_all(serde_json::to_string(e)?.as_bytes())?;
    fichero.sync_all()?;
    drop(fichero);
    fs::rename(&temporal, &destino)
}

/// `Ok(None)` si el trabajo no existe (o el identificador no tiene la forma de uno).
pub fn leer_estado(estado: &Path, id: &str) -> io::Result<Option<EstadoTrabajo>> {
    if !id_valido(id) {
        return Ok(None);
    }
    match fs::read(ruta_estado(estado, id)) {
        Ok(bytes) => Ok(Some(serde_json::from_slice(&bytes)?)),
        Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(None),
        Err(e) => Err(e),
    }
}

/// Lado del servidor de `lanzar`: deja el trabajo en cola y lo suelta. Bloquea unos milisegundos.
pub fn lanzar(estado: &Path, segundos: u64, paso_s: u64) -> io::Result<String> {
    let id = id_nuevo()?;
    let carpeta = carpeta_del_trabajo(estado, &id);
    fs::create_dir_all(&carpeta)?;
    let mut en_cola = EstadoTrabajo {
        id: id.clone(),
        estado: EN_COLA.into(),
        paso: 0,
        pasos: fin_de_cada_paso(segundos, paso_s).len() as u64,
        inicio: None,
        actualizado: hora(),
        fin: None,
        pid: None,
        resultado: None,
    };
    escribir_estado(estado, &en_cola)?;
    if let Err(e) = soltar_desde_el_servidor(estado, &carpeta, &id, segundos, paso_s) {
        en_cola.estado = FALLO.into();
        en_cola.actualizado = hora();
        en_cola.fin = Some(en_cola.actualizado.clone());
        en_cola.resultado = Some(json!({ "error": e.to_string() }));
        escribir_estado(estado, &en_cola)?;
        return Err(e);
    }
    Ok(id)
}

fn soltar_desde_el_servidor(estado: &Path, carpeta: &Path, id: &str, segundos: u64, paso_s: u64) -> io::Result<()> {
    let registro_del_trabajo = OpenOptions::new()
        .create(true)
        .append(true)
        .open(carpeta.join("registro.log"))?;
    let salida = Command::new(std::env::current_exe()?)
        .arg("soltar")
        .args(argumentos_del_trabajo(estado, id, segundos, paso_s))
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(registro_del_trabajo)
        .status()?;
    if !salida.success() {
        return Err(io::Error::other(format!("`soltar` salió con {salida}")));
    }
    Ok(())
}

fn argumentos_del_trabajo(estado: &Path, id: &str, segundos: u64, paso_s: u64) -> Vec<String> {
    vec![
        "--estado".into(),
        estado.display().to_string(),
        "--id".into(),
        id.into(),
        "--segundos".into(),
        segundos.to_string(),
        "--paso-s".into(),
        paso_s.to_string(),
    ]
}

struct ArgsTrabajo {
    estado: PathBuf,
    id: String,
    segundos: u64,
    paso_s: u64,
}

fn leer_args_trabajo(args: &[String]) -> Result<ArgsTrabajo, String> {
    let (mut estado, mut id, mut segundos, mut paso_s) = (None, None, None, None);
    let mut resto = args.iter();
    while let Some(clave) = resto.next() {
        let valor = resto.next().ok_or_else(|| format!("falta el valor de {clave}"))?;
        match clave.as_str() {
            "--estado" => estado = Some(PathBuf::from(valor)),
            "--id" => id = Some(valor.clone()),
            "--segundos" => segundos = Some(valor.parse().map_err(|e| format!("--segundos: {e}"))?),
            "--paso-s" => paso_s = Some(valor.parse().map_err(|e| format!("--paso-s: {e}"))?),
            otra => return Err(format!("argumento desconocido {otra}")),
        }
    }
    let args = ArgsTrabajo {
        estado: estado.ok_or("falta --estado")?,
        id: id.ok_or("falta --id")?,
        segundos: segundos.ok_or("falta --segundos")?,
        paso_s: paso_s.ok_or("falta --paso-s")?,
    };
    if !id_valido(&args.id) {
        return Err(format!("--id {} no tiene la forma de un identificador", args.id));
    }
    validar_duracion(args.segundos, args.paso_s)?;
    Ok(args)
}

/// Suborden `soltar`: arranca `trabajar` en sesión propia y sale sin esperarlo.
pub fn soltar(args: &[String]) -> ExitCode {
    let a = match leer_args_trabajo(args) {
        Ok(a) => a,
        Err(e) => {
            eprintln!("tarea-larga soltar: {e}");
            return ExitCode::from(2);
        }
    };
    let ejecutable = match std::env::current_exe() {
        Ok(ruta) => ruta,
        Err(e) => {
            eprintln!("tarea-larga soltar: no se encuentra el propio ejecutable: {e}");
            return ExitCode::FAILURE;
        }
    };
    let mut orden = Command::new(ejecutable);
    orden
        .arg("trabajar")
        .args(argumentos_del_trabajo(&a.estado, &a.id, a.segundos, a.paso_s))
        .stdin(Stdio::null())
        .stdout(Stdio::null());
    // SAFETY: el cierre corre en el hijo entre fork y exec, donde solo se puede
    // llamar a funciones async-signal-safe. Solo llama a setsid(2), que lo es,
    // y a `last_os_error`, que lee errno sin reservar memoria ni tomar cerrojos.
    unsafe {
        orden.pre_exec(|| {
            if libc::setsid() == -1 {
                return Err(io::Error::last_os_error());
            }
            Ok(())
        });
    }
    match orden.spawn() {
        Ok(hijo) => {
            eprintln!("{} soltar: trabajo {} en el pid {}", hora(), a.id, hijo.id());
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("{} soltar: no se pudo arrancar el trabajo {}: {e}", hora(), a.id);
            ExitCode::FAILURE
        }
    }
}

/// Suborden `trabajar`: el trabajo falso. Escribe `estado.json` en cada paso.
pub fn trabajar(args: &[String]) -> ExitCode {
    let a = match leer_args_trabajo(args) {
        Ok(a) => a,
        Err(e) => {
            eprintln!("tarea-larga trabajar: {e}");
            return ExitCode::from(2);
        }
    };
    let pid = std::process::id();
    let plan = fin_de_cada_paso(a.segundos, a.paso_s);
    let pasos = plan.len() as u64;
    let inicio = hora();
    let arranque = Instant::now();
    let mut e = EstadoTrabajo {
        id: a.id.clone(),
        estado: TRABAJANDO.into(),
        paso: 0,
        pasos,
        inicio: Some(inicio.clone()),
        actualizado: inicio.clone(),
        fin: None,
        pid: Some(pid),
        resultado: None,
    };
    eprintln!("{inicio} trabajar: empieza {} ({} s, {pasos} pasos)", a.id, a.segundos);
    if let Err(err) = escribir_estado(&a.estado, &e) {
        eprintln!("{} trabajar: no se pudo escribir el estado: {err}", hora());
        return ExitCode::FAILURE;
    }
    for (i, fin_del_paso) in plan.iter().enumerate() {
        let objetivo = arranque + Duration::from_secs(*fin_del_paso);
        std::thread::sleep(objetivo.saturating_duration_since(Instant::now()));
        e.paso = i as u64 + 1;
        e.actualizado = hora();
        if (i + 1) as u64 == pasos {
            e.estado = HECHO.into();
            e.fin = Some(e.actualizado.clone());
            e.resultado = Some(json!({
                "cara": "B",
                "modo": "proceso_aparte",
                "segundos": a.segundos,
                "pasos": pasos,
                "inicio": inicio,
                "fin": e.actualizado,
                "pid": pid,
            }));
        }
        if let Err(err) = escribir_estado(&a.estado, &e) {
            eprintln!("{} trabajar: no se pudo escribir el paso {}: {err}", hora(), e.paso);
            return ExitCode::FAILURE;
        }
    }
    eprintln!("{} trabajar: acaba {}", hora(), a.id);
    ExitCode::SUCCESS
}

#[cfg(test)]
mod pruebas {
    use super::*;

    #[test]
    fn la_espera_de_estado_se_recorta_a_30_segundos() {
        assert_eq!(espera_aplicada(0), 0);
        assert_eq!(espera_aplicada(29), 29);
        assert_eq!(espera_aplicada(30), 30);
        assert_eq!(espera_aplicada(31), 30);
        assert_eq!(espera_aplicada(u64::MAX), 30);
    }

    #[test]
    fn los_pasos_acaban_en_la_duracion_y_el_ultimo_puede_ser_corto() {
        assert_eq!(fin_de_cada_paso(3, 1), vec![1, 2, 3]);
        assert_eq!(fin_de_cada_paso(300, 5).len(), 60);
        assert_eq!(fin_de_cada_paso(5, 2), vec![2, 4, 5]);
        assert_eq!(fin_de_cada_paso(2, 5), vec![2]);
    }

    #[test]
    fn duraciones_sin_sentido_se_rechazan() {
        assert!(validar_duracion(0, 1).is_err());
        assert!(validar_duracion(1, 0).is_err());
        assert!(validar_duracion(SEGUNDOS_MAXIMOS + 1, 1).is_err());
        assert!(validar_duracion(SEGUNDOS_MAXIMOS, 1).is_ok());
    }

    #[test]
    fn solo_valen_identificadores_de_16_hex_en_minuscula() {
        assert!(id_valido("0123456789abcdef"));
        assert!(!id_valido("0123456789ABCDEF"));
        assert!(!id_valido("0123456789abcde"));
        assert!(!id_valido("../../etc/passwd"));
        assert!(!id_valido(""));
        assert!(!id_valido("0123456789abcdeñ"));
        let nuevo = id_nuevo().unwrap();
        assert!(id_valido(&nuevo), "{nuevo}");
        assert_ne!(nuevo, id_nuevo().unwrap());
    }

    #[test]
    fn el_estado_escrito_se_lee_igual_y_un_id_ajeno_no_existe() {
        let carpeta = std::env::temp_dir().join(format!("talos-tarea-larga-unidad-{}", std::process::id()));
        let id = id_nuevo().unwrap();
        fs::create_dir_all(carpeta_del_trabajo(&carpeta, &id)).unwrap();
        let e = EstadoTrabajo {
            id: id.clone(),
            estado: TRABAJANDO.into(),
            paso: 1,
            pasos: 3,
            inicio: Some(hora()),
            actualizado: hora(),
            fin: None,
            pid: Some(1),
            resultado: None,
        };
        escribir_estado(&carpeta, &e).unwrap();
        let leido = leer_estado(&carpeta, &id);
        let ajeno = leer_estado(&carpeta, "0000000000000000");
        let con_ruta = leer_estado(&carpeta, "../estado");
        fs::remove_dir_all(&carpeta).unwrap();
        assert_eq!(leido.unwrap(), Some(e));
        assert_eq!(ajeno.unwrap(), None);
        assert_eq!(con_ruta.unwrap(), None);
    }
}
