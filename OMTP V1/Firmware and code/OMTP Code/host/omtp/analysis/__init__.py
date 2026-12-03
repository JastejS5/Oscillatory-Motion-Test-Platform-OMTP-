"""Analysis methods of Requirements Section 6.

All functions take plain numpy arrays (time in seconds, positions in mm) and
return dataclasses, so they can be used from the UI, from tests, or offline on
exported CSV files.
"""

from .chirp_response import ChirpResult, analyze_chirp, recommended_max_rate
from .derivatives import savgol_derivatives
from .free_response import FreeResponseResult, analyze_free_response, detect_release
from .model import OscillatorModel
from .smoothing import MA_MAX, MA_MIN, moving_average
from .sine_response import (
    SineFit,
    SineResult,
    SteadyStateDetector,
    analyze_sine,
    fit_sinusoid,
    max_sine_amplitude,
)
from .step_response import StepResponseResult, analyze_step_response

__all__ = [
    "ChirpResult",
    "analyze_chirp",
    "recommended_max_rate",
    "savgol_derivatives",
    "FreeResponseResult",
    "analyze_free_response",
    "detect_release",
    "OscillatorModel",
    "moving_average",
    "MA_MIN",
    "MA_MAX",
    "SineFit",
    "SineResult",
    "SteadyStateDetector",
    "analyze_sine",
    "fit_sinusoid",
    "max_sine_amplitude",
    "StepResponseResult",
    "analyze_step_response",
]
