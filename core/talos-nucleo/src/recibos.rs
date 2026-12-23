//! Recibos que escribe el propio núcleo (códigos comunes a toda orden) y montaje del recibo del trabajador.

use std::collections::BTreeMap;

use serde_json::{Map, Value};

use talos_contrato::{
    forma_canonica, validar_recibo, Alcance, Contexto, Entrada, Herramienta, Origen, Recibo,
    Umbral, Veredicto, FORMATO_RECIBO,
};

use crate::ejecutores::Ejecutor;
use crate::reloj::Ahora;

pub const VERSION_NUCLEO: &str = env!("CARGO_PKG_VERSION");

const REPETIR: &str = "Después, repetir la misma llamada pidiendo reintentar: «talos <orden> <argumentos> \
                       --reintentar» por terminal, «reintentar: true» por MCP o «talos lanzar --reintentar» con una \
                       petición (sin pedirlo, la misma llamada devuelve este recibo).";

/// Los códigos del núcleo con los que reintentar (`--reintentar` por terminal, `reintentar: true` por MCP) vuelve a
/// ejecutar el trabajo (D-021, D-035).
pub const REINTENTABLES: [CodigoNucleo; 8] = [
    CodigoNucleo::Memoria,
    CodigoNucleo::Caida,
    CodigoNucleo::TiempoAgotado,
    CodigoNucleo::Cancelado,
    CodigoNucleo::ReciboInvalido,
    CodigoNucleo::TopeNoDisponible,
    CodigoNucleo::SinEspacio,
    CodigoNucleo::TrabajoDanado,
];

/// `true` si el recibo lo escribió el núcleo con un código de [`REINTENTABLES`].
pub fn es_reintentable(r: &Recibo) -> bool {
    r.herramientas
        .first()
        .is_some_and(|h| h.nombre == "talos-nucleo")
        && REINTENTABLES.iter().any(|c| c.codigo() == r.codigo)
}

/// Códigos del núcleo, comunes a toda orden. Lista cerrada: un código no cambia de significado.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CodigoNucleo {
    Memoria,
    Caida,
    TiempoAgotado,
    Cancelado,
    ReciboInvalido,
    OrdenDesconocida,
    TopeNoDisponible,
    TrabajoDanado,
    SinEspacio,
}

impl CodigoNucleo {
    pub const TODOS: [CodigoNucleo; 9] = [
        CodigoNucleo::Memoria,
        CodigoNucleo::Caida,
        CodigoNucleo::TiempoAgotado,
        CodigoNucleo::Cancelado,
        CodigoNucleo::ReciboInvalido,
        CodigoNucleo::OrdenDesconocida,
        CodigoNucleo::TopeNoDisponible,
        CodigoNucleo::TrabajoDanado,
        CodigoNucleo::SinEspacio,
    ];

    pub fn desde(codigo: &str) -> Option<CodigoNucleo> {
        CodigoNucleo::TODOS
            .into_iter()
            .find(|c| c.codigo() == codigo)
    }

    pub fn codigo(self) -> &'static str {
        match self {
            CodigoNucleo::Memoria => "memoria",
            CodigoNucleo::Caida => "caida",
            CodigoNucleo::TiempoAgotado => "tiempo_agotado",
            CodigoNucleo::Cancelado => "cancelado",
            CodigoNucleo::ReciboInvalido => "recibo_invalido",
            CodigoNucleo::OrdenDesconocida => "orden_desconocida",
            CodigoNucleo::TopeNoDisponible => "tope_no_disponible",
            CodigoNucleo::TrabajoDanado => "trabajo_danado",
            CodigoNucleo::SinEspacio => "sin_espacio",
        }
    }

    pub fn veredicto(self) -> Veredicto {
        match self {
            CodigoNucleo::OrdenDesconocida
            | CodigoNucleo::TopeNoDisponible
            | CodigoNucleo::TrabajoDanado => Veredicto::Rechazado,
            _ => Veredicto::NoEvaluable,
        }
    }

    /// Qué hacer para que funcione, al pie de la letra (M3): cada frase tiene su prueba en `tests/reintentar.rs`.
    pub fn que_si_funcionaria(self) -> String {
        match self {
            CodigoNucleo::Memoria => format!(
                "Subir memoria_max_mb de la orden en el fichero de ejecutores (o pedirla con una entrada más \
                 pequeña). {REPETIR}"
            ),
            CodigoNucleo::Caida => format!(
                "Mirar registro.log en la carpeta del trabajo y, si el fallo era pasajero o ya está corregido, \
                 repetirla. {REPETIR}"
            ),
            CodigoNucleo::TiempoAgotado => format!(
                "Subir tiempo_max_s de la orden en el fichero de ejecutores (o pedir menos trabajo). {REPETIR}"
            ),
            CodigoNucleo::Cancelado => format!("Si se quiere el resultado, repetirla. {REPETIR}"),
            CodigoNucleo::ReciboInvalido => format!(
                "Corregir el trabajador de la orden para que su recibo cumpla contracts/recibo.schema.json (el \
                 detalle está en registro.log). {REPETIR}"
            ),
            CodigoNucleo::OrdenDesconocida => "Declarar la orden en el fichero de ejecutores (con su version x.y.z) \
                                               y volver a lanzar la misma petición con «talos lanzar»: con la versión \
                                               cambia el id y se ejecuta."
                .to_string(),
            CodigoNucleo::TopeNoDisponible => format!(
                "Lanzar desde una sesión con systemd de usuario y grupos de control v2 con memory y pids \
                 delegados, o poner \"permitir_sin_tope\": true en el fichero de ejecutores. {REPETIR}"
            ),
            CodigoNucleo::TrabajoDanado => format!(
                "La petición guardada del trabajo se dañó en disco: al reintentar, el núcleo la vuelve a escribir. \
                 {REPETIR}"
            ),
            CodigoNucleo::SinEspacio => format!(
                "Liberar espacio en el disco de la carpeta de estado. {REPETIR}"
            ),
        }
    }
}

