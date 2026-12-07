//! Contract-driven NDJSON protocol types for Ethiroli.

use serde::{Deserialize, Serialize};
use serde_json::Value;
use thiserror::Error;

/// Maximum NDJSON line size (16 MiB), matching `contract/protocol.json`.
pub const MAX_LINE_BYTES: usize = 16 * 1024 * 1024;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ErrorCode {
    BadRequest,
    NotFound,
    Busy,
    NotReady,
    Paused,
    Cancelled,
    NoMemory,
    Internal,
}

impl ErrorCode {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::BadRequest => "bad_request",
            Self::NotFound => "not_found",
            Self::Busy => "busy",
            Self::NotReady => "not_ready",
            Self::Paused => "paused",
            Self::Cancelled => "cancelled",
            Self::NoMemory => "no_memory",
            Self::Internal => "internal",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct EngineErrorPayload {
    pub code: ErrorCode,
    pub message: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub detail: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct EngineRequest {
    pub id: String,
    pub method: String,
    #[serde(default, skip_serializing_if = "Value::is_null")]
    pub params: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct EngineEvent {
    pub event: String,
    #[serde(default)]
    pub job: Option<String>,
    #[serde(default)]
    pub data: Value,
}

#[derive(Debug, Clone, PartialEq)]
pub enum EngineMessage {
    Ready(Value),
    Event(EngineEvent),
    Success { id: String, result: Value },
    Failure { id: String, error: EngineErrorPayload },
    Exited { code: Option<i32>, stderr_tail: Vec<String> },
}

#[derive(Debug, Error)]
pub enum ProtocolError {
    #[error("NDJSON line exceeded {MAX_LINE_BYTES} bytes")]
    LineTooLarge,
    #[error("invalid JSON in NDJSON frame: {0}")]
    InvalidJson(#[from] serde_json::Error),
    #[error("unrecognized NDJSON frame shape")]
    UnrecognizedFrame,
}

/// Parse one UTF-8 NDJSON line emitted by `ethiroli_engine`.
pub fn parse_ndjson_line(line: &str) -> Result<EngineMessage, ProtocolError> {
    if line.len() > MAX_LINE_BYTES {
        return Err(ProtocolError::LineTooLarge);
    }
    let val: Value = serde_json::from_str(line)?;
    let obj = val.as_object().ok_or(ProtocolError::UnrecognizedFrame)?;

    if let Some(ev) = obj.get("event").and_then(|v| v.as_str()) {
        let data = obj.get("data").cloned().unwrap_or(Value::Null);
        if ev == "ready" {
            return Ok(EngineMessage::Ready(data));
        }
        let job = obj.get("job").and_then(|v| v.as_str()).map(str::to_owned);
        return Ok(EngineMessage::Event(EngineEvent {
            event: ev.to_owned(),
            job,
            data,
        }));
    }

    if let Some(id) = obj.get("id").and_then(|v| v.as_str()) {
        if let Some(err_val) = obj.get("error") {
            let error: EngineErrorPayload = serde_json::from_value(err_val.clone())?;
            return Ok(EngineMessage::Failure {
                id: id.to_owned(),
                error,
            });
        }
        let result = obj.get("result").cloned().unwrap_or(Value::Null);
        return Ok(EngineMessage::Success {
            id: id.to_owned(),
            result,
        });
    }

    Err(ProtocolError::UnrecognizedFrame)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_ready_event_and_responses() {
        let ready = parse_ndjson_line(r#"{"event":"ready","job":null,"data":{"version":"0.1.0"}}"#).unwrap();
        assert!(matches!(ready, EngineMessage::Ready(_)));

        let chunk = parse_ndjson_line(r#"{"event":"tts.chunk","job":"job-1","data":{"index":0}}"#).unwrap();
        match chunk {
            EngineMessage::Event(ev) => {
                assert_eq!(ev.event, "tts.chunk");
                assert_eq!(ev.job.as_deref(), Some("job-1"));
            }
            _ => panic!("expected event"),
        }

        let ok = parse_ndjson_line(r#"{"id":"42","result":{"ok":true}}"#).unwrap();
        assert!(matches!(ok, EngineMessage::Success { ref id, .. } if id == "42"));

        let err = parse_ndjson_line(
            r#"{"id":"42","error":{"code":"no_memory","message":"OOM","detail":"CUDA"}}"#,
        )
        .unwrap();
        match err {
            EngineMessage::Failure { id, error } => {
                assert_eq!(id, "42");
                assert_eq!(error.code, ErrorCode::NoMemory);
                assert_eq!(error.detail.as_deref(), Some("CUDA"));
            }
            _ => panic!("expected failure"),
        }
    }

    #[test]
    fn contract_json_parity() {
        let raw = include_str!("../../../contract/protocol.json");
        let contract: Value = serde_json::from_str(raw).unwrap();
        assert_eq!(contract["transport"]["max_line_bytes"].as_u64().unwrap(), MAX_LINE_BYTES as u64);

        let codes: Vec<String> = contract["error_codes"]
            .as_array()
            .unwrap()
            .iter()
            .map(|v| v.as_str().unwrap().to_owned())
            .collect();
        for c in [
            ErrorCode::BadRequest,
            ErrorCode::NotFound,
            ErrorCode::Busy,
            ErrorCode::NotReady,
            ErrorCode::Paused,
            ErrorCode::Cancelled,
            ErrorCode::NoMemory,
            ErrorCode::Internal,
        ] {
            assert!(codes.contains(&c.as_str().to_owned()), "missing {}", c.as_str());
        }
    }
}
