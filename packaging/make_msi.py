"""Build a per-user Windows Installer package with CPython 3.12 on Windows."""

import hashlib
import msilib as m
import subprocess
import sys
import tempfile
from msilib import schema, sequence
from pathlib import Path

from PyInstaller.archive.readers import CArchiveReader

root = Path(__file__).resolve().parents[1]
work = root / ".local" / "packaging"
exe = Path(sys.argv[1]).resolve() if len(sys.argv) == 2 else root / "release" / "Aether.exe"
msi = work / "Aether.msi"
cab = work / "aether.cab"


def build():
    for entry in CArchiveReader(str(exe)).toc:
        name = Path(entry).name.lower()
        if name.startswith(".env") or name.endswith(
            (".db", ".sqlite", ".sqlite3", "profile.dat", "settings.dat")
        ):
            raise ValueError(f"Unexpected private file in application: {entry}")
    db = m.init_database(
        str(msi), schema, "Aether", "{10F89919-684A-47F7-8276-AD397F290116}", "1.0.0", "Aether"
    )
    info = db.GetSummaryInformation(20)
    info.SetProperty(m.PID_WORDCOUNT, 10)  # compressed media, no elevation
    info.SetProperty(m.PID_TEMPLATE, "x64;1033")
    info.SetProperty(m.PID_PAGECOUNT, 500)
    info.Persist()
    m.add_data(db, "InstallExecuteSequence", sequence.InstallExecuteSequence)
    m.add_data(
        db,
        "Property",
        [
            ("INSTALLLEVEL", "1"),
            ("ARPNOMODIFY", "1"),
            ("ARPPRODUCTICON", "Aether.ico"),
            ("UpgradeCode", "{167C1CC2-4D75-448E-8CA1-A05244302293}"),
        ],
    )
    m.add_data(db, "Icon", [("Aether.ico", m.Binary(str(work / "Aether.ico")))])
    m.add_data(
        db,
        "Directory",
        [
            ("TARGETDIR", None, "SourceDir"),
            ("LocalAppDataFolder", "TARGETDIR", "."),
            ("Programs", "LocalAppDataFolder", "Programs"),
            ("INSTALLDIR", "Programs", "Aether"),
            ("DesktopFolder", "TARGETDIR", "."),
            ("ProgramMenuFolder", "TARGETDIR", "."),
        ],
    )
    m.add_data(db, "Feature", [("Main", None, "Aether", None, 1, 1, "INSTALLDIR", 0)])
    m.add_data(
        db,
        "Component",
        [("App", "{BA1933F5-5E26-48F3-826C-4BA6642F0F8A}", "INSTALLDIR", 260, None, "Marker")],
    )
    m.add_data(
        db,
        "Registry",
        [("Marker", 1, r"Software\Aether\Installer", "Location", "[INSTALLDIR]", "App")],
    )
    m.add_data(db, "FeatureComponents", [("Main", "App")])
    m.add_data(
        db, "File", [("AetherExe", "App", "Aether.exe", exe.stat().st_size, None, None, 512, 1)]
    )
    m.add_data(
        db,
        "Shortcut",
        [
            (
                key,
                folder,
                "Aether",
                "App",
                "[#AetherExe]",
                None,
                "Aether investment research",
                None,
                None,
                None,
                1,
                "INSTALLDIR",
            )
            for key, folder in [("Desktop", "DesktopFolder"), ("Menu", "ProgramMenuFolder")]
        ],
    )
    m.add_data(db, "RemoveFile", [("EmptyFolder", "App", None, "INSTALLDIR", 2)])
    m.FCICreate(str(cab), [(str(exe), "AetherExe")])
    m.add_data(db, "Media", [(1, 1, None, "#aether.cab", None, None)])
    m.add_stream(db, "aether.cab", str(cab))
    db.Commit()


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


def verify():
    db = m.OpenDatabase(str(msi), m.MSIDBOPEN_READONLY)
    view = db.OpenView("SELECT `Directory_`, `Target` FROM `Shortcut`")
    view.Execute(None)
    shortcuts = {}
    while row := view.Fetch():
        shortcuts[row.GetString(1)] = row.GetString(2)
    assert shortcuts == {"DesktopFolder": "[#AetherExe]", "ProgramMenuFolder": "[#AetherExe]"}
    with tempfile.TemporaryDirectory(dir=work) as folder:
        subprocess.run(["expand.exe", "-R", str(cab), "-F:*", folder], check=True)
        assert digest(Path(folder) / "AetherExe") == digest(exe)


if __name__ == "__main__":
    build()
    verify()
