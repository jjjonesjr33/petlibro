"""Regression tests for the Polar wet food feeder."""

from pathlib import Path
import sys
from types import ModuleType
import unittest


REPOSITORY_ROOT = Path(__file__).parents[1]


def _install_package_stub(name: str, path: Path) -> None:
    """Install a package stub without running the integration's __init__.py."""
    package = ModuleType(name)
    package.__path__ = [str(path)]
    sys.modules[name] = package


_install_package_stub("custom_components.petlibro", REPOSITORY_ROOT / "custom_components" / "petlibro")
_install_package_stub(
    "custom_components.petlibro.devices",
    REPOSITORY_ROOT / "custom_components" / "petlibro" / "devices",
)
_install_package_stub(
    "custom_components.petlibro.devices.feeders",
    REPOSITORY_ROOT / "custom_components" / "petlibro" / "devices" / "feeders",
)

aiohttp = ModuleType("aiohttp")
aiohttp.ClientSession = type("ClientSession", (), {})
aiohttp.ClientError = type("ClientError", (Exception,), {})
sys.modules["aiohttp"] = aiohttp

petlibro_exceptions = ModuleType("custom_components.petlibro.exceptions")
petlibro_exceptions.PetLibroAPIError = type("PetLibroAPIError", (Exception,), {})
sys.modules["custom_components.petlibro.exceptions"] = petlibro_exceptions

petlibro_device = ModuleType("custom_components.petlibro.devices.device")
petlibro_device.Device = type("Device", (), {})
sys.modules["custom_components.petlibro.devices.device"] = petlibro_device

homeassistant = ModuleType("homeassistant")
homeassistant_util = ModuleType("homeassistant.util")
homeassistant_dt = ModuleType("homeassistant.util.dt")
homeassistant_util.dt = homeassistant_dt
homeassistant.util = homeassistant_util
sys.modules["homeassistant"] = homeassistant
sys.modules["homeassistant.util"] = homeassistant_util
sys.modules["homeassistant.util.dt"] = homeassistant_dt

from custom_components.petlibro.devices.feeders.polar_wet_food_feeder import (  # noqa: E402
    PolarWetFoodFeeder,
)


class TestElectricQuantity(unittest.TestCase):
    """Verify battery readings do not invent a zero-percent state."""

    def electric_quantity(self, value=...):
        feeder = object.__new__(PolarWetFoodFeeder)
        feeder._data = {} if value is ... else {"electricQuantity": value}
        return feeder.electric_quantity

    def test_missing_and_invalid_readings_are_unavailable(self):
        for value in (
            ...,
            None,
            "50",
            True,
            False,
            -1,
            101,
            float("nan"),
            float("inf"),
        ):
            with self.subTest(value=value):
                self.assertIsNone(self.electric_quantity(value))

    def test_zero_is_preserved(self):
        self.assertEqual(self.electric_quantity(0), 0)

    def test_valid_numeric_readings_are_preserved(self):
        for value in (1, 50, 100, 42.5):
            with self.subTest(value=value):
                self.assertEqual(self.electric_quantity(value), value)


if __name__ == "__main__":
    unittest.main()
