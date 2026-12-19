from enum import StrEnum


class Role(StrEnum):
    ADMIN = "ADMIN"
    WAREHOUSE = "WAREHOUSE"
    SAMPLER = "SAMPLER"
    PRODUCTION = "PRODUCTION"
    VIEWER = "VIEWER"


class MaterialType(StrEnum):
    FULL_PACKAGE = "FULL_PACKAGE"
    BULK = "BULK"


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
