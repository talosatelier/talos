//! El estado de un trabajo en disco (`status.json`) y lo que se devuelve por la salida estándar.

use std::path::Path;
use std::sync::OnceLock;

use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

use talos_contrato::{Progreso, Recibo, Trabajo};

use crate::ejecutores::Ejecutor;
use crate::recibos::DatosCierre;

/// Sube con cualquier cambio de los campos de [`EstadoInterno`] (D-031): un binario no toca un estado de otro formato.
pub const FORMATO_ESTADO_INTERNO: &str = "talos-internal-status/2";
/// Lo que tienen delante todos los formatos de `status.json`, de esta versión y de las demás.
pub const FAMILIA_ESTADO_INTERNO: &str = "talos-internal-status/";
/// Los campos de [`EstadoInterno`] en este formato (una prueba lo compara con lo que se escribe). Uno más en un
/// `status.json` de este formato = lo escribió otra versión (D-031).
pub const CAMPOS_ESTADO_INTERNO: [&str; 25] = [
    "format",
    "job_id",
    "base_folder",
    "command",
    "command_version",
    "phase",
    "submitted_ms",
    "submitted_at",
    "submitted_monotonic_ms",
    "running_monotonic_ms",
    "heartbeat_ms",
    "heartbeat_monotonic_ms",
    "supervisor_pid",
    "supervisor_start",
    "group",
    "without_limit",
    "worker_pid",
    "worker_start",
    "slot",
    "slots",
    "allow_without_limit",
    "max_log_mb",
    "executor",
    "receipt_sha256",
    "pending_close",
];
pub const FORMATO_ESTADO: &str = "talos-status/1";

/// Un `status.json` de este formato con todos los opcionales puestos (también dentro de `ejecutor` y
/// `cierre_pendiente`): con él se ve si uno leído trae un campo, a cualquier nivel, que este binario no conoce (D-031).
pub fn plantilla_estado_interno() -> Value {
    let e = EstadoInterno {
        formato: FORMATO_ESTADO_INTERNO.into(),
        id_trabajo: String::new(),
        carpeta_base: String::new(),
        orden: String::new(),
        version_orden: String::new(),
        fase: Fase::Lanzando,
        lanzado_ms: 0,
        lanzado: String::new(),
        lanzado_monotono_ms: Some(0),
        corriendo_monotono_ms: Some(0),
        latido_ms: Some(0),
        latido_monotono_ms: Some(0),
        pid_supervisor: Some(0),
        arranque_supervisor: Some(0),
        grupo: Some(String::new()),
        sin_tope: false,
        pid_trabajador: Some(0),
        arranque_trabajador: Some(0),
        turno: Some(0),
        turnos: 1,
        permitir_sin_tope: false,
        registro_max_mb: 1,
        ejecutor: Some(Ejecutor {
            version: String::new(),
            argv: vec![],
            memoria_max_mb: 1,
            tiempo_max_s: 1,
            entorno: vec![],
        }),
        recibo_sha256: Some(String::new()),
        cierre_pendiente: Some(CierrePendiente {
            codigo: Some(String::new()),
            mensaje: String::new(),
            segundos: 0.0,
        }),
    };
    serde_json::to_value(e).expect("the state always converts to JSON")
}

/// Las claves de `valor` que no están en `plantilla`, a cualquier nivel de objeto («ejecutor.campo_nuevo»).
pub fn campos_ajenos(valor: &Value, plantilla: &Value, donde: &str, ajenos: &mut Vec<String>) {
    let (Some(v), Some(p)) = (valor.as_object(), plantilla.as_object()) else {
        return;
    };
    for (clave, hijo) in v {
        let ruta = match donde.is_empty() {
            true => clave.clone(),
            false => format!("{donde}.{clave}"),
        };
        match p.get(clave) {
            None => ajenos.push(ruta),
            Some(de_plantilla) => campos_ajenos(hijo, de_plantilla, &ruta, ajenos),
        }
    }
}

/// Sin recibo todavía: el trabajo está en cola o corriendo (EX_TEMPFAIL: «vuelve a preguntar»).
pub const SALIDA_EN_CURSO: i32 = 75;
/// Error controlado sin trabajo: uso, petición o ejecutores ilegibles, id desconocido, disco.
pub const SALIDA_ERROR: i32 = 3;

