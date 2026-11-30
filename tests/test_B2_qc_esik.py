# -*- coding: utf-8 -*-
"""B2 (2026-11-11), kalem 3: QC eşiği tek yerde.

``config/defaults.py`` ``QC_MIN_SCORE`` tek kaynaktır;
``latex_pipeline/config.py`` (``PipelineConfig.min_qc_score``) ve
``latex_pipeline/autofix.py`` (``DEFAULT_MIN_QC_SCORE``) oradan alır.
Davranış değişmez: eşik 90.
"""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _assigned_value(path: Path, name: str) -> ast.expr:
    """*path* içinde *name* adına atanan ifadenin AST düğümü."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == name:
                    return node.value
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if node.target.id == name and node.value is not None:
                return node.value
    raise AssertionError(f"{name} ataması {path} içinde yok")


def test_esik_merkezi_sabit_ve_degeri_degismedi():
    from config.defaults import QC_MIN_SCORE

    assert QC_MIN_SCORE == 90.0


def test_pipeline_config_esigi_merkezden_alir():
    from config.defaults import QC_MIN_SCORE
    from latex_pipeline.config import PipelineConfig

    assert PipelineConfig().min_qc_score == QC_MIN_SCORE
    value = _assigned_value(ROOT / "latex_pipeline" / "config.py", "min_qc_score")
    assert isinstance(value, ast.Name) and value.id == "QC_MIN_SCORE", (
        "min_qc_score sihirli sayı olmamalı; config.defaults.QC_MIN_SCORE")


def test_autofix_esigi_merkezden_alir():
    from config.defaults import QC_MIN_SCORE
    from latex_pipeline import autofix

    assert autofix.DEFAULT_MIN_QC_SCORE == QC_MIN_SCORE
    assert autofix.AutoFixReport().min_qc_score == QC_MIN_SCORE
    value = _assigned_value(ROOT / "latex_pipeline" / "autofix.py",
                            "DEFAULT_MIN_QC_SCORE")
    assert isinstance(value, ast.Name) and value.id == "QC_MIN_SCORE", (
        "DEFAULT_MIN_QC_SCORE sihirli sayı olmamalı")


def test_kayip_tavani_esigin_altinda():
    """Kayıpsızlık kapısının tavanı her zaman eşiğin altındadır."""
    from config.defaults import QC_LOSS_GATE_MARGIN, QC_MIN_SCORE

    assert QC_LOSS_GATE_MARGIN > 0
    assert QC_MIN_SCORE - QC_LOSS_GATE_MARGIN < QC_MIN_SCORE
