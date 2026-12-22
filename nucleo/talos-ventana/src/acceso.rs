//! Las reglas de §2 sobre una petición ya leída, en su orden: `Host`, `Origin`, `OPTIONS`, clave, método. Sin E/S:
//! se prueban solas.

/// Cabeceras de una petición: nombre en minúsculas y valor tal cual.
pub type Cabeceras = Vec<(String, Vec<u8>)>;

pub struct Acceso {
    pub puerto: u16,
    /// 64 hexadecimales, generada al arrancar. Nunca se escribe en disco ni en el registro.
    pub clave: String,
    /// Orígenes de página permitidos (`--origen`).
    pub origenes: Vec<String>,
}

/// Qué hacer con la petición.
#[derive(Debug, PartialEq, Eq)]
pub enum Decision {
    /// Atenderla. `origen`: el permitido que trae (para `Access-Control-Allow-Origin`), si trae uno.
    Atender { origen: Option<String> },
    /// Pregunta previa del navegador: 204 con las cabeceras de CORS.
    Preflight { origen: Option<String> },
    /// Rechazarla con este estado y código; `origen` permitido, si lo hay (para que la página lea el error).
    Rechazar {
        estado: u16,
        codigo: &'static str,
        origen: Option<String>,
    },
}

/// Valor de la única cabecera `nombre`; `Err` si viene más de una vez.
fn unica<'a>(c: &'a Cabeceras, nombre: &str) -> Result<Option<&'a [u8]>, ()> {
    let mut valores = c
        .iter()
        .filter(|(n, _)| n == nombre)
        .map(|(_, v)| v.as_slice());
    let primero = valores.next();
    match valores.next() {
        Some(_) => Err(()),
        None => Ok(primero),
    }
}

/// Comparación que no se para en el primer byte distinto (la clave no se adivina midiendo tiempos).
pub fn iguales_en_tiempo_constante(a: &[u8], b: &[u8]) -> bool {
    if a.len() != b.len() {
        return false;
    }
    let diferencia = a.iter().zip(b).fold(0u8, |d, (x, y)| d | (x ^ y));
    std::hint::black_box(diferencia) == 0
}

/// `--origen`: `esquema://anfitrión[:puerto]`, sin ruta, sin comodines, sin espacios. `null` y `*` no valen.
pub fn origen_valido(o: &str) -> bool {
    let Some((esquema, resto)) = o.split_once("://") else {
        return false;
    };
    let mut e = esquema.chars();
    matches!(e.next(), Some(c) if c.is_ascii_lowercase())
        && e.all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || matches!(c, '+' | '.' | '-'))
        && !resto.is_empty()
        && resto
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, '.' | '-' | ':' | '[' | ']'))
}

impl Acceso {
    /// §2, en su orden. `objetivo`: la dirección pedida (ruta y consulta).
    pub fn decidir(&self, metodo: &str, objetivo: &str, c: &Cabeceras) -> Decision {
        let rechazar = |estado, codigo, origen: &Option<String>| Decision::Rechazar {
            estado,
            codigo,
            origen: origen.clone(),
        };
        // 1. Host.
        let host_bueno = match unica(c, "host") {
            Ok(Some(h)) => std::str::from_utf8(h).is_ok_and(|h| {
                let h = h.to_ascii_lowercase();
                h == format!("127.0.0.1:{}", self.puerto)
                    || h == format!("localhost:{}", self.puerto)
            }),
            _ => false,
        };
        if !host_bueno {
            return rechazar(403, "host_no_permitido", &None);
        }
        // 2. Origin.
        let origen = match unica(c, "origin") {
            Err(()) => return rechazar(403, "origen_no_permitido", &None),
            Ok(None) => None,
            Ok(Some(o)) => match std::str::from_utf8(o) {
                Ok(o) if self.origenes.iter().any(|p| p == o) => Some(o.to_string()),
                _ => return rechazar(403, "origen_no_permitido", &None),
            },
        };
        // 3. Pregunta previa: sin clave.
        if metodo == "OPTIONS" {
            return Decision::Preflight { origen };
        }
        // 4. Clave: solo en la cabecera, nunca en la dirección (tampoco codificada con `%xx`).
        let decodificada = String::from_utf8_lossy(&decodificar(objetivo)).to_ascii_lowercase();
        if decodificada.contains(&self.clave) {
            return rechazar(401, "sin_clave", &origen);
        }
        let clave_buena = match unica(c, "authorization") {
            Ok(Some(a)) => {
                a.get(..7)
                    .is_some_and(|esquema| esquema.eq_ignore_ascii_case(b"bearer "))
                    && iguales_en_tiempo_constante(&a[7..], self.clave.as_bytes())
            }
            _ => false,
        };
        if !clave_buena {
            return rechazar(401, "sin_clave", &origen);
        }
        // 5. Solo lectura.
        if metodo != "GET" {
            return rechazar(405, "metodo_no_permitido", &origen);
        }
        Decision::Atender { origen }
    }
}