/// Códigos de error sin trabajo (`estado: "error"`, salida 3). Lista cerrada, la misma que
/// `contracts/core/codes.json` (una prueba lo comprueba en los dos sentidos).
pub const CODIGOS_ERROR: [&str; 24] = [
    "incorrect_usage",
    "invalid_request",
    "unreadable_input",
    "input_not_allowed",
    "edited_receipt",
    "receipt_without_job",
    "receipt_not_checked",
    "receipt_too_large",
    "base_folder_not_allowed",
    "invalid_executors",
    "invalid_id",
    "unknown_job",
    "unreadable_state",
    "state_of_another_version",
    "unreadable_receipt",
    "invalid_state_folder",
    "no_space",
    "retry_not_allowed",
    "invalid_arguments",
    "old_project",
    "command_without_executor",
    "invalid_declarations",
    "too_many_commands",
    "internal_failure",
];

/// `contracts/core/codes.json`, metido en el binario al compilar: de aquí sale el `what_would_work` de cada
/// error y la lista de códigos de `explicar`.
pub const CODIGOS_JSON: &str = include_str!("../../../contracts/core/codes.json");

/// Los códigos de `codes.json` tal cual.
pub fn codigos_nucleo() -> &'static [Value] {
    static LISTA: OnceLock<Vec<Value>> = OnceLock::new();
    LISTA.get_or_init(|| {
        let v: Value = serde_json::from_str(CODIGOS_JSON).expect("codes.json is JSON");
        v["codes"]
            .as_array()
            .cloned()
            .expect("codes.json has `codes`")
    })
}

