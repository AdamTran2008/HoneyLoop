"""Puts a HoneyLoop icon on the desktop and in the Start menu:  python -m honeyloop.shortcut"""
import os
import subprocess

from .config import ROOT

ICON = ROOT / "honeyloop" / "ui" / "honeyloop.ico"
MAKE = """
$shell = New-Object -ComObject WScript.Shell
foreach ($place in 'Desktop', 'Programs') {
  $file = Join-Path ([Environment]::GetFolderPath($place)) 'HoneyLoop.lnk'
  $link = $shell.CreateShortcut($file)
  $link.TargetPath = Join-Path $env:HL_ROOT '.venv\\Scripts\\pythonw.exe'
  $link.Arguments = '-m honeyloop.app'
  $link.WorkingDirectory = $env:HL_ROOT
  $link.IconLocation = $env:HL_ICON
  $link.Description = 'Bee Swarm Simulator macro'
  $link.Save()
  $file
}
"""


def make():
    env = {**os.environ, "HL_ROOT": str(ROOT), "HL_ICON": str(ICON)}
    return subprocess.run(["powershell", "-NoProfile", "-Command", "$ErrorActionPreference = 'Stop'\n" + MAKE],
                          env=env, check=True, capture_output=True, text=True).stdout.split("\n")[:2]


if __name__ == "__main__":
    print("Made:", *make(), sep="\n  ")