/// La dirección con los `%xx` resueltos, hasta tres veces (para `%2530…`). Un `%` que no va seguido de dos
/// hexadecimales se queda como está.
pub fn decodificar(objetivo: &str) -> Vec<u8> {
    let mut b = objetivo.as_bytes().to_vec();
    for _ in 0..3 {
        let mut d = Vec::with_capacity(b.len());
        let mut i = 0;
        while i < b.len() {
            let hex = |c: u8| (c as char).to_digit(16);
            match (
                b.get(i),
                b.get(i + 1).and_then(|&c| hex(c)),
                b.get(i + 2).and_then(|&c| hex(c)),
            ) {
                (Some(b'%'), Some(alto), Some(bajo)) => {
                    d.push((alto * 16 + bajo) as u8);
                    i += 3;
                }
                (Some(&c), _, _) => {
                    d.push(c);
                    i += 1;
                }
                (None, _, _) => break,
            }
        }
        if d == b {
            break;
        }
        b = d;
    }
    b
}

#[cfg(test)]
mod pruebas {
    use super::*;

    const CLAVE: &str = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";

    fn acceso() -> Acceso {
        Acceso {
            puerto: 4321,
            clave: CLAVE.into(),
            origenes: vec!["talos://ventana".into(), "http://127.0.0.1:5173".into()],
        }
    }

    fn cab(pares: &[(&str, &str)]) -> Cabeceras {
        pares
            .iter()
            .map(|(n, v)| (n.to_string(), v.as_bytes().to_vec()))
            .collect()
    }

    fn con_clave(extra: &[(&str, &str)]) -> Cabeceras {
        let bearer = format!("Bearer {CLAVE}");
        let mut c = cab(&[("host", "127.0.0.1:4321"), ("authorization", &bearer)]);
        c.extend(cab(extra));
        c
    }

    fn rechazo(d: Decision) -> (u16, &'static str) {
        match d {
            Decision::Rechazar { estado, codigo, .. } => (estado, codigo),
            otra => panic!("tenía que rechazar: {otra:?}"),
        }
    }

    #[test]
    fn con_host_bueno_y_la_clave_en_la_cabecera_se_atiende() {
        let a = acceso();
        assert_eq!(
            a.decidir("GET", "/api/v1/salud", &con_clave(&[])),
            Decision::Atender { origen: None }
        );
        let mut c = con_clave(&[("origin", "talos://ventana")]);
        c[0].1 = b"LOCALHOST:4321".to_vec();
        assert_eq!(
            a.decidir("GET", "/api/v1/salud", &c),
            Decision::Atender {
                origen: Some("talos://ventana".into())
            }
        );
    }

    #[test]
    fn un_host_ajeno_que_falta_o_repetido_es_403_antes_que_nada() {
        let a = acceso();
        for host in [
            "evil.com",
            "127.0.0.1",
            "127.0.0.1:4322",
            "localhost.evil.com:4321",
            "127.0.0.1:4321 ",
        ] {
            let mut c = con_clave(&[]);
            c[0].1 = host.as_bytes().to_vec();
            assert_eq!(
                rechazo(a.decidir("GET", "/", &c)),
                (403, "host_no_permitido"),
                "{host}"
            );
        }
        let sin: Cabeceras = con_clave(&[]).into_iter().skip(1).collect();
        assert_eq!(
            rechazo(a.decidir("GET", "/", &sin)),
            (403, "host_no_permitido")
        );
        let doble = con_clave(&[("host", "127.0.0.1:4321")]);
        assert_eq!(
            rechazo(a.decidir("GET", "/", &doble)),
            (403, "host_no_permitido")
        );
        // Antes que la clave: sin clave y host ajeno sigue siendo 403.
        assert_eq!(
            rechazo(a.decidir("GET", "/", &cab(&[("host", "x:1")]))),
            (403, "host_no_permitido")
        );
    }

    #[test]
    fn un_origen_que_no_esta_en_la_lista_es_403_y_nunca_se_le_contesta_con_su_origen() {
        let a = acceso();
        for o in [
            "https://evil.com",
            "null",
            "talos://ventana/",
            "TALOS://ventana",
            "*",
        ] {
            let d = a.decidir("GET", "/", &con_clave(&[("origin", o)]));
            assert_eq!(
                d,
                Decision::Rechazar {
                    estado: 403,
                    codigo: "origen_no_permitido",
                    origen: None
                },
                "{o}"
            );
        }
        let doble = con_clave(&[("origin", "talos://ventana"), ("origin", "talos://ventana")]);
        assert_eq!(
            rechazo(a.decidir("GET", "/", &doble)),
            (403, "origen_no_permitido")
        );
    }

