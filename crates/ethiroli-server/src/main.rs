//! Headless HTTP & OpenAI-compatible server for Ethiroli.

use std::net::SocketAddr;
use std::path::PathBuf;
use std::sync::Arc;

use anyhow::Context;
use clap::{Parser, Subcommand};
use ethiroli_api::hub::EngineHub;
use ethiroli_api::{ApiState, build_router, check_bind, token};
use ethiroli_supervisor::EngineLaunchConfig;
use tokio::net::TcpListener;

#[derive(Parser)]
#[command(name = "ethiroli-server", about = "Ethiroli headless local API server")]
struct Cli {
    #[command(subcommand)]
    cmd: Option<Cmd>,

    #[arg(long, default_value = "127.0.0.1:8765")]
    bind: SocketAddr,

    #[arg(long, env = "ETHIROLI_DATA", default_value = "./data")]
    data_dir: PathBuf,

    #[arg(long, env = "ETHIROLI_PYTHON", default_value = "python3")]
    python: PathBuf,

    #[arg(long, env = "ETHIROLI_ENGINE_SRC", default_value = "./engine/src")]
    engine_src: PathBuf,

    #[arg(long, env = "ETHIROLI_RUNTIME")]
    runtime: Option<PathBuf>,

    #[arg(long)]
    require_token: bool,

    #[arg(long, default_value_t = 2048)]
    max_upload_mb: usize,
}

#[derive(Subcommand)]
enum Cmd {
    /// Manage API bearer tokens
    Token {
        #[arg(value_enum)]
        action: TokenAction,
    },
}

#[derive(clap::ValueEnum, Clone)]
enum TokenAction {
    Show,
    New,
}

#[tokio::main]
async fn main() -> anyhow::Result<()> {
    tracing_subscriber::fmt::init();
    let cli = Cli::parse();
    let token_path = cli.data_dir.join("api").join("token");

    if let Some(Cmd::Token { action }) = cli.cmd {
        match action {
            TokenAction::Show => {
                if token_path.is_file() {
                    println!("{}", std::fs::read_to_string(&token_path)?.trim());
                } else {
                    eprintln!("No token at {}", token_path.display());
                    std::process::exit(1);
                }
            }
            TokenAction::New => {
                let tok = token::generate().map_err(|e| anyhow::anyhow!("generate token: {e}"))?;
                token::write_private(&token_path, &tok)?;
                println!("{tok}");
            }
        }
        return Ok(());
    }

    let bearer = std::env::var("ETHIROLI_API_TOKEN").ok().or_else(|| {
        if cli.require_token {
            if let Ok(existing) = std::fs::read_to_string(&token_path) {
                let trimmed = existing.trim().to_owned();
                if !trimmed.is_empty() {
                    return Some(trimmed);
                }
            }
            let tok = token::generate().expect("random token");
            token::write_private(&token_path, &tok).expect("write token");
            Some(tok)
        } else {
            None
        }
    });

    check_bind(cli.bind, bearer.as_deref()).map_err(anyhow::Error::msg)?;

    let hub = EngineHub::spawn(EngineLaunchConfig {
        python: cli.python,
        engine_src: cli.engine_src,
        data_dir: cli.data_dir.clone(),
        runtime_toml: cli.runtime,
    })
    .context("spawn ethiroli engine")?;

    let state = ApiState {
        hub: Some(Arc::clone(&hub)),
        data_dir: cli.data_dir,
        bearer_token: bearer,
        max_upload_bytes: cli.max_upload_mb.saturating_mul(1024 * 1024),
    };

    let listener = TcpListener::bind(cli.bind).await?;
    tracing::info!("Ethiroli API listening on http://{}", cli.bind);

    axum::serve(listener, build_router(state))
        .with_graceful_shutdown(shutdown_signal())
        .await?;

    hub.shutdown();
    Ok(())
}

async fn shutdown_signal() {
    let _ = tokio::signal::ctrl_c().await;
}
