use serde::Serialize;
use std::time::Duration;
use tauri::{AppHandle, Manager, State};
use tauri_plugin_shell::{
    process::{CommandChild, CommandEvent},
    ShellExt,
};
use tokio::sync::Mutex;

#[derive(Clone, Serialize)]
struct Connection {
    port: u16,
    token: String,
}

#[derive(Default)]
struct Sidecar(Mutex<Option<(Connection, CommandChild)>>);

#[tauri::command]
async fn local_api(app: AppHandle, sidecar: State<'_, Sidecar>) -> Result<Connection, String> {
    let mut process = sidecar.0.lock().await;
    if let Some((connection, _)) = process.as_ref() {
        return Ok(connection.clone());
    }

    let token = uuid::Uuid::new_v4().to_string();
    let (mut events, child) = app
        .shell()
        .sidecar("local-api")
        .map_err(|error| format!("Local API binary unavailable: {error}"))?
        .env("AGENT_SIDECAR_TOKEN", &token)
        .spawn()
        .map_err(|error| format!("Local API failed to start: {error}"))?;
    let port = tokio::time::timeout(Duration::from_secs(30), async {
        while let Some(event) = events.recv().await {
            match event {
                CommandEvent::Stdout(line) => {
                    if let Some(port) = String::from_utf8_lossy(&line)
                        .trim()
                        .strip_prefix("AGENT_PORT=")
                        .and_then(|value| value.parse::<u16>().ok())
                    {
                        return Ok(port);
                    }
                }
                CommandEvent::Terminated(status) => {
                    return Err(format!("Local API exited before startup: {status:?}"));
                }
                CommandEvent::Error(error) => return Err(format!("Local API error: {error}")),
                _ => {}
            }
        }
        Err("Local API closed its output before startup".into())
    })
    .await;

    let port = match port {
        Ok(Ok(port)) => port,
        outcome => {
            let _ = child.kill();
            return Err(match outcome {
                Ok(Err(error)) => error,
                _ => "Local API startup timed out".into(),
            });
        }
    };

    let connection = Connection { port, token };
    *process = Some((connection.clone(), child));
    tauri::async_runtime::spawn(async move {
        while let Some(event) = events.recv().await {
            if matches!(event, CommandEvent::Terminated(_)) {
                break;
            }
        }
        *app.state::<Sidecar>().0.lock().await = None;
    });
    Ok(connection)
}

pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .manage(Sidecar::default())
        .invoke_handler(tauri::generate_handler![local_api])
        .build(tauri::generate_context!())
        .expect("Failed to initialize Agent Orbit")
        .run(|app, event| {
            if let tauri::RunEvent::Exit = event {
                let state = app.state::<Sidecar>();
                if let Ok(mut process) = state.0.try_lock() {
                    if let Some((_, child)) = process.take() {
                        let _ = child.kill();
                    }
                };
            }
        });
}
