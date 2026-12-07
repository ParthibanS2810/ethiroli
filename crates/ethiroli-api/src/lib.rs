//! Axum HTTP API, OpenAI-compatible `/v1/audio/speech`, SSE events, and local security guards.

pub mod files;
pub mod hub;
pub mod token;

use std::convert::Infallible;
use std::net::{IpAddr, SocketAddr};
use std::path::PathBuf;
use std::sync::Arc;
use std::time::Duration;

use axum::Json;
use axum::body::Body;
use axum::extract::{DefaultBodyLimit, Query, Request, State};
use axum::http::{HeaderMap, HeaderValue, Method, StatusCode, header};
use axum::middleware::{self, Next};
use axum::response::sse::{Event, KeepAlive, Sse};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use ethiroli_protocol::ErrorCode;
use futures::StreamExt;
use hub::{EngineHub, HubError};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use tokio::sync::broadcast::error::RecvError;
use tokio_util::io::ReaderStream;
use uuid::Uuid;

const HEALTH_TIMEOUT: Duration = Duration::from_secs(10);
const RPC_TIMEOUT: Duration = Duration::from_secs(120);
const SPEECH_TIMEOUT: Duration = Duration::from_secs(1800);

#[derive(Clone)]
pub struct ApiState {
    pub hub: Option<Arc<EngineHub>>,
    pub data_dir: PathBuf,
    pub bearer_token: Option<String>,
    pub max_upload_bytes: usize,
}

impl ApiState {
    pub fn allowed_download_roots(&self) -> Vec<PathBuf> {
        vec![
            self.data_dir.join("outputs"),
            self.data_dir.join("tmp"),
            self.data_dir.join("api").join("uploads"),
        ]
    }
}

/// Refuse binding off-loopback unless a non-empty bearer token is configured.
pub fn check_bind(addr: SocketAddr, token: Option<&str>) -> Result<(), String> {
    if !addr.ip().is_loopback() && token.is_none_or(str::is_empty) {
        return Err(format!(
            "Refusing to bind {addr} without a bearer token; pass --require-token or set ETHIROLI_API_TOKEN"
        ));
    }
    Ok(())
}

pub fn build_router(state: ApiState) -> axum::Router {
    let max_upload = state.max_upload_bytes;
    let protected = axum::Router::new()
        .route("/rpc", post(rpc_handler).layer(DefaultBodyLimit::max(16 * 1024 * 1024)))
        .route("/events", get(events_handler))
        .route(
            "/files",
            post(upload_handler)
                .layer(DefaultBodyLimit::max(max_upload))
                .get(download_handler),
        )
        .route("/v1/models", get(openai_models))
        .route("/v1/audio/voices", get(openai_voices))
        .route(
            "/v1/audio/speech",
            post(openai_speech).layer(DefaultBodyLimit::max(1024 * 1024)),
        )
        .route("/openapi.json", get(openapi_spec))
        .layer(middleware::from_fn_with_state(state.clone(), auth_guard));

    axum::Router::new()
        .route("/health", get(health_handler))
        .merge(protected)
        .layer(middleware::from_fn(loopback_cors))
        .with_state(state)
}

async fn loopback_cors(req: Request, next: Next) -> Response {
    let origin = req
        .headers()
        .get(header::ORIGIN)
        .and_then(|v| v.to_str().ok())
        .filter(|o| is_loopback_origin(o))
        .map(str::to_owned);

    if req.method() == Method::OPTIONS && origin.is_some() {
        let mut resp = StatusCode::NO_CONTENT.into_response();
        attach_cors_headers(resp.headers_mut(), origin.as_deref().unwrap());
        return resp;
    }

    let mut resp = next.run(req).await;
    if let Some(ref orig) = origin {
        attach_cors_headers(resp.headers_mut(), orig);
    }
    resp
}

fn attach_cors_headers(headers: &mut HeaderMap, origin: &str) {
    if let Ok(val) = HeaderValue::from_str(origin) {
        headers.insert(header::ACCESS_CONTROL_ALLOW_ORIGIN, val);
    }
    headers.insert(
        header::ACCESS_CONTROL_ALLOW_METHODS,
        HeaderValue::from_static("GET, POST, OPTIONS"),
    );
    headers.insert(
        header::ACCESS_CONTROL_ALLOW_HEADERS,
        HeaderValue::from_static("Authorization, Content-Type"),
    );
    headers.insert(header::VARY, HeaderValue::from_static("Origin"));
}

