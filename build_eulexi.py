"""Builds dist/Eulexi/Eulexi.exe - a folder that runs on PCs with no Python installed."""
import os
import sys
from pathlib import Path

here = Path(__file__).parent
os.chdir(here)

try:
    import nvidia.cublas
    import nvidia.cudnn
except ImportError:
    sys.exit("The NVIDIA libraries aren't installed. Run Start Eulexi.bat once first.")

import PyInstaller.__main__


def bin_dir(package, name):
    path = Path(list(package.__path__)[0]) / "bin"
    if not path.exists():
        sys.exit(f"Could not find the NVIDIA {name} files at {path}. Send this window to Claude.")
    return path


cublas = bin_dir(nvidia.cublas, "cublas")
cudnn = bin_dir(nvidia.cudnn, "cudnn")
print("cublas files:", cublas)
print("cudnn files: ", cudnn)

PyInstaller.__main__.run([
    "--noconfirm",
    "--clean",
    "--onedir",
    "--windowed",
    "--name", "Eulexi",
    "--icon", "eulexi.ico",
    "--add-data", f"eulexi.ico{os.pathsep}.",
    "--add-data", f"eulexi_tray.ico{os.pathsep}.",
    "--hidden-import", "pystray._win32",
    "--collect-all", "faster_whisper",
    "--collect-all", "ctranslate2",
    "--collect-all", "customtkinter",
    "--collect-all", "onnxruntime",
    "--add-binary", f"{cublas}{os.sep}*.dll{os.pathsep}nvidia/cublas/bin",
    "--add-binary", f"{cudnn}{os.sep}*.dll{os.pathsep}nvidia/cudnn/bin",
    "eulexi.py",
])

print()
print("Done. The app is the whole folder dist\\Eulexi")
print("Copy that entire folder to the other PC and run Eulexi.exe inside it.")
