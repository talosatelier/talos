//! `talos-ventana --proyecto <carpeta> [--estado <carpeta>] [--origen <origen>]… [--puerto <n>]`: servidor local de
//! solo lectura para la ventana de TALOS (`contracts/ventana/README.md`). Escribe una línea JSON en la salida estándar
//! al estar listo y nada más por ahí; sale con 0 al cerrarse su entrada estándar o con SIGTERM/SIGINT, y con 2 si la
//! configuración no vale.

fn main() {
    std::process::exit(talos_ventana::arranque::principal());
}
