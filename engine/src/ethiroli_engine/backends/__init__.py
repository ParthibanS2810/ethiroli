"""TTS backend package for Ethiroli."""

from .base import LicenseTier, SynthParams, TtsBackend, WorkerTtsBackend
from .catalog import CHATTERBOX_LANGS, OMNIVOICE_LANGS, VOXCPM_LANGS, BackendRegistry, default_backends

__all__ = [
    "CHATTERBOX_LANGS",
    "OMNIVOICE_LANGS",
    "VOXCPM_LANGS",
    "BackendRegistry",
    "LicenseTier",
    "SynthParams",
    "TtsBackend",
    "WorkerTtsBackend",
    "default_backends",
]
