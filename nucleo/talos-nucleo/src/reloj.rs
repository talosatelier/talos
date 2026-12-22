//! «Ahora» sale de aquí y solo de aquí, con su zona horaria. El latido usa además el reloj monótono del sistema,
//! que no salta con NTP ni cuenta el tiempo suspendido. Las duraciones dentro de un proceso se miden con `Instant`.

use std::time::{SystemTime, UNIX_EPOCH};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Ahora {
    /// Milisegundos desde 1970-01-01T00:00:00Z.
    pub unix_ms: i64,
    /// Desfase de la zona horaria local respecto a UTC, en segundos (Madrid en invierno: 3600).
    pub desfase_s: i32,
}

pub trait Reloj: Send + Sync {
    fn ahora(&self) -> Ahora;
    /// Milisegundos de `CLOCK_MONOTONIC`: comparables entre procesos del mismo arranque del sistema.
    fn monotono_ms(&self) -> i64;
}

/// `true` si el latido (monótono) tiene más de `max`. Si el reloj «retrocede» (otro arranque), no es viejo: de un
/// supervisor de otro arranque ya se encarga el cerrojo, que el sistema suelta al morir.
pub fn latido_viejo(latido_ms: i64, ahora_ms: i64, max: std::time::Duration) -> bool {
    ahora_ms - latido_ms > max.as_millis() as i64
}

/// El reloj del sistema con la zona horaria local (`TZ` o `/etc/localtime`).
pub struct RelojSistema;

impl Reloj for RelojSistema {
    fn ahora(&self) -> Ahora {
        let unix_ms = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_millis() as i64)
            .unwrap_or(0);
        Ahora {
            unix_ms,
            desfase_s: desfase_local(unix_ms.div_euclid(1000)),
        }
    }

    fn monotono_ms(&self) -> i64 {
        // SAFETY: `clock_gettime` solo escribe en `t`, que es nuestro.
        let mut t: libc::timespec = unsafe { std::mem::zeroed() };
        if unsafe { libc::clock_gettime(libc::CLOCK_MONOTONIC, &mut t) } != 0 {
            return 0;
        }
        t.tv_sec * 1000 + t.tv_nsec / 1_000_000
    }
}

/// Un reloj parado, para pruebas.
pub struct RelojFijo(pub Ahora);

impl Reloj for RelojFijo {
    fn ahora(&self) -> Ahora {
        self.0
    }

    fn monotono_ms(&self) -> i64 {
        self.0.unix_ms
    }
}

extern "C" {
    // POSIX; la crate `libc` no la expone.
    fn tzset();
}

fn desfase_local(unix_s: i64) -> i32 {
    // SAFETY: `tzset` lee `TZ`; `localtime_r` solo escribe en `tm`, que es nuestro.
    unsafe {
        tzset();
        let t: libc::time_t = unix_s as libc::time_t;
        let mut tm: libc::tm = std::mem::zeroed();
        if libc::localtime_r(&t, &mut tm).is_null() {
            return 0;
        }
        tm.tm_gmtoff as i32
    }
}

impl Ahora {
    /// ISO 8601 con milisegundos y zona: `2026-11-28T20:15:03.123+01:00`.
    pub fn iso8601(&self) -> String {
        let local_ms = self.unix_ms + i64::from(self.desfase_s) * 1000;
        let dias = local_ms.div_euclid(86_400_000);
        let ms_del_dia = local_ms.rem_euclid(86_400_000);
        let (anio, mes, dia) = civil_desde_dias(dias);
        let (h, min, s, ms) = (
            ms_del_dia / 3_600_000,
            (ms_del_dia / 60_000) % 60,
            (ms_del_dia / 1000) % 60,
            ms_del_dia % 1000,
        );
        let signo = if self.desfase_s < 0 { '-' } else { '+' };
        let desfase = self.desfase_s.unsigned_abs();
        format!(
            "{anio:04}-{mes:02}-{dia:02}T{h:02}:{min:02}:{s:02}.{ms:03}{signo}{:02}:{:02}",
            desfase / 3600,
            (desfase / 60) % 60
        )
    }
}

/// Fecha civil (proléptica gregoriana) a partir de días desde 1970-01-01 (algoritmo de H. Hinnant).
fn civil_desde_dias(dias: i64) -> (i64, u32, u32) {
    let z = dias + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z.rem_euclid(146_097);
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let dia = (doy - (153 * mp + 2) / 5 + 1) as u32;
    let mes = if mp < 10 { mp + 3 } else { mp - 9 } as u32;
    let anio = yoe + era * 400 + i64::from(mes <= 2);
    (anio, mes, dia)
}

#[cfg(test)]
mod pruebas {
    use super::*;

    #[test]
    fn la_hora_sale_en_iso_8601_con_su_zona() {
        // 2026-11-28T19:15:03.123Z
        let a = Ahora {
            unix_ms: 1_795_893_303_123,
            desfase_s: 3600,
        };
        assert_eq!(a.iso8601(), "2026-11-28T20:15:03.123+01:00");
        let b = Ahora {
            unix_ms: 1_795_893_303_123,
            desfase_s: -(3 * 3600 + 1800),
        };
        assert_eq!(b.iso8601(), "2026-11-28T15:45:03.123-03:30");
    }

    #[test]
    fn el_cambio_de_dia_lo_pone_la_zona_no_utc() {
        // 2026-03-31T23:30:00Z es ya 1 de abril en Madrid (horario de verano, +02:00).
        let a = Ahora {
            unix_ms: 1_774_999_800_000,
            desfase_s: 7200,
        };
        assert_eq!(a.iso8601(), "2026-04-01T01:30:00.000+02:00");
    }

    #[test]
    fn fechas_limite_del_calendario() {
        assert_eq!(
            Ahora {
                unix_ms: 0,
                desfase_s: 0
            }
            .iso8601(),
            "1970-01-01T00:00:00.000+00:00"
        );
        assert_eq!(civil_desde_dias(-1), (1969, 12, 31));
        assert_eq!(civil_desde_dias(11_016), (2000, 2, 29));
        assert_eq!(civil_desde_dias(20_513), (2026, 3, 1));
    }

    #[test]
    fn el_reloj_monotono_del_sistema_no_va_hacia_atras_y_avanza() {
        let a = RelojSistema.monotono_ms();
        std::thread::sleep(std::time::Duration::from_millis(20));
        let b = RelojSistema.monotono_ms();
        assert!(b >= a + 15, "{a} → {b}");
    }

    #[test]
    fn un_latido_es_viejo_solo_si_pasa_del_maximo_en_tiempo_monotono() {
        let max = std::time::Duration::from_secs(60);
        assert!(!latido_viejo(10_000, 69_999, max));
        assert!(latido_viejo(10_000, 70_001, max));
        // Un reloj monótono que «retrocede» (otro arranque del sistema) nunca da un latido viejo.
        assert!(!latido_viejo(70_000, 10_000, max));
    }

    #[test]
    fn el_reloj_del_sistema_da_una_hora_con_forma_iso() {
        let texto = RelojSistema.ahora().iso8601();
        assert_eq!(
            texto.len(),
            "2026-11-28T20:15:03.123+01:00".len(),
            "{texto}"
        );
        assert_eq!(&texto[10..11], "T");
    }
}
