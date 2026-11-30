"""TURBULENCE X — atmospheric disturbance engine for Absolute Flight integration."""
from .core import TurbulenceConfig, TurbulenceEngine, TurbulenceFrame, strength_from_altitude
from .absolute_flight_adapter import AbsoluteFlightAdapter, AdapterConfig

__all__ = [
    "TurbulenceConfig", "TurbulenceEngine", "TurbulenceFrame",
    "strength_from_altitude", "AbsoluteFlightAdapter", "AdapterConfig",
]

__version__ = "0.1.0"
