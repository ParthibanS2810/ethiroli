//! Async RPC multiplexer and replay-buffered event hub over `EngineSupervisor`.

use std::collections::{HashMap, VecDeque};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use ethiroli_protocol::{EngineErrorPayload, EngineEvent, EngineMessage, ErrorCode};
use ethiroli_supervisor::{EngineLaunchConfig, EngineSupervisor, SupervisorError};
use serde_json::Value;
use thiserror::Error;
use tokio::sync::{broadcast, oneshot};

const EVENT_CAPACITY: usize = 4096;
const REPLAY_CAPACITY: usize = 128;

#[derive(Debug, Error)]
pub enum HubError {
    #[error("supervisor error: {0}")]
    Supervisor(#[from] SupervisorError),
    #[error("engine error ({}): {}", .0.code.as_str(), .0.message)]
    Engine(EngineErrorPayload),
    #[error("engine exited before replying")]
    EngineExited,
    #[error("request timed out")]
    Timeout,
}

struct PendingGuard {
    id: String,
    pending: Arc<Mutex<HashMap<String, oneshot::Sender<Result<Value, EngineErrorPayload>>>>>,
    armed: bool,
}

impl Drop for PendingGuard {
    fn drop(&mut self) {
        if self.armed {
            let _ = self.pending.lock().unwrap().remove(&self.id);
        }
    }
}

pub struct EngineHub {
    supervisor: EngineSupervisor,
    pending: Arc<Mutex<HashMap<String, oneshot::Sender<Result<Value, EngineErrorPayload>>>>>,
    events_tx: broadcast::Sender<EngineEvent>,
    replay: Arc<Mutex<VecDeque<EngineEvent>>>,
    /// Unified serialization lock shared between `/rpc` (`tts.generate`) and `/v1/audio/speech`.
    pub speech_lock: tokio::sync::Mutex<()>,
}

impl EngineHub {
    pub fn spawn(cfg: EngineLaunchConfig) -> Result<Arc<Self>, HubError> {
        let pending: Arc<Mutex<HashMap<String, oneshot::Sender<Result<Value, EngineErrorPayload>>>>> =
            Arc::new(Mutex::new(HashMap::new()));
        let (events_tx, _) = broadcast::channel(EVENT_CAPACITY);
        let replay = Arc::new(Mutex::new(VecDeque::with_capacity(REPLAY_CAPACITY)));

        let pending_sink = Arc::clone(&pending);
        let events_sink = events_tx.clone();
        let replay_sink = Arc::clone(&replay);

        let sink = Arc::new(move |msg: EngineMessage| match msg {
            EngineMessage::Ready(data) => {
                push_event(&events_sink, &replay_sink, EngineEvent {
                    event: "ready".into(),
                    job: None,
                    data,
                });
            }
            EngineMessage::Event(ev) => {
                push_event(&events_sink, &replay_sink, ev);
            }
            EngineMessage::Success { id, result } => {
                if let Some(tx) = pending_sink.lock().unwrap().remove(&id) {
                    let _ = tx.send(Ok(result));
                }
            }
            EngineMessage::Failure { id, error } => {
                if let Some(tx) = pending_sink.lock().unwrap().remove(&id) {
                    let _ = tx.send(Err(error));
                }
            }
            EngineMessage::Exited { code, stderr_tail } => {
                let mut map = pending_sink.lock().unwrap();
                for (_, tx) in map.drain() {
                    let _ = tx.send(Err(EngineErrorPayload {
                        code: ErrorCode::Internal,
                        message: "Engine process exited".into(),
                        detail: None,
                    }));
                }
                push_event(
                    &events_sink,
                    &replay_sink,
                    EngineEvent {
                        event: "engine.exited".into(),
                        job: None,
                        data: serde_json::json!({ "code": code, "stderr_tail": stderr_tail }),
                    },
                );
            }
        });

        let supervisor = EngineSupervisor::spawn(cfg, sink)?;
        Ok(Arc::new(Self {
            supervisor,
            pending,
            events_tx,
            replay,
            speech_lock: tokio::sync::Mutex::new(()),
        }))
    }

    pub fn subscribe(&self, with_replay: bool) -> (Vec<EngineEvent>, broadcast::Receiver<EngineEvent>) {
        let rx = self.events_tx.subscribe();
        let snapshot = if with_replay {
            self.replay.lock().unwrap().iter().cloned().collect()
        } else {
            Vec::new()
        };
        (snapshot, rx)
    }

    pub async fn call(&self, method: &str, params: Value, timeout: Duration) -> Result<Value, HubError> {
        let id = self.supervisor.reserve_id();
        let (tx, rx) = oneshot::channel();
        self.pending.lock().unwrap().insert(id.clone(), tx);
        let mut guard = PendingGuard {
            id: id.clone(),
            pending: Arc::clone(&self.pending),
            armed: true,
        };

        self.supervisor.send_request(&id, method, params)?;
        let res = tokio::time::timeout(timeout, rx)
            .await
            .map_err(|_| HubError::Timeout)?
            .map_err(|_| HubError::EngineExited)?;
        guard.armed = false;
        res.map_err(HubError::Engine)
    }

    pub fn shutdown(&self) {
        self.supervisor.shutdown();
    }
}

fn push_event(
    tx: &broadcast::Sender<EngineEvent>,
    replay: &Arc<Mutex<VecDeque<EngineEvent>>>,
    ev: EngineEvent,
) {
    {
        let mut q = replay.lock().unwrap();
        if q.len() >= REPLAY_CAPACITY {
            q.pop_front();
        }
        q.push_back(ev.clone());
    }
    let _ = tx.send(ev);
}
