//! El servicio MCP: `tarea_falsa` (cara A), `lanzar` y `estado` (cara B).

use std::path::PathBuf;
use std::sync::Arc;
use std::time::Duration;

use rmcp::handler::server::router::tool::ToolRouter;
use rmcp::handler::server::tool::ToolCallContext;
use rmcp::handler::server::wrapper::Parameters;
use rmcp::model::*;
use rmcp::service::{RequestContext, RoleServer};
use rmcp::task_manager::{TaskExit, TaskManager, TaskOptions};
use rmcp::{ErrorData as McpError, ServerHandler, schemars, tool, tool_router};
use serde_json::{Value, json};
use tokio::time::Instant;

use crate::diagnostico;
use crate::registro::{Registro, hora};
use crate::trabajo;

/// Margen del TTL de una tarea sobre su duración: el de `rmcp` por defecto (5 min) la mataría.
const MARGEN_TTL_S: u64 = 600;
/// Cada cuánto mira `estado` el fichero mientras espera.
const SONDEO_ESTADO: Duration = Duration::from_millis(200);

fn por_defecto_segundos() -> u64 {
    300
}

fn por_defecto_paso_s() -> u64 {
    5
}

#[derive(Debug, serde::Deserialize, serde::Serialize, schemars::JsonSchema)]
pub struct ArgsDuracion {
    /// Duración total del trabajo falso, en segundos.
    #[serde(default = "por_defecto_segundos")]
    pub segundos: u64,
    /// Cada cuántos segundos se da un paso (aviso de progreso o estado nuevo).
    #[serde(default = "por_defecto_paso_s")]
    pub paso_s: u64,
}

#[derive(Debug, serde::Deserialize, serde::Serialize, schemars::JsonSchema)]
pub struct ArgsEstado {
    /// Identificador que devolvió `lanzar`.
    pub id: String,
    /// Segundos que se espera a que acabe si aún no ha acabado; más de 30 se recorta a 30.
    #[serde(default)]
    pub esperar_s: u64,
}

#[derive(Clone)]
pub struct TareaLarga {
    tool_router: ToolRouter<Self>,
    tareas: TaskManager,
    estado: Option<Arc<PathBuf>>,
    registro: Registro,
}

fn texto(valor: Value) -> Vec<ContentBlock> {
    vec![ContentBlock::text(valor.to_string())]
}

fn error_de_herramienta(codigo: &str, detalle: Value) -> CallToolResult {
    let mut cuerpo = json!({ "codigo": codigo });
    if let (Value::Object(cuerpo), Value::Object(detalle)) = (&mut cuerpo, detalle) {
        cuerpo.extend(detalle);
    }
    CallToolResult::error(texto(cuerpo))
}

fn resultado_cara_a(modo: &str, segundos: u64, pasos: usize, inicio: String) -> CallToolResult {
    CallToolResult::success(texto(json!({
        "cara": "A",
        "modo": modo,
        "segundos": segundos,
        "pasos": pasos,
        "inicio": inicio,
        "fin": hora(),
        "pid": std::process::id(),
    })))
}

#[tool_router]
impl TareaLarga {
    pub fn new(estado: Option<PathBuf>, registro: Registro) -> Self {
        Self {
            tool_router: Self::tool_router(),
            tareas: TaskManager::new(),
            estado: estado.map(Arc::new),
            registro,
        }
    }

