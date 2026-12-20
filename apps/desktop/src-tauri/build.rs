fn main() {
    tauri_build::try_build(
        tauri_build::Attributes::new()
            .app_manifest(tauri_build::AppManifest::new().commands(&[
                "local_services",
                "choose_local_work",
            ])),
    )
    .expect("Could not build the Leornian desktop permissions")
}