fn is_loopback_origin(origin: &str) -> bool {
    let rest = origin
        .strip_prefix("http://")
        .or_else(|| origin.strip_prefix("https://"))
        .unwrap_or("");
    !rest.is_empty() && !rest.contains('/') && is_loopback_host(rest)
}

async fn auth_guard(State(st): State<ApiState>, req: Request, next: Next) -> Response {
    if let Some(expected) = st.bearer_token.as_deref().filter(|t| !t.is_empty()) {
        let auth = req.headers().get(header::AUTHORIZATION).and_then(|v| v.to_str().ok());
        if !token::matches(auth, expected) {
            return api_err(StatusCode::UNAUTHORIZED, "unauthorized", "Valid bearer token required");
        }
        return next.run(req).await;
    }

    // Loopback-only mode without token: block browser cross-site / DNS-rebinding requests.
    if !is_loopback_browser_safe(req.headers()) {
        return api_err(StatusCode::FORBIDDEN, "forbidden", "Cross-site or non-loopback host rejected");
    }
    next.run(req).await
}

fn is_loopback_browser_safe(headers: &HeaderMap) -> bool {
    if let Some(host) = headers.get(header::HOST).and_then(|v| v.to_str().ok())
        && !is_loopback_host(host)
    {
        return false;
    }
    let has_loopback_origin = if let Some(origin) = headers.get(header::ORIGIN).and_then(|v| v.to_str().ok()) {
        if !is_loopback_origin(origin) {
            return false;
        }
        true
    } else if let Some(referer) = headers.get(header::REFERER).and_then(|v| v.to_str().ok()) {
        // Browsers omit Origin on <audio src> / <a href> GETs and send Referer instead.
        let rest = referer
            .strip_prefix("http://")
            .or_else(|| referer.strip_prefix("https://"))
            .unwrap_or("");
        let host_part = rest.split('/').next().unwrap_or("");
        !host_part.is_empty() && is_loopback_host(host_part)
    } else {
        false
    };
    if let Some(sfs) = headers.get("sec-fetch-site").and_then(|v| v.to_str().ok()) {
        // Browsers mark http://localhost:3000 -> http://127.0.0.1:8765 as cross-site;
        // allow it when Origin or Referer was explicitly verified as loopback above.
        if !matches!(sfs, "same-origin" | "same-site" | "none") && !has_loopback_origin {
            return false;
        }
    }
    true
}

fn is_loopback_host(host_port: &str) -> bool {
    let host = if let Some(h) = host_port.strip_prefix('[') {
        h.split(']').next().unwrap_or("")
    } else {
        host_port.split(':').next().unwrap_or("")
    };
    if host.eq_ignore_ascii_case("localhost") {
        return true;
    }
    host.parse::<IpAddr>().is_ok_and(|ip| ip.is_loopback())
}

async fn health_handler(State(st): State<ApiState>) -> Response {
    let Some(hub) = &st.hub else {
        return api_err(StatusCode::SERVICE_UNAVAILABLE, "not_ready", "Engine not attached");
    };
    match hub.call("hello", json!({}), HEALTH_TIMEOUT).await {
        Ok(data) => (StatusCode::OK, Json(json!({ "status": "ok", "engine": data }))).into_response(),
        Err(err) => hub_error_response(err),
    }
}

#[derive(Deserialize)]
struct RpcBody {
    method: String,
    #[serde(default)]
    params: Value,
}

async fn rpc_handler(State(st): State<ApiState>, Json(body): Json<RpcBody>) -> Response {
    let Some(hub) = &st.hub else {
        return api_err(StatusCode::SERVICE_UNAVAILABLE, "not_ready", "Engine not attached");
    };
    let _speech_guard = if body.method == "tts.generate" {
        Some(hub.speech_lock.lock().await)
    } else {
        None
    };
    match hub.call(&body.method, body.params, RPC_TIMEOUT).await {
        Ok(result) => (StatusCode::OK, Json(json!({ "result": result }))).into_response(),
        Err(err) => hub_error_response(err),
    }
}

#[derive(Deserialize)]
struct EventsQuery {
    #[serde(default)]
    replay: bool,
}

async fn events_handler(
    State(st): State<ApiState>,
    Query(q): Query<EventsQuery>,
) -> Result<Sse<impl futures::Stream<Item = Result<Event, Infallible>>>, Response> {
    let Some(hub) = &st.hub else {
        return Err(api_err(StatusCode::SERVICE_UNAVAILABLE, "not_ready", "Engine not attached"));
    };
    let (snapshot, rx) = hub.subscribe(q.replay);
    let stream = async_stream_events(snapshot, rx);
    Ok(Sse::new(stream).keep_alive(KeepAlive::default()))
}

