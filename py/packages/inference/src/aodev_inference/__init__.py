"""Inference backend adapters."""

from aodev_inference.apple_fm import AppleFmBackend
from aodev_inference.backend import StubInferenceBackend

__all__ = ["AppleFmBackend", "StubInferenceBackend"]
