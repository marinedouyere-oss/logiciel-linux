"""Point d'entrée (utilisé aussi par PyInstaller pour fabriquer le .exe)."""

from clone.app import main

if __name__ == "__main__":
    raise SystemExit(main())