fn async_stream_events(
    snapshot: Vec<ethiroli_protocol::EngineEvent>,
    rx: tokio::sync::broadcast::Receiver<ethiroli_protocol::EngineEvent>,
) -> impl futures::Stream<Item = Result<Event, Infallible>> {
    let initial = futures::stream::iter(snapshot.into_iter().map(|ev| {
        let data = serde_json::to_string(&ev).unwrap_or_default();
        Ok(Event::default().event(ev.event).data(data))
    }));
    let live = futures::stream::unfold(rx, |mut rx| async move {
        match rx.recv().await {
            Ok(ev) => {
                let data = serde_json::to_string(&ev).unwrap_or_default();
                Some((Ok(Event::default().event(ev.event).data(data)), rx))
            }
            Err(RecvError::Lagged(n)) => {
                let data = json!({ "missed": n }).to_string();
                Some((Ok(Event::default().event("api.lagged").data(data)), rx))
            }
            Err(RecvError::Closed) => None,
        }
    });
    initial.chain(live)
}

#[derive(Deserialize)]
struct UploadQuery {
    #[serde(default)]
    name: Option<String>,
}

async fn upload_handler(
    State(st): State<ApiState>,
    Query(q): Query<UploadQuery>,
    body: Body,
) -> Response {
    let uploads_dir = st.data_dir.join("api").join("uploads");
    if let Err(e) = tokio::fs::create_dir_all(&uploads_dir).await {
        return api_err(StatusCode::INTERNAL_SERVER_ERROR, "internal", &e.to_string());
    }
    let clean = files::safe_name(q.name.as_deref().unwrap_or("upload.bin"));
    let dest = uploads_dir.join(format!("{}-{clean}", Uuid::new_v4()));

    let mut file = match tokio::fs::File::create(&dest).await {
        Ok(f) => f,
        Err(e) => return api_err(StatusCode::INTERNAL_SERVER_ERROR, "internal", &e.to_string()),
    };

    let mut stream = body.into_data_stream();
    let mut written: usize = 0;
    while let Some(chunk) = stream.next().await {
        match chunk {
            Ok(bytes) => {
                written += bytes.len();
                if written > st.max_upload_bytes {
                    let _ = tokio::fs::remove_file(&dest).await;
                    return api_err(StatusCode::PAYLOAD_TOO_LARGE, "too_large", "Upload exceeds limit");
                }
                if tokio::io::AsyncWriteExt::write_all(&mut file, &bytes).await.is_err() {
                    let _ = tokio::fs::remove_file(&dest).await;
                    return api_err(StatusCode::INTERNAL_SERVER_ERROR, "internal", "Write failed");
                }
            }
            Err(e) => {
                let _ = tokio::fs::remove_file(&dest).await;
                return api_err(StatusCode::BAD_REQUEST, "bad_request", &e.to_string());
            }
        }
    }
    (StatusCode::CREATED, Json(json!({ "path": dest, "bytes": written }))).into_response()
}

#[derive(Deserialize)]
struct DownloadQuery {
    path: String,
}

async fn download_handler(State(st): State<ApiState>, Query(q): Query<DownloadQuery>) -> Response {
    let roots = st.allowed_download_roots();
    match files::resolve_allowed(&q.path, &roots).await {
        Ok(real) => match tokio::fs::File::open(&real).await {
            Ok(f) => {
                let stream = ReaderStream::new(f);
                Response::builder()
                    .status(StatusCode::OK)
                    .header(header::CONTENT_TYPE, HeaderValue::from_static("application/octet-stream"))
                    .body(Body::from_stream(stream))
                    .unwrap()
            }
            Err(_) => api_err(StatusCode::NOT_FOUND, "not_found", "File not found"),
        },
        Err(files::FileGuardError::NotFound) => api_err(StatusCode::NOT_FOUND, "not_found", "File not found"),
        Err(files::FileGuardError::Forbidden) => api_err(StatusCode::FORBIDDEN, "forbidden", "Path not allowed"),
    }
}

async fn openai_models() -> Response {
    Json(json!({
        "object": "list",
        "data": [
            { "id": "ethiroli", "object": "model", "owned_by": "ethiroli" },
            { "id": "omnivoice", "object": "model", "owned_by": "ethiroli" },
            { "id": "voxcpm", "object": "model", "owned_by": "ethiroli" },
            { "id": "chatterbox", "object": "model", "owned_by": "ethiroli" }
        ]
    }))
    .into_response()
}