/// Lo que el núcleo sabe de un trabajo para poder cerrarlo él.
#[derive(Debug, Clone)]
pub struct DatosCierre<'a> {
    pub id_trabajo: &'a str,
    pub orden: &'a str,
    pub version_orden: &'a str,
    pub entradas: &'a [Entrada],
    pub umbrales: &'a BTreeMap<String, Umbral>,
    pub ejecutor: Option<&'a Ejecutor>,
    pub lanzado_ms: i64,
    /// Carpeta absoluta respecto a la que se leen las rutas de `entradas`.
    pub carpeta_base: &'a str,
    /// Carpeta absoluta del trabajo (registro, progreso y salida del trabajador).
    pub ruta_detalle: String,
}

impl DatosCierre<'_> {
    fn contexto(&self, ahora: Ahora, segundos: f64) -> Contexto {
        Contexto {
            generado: ahora.iso8601(),
            segundos,
            procesos: None,
            equipo: None,
            carpeta_base: Some(self.carpeta_base.into()),
            ruta_detalle: Some(self.ruta_detalle.clone()),
            segundos_en_cola: None,
        }
    }
}

/// Recibo escrito por el núcleo. `mensaje` es la frase fija del código con los valores medidos.
pub fn recibo_del_nucleo(
    codigo: CodigoNucleo,
    mensaje: String,
    d: &DatosCierre<'_>,
    ahora: Ahora,
) -> Recibo {
    let mut herramientas = vec![Herramienta {
        nombre: "talos-nucleo".into(),
        version: VERSION_NUCLEO.into(),
    }];
    let mut umbrales = d.umbrales.clone();
    if let Some(e) = d.ejecutor {
        herramientas.push(Herramienta {
            nombre: d.orden.into(),
            version: d.version_orden.into(),
        });
        umbrales.insert(
            "nucleo_memoria_max".into(),
            Umbral {
                valor: e.memoria_max_mb.into(),
                unidad: Some("MiB".into()),
                origen: Origen::DecisionHerramienta,
                detalle_origen: Some(format!(
                    "fichero de ejecutores: memoria_max_mb de «{}»",
                    d.orden
                )),
                regla: None,
            },
        );
        umbrales.insert(
            "nucleo_tiempo_max".into(),
            Umbral {
                valor: e.tiempo_max_s.into(),
                unidad: Some("s".into()),
                origen: Origen::DecisionHerramienta,
                detalle_origen: Some(format!(
                    "fichero de ejecutores: tiempo_max_s de «{}»",
                    d.orden
                )),
                regla: None,
            },
        );
    }
    let segundos = ((ahora.unix_ms - d.lanzado_ms).max(0) as f64) / 1000.0;
    Recibo {
        formato: FORMATO_RECIBO.into(),
        orden: d.orden.into(),
        version_orden: d.version_orden.into(),
        id_trabajo: d.id_trabajo.into(),
        veredicto: codigo.veredicto(),
        codigo: codigo.codigo().into(),
        mensaje,
        que_si_funcionaria: Some(codigo.que_si_funcionaria()),
        completo: false,
        entradas: d.entradas.to_vec(),
        herramientas,
        umbrales,
        alcance: Alcance {
            medido_sobre: "nada: el núcleo cerró el trabajo sin un recibo válido de la orden"
                .into(),
            no_cubre: vec![format!("todo lo que mide la orden «{}»", d.orden)],
        },
        cambios: None,
        contexto: d.contexto(ahora, segundos),
        datos: Map::new(),
    }
}

