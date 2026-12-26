# Build with Build-Windows.ps1. Never collect the project or frontend wholesale.
from pathlib import Path
import ssl
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, copy_metadata

root = Path(SPECPATH).parent
work = root / ".local" / "packaging"
ui = root / "frontend" / "dist-desktop"
data = [(str(work / "profile-id.txt"), ".")]
for path in [ui / "index.html", ui / "favicon.svg", *sorted((ui / "assets").glob("*"))]:
    if not path.is_file() or path.suffix not in {".html", ".js", ".css", ".svg"}:
        raise ValueError(f"Unexpected desktop asset: {path.name}")
    data.append((str(path), str(path.parent.relative_to(root))))
for package in ("plaid-python", "pywebview", "holidays", "openai", "pydantic"):
    data += copy_metadata(package)
data += collect_data_files("tzdata")
data += collect_data_files("holidays", includes=["locale/en_US/**", "locale/en/**"])
data += collect_data_files("pythonnet", includes=["runtime/*.json"])
analysis = Analysis(
    [str(root / "desktop.py")], pathex=[str(root)],
    binaries=collect_dynamic_libs("pythonnet"), datas=data,
    hiddenimports=[
        "webview.platforms.edgechromium", "clr", "clr_loader", "pythonnet",
        "holidays.financial.ny_stock_exchange", "holidays.countries.united_states",
        "sqlalchemy.dialects.sqlite.pysqlite", "uvicorn.logging",
        "uvicorn.loops.asyncio", "uvicorn.protocols.http.h11_impl",
        "uvicorn.lifespan.on", "pwdlib.hashers.argon2",
    ],
    excludes=["pytest", "ruff", "alembic", "tkinter", "IPython", "matplotlib",
              "webview.platforms.qt", "webview.platforms.gtk", "webview.platforms.cocoa",
              "webview.platforms.cef", "webview.platforms.android", "backend.tests"],
    noarchive=False,
)
# Some Windows Python distributions load an additional CA distrust list in SSLContext.
policy = Path(ssl.__file__).with_name("codex-rejected-cas.pem")
if policy.is_file():
    analysis.datas.append((policy.name, str(policy), "DATA"))
pyz = PYZ(analysis.pure)
exe = EXE(pyz, analysis.scripts, analysis.binaries, analysis.datas, [],
          name="Aether", debug=False, strip=False, upx=False, console=False,
          icon=str(work / "Aether.ico"), disable_windowed_traceback=True)