    /// Camino bloqueante de la cara A: cuando el cliente no declaró la extensión de tareas.
    #[tool(
        description = "Trabajo falso que vive dentro del servidor. Tarda `segundos` y da un paso cada `paso_s`. \
                       Si el cliente declara la extensión de tareas se ejecuta como tarea MCP; si no, \
                       la llamada bloquea hasta acabar y avisa del progreso si recibió progressToken."
    )]
    async fn tarea_falsa(
        &self,
        Parameters(args): Parameters<ArgsDuracion>,
        ctx: RequestContext<RoleServer>,
    ) -> Result<CallToolResult, McpError> {
        if let Err(detalle) = trabajo::validar_duracion(args.segundos, args.paso_s) {
            return Ok(error_de_herramienta("parametro_invalido", json!({ "detalle": detalle })));
        }
        let token = ctx.meta.get_progress_token();
        let plan = trabajo::fin_de_cada_paso(args.segundos, args.paso_s);
        let pasos = plan.len();
        let inicio = hora();
        let arranque = Instant::now();
        for (i, fin_del_paso) in plan.iter().enumerate() {
            let paso = i + 1;
            tokio::select! {
                _ = ctx.ct.cancelled() => {
                    self.registro.anotar("llamada_cancelada", json!({
                        "cara": "A", "modo": "bloqueante", "id": ctx.id, "paso": i, "pasos": pasos,
                    }));
                    return Err(McpError::internal_error("llamada cancelada", None));
                }
                _ = tokio::time::sleep_until(arranque + Duration::from_secs(*fin_del_paso)) => {}
            }
            let mensaje = format!("paso {paso} de {pasos}");
            match &token {
                Some(token) => {
                    let aviso = ProgressNotificationParam::new(token.clone(), paso as f64)
                        .with_total(pasos as f64)
                        .with_message(mensaje);
                    let envio = ctx.peer.notify_progress(aviso).await;
                    self.registro.anotar("paso", json!({
                        "cara": "A", "modo": "bloqueante", "id": ctx.id, "paso": paso, "pasos": pasos,
                        "via": "progreso", "envio_ok": envio.is_ok(),
                        "error": envio.err().map(|e| e.to_string()),
                    }));
                }
                None => self.registro.anotar("paso", json!({
                    "cara": "A", "modo": "bloqueante", "id": ctx.id, "paso": paso, "pasos": pasos,
                    "via": "ninguna", "envio_ok": null,
                })),
            }
        }
        Ok(resultado_cara_a("bloqueante", args.segundos, pasos, inicio))
    }

    #[tool(
        description = "Cara B: suelta un trabajo falso de `segundos` en un proceso aparte que sobrevive al servidor \
                       y devuelve al momento su `id`. El avance se consulta con `estado`."
    )]
    async fn lanzar(&self, Parameters(args): Parameters<ArgsDuracion>) -> Result<CallToolResult, McpError> {
        let Some(estado) = self.estado.clone() else {
            return Ok(error_de_herramienta("sin_carpeta_de_estado", json!({})));
        };
        if let Err(detalle) = trabajo::validar_duracion(args.segundos, args.paso_s) {
            return Ok(error_de_herramienta("parametro_invalido", json!({ "detalle": detalle })));
        }
        let lanzado =
            tokio::task::spawn_blocking(move || trabajo::lanzar(&estado, args.segundos, args.paso_s)).await;
        match lanzado {
            Ok(Ok(id)) => {
                self.registro.anotar("trabajo_lanzado", json!({ "id": id, "segundos": args.segundos }));
                Ok(CallToolResult::success(texto(json!({ "id": id, "estado": trabajo::EN_COLA }))))
            }
            Ok(Err(e)) => Ok(error_de_herramienta("no_se_pudo_lanzar", json!({ "detalle": e.to_string() }))),
            Err(e) => Ok(error_de_herramienta("no_se_pudo_lanzar", json!({ "detalle": e.to_string() }))),
        }
    }

    #[tool(
        description = "Cara B: estado del trabajo `id`. Si no ha acabado espera hasta `esperar_s` segundos \
                       (máximo 30) a que acabe y devuelve el estado de ese momento."
    )]
    async fn estado(&self, Parameters(args): Parameters<ArgsEstado>) -> Result<CallToolResult, McpError> {
        let Some(carpeta) = self.estado.clone() else {
            return Ok(error_de_herramienta("sin_carpeta_de_estado", json!({})));
        };
        let aplicada = trabajo::espera_aplicada(args.esperar_s);
        let limite = Duration::from_secs(aplicada);
        let desde = Instant::now();
        let actual = loop {
            let leido = match trabajo::leer_estado(&carpeta, &args.id) {
                Ok(Some(e)) => e,
                Ok(None) => {
                    return Ok(error_de_herramienta("trabajo_desconocido", json!({ "id": args.id })));
                }
                Err(e) => {
                    return Ok(error_de_herramienta(
                        "estado_ilegible",
                        json!({ "id": args.id, "detalle": e.to_string() }),
                    ));
                }
            };
            let pasado = desde.elapsed();
            if leido.terminado() || pasado >= limite {
                break leido;
            }
            tokio::time::sleep(SONDEO_ESTADO.min(limite - pasado)).await;
        };
        let mut cuerpo = serde_json::to_value(&actual).unwrap_or(Value::Null);
        if let Value::Object(campos) = &mut cuerpo {
            campos.insert("esperar_s_pedido".into(), json!(args.esperar_s));
            campos.insert("esperar_s_aplicado".into(), json!(aplicada));
            campos.insert("esperado_s".into(), json!(desde.elapsed().as_secs_f64()));
        }
        Ok(CallToolResult::success(texto(cuerpo)))
    }

    #[tool(
        description = "B10: lo que ve el proceso del servidor (pid, padre, seccomp, namespaces, cgroup, bus de \
                       usuario, `systemd-run --user --scope`, escritura en la carpeta de estado y en /tmp) y suelta \
                       un `setsid sleep 30` para mirar desde fuera si sobrevive."
    )]
    async fn diagnostico(&self) -> Result<CallToolResult, McpError> {
        let estado = self.estado.clone();
        let informe =
            tokio::task::spawn_blocking(move || diagnostico::diagnostico(estado.as_deref().map(PathBuf::as_path)))
                .await
                .map_err(|e| McpError::internal_error(e.to_string(), None))?;
        self.registro.anotar("diagnostico", json!({ "informe": informe }));
        Ok(CallToolResult::success(texto(informe)))
    }
}

