"""
MSI Center Linux - native Linux implementation for MSI laptop control.
"""

from .ec import MSIECController
from .fan import ThermalGovernor
from .power import PowerController
from .monitor import HardwareMonitor
from .keyboard import KeyboardBacklight
from .scenarios import ScenarioManager
from .color import ColorController
from .display import DisplayController
from .diagnostics import Diagnostics

__all__ = [
    'MSIECController',
    'ThermalGovernor',
    'PowerController',
    'HardwareMonitor',
    'KeyboardBacklight',
    'ScenarioManager',
    'ColorController',
    'DisplayController',
    'Diagnostics',
]

__version__ = '2.1.0'
