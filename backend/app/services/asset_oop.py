"""Define the pure Python asset hierarchy and composed specifications."""

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from math import isfinite
from types import MappingProxyType

from app.utils.exceptions import ValidationError


@dataclass(frozen=True)
class AssetSpec:
    """Hold a read-only snapshot of an asset's specification fields."""

    details: Mapping[str, object]

    def __post_init__(self) -> None:
        if not isinstance(self.details, Mapping):
            raise ValidationError("Asset specifications must be a mapping.")
        object.__setattr__(self, "details", MappingProxyType(dict(self.details)))

    def require_text(self, field: str) -> None:
        """Require a non-empty string specification."""
        value = self.details.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValidationError(f"{field} must be a non-empty string.")

    def require_positive_int(self, field: str) -> None:
        """Require a positive integer, excluding Boolean values."""
        value = self.details.get(field)
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValidationError(f"{field} must be a positive integer.")

    def require_positive_number(self, field: str) -> None:
        """Require a finite positive integer or floating-point number."""
        value = self.details.get(field)
        if (
            isinstance(value, bool) or not isinstance(value, (int, float))
            or value <= 0 or (isinstance(value, float) and not isfinite(value))
        ):
            raise ValidationError(f"{field} must be a finite positive number.")

    def require_bool(self, field: str) -> None:
        """Require a Boolean specification."""
        if not isinstance(self.details.get(field), bool):
            raise ValidationError(f"{field} must be a Boolean.")


class Asset(ABC):
    """Encapsulate shared asset identity, status, and specifications."""

    def __init__(
        self, asset_tag: str, serial_number: str, specs: AssetSpec, status: str = "AVAILABLE"
    ) -> None:
        if not isinstance(asset_tag, str) or not asset_tag.strip():
            raise ValidationError("Asset tag must be a non-empty string.")
        if not isinstance(serial_number, str) or not serial_number.strip():
            raise ValidationError("Serial number must be a non-empty string.")
        if status not in ("AVAILABLE", "ASSIGNED", "MAINTENANCE", "RETIRED", "LOST"):
            raise ValidationError("Invalid asset status.")
        if not isinstance(specs, AssetSpec):
            raise ValidationError("Asset specifications must be an AssetSpec.")
        self._asset_tag = asset_tag.strip()
        self._serial_number = serial_number.strip()
        self._status = status
        self._specs = specs
        self.validate_specs()

    @property
    def asset_tag(self) -> str:
        """Return the asset's immutable public tag."""
        return self._asset_tag

    @property
    def serial_number(self) -> str:
        """Return the asset's serial number."""
        return self._serial_number

    @property
    def status(self) -> str:
        """Return the asset's current status."""
        return self._status

    @property
    def specs(self) -> AssetSpec:
        """Return the composed specification object."""
        return self._specs

    @abstractmethod
    def validate_specs(self) -> None:
        """Validate specifications required by the concrete asset category."""

    @abstractmethod
    def summary(self) -> str:
        """Describe the concrete asset and its relevant specifications."""

    def _summary(self, details: str) -> str:
        """Format the identity and category-specific details consistently."""
        return (
            f"{type(self).__name__} {self.asset_tag} ({self.serial_number}) "
            f"[{self.status}]: {details}"
        )


class Laptop(Asset):
    """A portable computer with CPU, memory, and storage specifications."""

    def validate_specs(self) -> None:
        self.specs.require_text("cpu")
        self.specs.require_positive_int("ram_gb")
        self.specs.require_positive_int("storage_gb")

    def summary(self) -> str:
        details = self.specs.details
        return self._summary(
            f"{details['cpu']}, {details['ram_gb']} GB RAM, {details['storage_gb']} GB storage"
        )


class Monitor(Asset):
    """A display characterized by screen size and resolution."""

    def validate_specs(self) -> None:
        self.specs.require_positive_number("screen_size_inches")
        self.specs.require_text("resolution")

    def summary(self) -> str:
        details = self.specs.details
        return self._summary(f"{details['screen_size_inches']} inches, {details['resolution']}")


class Keyboard(Asset):
    """A keyboard characterized by layout and connection type."""

    def validate_specs(self) -> None:
        self.specs.require_text("layout")
        self.specs.require_text("connection_type")

    def summary(self) -> str:
        details = self.specs.details
        return self._summary(f"{details['layout']} layout, {details['connection_type']}")


class Mouse(Asset):
    """A pointing device with sensitivity and connection specifications."""

    def validate_specs(self) -> None:
        self.specs.require_positive_int("dpi")
        self.specs.require_text("connection_type")

    def summary(self) -> str:
        details = self.specs.details
        return self._summary(f"{details['dpi']} DPI, {details['connection_type']}")


class Printer(Asset):
    """A printer characterized by print technology and color capability."""

    def validate_specs(self) -> None:
        self.specs.require_text("print_type")
        self.specs.require_bool("color")

    def summary(self) -> str:
        details = self.specs.details
        color_mode = "color" if details["color"] else "monochrome"
        return self._summary(f"{details['print_type']}, {color_mode}")