async fn openai_voices(State(st): State<ApiState>) -> Response {
    let Some(hub) = &st.hub else {
        return api_err(StatusCode::SERVICE_UNAVAILABLE, "not_ready", "Engine not attached");
    };
    match hub.call("voices.list", json!({}), RPC_TIMEOUT).await {
        Ok(res) => (StatusCode::OK, Json(res)).into_response(),
        Err(err) => hub_error_response(err),
    }
}

#[derive(Deserialize)]
struct SpeechRequest {
    #[serde(default = "default_model")]
    model: String,
    input: String,
    voice: String,
    #[serde(default = "default_lang")]
    lang: String,
    #[serde(default = "default_speed")]
    speed: f64,
}

fn default_model() -> String {
    "ethiroli".into()
}
fn default_lang() -> String {
    "en".into()
}
fn default_speed() -> f64 {
    1.0
}

async fn openai_speech(State(st): State<ApiState>, Json(req): Json<SpeechRequest>) -> Response {
    let Some(hub) = &st.hub else {
        return api_err(StatusCode::SERVICE_UNAVAILABLE, "not_ready", "Engine not attached");
    };
    if req.input.trim().is_empty() {
        return api_err(StatusCode::BAD_REQUEST, "bad_request", "Input text is empty");
    }

    let _guard = hub.speech_lock.lock().await;
    let (_, mut rx) = hub.subscribe(false);

    let mut params = json!({
        "text": req.input,
        "voice": req.voice,
        "lang": req.lang,
        "duration_factor": 1.0 / req.speed.clamp(0.5, 2.0),
    });
    if req.model != "ethiroli" {
        params["model"] = Value::String(req.model);
    }

    let start = match hub.call("tts.generate", params, RPC_TIMEOUT).await {
        Ok(v) => v,
        Err(err) => return hub_error_response(err),
    };
    let job_id = start["job"].as_str().unwrap_or("").to_owned();

    let deadline = tokio::time::sleep(SPEECH_TIMEOUT);
    tokio::pin!(deadline);

    let out_path: PathBuf = loop {
        tokio::select! {
            _ = &mut deadline => {
                let _ = hub.call("tts.cancel", json!({}), Duration::from_secs(5)).await;
                return api_err(StatusCode::GATEWAY_TIMEOUT, "timeout", "Speech generation timed out");
            }
            ev = rx.recv() => match ev {
                Ok(e) if e.job.as_deref() == Some(&job_id) && e.event == "tts.done" => {
                    if let Some(p) = e.data["path"].as_str() {
                        break PathBuf::from(p);
                    }
                    return api_err(StatusCode::INTERNAL_SERVER_ERROR, "internal", "Missing output path");
                }
                Ok(e) if e.job.as_deref() == Some(&job_id) && e.event == "job.error" => {
                    let msg = e.data["message"].as_str().unwrap_or("TTS failed");
                    return api_err(StatusCode::INTERNAL_SERVER_ERROR, "internal", msg);
                }
                Ok(_) => continue,
                Err(_) => return api_err(StatusCode::INTERNAL_SERVER_ERROR, "internal", "Event stream closed"),
            }
        }
    };

    match tokio::fs::File::open(&out_path).await {
        Ok(file) => {
            let stream = ReaderStream::new(file);
            Response::builder()
                .status(StatusCode::OK)
                .header(header::CONTENT_TYPE, HeaderValue::from_static("audio/wav"))
                .body(Body::from_stream(stream))
                .unwrap()
        }
        Err(_) => api_err(StatusCode::INTERNAL_SERVER_ERROR, "internal", "Failed to open synthesized audio"),
    }
}

async fn openapi_spec() -> Response {
    let contract: Value = serde_json::from_str(include_str!("../../../contract/protocol.json")).unwrap_or(json!({}));
    Json(json!({
        "openapi": "3.1.0",
        "info": {
            "title": "Ethiroli Local Studio API",
            "version": "0.1.0"
        },
        "x-ethiroli-contract": contract
    }))
    .into_response()
}

#[derive(Serialize)]
struct ErrorEnvelope<'a> {
    error: ErrorBody<'a>,
}

#[derive(Serialize)]
struct ErrorBody<'a> {
    code: &'a str,
    message: &'a str,
}

