#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::path::PathBuf;
use std::process::Command;
use std::sync::Mutex;
use tauri::Manager;

fn hidden(command: &mut Command) {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000);
    }
}

fn resource_root(app: &tauri::AppHandle) -> Result<PathBuf, String> {
    let mut candidates = vec![
        app.path()
            .resource_dir()
            .map_err(|e| e.to_string())?
            .join("runtime"),
        std::env::current_exe()
            .map_err(|e| e.to_string())?
            .parent()
            .ok_or("Application directory is unavailable.")?
            .join("runtime"),
    ];
    if let Some(path) = std::env::var_os("LEORNIAN_RESOURCE_DIRECTORY") {
        candidates.insert(0, PathBuf::from(path));
    }
    if cfg!(debug_assertions) {
        let source = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
        if let Some(root) = source.ancestors().nth(3) {
            candidates.push(root.join(".local/windows-product/runtime"));
        }
    }
    candidates
        .into_iter()
        .find(|path| path.join("runtime.json").is_file())
        .ok_or_else(|| "应用专用运行包缺失；请使用包含 runtime 目录的完整本机发行包。".to_owned())
}

fn run_services(app: &tauri::AppHandle, action: &str) -> Result<serde_json::Value, String> {
    let resources = resource_root(app)?;
    let mut command = Command::new(resources.join("python/python.exe"));
    command
        .args([
            "-m",
            "leornian.bootstrap.product_desktop",
            action,
            "--resources",
        ])
        .arg(&resources)
        .arg("--client-pid")
        .arg(std::process::id().to_string())
        .current_dir(&resources)
        .env("PYTHONDONTWRITEBYTECODE", "1");
    hidden(&mut command);
    let output = command.output().map_err(|e| e.to_string())?;
    let body: serde_json::Value = serde_json::from_slice(&output.stdout)
        .map_err(|_| "本机服务管理器没有返回完整状态。".to_owned())?;
    if !output.status.success() {
        return Err(body["error"]
            .as_str()
            .unwrap_or("本机服务操作未完成。")
            .to_owned());
    }
    Ok(body)
}

#[tauri::command]
async fn local_services(
    app: tauri::AppHandle,
    action: String,
) -> Result<serde_json::Value, String> {
    tauri::async_runtime::spawn_blocking(move || match action.as_str() {
        "start" => {
            let state = app.state::<Mutex<bool>>();
            let mut attached = state.lock().map_err(|e| e.to_string())?;
            let result = run_services(&app, "start")?;
            *attached = true;
            Ok(result)
        }
        "status" | "prepare_runner" | "enable_wsl" => run_services(&app, &action),
        _ => Err("Unsupported local service action.".to_owned()),
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn choose_local_work(directory: bool) -> Result<Option<PathBuf>, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let picker = rfd::FileDialog::new();
        if directory {
            picker.pick_folder()
        } else {
            picker.pick_file()
        }
    })
    .await
    .map_err(|e| e.to_string())
}

fn main() {
    tauri::Builder::default()
        .manage(Mutex::new(false))
        .invoke_handler(tauri::generate_handler![local_services, choose_local_work])
        .build(tauri::generate_context!())
        .expect("Leornian desktop failed to start")
        .run(|app, event| {
            if let tauri::RunEvent::Exit = event {
                if app.state::<Mutex<bool>>().lock().is_ok_and(|value| *value) {
                    let _ = run_services(app, "release");
                }
            }
        });
}