/// Monta el recibo final con lo que escribió el trabajador más `id_trabajo` y `contexto`, y lo valida contra el
/// esquema del repo. `Err` lleva la lista de fallos para `registro.log`.
pub fn montar_recibo_del_trabajador(
    bytes: &[u8],
    d: &DatosCierre<'_>,
    ahora: Ahora,
    segundos: f64,
) -> Result<Recibo, Vec<String>> {
    let valor: Value = std::str::from_utf8(bytes)
        .map_err(|_| vec!["el recibo no es texto UTF-8".to_string()])
        .and_then(|t| {
            serde_json::from_str(t).map_err(|e| vec![format!("el recibo no es JSON: {e}")])
        })?;
    let Value::Object(mut mapa) = valor else {
        return Err(vec!["el recibo no es un objeto JSON".into()]);
    };
    let mut fallos = Vec::new();
    for campo in ["id_trabajo", "contexto", "entradas"] {
        if mapa.contains_key(campo) {
            fallos.push(format!(
                "el trabajador escribió «{campo}», que pone el núcleo"
            ));
        }
    }
    if mapa.get("orden").and_then(Value::as_str) != Some(d.orden) {
        fallos.push(format!("«orden» no es «{}»", d.orden));
    }
    if mapa.get("version_orden").and_then(Value::as_str) != Some(d.version_orden) {
        fallos.push(format!(
            "«version_orden» no es «{}», la del fichero de ejecutores",
            d.version_orden
        ));
    }
    // Todo umbral de la petición vuelve en el recibo con el mismo valor, unidad y origen (M4).
    let escritos = mapa.get("umbrales").and_then(Value::as_object);
    for (clave, pedido) in d.umbrales {
        let mismo = escritos.and_then(|u| u.get(clave)).is_some_and(|u| {
            u.get("valor").map(forma_canonica) == Some(forma_canonica(&pedido.valor))
                && u.get("unidad").and_then(Value::as_str) == pedido.unidad.as_deref()
                && serde_json::from_value::<Origen>(u.get("origen").cloned().unwrap_or(Value::Null))
                    .ok()
                    == Some(pedido.origen)
        });
        if !mismo {
            fallos.push(format!(
                "el umbral pedido «{clave}» no está en el recibo con el mismo valor, unidad y origen"
            ));
        }
    }
    if !fallos.is_empty() {
        return Err(fallos);
    }
    mapa.insert("id_trabajo".into(), Value::String(d.id_trabajo.into()));
    mapa.insert(
        "entradas".into(),
        serde_json::to_value(d.entradas).expect("las entradas siempre se pasan a JSON"),
    );
    let contexto = d.contexto(ahora, segundos);
    mapa.insert(
        "contexto".into(),
        serde_json::to_value(contexto).expect("el contexto siempre se pasa a JSON"),
    );
    let valor = Value::Object(mapa);
    validar_recibo(&valor)?;
    serde_json::from_value(valor).map_err(|e| {
        vec![format!(
            "el recibo cumple el esquema pero no entra en el tipo: {e}"
        )]
    })
}

#[cfg(test)]
mod pruebas {
    use super::*;

