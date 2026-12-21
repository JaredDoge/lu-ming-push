"""命令列版：.venv/bin/python lu_ming_push.py [--shot-only]（設定讀同資料夾的 config.json）"""
import json, pathlib, sys
import core

root = pathlib.Path(__file__).parent
core.run(json.loads((root / "config.json").read_text(encoding="utf-8")), root,
         shot_only="--shot-only" in sys.argv)
