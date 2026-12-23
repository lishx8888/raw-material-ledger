from enum import StrEnum


class Role(StrEnum):
    ADMIN = "ADMIN"
    MASTER_DATA = "MASTER_DATA"
    WAREHOUSE = "WAREHOUSE"
    RECEIVER = "RECEIVER"
    RETURN_CLERK = "RETURN_CLERK"
    SAMPLER = "SAMPLER"
    PRODUCTION = "PRODUCTION"
    AUDITOR = "AUDITOR"
    VIEWER = "VIEWER"


class MaterialType(StrEnum):
    FULL_PACKAGE = "FULL_PACKAGE"
    BULK = "BULK"


class MaterialCategory(StrEnum):
    RAW = "RAW"
    PACKAGING = "PACKAGING"


class PackagingKind(StrEnum):
    INNER = "INNER"
    OUTER = "OUTER"


class MaterialScope(StrEnum):
    RAW = "RAW"
    INNER = "INNER"
    OUTER = "OUTER"


class SupplierCategory(StrEnum):
    RAW = "RAW"
    PACKAGING = "PACKAGING"


class LotStatus(StrEnum):
    PENDING_SAMPLE = "PENDING_SAMPLE"
    ACTIVE = "ACTIVE"
    CLOSED = "CLOSED"


class PackageStatus(StrEnum):
    PENDING_SAMPLE = "PENDING_SAMPLE"
    AVAILABLE = "AVAILABLE"
    ISSUED = "ISSUED"
    EMPTY = "EMPTY"
    EXPIRED = "EXPIRED"


class InboundStatus(StrEnum):
    PENDING_SAMPLE = "PENDING_SAMPLE"
    COMPLETED = "COMPLETED"


class IssueStatus(StrEnum):
    PENDING = "PENDING"
    ISSUED = "ISSUED"
    PARTIALLY_RETURNED = "PARTIALLY_RETURNED"
    RETURNED = "RETURNED"
    CLOSED = "CLOSED"


class TransactionType(StrEnum):
    INBOUND = "INBOUND"
    SAMPLE = "SAMPLE"
    ISSUE = "ISSUE"
    RETURN = "RETURN"
    EXPIRED = "EXPIRED"
