use std::path::PathBuf;

use axum::body::Body;
use axum::http::{Request, StatusCode};
use ethiroli_api::hub::EngineHub;
use ethiroli_api::{ApiState, build_router};
use ethiroli_supervisor::EngineLaunchConfig;
use http_body_util::BodyExt;
use serde_json::{Value, json};
use tower::ServiceExt;

#[tokio::test]
async fn rust_hub_talks_to_python_engine_e2e() {
    let tmp = tempfile::tempdir().unwrap();
    let repo_root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..");
    let engine_src = repo_root.join("engine").join("src");

    let hub = EngineHub::spawn(EngineLaunchConfig {
        python: PathBuf::from("python3"),
        engine_src,
        data_dir: tmp.path().to_path_buf(),
        runtime_toml: None,
    })
    .expect("spawn python engine");

    let app = build_router(ApiState {
        hub: Some(hub.clone()),
        data_dir: tmp.path().to_path_buf(),
        bearer_token: None,
        max_upload_bytes: 1024 * 1024,
    });

    // 1. /health -> hello
    let health = app
        .clone()
        .oneshot(Request::builder().uri("/health").body(Body::empty()).unwrap())
        .await
        .unwrap();
    assert_eq!(health.status(), StatusCode::OK);
    let body_bytes = health.into_body().collect().await.unwrap().to_bytes();
    let body: Value = serde_json::from_slice(&body_bytes).unwrap();
    assert_eq!(body["engine"]["name"], "ethiroli-engine");

    // 2. /rpc -> voices.create (Tamil voice)
    let create_req = Request::builder()
        .method("POST")
        .uri("/rpc")
        .header("content-type", "application/json")
        .body(Body::from(
            json!({ "method": "voices.create", "params": { "name": "Theni", "lang": "ta" } }).to_string(),
        ))
        .unwrap();
    let create_res = app.clone().oneshot(create_req).await.unwrap();
    assert_eq!(create_res.status(), StatusCode::OK);

    // 3. /rpc -> voices.list
    let list_req = Request::builder()
        .method("POST")
        .uri("/rpc")
        .header("content-type", "application/json")
        .body(Body::from(json!({ "method": "voices.list" }).to_string()))
        .unwrap();
    let list_res = app.oneshot(list_req).await.unwrap();
    assert_eq!(list_res.status(), StatusCode::OK);
    let list_bytes = list_res.into_body().collect().await.unwrap().to_bytes();
    let list_json: Value = serde_json::from_slice(&list_bytes).unwrap();
    let voices = list_json["result"]["voices"].as_array().unwrap();
    assert!(voices.iter().any(|v| v["id"] == "theni"));
    assert!(voices.iter().any(|v| v["id"] == "kural-ta"));

    hub.shutdown();
}
