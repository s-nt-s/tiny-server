#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat <<'EOF'
Uso: bash publish.sh [--testpypi | --pypi] [--dry-run] [--keep-dist]

  --testpypi   Publica en TestPyPI (predeterminado).
  --pypi       Publica en PyPI; solicita confirmación explícita.
  --dry-run    Ejecuta pruebas, build y validación, pero no sube archivos.
  --keep-dist  Conserva los artefactos en ./dist/ después de terminar.
  --no-git-check
               Permite publicar aunque haya cambios locales o no sea un repositorio Git.
  -h, --help   Muestra esta ayuda.

Variables:
  PYTHON       Intérprete Python alternativo.
EOF
}

REPOSITORY="testpypi"
DRY_RUN="false"
KEEP_DIST="false"
CHECK_GIT="true"

while (($#)); do
  case "$1" in
    --testpypi)
      REPOSITORY="testpypi"
      ;;
    --pypi)
      REPOSITORY="pypi"
      ;;
    --dry-run)
      DRY_RUN="true"
      ;;
    --keep-dist)
      KEEP_DIST="true"
      ;;
    --no-git-check)
      CHECK_GIT="false"
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      printf 'Opción desconocida: %s\n\n' "$1" >&2
      usage >&2
      exit 2
      ;;
  esac
  shift
done

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

if [[ -n "${PYTHON:-}" ]]; then
  PYTHON_BIN="$PYTHON"
elif [[ -x "$ROOT_DIR/.venv/bin/python" ]]; then
  PYTHON_BIN="$ROOT_DIR/.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="$(command -v python3)"
else
  echo "No encuentro Python 3. Define PYTHON o crea .venv." >&2
  exit 1
fi

if [[ "$CHECK_GIT" == "true" ]] && git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  if [[ -n "$(git status --porcelain)" ]]; then
    echo "Hay cambios locales sin confirmar; confirma o usa --no-git-check." >&2
    git status --short
    exit 1
  fi
fi

VERSION="$($PYTHON_BIN - <<'PY'
import tomllib

with open("pyproject.toml", "rb") as file:
    print(tomllib.load(file)["project"]["version"])
PY
)"

if [[ -z "$VERSION" ]]; then
  echo "No se encontró la versión del proyecto en pyproject.toml." >&2
  exit 1
fi

if ! "$PYTHON_BIN" -c 'import build, twine, pytest' >/dev/null 2>&1; then
  echo "Instalando herramientas de desarrollo (build, twine y pytest)..."
  "$PYTHON_BIN" -m pip install --upgrade build twine pytest
fi

DIST_DIR="$ROOT_DIR/dist"
rm -rf "$DIST_DIR"
mkdir -p "$DIST_DIR"

cleanup() {
  if [[ "$KEEP_DIST" != "true" ]]; then
    rm -rf "$DIST_DIR"
  fi
}
trap cleanup EXIT

trap 'echo "Error en el paso de publicación (línea $LINENO)." >&2' ERR

echo "Proyecto: $(basename "$ROOT_DIR")"
echo "Versión: $VERSION"
echo "Ejecutando pruebas..."
"$PYTHON_BIN" -m pytest -q

echo "Construyendo wheel y sdist..."
"$PYTHON_BIN" -m build --outdir "$DIST_DIR"

shopt -s nullglob
ARTIFACTS=("$DIST_DIR"/*)
if ((${#ARTIFACTS[@]} == 0)); then
  echo "El build no generó artefactos." >&2
  exit 1
fi

echo "Validando artefactos..."
"$PYTHON_BIN" -m twine check "${ARTIFACTS[@]}"

if [[ "$DRY_RUN" == "true" ]]; then
  echo "Simulación completada. Artefactos disponibles en ./dist/:"
  printf '  %s\n' "${ARTIFACTS[@]##$ROOT_DIR/}"
  KEEP_DIST="true"
  exit 0
fi

if [[ "$REPOSITORY" == "pypi" ]]; then
  echo "ATENCIÓN: se publicará la versión $VERSION en PyPI, visible para todo el mundo."
  read -r -p 'Escribe PUBLICAR para continuar: ' confirmation
  if [[ "$confirmation" != "PUBLICAR" ]]; then
    echo "Publicación cancelada."
    exit 1
  fi
fi

echo "Subiendo a ${REPOSITORY}..."
if [[ "$REPOSITORY" == "testpypi" ]]; then
  "$PYTHON_BIN" -m twine upload --repository testpypi "${ARTIFACTS[@]}"
else
  "$PYTHON_BIN" -m twine upload "${ARTIFACTS[@]}"
fi

echo "Publicación completada en ${REPOSITORY}: $VERSION"