impl TareaLarga {
    /// Camino de tarea de la cara A: el mismo trabajo, con el avance en `statusMessage`.
    fn crear_tarea(&self, args: ArgsDuracion) -> CallToolResponse {
        if let Err(detalle) = trabajo::validar_duracion(args.segundos, args.paso_s) {
            return CallToolResponse::Complete(error_de_herramienta(
                "parametro_invalido",
                json!({ "detalle": detalle }),
            ));
        }
        let plan = trabajo::fin_de_cada_paso(args.segundos, args.paso_s);
        let pasos = plan.len();
        let ttl_ms = (args.segundos + MARGEN_TTL_S) * 1000;
        let opciones = TaskOptions::new()
            .with_ttl_ms(ttl_ms)
            .with_status_message(format!("paso 0 de {pasos}"));
        let registro = self.registro.clone();
        let segundos = args.segundos;
        let tarea = self.tareas.spawn(opciones, move |ctx| {
            Box::pin(async move {
                let inicio = hora();
                let arranque = Instant::now();
                for (i, fin_del_paso) in plan.iter().enumerate() {
                    let paso = i + 1;
                    tokio::select! {
                        _ = ctx.cancelled() => {
                            registro.anotar("tarea_cancelada", json!({
                                "id_tarea": ctx.task_id(), "paso": i, "pasos": pasos,
                            }));
                            return Err(TaskExit::Cancelled);
                        }
                        _ = tokio::time::sleep_until(arranque + Duration::from_secs(*fin_del_paso)) => {}
                    }
                    ctx.set_status_message(format!("paso {paso} de {pasos}"));
                    registro.anotar("paso", json!({
                        "cara": "A", "modo": "tarea", "id_tarea": ctx.task_id(), "paso": paso, "pasos": pasos,
                        "via": "estado_tarea", "envio_ok": null,
                    }));
                }
                registro.anotar("tarea_acabada", json!({ "id_tarea": ctx.task_id() }));
                Ok(resultado_cara_a("tarea", segundos, pasos, inicio))
            })
        });
        self.registro.anotar("tarea_creada", json!({
            "id_tarea": tarea.task_id, "segundos": segundos, "pasos": pasos, "ttl_ms": ttl_ms,
        }));
        CallToolResponse::Task(CreateTaskResult::new(tarea))
    }
}

impl ServerHandler for TareaLarga {
    async fn call_tool(
        &self,
        request: CallToolRequestParams,
        context: RequestContext<RoleServer>,
    ) -> Result<CallToolResponse, McpError> {
        // SEP-2663: el servidor decide en cada llamada y solo puede devolver una
        // tarea si esa petición declaró la extensión.
        let cliente_con_tareas = context.client_capabilities().is_some_and(|c| c.supports_tasks());
        if request.name == "tarea_falsa" && cliente_con_tareas {
            let args: ArgsDuracion =
                serde_json::from_value(Value::Object(request.arguments.clone().unwrap_or_default()))
                    .map_err(|e| McpError::invalid_params(e.to_string(), None))?;
            return Ok(self.crear_tarea(args));
        }
        let llamada = ToolCallContext::new(self, request, context);
        self.tool_router.call(llamada).await
    }

    async fn list_tools(
        &self,
        _request: Option<PaginatedRequestParams>,
        _context: RequestContext<RoleServer>,
    ) -> Result<ListToolsResult, McpError> {
        Ok(ListToolsResult::with_all_items(self.tool_router.list_all()))
    }

    async fn get_task(
        &self,
        request: GetTaskParams,
        _context: RequestContext<RoleServer>,
    ) -> Result<GetTaskResult, McpError> {
        Ok(GetTaskResult::new(self.tareas.get_task(&request.task_id)?))
    }

    async fn update_task(
        &self,
        request: UpdateTaskParams,
        _context: RequestContext<RoleServer>,
    ) -> Result<(), McpError> {
        self.tareas.update_task(&request.task_id, request.input_responses)
    }

    async fn cancel_task(
        &self,
        request: CancelTaskParams,
        _context: RequestContext<RoleServer>,
    ) -> Result<(), McpError> {
        self.registro.anotar("cancelacion_pedida", json!({ "id_tarea": request.task_id }));
        self.tareas.cancel_task(&request.task_id)
    }

    fn get_info(&self) -> ServerConfig {
        ServerConfig::new(ServerCapabilities::builder().enable_tools().enable_tasks().build())
            .with_server_info(Implementation::new("tarea-larga", env!("CARGO_PKG_VERSION")))
            .with_instructions(
                "Experimento B3 de TALOS: una herramienta larga en dos caras. `tarea_falsa` vive en este \
                 proceso; `lanzar` + `estado` sobreviven a que se cierre.",
            )
    }
}
