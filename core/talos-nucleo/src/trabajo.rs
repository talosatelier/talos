//! El estado de un trabajo en disco (`estado.json`) y lo que se devuelve por la salida estándar.

use std::path::Path;
use std::sync::OnceLock;

use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

use talos_contrato::{Progreso, Recibo, Trabajo};

use crate::ejecutores::Ejecutor;
use crate::recibos::DatosCierre;

/// Sube con cualquier cambio de los campos de [`EstadoInterno`] (D-031): un binario no toca un estado de otro formato.
pub const FORMATO_ESTADO_INTERNO: &str = "talos-estado-interno/2";
/// Lo que tienen delante todos los formatos de `estado.json`, de esta versión y de las demás.
pub const FAMILIA_ESTADO_INTERNO: &str = "talos-estado-interno/";
/// Los campos de [`EstadoInterno`] en este formato (una prueba lo compara con lo que se escribe). Uno más en un
/// `estado.json` de este formato = lo escribió otra versión (D-031).
pub const CAMPOS_ESTADO_INTERNO: [&str; 25] = [
    "formato",
    "id_trabajo",
    "carpeta_base",
    "orden",
    "version_orden",
    "fase",
    "lanzado_ms",
    "lanzado",
    "lanzado_monotono_ms",
    "corriendo_monotono_ms",
    "latido_ms",
    "latido_monotono_ms",
    "pid_supervisor",
    "arranque_supervisor",
    "grupo",
    "sin_tope",
    "pid_trabajador",
    "arranque_trabajador",
    "turno",
    "turnos",
    "permitir_sin_tope",
    "registro_max_mb",
    "ejecutor",
    "recibo_sha256",
    "cierre_pendiente",
];
pub const FORMATO_ESTADO: &str = "talos-estado/1";

/// Un `estado.json` de este formato con todos los opcionales puestos (también dentro de `ejecutor` y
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
    serde_json::to_value(e).expect("el estado siempre se pasa a JSON")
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
/// `contracts/nucleo/codigos.json` (una prueba lo comprueba en los dos sentidos).
pub const CODIGOS_ERROR: [&str; 23] = [
    "uso_incorrecto",
    "peticion_invalida",
    "entrada_ilegible",
    "entrada_no_admitida",
    "recibo_retocado",
    "recibo_sin_trabajo",
    "recibo_sin_contrastar",
    "recibo_no_cabe",
    "carpeta_base_no_permitida",
    "ejecutores_invalidos",
    "id_invalido",
    "trabajo_desconocido",
    "estado_ilegible",
    "estado_de_otra_version",
    "recibo_ilegible",
    "carpeta_estado_invalida",
    "sin_espacio",
    "reintentar_no_permitido",
    "argumentos_invalidos",
    "orden_sin_ejecutor",
    "declaraciones_invalidas",
    "demasiadas_ordenes",
    "fallo_interno",
];

/// `contracts/nucleo/codigos.json`, metido en el binario al compilar: de aquí sale el `que_si_funcionaria` de cada
/// error y la lista de códigos de `explicar`.
pub const CODIGOS_JSON: &str = include_str!("../../../contracts/nucleo/codigos.json");

/// Los códigos de `codigos.json` tal cual.
pub fn codigos_nucleo() -> &'static [Value] {
    static LISTA: OnceLock<Vec<Value>> = OnceLock::new();
    LISTA.get_or_init(|| {
        let v: Value = serde_json::from_str(CODIGOS_JSON).expect("codigos.json es JSON");
        v["codigos"]
            .as_array()
            .cloned()
            .expect("codigos.json tiene «codigos»")
    })
}