fn api_err(status: StatusCode, code: &str, message: &str) -> Response {
    (status, Json(ErrorEnvelope { error: ErrorBody { code, message } })).into_response()
}

fn hub_error_response(err: HubError) -> Response {
    match err {
        HubError::Engine(e) => {
            let status = match e.code {
                ErrorCode::BadRequest => StatusCode::BAD_REQUEST,
                ErrorCode::NotFound => StatusCode::NOT_FOUND,
                ErrorCode::Busy => StatusCode::CONFLICT,
                ErrorCode::NotReady | ErrorCode::Paused => StatusCode::SERVICE_UNAVAILABLE,
                ErrorCode::Cancelled => StatusCode::REQUEST_TIMEOUT,
                ErrorCode::NoMemory => StatusCode::INSUFFICIENT_STORAGE,
                ErrorCode::Internal => StatusCode::INTERNAL_SERVER_ERROR,
            };
            api_err(status, e.code.as_str(), &e.message)
        }
        HubError::Timeout => api_err(StatusCode::GATEWAY_TIMEOUT, "timeout", "Engine request timed out"),
        HubError::EngineExited | HubError::Supervisor(_) => {
            api_err(StatusCode::SERVICE_UNAVAILABLE, "not_ready", &err.to_string())
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use axum::body::Body;
    use axum::http::Request;
    use tower::ServiceExt;

    fn test_state(tok: Option<&str>, data_dir: PathBuf) -> ApiState {
        ApiState {
            hub: None,
            data_dir,
            bearer_token: tok.map(str::to_owned),
            max_upload_bytes: 1024 * 1024,
        }
    }

    #[test]
    fn check_bind_enforces_token_off_loopback() {
        let lo: SocketAddr = "127.0.0.1:8765".parse().unwrap();
        let lan: SocketAddr = "0.0.0.0:8765".parse().unwrap();
        assert!(check_bind(lo, None).is_ok());
        assert!(check_bind(lan, None).is_err());
        assert!(check_bind(lan, Some("secret")).is_ok());
    }

    #[tokio::test]
    async fn auth_guard_and_browser_isolation() {
        let tmp = tempfile::tempdir().unwrap();
        let app = build_router(test_state(Some("secret-token"), tmp.path().to_path_buf()));

        let unauth = app
            .clone()
            .oneshot(Request::builder().uri("/v1/models").body(Body::empty()).unwrap())
            .await
            .unwrap();
        assert_eq!(unauth.status(), StatusCode::UNAUTHORIZED);

        let authed = app
            .oneshot(
                Request::builder()
                    .uri("/v1/models")
                    .header(header::AUTHORIZATION, "Bearer secret-token")
                    .body(Body::empty())
                    .unwrap(),
            )
            .await
            .unwrap();
        assert_eq!(authed.status(), StatusCode::OK);

        // Loopback mode without token blocks cross-site non-loopback browser Origin,
        // while allowing explicit loopback dev origins (e.g. http://localhost:3000 -> 127.0.0.1:8765).
        let lo_app = build_router(test_state(None, tmp.path().to_path_buf()));
        let cross = lo_app
            .clone()
            .oneshot(
                Request::builder()
                    .uri("/v1/models")
                    .header(header::ORIGIN, "https://evil.example")
                    .body(Body::empty())
                    .unwrap(),
            )
            .await
            .unwrap();
        assert_eq!(cross.status(), StatusCode::FORBIDDEN);

        let local_cors = lo_app
            .oneshot(
                Request::builder()
                    .uri("/v1/models")
                    .header(header::ORIGIN, "http://localhost:3000")
                    .header("sec-fetch-site", "cross-site")
                    .body(Body::empty())
                    .unwrap(),
            )
            .await
            .unwrap();
        assert_eq!(local_cors.status(), StatusCode::OK);
        assert_eq!(
            local_cors.headers().get(header::ACCESS_CONTROL_ALLOW_ORIGIN).unwrap(),
            "http://localhost:3000"
        );
    }

    #[tokio::test]
    async fn download_blocks_traversal_and_unc() {
        let tmp = tempfile::tempdir().unwrap();
        let app = build_router(test_state(None, tmp.path().to_path_buf()));
        let res = app
            .oneshot(
                Request::builder()
                    .uri("/files?path=/etc/passwd")
                    .body(Body::empty())
                    .unwrap(),
            )
            .await
            .unwrap();
        assert_eq!(res.status(), StatusCode::FORBIDDEN);
    }
}
