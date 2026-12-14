#!/bin/bash
# Entorno de Python del toolkit (opencv + numpy + pyyaml). Crear una vez.
set -e
cd "$(dirname "$0")"
python3 -m venv .venv
./.venv/bin/pip install -q --upgrade pip
./.venv/bin/pip install -q -r requirements.txt
./.venv/bin/python -c "import cv2, numpy, yaml; print('listo: opencv', cv2.__version__, '| numpy', numpy.__version__)"
echo "Usar: ./.venv/bin/python render.py guiones/avion_papel.yaml"
