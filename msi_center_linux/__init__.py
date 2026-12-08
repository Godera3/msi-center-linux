"""
MSI Center Linux - Native Linux implementation for MSI laptop control.
Replaces MSI Center functionality using the msi-ec kernel module.
"""

from .ec import MSIECController
from .fan import FanController
from .power import PowerController
from .monitor import HardwareMonitor
from .keyboard import KeyboardBacklight
from .scenarios import ScenarioManager

__all__ = [
    'MSIECController',
    'FanController', 
    'PowerController',
    'HardwareMonitor',
    'KeyboardBacklight',
    'ScenarioManager',
]

__version__ = '0.1.0'