"""Prevent future business models/columns from silently missing MCP support."""
from dataclasses import replace
import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.fixture
def metadata(client):
    # App/model imports must happen after conftest selects its isolated database.
    import models
    from mcp_catalog import SOURCES, FIELD_EXCLUSIONS
    return ({mapper.class_.__name__: mapper.class_ for mapper in models.Base.registry.mappers},
            dict(SOURCES), {name: dict(fields) for name, fields in FIELD_EXCLUSIONS.items()})


def changed_model(original, add=(), remove=()):
    from sqlalchemy import Column, MetaData, String, Table
    columns = [Column(c.name, c.type) for c in original.__table__.c if c.name not in remove]
    columns.extend(Column(name, String) for name in add)
    table = Table(original.__tablename__, MetaData(), *columns)
    return type(original.__name__, (), {"__table__": table, "__tablename__": table.name})


def test_current_models_and_columns_are_explicitly_classified(metadata):
    from mcp_coverage import coverage_errors
    assert coverage_errors() == []


def test_new_model_requires_mcp_registration_or_reason(metadata):
    from mcp_coverage import coverage_errors
    from sqlalchemy import Column, Integer, MetaData, Table
    mapped, _, _ = metadata
    mapped["FutureBusiness"] = type("FutureBusiness", (), {"__tablename__": "future_business",
        "__table__": Table("future_business", MetaData(), Column("id", Integer))})
    errors = coverage_errors(mapped_models=mapped)
    assert any("FutureBusiness: 新增模型尚未适配MCP" in error for error in errors)


def test_new_column_fails_until_added_to_public_query_fields(metadata):
    from mcp_coverage import coverage_errors
    mapped, sources, _ = metadata
    mapped["Customer"] = changed_model(mapped["Customer"], add=["new_progress"])
    assert any("Customer.new_progress: 新增字段尚未适配MCP" in error for error in coverage_errors(mapped_models=mapped))
    sources["customers"] = replace(sources["customers"], fields=(*sources["customers"].fields, "new_progress"))
    assert coverage_errors(sources=sources, mapped_models=mapped) == []


def test_excluded_new_field_needs_reason_and_cannot_be_exposed(metadata):
    from mcp_coverage import coverage_errors
    mapped, sources, exclusions = metadata
    mapped["Customer"] = changed_model(mapped["Customer"], add=["internal_marker"])
    exclusions["Customer"] = {"internal_marker": "内部运行标记，不作为业务信息开放。"}
    assert coverage_errors(mapped_models=mapped, field_exclusions=exclusions) == []
    sources["customers"] = replace(sources["customers"], fields=(*sources["customers"].fields, "internal_marker"))
    assert any("禁止同时开放查询和声明排除" in e for e in coverage_errors(sources=sources, mapped_models=mapped, field_exclusions=exclusions))
    exclusions["Customer"]["internal_marker"] = " "
    assert any("排除字段必须写明原因" in e for e in coverage_errors(mapped_models=mapped, field_exclusions=exclusions))


def test_renamed_or_deleted_field_requires_catalog_update(metadata):
    from mcp_coverage import coverage_errors
    mapped, _, _ = metadata
    mapped["Customer"] = changed_model(mapped["Customer"], remove=["intro"])
    assert any("Customer.intro: 字段已不存在" in e for e in coverage_errors(mapped_models=mapped))


@pytest.mark.parametrize("problem", ["no_reason", "removed_model", "both_registered", "stale_field"])
def test_exclusion_declarations_cannot_silently_hide_missing_work(metadata, problem):
    from mcp_catalog import MODEL_EXCLUSIONS
    from mcp_coverage import coverage_errors
    mapped, _, fields = metadata
    models = dict(MODEL_EXCLUSIONS)
    if problem == "no_reason":
        models["SpecialEditLock"] = ""
    elif problem == "removed_model":
        models["RemovedModel"] = "旧模型"
    elif problem == "both_registered":
        models["Customer"] = "已注册的模型不能再排除"
    else:
        fields["User"]["removed_secret"] = "已不存在的字段"
    assert coverage_errors(mapped_models=mapped, model_exclusions=models, field_exclusions=fields)


def test_invalid_module_is_rejected(metadata):
    from mcp_coverage import coverage_errors
    _, sources, _ = metadata
    sources["customers"] = replace(sources["customers"], module="not_a_module")
    assert any("有效的业务模块" in e for e in coverage_errors(sources=sources))


def test_cli_coverage_check_does_not_start_app_or_create_database(metadata, tmp_path):
    checker = Path(__file__).resolve().parents[1] / "mcp_coverage.py"
    result = subprocess.run([sys.executable, str(checker)], cwd=tmp_path, capture_output=True,
                            env={**os.environ, "PYTHONIOENCODING": "cp1252"})
    assert result.returncode == 0, result.stderr.decode("utf-8")
    assert "MCP覆盖检查通过" in result.stdout.decode("utf-8")
    assert not list(tmp_path.glob("app.db*"))
