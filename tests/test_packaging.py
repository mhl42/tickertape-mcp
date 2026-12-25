from __future__ import annotations

from importlib import metadata


def test_installed_distribution_contains_package_files() -> None:
    """Guard against a launcher whose editable path file is ignored on macOS."""
    files = metadata.files("tickertape-mcp") or []
    installed = {str(path) for path in files}
    assert any(
        path.endswith("tickertape_mcp/__init__.py") for path in installed
    ), "project must be installed as a wheel, not only through an editable .pth file"
