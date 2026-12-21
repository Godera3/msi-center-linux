"""MSI Center for Linux — graphical interface."""

try:
    from msi_center_linux import __version__
except Exception:          # backend not importable (e.g. `--demo` on a machine without it)
    __version__ = "demo"
