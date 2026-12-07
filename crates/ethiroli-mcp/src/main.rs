//! MCP (Model Context Protocol) stdio bridge for Ethiroli local studio API.

use std::io::{BufRead, Write};

use clap::Parser;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};

#[derive(Parser)]
#[command(name = "ethiroli-mcp", about = "Ethiroli MCP stdio server")]
struct Cli {
    #[arg(long, env = "ETHIROLI_API_URL", default_value = "http://127.0.0.1:8765")]
    api_url: String,

    #[arg(long, env = "ETHIROLI_API_TOKEN")]
    token: Option<String>,
}

#[derive(Deserialize)]
struct JsonRpcReq {
    #[serde(default)]
    id: Option<Value>,
    method: String,
    #[serde(default)]
    params: Value,
}

#[derive(Serialize)]
struct JsonRpcResp {
    jsonrpc: &'static str,
    id: Value,
    #[serde(skip_serializing_if = "Option::is_none")]
    result: Option<Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    error: Option<Value>,
}

pub fn tool_definitions() -> Value {
    json!([
        {
            "name": "list_voices",
            "description": "List available Ethiroli cloned, designed, and trained voices",
            "inputSchema": { "type": "object", "properties": {} }
        },
        {
            "name": "create_voice",
            "description": "Create a new voice profile",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "name": { "type": "string" },
                    "lang": { "type": "string", "default": "ta" }
                },
                "required": ["name"]
            }
        },
        {
            "name": "speak",
            "description": "Synthesize speech using an Ethiroli voice (supports Tamil, Hindi, Telugu, English, etc.)",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "voice": { "type": "string" },
                    "text": { "type": "string" },
                    "lang": { "type": "string", "default": "en" },
                    "model": { "type": "string" }
                },
                "required": ["voice", "text"]
            }
        },
        {
            "name": "models_status",
            "description": "Check installed TTS models, load state, and license tiers",
            "inputSchema": { "type": "object", "properties": {} }
        },
        {
            "name": "list_results",
            "description": "List synthesized audio/video outputs",
            "inputSchema": { "type": "object", "properties": {} }
        },
        {
            "name": "engine_call",
            "description": "Invoke any raw Ethiroli engine RPC method",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "method": { "type": "string" },
                    "params": { "type": "object" }
                },
                "required": ["method"]
            }
        }
    ])
}

async fn call_rpc(
    client: &reqwest::Client,
    base_url: &str,
    token: Option<&str>,
    method: &str,
    params: Value,
) -> Result<Value, String> {
    if !base_url.starts_with("http://") && !base_url.starts_with("https://") {
        return Err("API URL must start with http:// or https://".into());
    }
    let url = format!("{}/rpc", base_url.trim_end_matches('/'));
    let mut req = client.post(url).json(&json!({ "method": method, "params": params }));
    if let Some(tok) = token {
        req = req.bearer_auth(tok);
    }
    let resp = req.send().await.map_err(|e| e.to_string())?;
    let status = resp.status();
    let body: Value = resp.json().await.map_err(|e| e.to_string())?;
    if !status.is_success() {
        return Err(body.to_string());
    }
    Ok(body.get("result").cloned().unwrap_or(body))
}

async fn handle_request(
    client: &reqwest::Client,
    api_url: &str,
    token: Option<&str>,
    req: JsonRpcReq,
) -> Option<JsonRpcResp> {
    let id = req.id?;
    let resp = match req.method.as_str() {
        "initialize" => JsonRpcResp {
            jsonrpc: "2.0",
            id,
            result: Some(json!({
                "protocolVersion": "2024-11-05",
                "capabilities": { "tools": {} },
                "serverInfo": { "name": "ethiroli-mcp", "version": "0.1.0" }
            })),
            error: None,
        },
        "tools/list" => JsonRpcResp {
            jsonrpc: "2.0",
            id,
            result: Some(json!({ "tools": tool_definitions() })),
            error: None,
        },
        "tools/call" => {
            let name = req.params["name"].as_str().unwrap_or("");
            let args = req.params.get("arguments").cloned().unwrap_or_else(|| json!({}));
            let (method, params) = match name {
                "list_voices" => ("voices.list", json!({})),
                "create_voice" => ("voices.create", args),
                "speak" => ("tts.generate", args),
                "models_status" => ("models.status", json!({})),
                "list_results" => ("outputs.list", json!({})),
                "engine_call" => (
                    args["method"].as_str().unwrap_or("hello"),
                    args.get("params").cloned().unwrap_or_else(|| json!({})),
                ),
                other => {
                    return Some(JsonRpcResp {
                        jsonrpc: "2.0",
                        id,
                        result: None,
                        error: Some(json!({ "code": -32601, "message": format!("Unknown tool: {other}") })),
                    });
                }
            };
            match call_rpc(client, api_url, token, method, params).await {
                Ok(val) => JsonRpcResp {
                    jsonrpc: "2.0",
                    id,
                    result: Some(json!({
                        "content": [{ "type": "text", "text": val.to_string() }]
                    })),
                    error: None,
                },
                Err(err) => JsonRpcResp {
                    jsonrpc: "2.0",
                    id,
                    result: Some(json!({
                        "isError": true,
                        "content": [{ "type": "text", "text": err }]
                    })),
                    error: None,
                },
            }
        }
        _ => JsonRpcResp {
            jsonrpc: "2.0",
            id,
            result: None,
            error: Some(json!({ "code": -32601, "message": "Method not found" })),
        },
    };
    Some(resp)
}

#[tokio::main]
async fn main() -> anyhow::Result<()> {
    let cli = Cli::parse();
    let client = reqwest::Client::new();
    let stdin = std::io::stdin();
    let mut stdout = std::io::stdout();

    for line in stdin.lock().lines().map_while(Result::ok) {
        if line.trim().is_empty() {
            continue;
        }
        let Ok(req) = serde_json::from_str::<JsonRpcReq>(&line) else {
            continue;
        };
        if let Some(resp) = handle_request(&client, &cli.api_url, cli.token.as_deref(), req).await {
            let raw = serde_json::to_string(&resp)?;
            writeln!(stdout, "{raw}")?;
            stdout.flush()?;
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn initialize_and_list_tools() {
        let client = reqwest::Client::new();
        let init = handle_request(
            &client,
            "http://127.0.0.1:8765",
            None,
            JsonRpcReq {
                id: Some(json!(1)),
                method: "initialize".into(),
                params: json!({}),
            },
        )
        .await
        .unwrap();
        assert!(init.result.unwrap()["serverInfo"]["name"] == "ethiroli-mcp");

        let list = handle_request(
            &client,
            "http://127.0.0.1:8765",
            None,
            JsonRpcReq {
                id: Some(json!(2)),
                method: "tools/list".into(),
                params: json!({}),
            },
        )
        .await
        .unwrap();
        let tools = list.result.unwrap()["tools"].as_array().unwrap().len();
        assert_eq!(tools, 6);
    }
}
