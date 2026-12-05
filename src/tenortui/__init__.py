from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("tenor-tui")
# Only reached when running from a source tree that was never installed.
except PackageNotFoundError:  # pragma: no cover
    __version__ = "0+unknown"
