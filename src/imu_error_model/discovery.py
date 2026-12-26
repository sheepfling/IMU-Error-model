"""Compatibility exports. New code can import imu_error_model.catalogs.discovery."""

from .catalogs.discovery import (
    Company,
    CompanyLink,
    CompanyRole,
    DeviceKind,
    DeviceRelationship,
    PartNumber,
    Product,
    RelationshipKind,
    SensorTechnology,
    normalized as normalized,
    Directory as Directory,
)

__all__ = [
    "Company",
    "CompanyLink",
    "CompanyRole",
    "DeviceKind",
    "DeviceRelationship",
    "PartNumber",
    "Product",
    "RelationshipKind",
    "SensorTechnology",
]
