//! Configure platform-specific PyO3 extension-module linker arguments (including
//! macOS `-undefined dynamic_lookup` for `cdylib` targets built via `cargo`).

fn main() {
    pyo3_build_config::add_extension_module_link_args();
}
