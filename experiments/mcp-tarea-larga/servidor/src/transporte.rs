//! Transporte que anota en el registro todo lo que cruza stdio.
//!
//! Envuelve el transporte de `rmcp` sin tocar los mensajes. Es el único sitio
//! que ve cada petición tal como llega (también las del saludo, antes de que
//! haya servicio) y que sabe si la respuesta se llegó a escribir.

use std::collections::HashMap;
use std::sync::{Arc, Mutex};
use std::time::Instant;

use rmcp::RoleServer;
use rmcp::service::{RxJsonRpcMessage, TxJsonRpcMessage};
use rmcp::transport::Transport;
use serde_json::{Value, json};

use crate::registro::Registro;

const CLAVE_VERSION: &str = "io.modelcontextprotocol/protocolVersion";
const CLAVE_CAPACIDADES: &str = "io.modelcontextprotocol/clientCapabilities";
const EXT_TAREAS: &str = "io.modelcontextprotocol/tasks";

struct Abierta {
    metodo: String,
    herramienta: Option<String>,
    desde: Instant,
}

#[derive(Default)]
struct Comun {
    abiertas: HashMap<String, Abierta>,
    /// Versión acordada con `initialize`; con el saludo nuevo no hay sesión y queda `None`.
    version_sesion: Option<String>,
    /// Si el `initialize` declaró la extensión de tareas (rmcp la usa como respaldo en esas sesiones).
    tareas_sesion: bool,
}

pub struct TransporteRegistrado<T> {
    interior: T,
    registro: Registro,
    comun: Arc<Mutex<Comun>>,
}

impl<T> TransporteRegistrado<T> {
    pub fn new(interior: T, registro: Registro) -> Self {
        Self {
            interior,
            registro,
            comun: Arc::default(),
        }
    }
}

fn bloquear(comun: &Mutex<Comun>) -> std::sync::MutexGuard<'_, Comun> {
    match comun.lock() {
        Ok(guarda) => guarda,
        Err(envenenado) => envenenado.into_inner(),
    }
}

fn declara_tareas(capacidades: Option<&Value>) -> bool {
    capacidades
        .and_then(|c| c.get("extensions"))
        .and_then(|e| e.get(EXT_TAREAS))
        .is_some()
}

fn anotar_entrada(registro: &Registro, comun: &Mutex<Comun>, mensaje: &Value) {
    let metodo = mensaje.get("method").and_then(Value::as_str);
    let params = mensaje.get("params");
    let meta = params.and_then(|p| p.get("_meta"));
    match (metodo, mensaje.get("id")) {
        (Some(metodo), Some(id)) => {
            let mut comun = bloquear(comun);
            let version_declarada = if metodo == "initialize" {
                params.and_then(|p| p.get("protocolVersion"))
            } else {
                meta.and_then(|m| m.get(CLAVE_VERSION))
            };
            let capacidades_meta = meta.and_then(|m| m.get(CLAVE_CAPACIDADES));
            if metodo == "initialize" {
                comun.tareas_sesion = declara_tareas(params.and_then(|p| p.get("capabilities")));
            }
            let extension_tareas = match capacidades_meta {
                Some(c) => declara_tareas(Some(c)),
                None => comun.tareas_sesion,
            };
            let token = meta.and_then(|m| m.get("progressToken"));
            let herramienta = if metodo == "tools/call" {
                params.and_then(|p| p.get("name")).and_then(Value::as_str).map(String::from)
            } else {
                None
            };
            registro.anotar(
                "peticion",
                json!({
                    "metodo": metodo,
                    "id": id,
                    "herramienta": herramienta,
                    "id_tarea": params.and_then(|p| p.get("taskId")),
                    "version_declarada": version_declarada,
                    "version_sesion": comun.version_sesion,
                    "con_progress_token": token.is_some(),
                    "progress_token": token,
                    "extension_tareas": extension_tareas,
                }),
            );
            comun.abiertas.insert(
                id.to_string(),
                Abierta {
                    metodo: metodo.into(),
                    herramienta,
                    desde: Instant::now(),
                },
            );
        }
        (Some(metodo), None) => registro.anotar("notificacion", json!({ "metodo": metodo, "params": params })),
        (None, _) => registro.anotar("mensaje_del_cliente", json!({ "id": mensaje.get("id") })),
    }
}

fn anotar_salida<E: std::fmt::Display>(
    registro: &Registro,
    comun: &Mutex<Comun>,
    mensaje: &Value,
    envio: &Result<(), E>,
) {
    let error_envio = envio.as_ref().err().map(ToString::to_string);
    let es_respuesta = mensaje.get("result").is_some() || mensaje.get("error").is_some();
    if !es_respuesta {
        if let Some(error) = error_envio {
            registro.anotar(
                "aviso_no_entregado",
                json!({ "metodo": mensaje.get("method"), "error": error }),
            );
        }
        return;
    }
    let id = mensaje.get("id").cloned().unwrap_or(Value::Null);
    let resultado = mensaje.get("result");
    let mut comun = bloquear(comun);
    let abierta = comun.abiertas.remove(&id.to_string());
    let metodo = abierta.as_ref().map(|a| a.metodo.clone());
    if metodo.as_deref() == Some("initialize")
        && let Some(version) = resultado.and_then(|r| r.get("protocolVersion")).and_then(Value::as_str)
    {
        comun.version_sesion = Some(version.into());
    }
    registro.anotar(
        "respuesta",
        json!({
            "id": id,
            "metodo": metodo,
            "herramienta": abierta.as_ref().and_then(|a| a.herramienta.clone()),
            "duracion_s": abierta.as_ref().map(|a| a.desde.elapsed().as_secs_f64()),
            "entregada": envio.is_ok(),
            "error_envio": error_envio,
            "error_jsonrpc": mensaje.get("error"),
            "tipo_resultado": resultado.and_then(|r| r.get("resultType")),
            "error_de_herramienta": resultado.and_then(|r| r.get("isError")),
            "version_negociada": if metodo.as_deref() == Some("initialize") {
                resultado.and_then(|r| r.get("protocolVersion")).cloned()
            } else {
                None
            },
        }),
    );
}

impl<T> Transport<RoleServer> for TransporteRegistrado<T>
where
    T: Transport<RoleServer>,
{
    type Error = T::Error;

    fn send(
        &mut self,
        item: TxJsonRpcMessage<RoleServer>,
    ) -> impl Future<Output = Result<(), Self::Error>> + Send + 'static {
        let mensaje = serde_json::to_value(&item).unwrap_or(Value::Null);
        let envio = self.interior.send(item);
        let registro = self.registro.clone();
        let comun = self.comun.clone();
        async move {
            let resultado = envio.await;
            anotar_salida(&registro, &comun, &mensaje, &resultado);
            resultado
        }
    }

    async fn receive(&mut self) -> Option<RxJsonRpcMessage<RoleServer>> {
        let mensaje = self.interior.receive().await;
        match &mensaje {
            Some(m) => anotar_entrada(
                &self.registro,
                &self.comun,
                &serde_json::to_value(m).unwrap_or(Value::Null),
            ),
            None => self.registro.anotar("fin_de_entrada", json!({})),
        }
        mensaje
    }

    async fn close(&mut self) -> Result<(), Self::Error> {
        self.interior.close().await
    }
}