    #[test]
    fn la_pregunta_previa_no_pide_clave_pero_si_host_y_origen() {
        let a = acceso();
        let c = cab(&[("host", "127.0.0.1:4321"), ("origin", "talos://ventana")]);
        assert_eq!(
            a.decidir("OPTIONS", "/api/v1/salud", &c),
            Decision::Preflight {
                origen: Some("talos://ventana".into())
            }
        );
        let c = cab(&[("host", "127.0.0.1:4321"), ("origin", "https://evil.com")]);
        assert_eq!(
            rechazo(a.decidir("OPTIONS", "/api/v1/salud", &c)),
            (403, "origen_no_permitido")
        );
    }

    #[test]
    fn la_clave_en_la_direccion_codificada_con_por_ciento_tambien_es_401() {
        let a = acceso();
        let codificada: String = CLAVE.bytes().map(|b| format!("%{b:02X}")).collect();
        let doble = codificada.replace('%', "%25");
        for objetivo in [
            format!("/api/v1/salud?clave={codificada}"),
            format!("/api/v1/salud?clave={doble}"),
            format!("/api/v1/{}", codificada.to_ascii_lowercase()),
        ] {
            assert_eq!(
                rechazo(a.decidir("GET", &objetivo, &con_clave(&[]))),
                (401, "sin_clave"),
                "{objetivo}"
            );
        }
        assert_eq!(decodificar("/a%2Fb%zz%4"), b"/a/b%zz%4");
    }

    #[test]
    fn sin_clave_con_otra_clave_o_con_la_clave_en_la_direccion_es_401() {
        let a = acceso();
        let host = cab(&[("host", "127.0.0.1:4321")]);
        assert_eq!(
            rechazo(a.decidir("GET", "/api/v1/salud", &host)),
            (401, "sin_clave")
        );
        let otra = format!("Bearer {}", "f".repeat(64));
        for valor in [
            otra.as_str(),
            CLAVE,
            &format!("Basic {CLAVE}"),
            &format!("Bearer  {CLAVE}"),
            &format!("Bearer {CLAVE}x"),
            "Bearer",
            "",
        ] {
            let mut c = host.clone();
            c.push(("authorization".into(), valor.as_bytes().to_vec()));
            assert_eq!(
                rechazo(a.decidir("GET", "/api/v1/salud", &c)),
                (401, "sin_clave"),
                "{valor}"
            );
        }
        // La clave en la dirección no vale, aunque además venga bien en la cabecera.
        for objetivo in [
            format!("/api/v1/salud?clave={CLAVE}"),
            format!("/api/v1/recibos/{CLAVE}"),
        ] {
            assert_eq!(
                rechazo(a.decidir("GET", &objetivo, &host)),
                (401, "sin_clave")
            );
            assert_eq!(
                rechazo(a.decidir("GET", &objetivo, &con_clave(&[]))),
                (401, "sin_clave")
            );
        }
        let doble = con_clave(&[("authorization", &format!("Bearer {CLAVE}"))]);
        assert_eq!(rechazo(a.decidir("GET", "/", &doble)), (401, "sin_clave"));
        assert_eq!(
            a.decidir(
                "GET",
                "/",
                &cab(&[
                    ("host", "127.0.0.1:4321"),
                    ("authorization", &format!("bearer {CLAVE}"))
                ])
            ),
            Decision::Atender { origen: None }
        );
    }

    #[test]
    fn todo_lo_que_no_es_get_ni_options_es_405_con_la_clave_buena() {
        let a = acceso();
        for m in ["POST", "PUT", "DELETE", "PATCH", "HEAD", "get"] {
            assert_eq!(
                rechazo(a.decidir(m, "/api/v1/salud", &con_clave(&[]))),
                (405, "metodo_no_permitido"),
                "{m}"
            );
        }
        // Sin clave, primero la clave.
        assert_eq!(
            rechazo(a.decidir("POST", "/api/v1/salud", &cab(&[("host", "127.0.0.1:4321")]))),
            (401, "sin_clave")
        );
    }

    #[test]
    fn un_origen_de_arranque_tiene_que_ser_esquema_y_anfitrion_sin_ruta() {
        for bueno in [
            "talos://ventana",
            "http://127.0.0.1:5173",
            "app://x-y.z",
            "http://[::1]:80",
        ] {
            assert!(origen_valido(bueno), "{bueno}");
        }
        for malo in [
            "",
            "null",
            "*",
            "http://*",
            "http://a/b",
            "http://",
            "talos:ventana",
            "HTTP://a",
            "http://a b",
            "http://a?x",
            "1http://a",
        ] {
            assert!(!origen_valido(malo), "{malo}");
        }
    }

    #[test]
    fn la_comparacion_de_la_clave_solo_dice_igual_con_los_mismos_bytes() {
        assert!(iguales_en_tiempo_constante(b"abc", b"abc"));
        assert!(!iguales_en_tiempo_constante(b"abc", b"abd"));
        assert!(!iguales_en_tiempo_constante(b"abc", b"ab"));
        assert!(iguales_en_tiempo_constante(b"", b""));
    }
}