/// El `que_si_funcionaria` de un código de error, de `codigos.json`.
pub fn que_si_funcionaria_error(codigo: &str) -> &'static str {
    codigos_nucleo()
        .iter()
        .find(|c| c["codigo"] == codigo && c["veredicto"] == "error")
        .and_then(|c| c["que_si_funcionaria"].as_str())
        .unwrap_or("Leer el mensaje.")
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Fase {
    /// `lanzar` escribió el trabajo y está soltando el supervisor.
    Lanzando,
    /// El supervisor espera turno.
    EnCola,
    /// El trabajador corre.
    Corriendo,
    /// Hay `recibo.json`.
    Acabado,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EstadoInterno {
    pub formato: String,
    pub id_trabajo: String,
    /// Carpeta absoluta desde la que se lanzó (la de quien lanza; el trabajador lee las copias de `entradas/`).
    /// Va en `contexto.carpeta_base` de los recibos.
    pub carpeta_base: String,
    pub orden: String,
    pub version_orden: String,
    pub fase: Fase,
    pub lanzado_ms: i64,
    pub lanzado: String,
    /// `CLOCK_MONOTONIC` al lanzar y al arrancar el trabajador: de ellos salen `contexto.segundos_en_cola` y
    /// `contexto.segundos` del recibo.
    #[serde(default)]
    pub lanzado_monotono_ms: Option<i64>,
    #[serde(default)]
    pub corriendo_monotono_ms: Option<i64>,
    pub latido_ms: Option<i64>,
    /// El mismo latido en `CLOCK_MONOTONIC`: es el que decide si el supervisor está colgado.
    pub latido_monotono_ms: Option<i64>,
    pub pid_supervisor: Option<i32>,
    pub arranque_supervisor: Option<u64>,
    /// Ámbito de systemd del supervisor (`/sys/fs/cgroup/…/talos-….scope`), si hay tope.
    pub grupo: Option<String>,
    pub sin_tope: bool,
    pub pid_trabajador: Option<i32>,
    pub arranque_trabajador: Option<u64>,
    pub turno: Option<u32>,
    pub turnos: u32,
    pub permitir_sin_tope: bool,
    /// Tope de la salida del trabajador en `registro.log`, en MiB (del fichero de ejecutores).
    #[serde(default = "registro_max_por_defecto")]
    pub registro_max_mb: u64,
    pub ejecutor: Option<Ejecutor>,
    /// Huella del `recibo.json` que publicó el núcleo; se anota antes de enlazarlo. Solo vale ese (A1).
    #[serde(default)]
    pub recibo_sha256: Option<String>,
    /// Cómo acabó el trabajador, anotado antes de publicar: si publicar falla (disco lleno), quien cierre después
    /// monta el mismo recibo (A2).
    #[serde(default)]
    pub cierre_pendiente: Option<CierrePendiente>,
}

fn registro_max_por_defecto() -> u64 {
    64
}

/// Qué recibo toca publicar. Sin `codigo`, el del trabajador (validado otra vez desde `salida/recibo.json`).
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CierrePendiente {
    pub codigo: Option<String>,
    pub mensaje: String,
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
    /// Lo que devuelve `explicar` (`talos-explicacion/2`) y, por la terminal, `etapas` (`talos-etapas/1`).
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
                serde_json::to_value(r).expect("un recibo siempre se pasa a JSON")
            }
            Respuesta::Estado(v) | Respuesta::Explicacion(v) => v.clone(),
            Respuesta::Error {
                codigo,
                mensaje,
                id_trabajo,
            } => {
                debug_assert!(
                    CODIGOS_ERROR.contains(codigo),
                    "código de error fuera de la lista cerrada: {codigo}"
                );
                json!({
                "formato": FORMATO_ESTADO,
                "estado": "error",
                "id_trabajo": id_trabajo,
                "codigo": codigo,
                "mensaje": mensaje,
                "que_si_funcionaria": que_si_funcionaria_error(codigo),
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
        Fase::Lanzando => "lanzando",
        Fase::EnCola => "en_cola",
        Fase::Corriendo | Fase::Acabado => "corriendo",
    };
    json!({
        "formato": FORMATO_ESTADO,
        "estado": estado,
        "id_trabajo": e.id_trabajo,
        "orden": e.orden,
        "version_orden": e.version_orden,
        "lanzado": e.lanzado,
        "latido": latido_iso,
        "turno": e.turno,
        "sin_tope": e.sin_tope,
        "progreso": progreso,
        "cancelacion_pedida": cancelacion_pedida,
        "carpeta": dir,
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
        sin_nulos(&p, "estado");
        let mut claves: Vec<&str> = p.as_object().unwrap().keys().map(String::as_str).collect();
        let mut lista = CAMPOS_ESTADO_INTERNO.to_vec();
        claves.sort();
        lista.sort();
        assert_eq!(claves, lista);
        let mut ajenos = vec![];
        let mut con = p.clone();
        con["ejecutor"]["nuevo"] = serde_json::json!(1);
        con["cierre_pendiente"]["otro"] = serde_json::json!(1);
        con["arriba"] = serde_json::json!(1);
        campos_ajenos(&con, &p, "", &mut ajenos);
        ajenos.sort();
        assert_eq!(
            ajenos,
            ["arriba", "cierre_pendiente.otro", "ejecutor.nuevo"]
        );
    }
}