    fn datos<'a>(
        umbrales: &'a BTreeMap<String, Umbral>,
        ejecutor: Option<&'a Ejecutor>,
    ) -> DatosCierre<'a> {
        DatosCierre {
            id_trabajo: "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
            orden: "operacion_falsa",
            version_orden: "0.1.0",
            entradas: &[],
            umbrales,
            ejecutor,
            lanzado_ms: 1_000,
            carpeta_base: "/home/quien/proyecto",
            ruta_detalle: "/estado/trabajos/0123".into(),
        }
    }

    const AHORA: Ahora = Ahora {
        unix_ms: 3_500,
        desfase_s: 3600,
    };

    #[test]
    fn cada_codigo_del_nucleo_da_un_recibo_que_cumple_el_esquema() {
        let umbrales = BTreeMap::new();
        let ej = Ejecutor {
            version: "0.1.0".into(),
            argv: vec!["x".into()],
            memoria_max_mb: 64,
            tiempo_max_s: 5,
            entorno: vec![],
        };
        for codigo in CodigoNucleo::TODOS {
            for ejecutor in [None, Some(&ej)] {
                let r =
                    recibo_del_nucleo(codigo, "Frase.".into(), &datos(&umbrales, ejecutor), AHORA);
                let v = serde_json::to_value(&r).unwrap();
                assert_eq!(validar_recibo(&v), Ok(()), "{codigo:?}");
                assert!(matches!(
                    r.veredicto,
                    Veredicto::NoEvaluable | Veredicto::Rechazado
                ));
                assert!(r.que_si_funcionaria.is_some());
                assert_eq!(r.contexto.segundos, 2.5);
                assert_eq!(
                    r.contexto.carpeta_base.as_deref(),
                    Some("/home/quien/proyecto")
                );
                assert_eq!(
                    r.contexto.ruta_detalle.as_deref(),
                    Some("/estado/trabajos/0123")
                );
            }
        }
    }

    fn base_trabajador() -> Value {
        serde_json::json!({
            "formato": "talos-recibo/1", "orden": "operacion_falsa", "version_orden": "0.1.0",
            "veredicto": "pasa", "codigo": "hecho", "mensaje": "Hecho.", "completo": true,
            "herramientas": [{"nombre": "operacion_falsa", "version": "0.1.0"}],
            "umbrales": {}, "alcance": {"medido_sobre": "nada", "no_cubre": []}, "datos": {"x": 1}
        })
    }

    #[test]
    fn el_recibo_del_trabajador_se_completa_con_id_y_contexto() {
        let umbrales = BTreeMap::new();
        let bytes = serde_json::to_vec(&base_trabajador()).unwrap();
        let r = montar_recibo_del_trabajador(&bytes, &datos(&umbrales, None), AHORA, 1.25).unwrap();
        assert_eq!(r.id_trabajo.len(), 64);
        assert_eq!(r.contexto.segundos, 1.25);
        assert_eq!(r.contexto.generado, "1970-01-01T01:00:03.500+01:00");
        assert_eq!(
            r.contexto.carpeta_base.as_deref(),
            Some("/home/quien/proyecto")
        );
        assert_eq!(
            r.contexto.ruta_detalle.as_deref(),
            Some("/estado/trabajos/0123")
        );
    }

    #[test]
    fn las_entradas_del_recibo_las_pone_el_nucleo_y_no_el_trabajador() {
        let umbrales = BTreeMap::new();
        let entrada = Entrada {
            papel: "pieza".into(),
            ruta: "probetas/a.stl".into(),
            sha256: "9b74c9897bac770ffc029102a200c5de9b74c9897bac770ffc029102a200c5de".into(),
            bytes: 3,
        };
        let mut d = datos(&umbrales, None);
        let entradas = [entrada];
        d.entradas = &entradas;
        let bytes = serde_json::to_vec(&base_trabajador()).unwrap();
        let r = montar_recibo_del_trabajador(&bytes, &d, AHORA, 0.0).unwrap();
        assert_eq!(r.entradas, entradas);
        let mut v = base_trabajador();
        v["entradas"] = serde_json::json!([]);
        let bytes = serde_json::to_vec(&v).unwrap();
        assert!(montar_recibo_del_trabajador(&bytes, &d, AHORA, 0.0).is_err());
    }

    #[test]
    fn recibos_del_trabajador_que_no_cumplen_se_rechazan() {
        let umbrales = BTreeMap::new();
        let d = datos(&umbrales, None);
        let mut malos: Vec<Vec<u8>> = vec![
            b"".to_vec(),
            b"\xff\x00".to_vec(),
            b"[]".to_vec(),
            b"{\"formato\":".to_vec(),
        ];
        for (clave, valor) in [
            ("sobra", serde_json::json!(1)),
            ("veredicto", serde_json::json!("casi")),
            ("id_trabajo", serde_json::json!("0".repeat(64))),
            (
                "contexto",
                serde_json::json!({"generado": "x", "segundos": 0}),
            ),
            ("orden", serde_json::json!("otra")),
            ("version_orden", serde_json::json!("9.9.9")),
            ("completo", serde_json::json!(false)),
        ] {
            let mut v = base_trabajador();
            v[clave] = valor;
            malos.push(serde_json::to_vec(&v).unwrap());
        }
        for malo in malos {
            assert!(
                montar_recibo_del_trabajador(&malo, &d, AHORA, 0.0).is_err(),
                "aceptó {}",
                String::from_utf8_lossy(&malo)
            );
        }
    }
}
