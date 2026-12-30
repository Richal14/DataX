"""Domain errors raised by services; the API layer maps them to HTTP responses."""


class DataXError(Exception):
    status_code = 400


class InvalidInput(DataXError):
    status_code = 422


class NotFound(DataXError):
    status_code = 404


class Conflict(DataXError):
    status_code = 409


class TooLarge(DataXError):
    status_code = 413


class UnsupportedFormat(DataXError):
    status_code = 415