/// El `what_would_work` de un código de error, de `codes.json`.
pub fn que_si_funcionaria_error(codigo: &str) -> &'static str {
    codigos_nucleo()
        .iter()
        .find(|c| c["code"] == codigo && c["verdict"] == "error")
        .and_then(|c| c["what_would_work"].as_str())
        .unwrap_or("Read the message.")
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Fase {
    /// `lanzar` escribió el trabajo y está soltando el supervisor.
    #[serde(rename = "starting")]
    Lanzando,
    /// El supervisor espera turno.
    #[serde(rename = "queued")]
    EnCola,
    /// El trabajador corre.
    #[serde(rename = "running")]
    Corriendo,
    /// Hay `receipt.json`.
    #[serde(rename = "finished")]
    Acabado,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EstadoInterno {
    #[serde(rename = "format")]
    pub formato: String,
    #[serde(rename = "job_id")]
    pub id_trabajo: String,
    /// Carpeta absoluta desde la que se lanzó (la de quien lanza; el trabajador lee las copias de `inputs/`).
    /// Va en `context.base_folder` de los recibos.
    #[serde(rename = "base_folder")]
    pub carpeta_base: String,
    #[serde(rename = "command")]
    pub orden: String,
    #[serde(rename = "command_version")]
    pub version_orden: String,
    #[serde(rename = "phase")]
    pub fase: Fase,
    #[serde(rename = "submitted_ms")]
    pub lanzado_ms: i64,
    #[serde(rename = "submitted_at")]
    pub lanzado: String,
    /// `CLOCK_MONOTONIC` al lanzar y al arrancar el trabajador: de ellos salen `context.seconds_queued` y
    /// `contexto.segundos` del recibo.
    #[serde(default)]
    #[serde(rename = "submitted_monotonic_ms")]
    pub lanzado_monotono_ms: Option<i64>,
    #[serde(default)]
    #[serde(rename = "running_monotonic_ms")]
    pub corriendo_monotono_ms: Option<i64>,
    #[serde(rename = "heartbeat_ms")]
    pub latido_ms: Option<i64>,
    /// El mismo latido en `CLOCK_MONOTONIC`: es el que decide si el supervisor está colgado.
    #[serde(rename = "heartbeat_monotonic_ms")]
    pub latido_monotono_ms: Option<i64>,
    #[serde(rename = "supervisor_pid")]
    pub pid_supervisor: Option<i32>,
    #[serde(rename = "supervisor_start")]
    pub arranque_supervisor: Option<u64>,
    /// Ámbito de systemd del supervisor (`/sys/fs/cgroup/…/talos-….scope`), si hay tope.
    #[serde(rename = "group")]
    pub grupo: Option<String>,
    #[serde(rename = "without_limit")]
    pub sin_tope: bool,
    #[serde(rename = "worker_pid")]
    pub pid_trabajador: Option<i32>,
    #[serde(rename = "worker_start")]
    pub arranque_trabajador: Option<u64>,
    #[serde(rename = "slot")]
    pub turno: Option<u32>,
    #[serde(rename = "slots")]
    pub turnos: u32,
    #[serde(rename = "allow_without_limit")]
    pub permitir_sin_tope: bool,
    /// Tope de la salida del trabajador en `log.txt`, en MiB (del fichero de ejecutores).
    #[serde(default = "registro_max_por_defecto")]
    #[serde(rename = "max_log_mb")]
    pub registro_max_mb: u64,
    #[serde(rename = "executor")]
    pub ejecutor: Option<Ejecutor>,
    /// Huella del `receipt.json` que publicó el núcleo; se anota antes de enlazarlo. Solo vale ese (A1).
    #[serde(default)]
    #[serde(rename = "receipt_sha256")]
    pub recibo_sha256: Option<String>,
    /// Cómo acabó el trabajador, anotado antes de publicar: si publicar falla (disco lleno), quien cierre después
    /// monta el mismo recibo (A2).
    #[serde(default)]
    #[serde(rename = "pending_close")]
    pub cierre_pendiente: Option<CierrePendiente>,
}

fn registro_max_por_defecto() -> u64 {
    64
}

/// Qué recibo toca publicar. Sin `codigo`, el del trabajador (validado otra vez desde `output/receipt.json`).
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CierrePendiente {
    #[serde(rename = "code")]
    pub codigo: Option<String>,
    #[serde(rename = "message")]
    pub mensaje: String,
    #[serde(rename = "seconds")]
    pub segundos: f64,
}

impl CierrePendiente {
    pub fn nucleo(codigo: crate::recibos::CodigoNucleo, mensaje: String) -> CierrePendiente {
        CierrePendiente {
            codigo: Some(codigo.codigo().into()),
            mensaje,
            segundos: 0.0,
        }
    }

    pub fn trabajador(segundos: f64) -> CierrePendiente {
        CierrePendiente {
            codigo: None,
            mensaje: String::new(),
            segundos,
        }
    }
}

impl EstadoInterno {
    pub fn datos_cierre<'a>(&'a self, trabajo: &'a Trabajo, dir: &Path) -> DatosCierre<'a> {
        DatosCierre {
            id_trabajo: &self.id_trabajo,
            orden: &self.orden,
            version_orden: &self.version_orden,
            entradas: &trabajo.entradas,
            umbrales: &trabajo.umbrales,
            ejecutor: self.ejecutor.as_ref(),
            lanzado_ms: self.lanzado_ms,
            carpeta_base: &self.carpeta_base,
            ruta_detalle: dir.to_string_lossy().into_owned(),
        }
    }
}

/// Lo que imprime la orden: un recibo, el estado de un trabajo sin acabar o un error sin trabajo.
#[derive(Debug, Clone)]
pub enum Respuesta {
    Recibo(Box<Recibo>),
    Estado(Value),
    /// Lo que devuelve `explicar` (`talos-explanation/2`) y, por la terminal, `etapas` (`talos-stages/1`).
    Explicacion(Value),
    Error {
        codigo: &'static str,
        mensaje: String,
        id_trabajo: Option<String>,
    },
}

impl Respuesta {
    pub fn error(codigo: &'static str, mensaje: impl Into<String>) -> Respuesta {
        Respuesta::Error {
            codigo,
            mensaje: mensaje.into(),
            id_trabajo: None,
        }
    }

    pub fn codigo_salida(&self) -> i32 {
        match self {
            Respuesta::Recibo(r) => r.veredicto.codigo_salida(),
            Respuesta::Estado(_) => SALIDA_EN_CURSO,
            Respuesta::Explicacion(_) => 0,
            Respuesta::Error { .. } => SALIDA_ERROR,
        }
    }

    /// D-022: `lanzar` sale con 0 si aceptó el trabajo y aún no hay recibo; con recibo, con el de su veredicto.
    pub fn codigo_salida_lanzar(&self) -> i32 {
        match self {
            Respuesta::Estado(_) => 0,
            otra => otra.codigo_salida(),
        }
    }

    pub fn a_json(&self) -> Value {
        match self {
            Respuesta::Recibo(r) => {
                serde_json::to_value(r).expect("a receipt always converts to JSON")
            }
            Respuesta::Estado(v) | Respuesta::Explicacion(v) => v.clone(),
            Respuesta::Error {
                codigo,
                mensaje,
                id_trabajo,
            } => {
                debug_assert!(
                    CODIGOS_ERROR.contains(codigo),
                    "error code outside the closed list: {codigo}"
                );
                json!({
                "format": FORMATO_ESTADO,
                "status": "error",
                "job_id": id_trabajo,
                "code": codigo,
                "message": mensaje,
                "what_would_work": que_si_funcionaria_error(codigo),
                })
            }
        }
    }
}

pub fn estado_visible(
    e: &EstadoInterno,
    progreso: Option<Progreso>,
    cancelacion_pedida: bool,
    latido_iso: Option<String>,
    dir: &str,
) -> Value {
    let estado = match e.fase {
        Fase::Lanzando => "starting",
        Fase::EnCola => "queued",
        Fase::Corriendo | Fase::Acabado => "running",
    };
    json!({
        "format": FORMATO_ESTADO,
        "status": estado,
        "job_id": e.id_trabajo,
        "command": e.orden,
        "command_version": e.version_orden,
        "submitted_at": e.lanzado,
        "heartbeat_at": latido_iso,
        "slot": e.turno,
        "without_limit": e.sin_tope,
        "progress": progreso,
        "cancel_requested": cancelacion_pedida,
        "folder": dir,
    })
}

#[cfg(test)]
mod pruebas {
    use super::*;

    #[test]
    fn los_campos_del_estado_interno_son_los_que_se_escriben() {
        let e = EstadoInterno {
            formato: FORMATO_ESTADO_INTERNO.into(),
            id_trabajo: "a".repeat(64),
            carpeta_base: "/base".into(),
            orden: "operacion_falsa".into(),
            version_orden: "0.1.0".into(),
            fase: Fase::Lanzando,
            lanzado_ms: 0,
            lanzado: String::new(),
            lanzado_monotono_ms: None,
            corriendo_monotono_ms: None,
            latido_ms: None,
            latido_monotono_ms: None,
            pid_supervisor: None,
            arranque_supervisor: None,
            grupo: None,
            sin_tope: false,
            pid_trabajador: None,
            arranque_trabajador: None,
            turno: None,
            turnos: 1,
            permitir_sin_tope: false,
            registro_max_mb: 64,
            ejecutor: None,
            recibo_sha256: None,
            cierre_pendiente: None,
        };
        let v = serde_json::to_value(&e).unwrap();
        let mut escritos: Vec<&str> = v.as_object().unwrap().keys().map(String::as_str).collect();
        let mut lista = CAMPOS_ESTADO_INTERNO.to_vec();
        escritos.sort();
        lista.sort();
        assert_eq!(escritos, lista);
        assert!(FORMATO_ESTADO_INTERNO.starts_with(FAMILIA_ESTADO_INTERNO));
    }

    /// R5: la plantilla con la que se buscan campos desconocidos tiene puesto cada opcional, también los de dentro de
    /// `ejecutor` y `cierre_pendiente` (un campo nuevo que se quedara en `null` no se vería), y los mismos campos de
    /// primer nivel que el estado.
    #[test]
    fn la_plantilla_del_estado_tiene_todos_los_campos_a_todos_los_niveles() {
        fn sin_nulos(v: &Value, donde: &str) {
            match v {
                Value::Null => panic!("{donde} es null en la plantilla"),
                Value::Object(m) => m
                    .iter()
                    .for_each(|(k, h)| sin_nulos(h, &format!("{donde}.{k}"))),
                _ => {}
            }
        }
        let p = plantilla_estado_interno();
        sin_nulos(&p, "status");
        let mut claves: Vec<&str> = p.as_object().unwrap().keys().map(String::as_str).collect();
        let mut lista = CAMPOS_ESTADO_INTERNO.to_vec();
        claves.sort();
        lista.sort();
        assert_eq!(claves, lista);
        let mut ajenos = vec![];
        let mut con = p.clone();
        con["executor"]["new"] = serde_json::json!(1);
        con["pending_close"]["otro"] = serde_json::json!(1);
        con["arriba"] = serde_json::json!(1);
        campos_ajenos(&con, &p, "", &mut ajenos);
        ajenos.sort();
        assert_eq!(ajenos, ["arriba", "executor.new", "pending_close.otro"]);
    }
}
