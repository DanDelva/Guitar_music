"""Lanzador (usado también por PyInstaller para crear el .exe)."""
import multiprocessing
import sys

from gh3live.app import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
