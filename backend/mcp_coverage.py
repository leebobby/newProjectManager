"""Check MCP model/column coverage using metadata only; never open a database."""
import sys

import models
from mcp_catalog import FIELD_EXCLUSIONS, MODEL_EXCLUSIONS, MODULES, SOURCES


def coverage_errors(sources=None, mapped_models=None, model_exclusions=None, field_exclusions=None):
    sources = SOURCES if sources is None else sources
    mapped_models = {mapper.class_.__name__: mapper.class_ for mapper in models.Base.registry.mappers} if mapped_models is None else mapped_models
    model_exclusions = MODEL_EXCLUSIONS if model_exclusions is None else model_exclusions
    field_exclusions = FIELD_EXCLUSIONS if field_exclusions is None else field_exclusions
    errors, registered = [], {}
    for source, spec in sources.items():
        if spec.model_name not in mapped_models:
            errors.append(f"{source}: 注册的模型 {spec.model_name} 不存在，请同步重命名或移除数据源。")
            continue
        if spec.model_name in registered:
            errors.append(f"{spec.model_name}: 重复注册于 {registered[spec.model_name]} 和 {source}。")
        registered[spec.model_name] = source
        model = mapped_models[spec.model_name]
        if source != model.__tablename__:
            errors.append(f"{source}: 数据源名称应与模型表名 {model.__tablename__} 一致。")
        if spec.module not in MODULES or not spec.label.strip():
            errors.append(f"{source}: 需要有效的业务模块和非空说明。")
        if len(spec.fields) != len(set(spec.fields)):
            errors.append(f"{source}: 存在重复的查询字段。")
        actual = set(model.__table__.c.keys())
        exposed = set(spec.fields)
        excluded = set(field_exclusions.get(spec.model_name, {}))
        for field in sorted(actual - exposed - excluded):
            errors.append(f"{spec.model_name}.{field}: 新增字段尚未适配MCP；加入SOURCES.fields，或在FIELD_EXCLUSIONS登记明确原因。")
        for field in sorted((exposed | excluded) - actual):
            errors.append(f"{spec.model_name}.{field}: 字段已不存在，请同步更新查询目录和排除声明。")
        for field in sorted(exposed & excluded):
            errors.append(f"{spec.model_name}.{field}: 禁止同时开放查询和声明排除。")
        for field, reason in field_exclusions.get(spec.model_name, {}).items():
            if not isinstance(reason, str) or not reason.strip():
                errors.append(f"{spec.model_name}.{field}: 排除字段必须写明原因。")
    for name in sorted(set(mapped_models) - set(registered) - set(model_exclusions)):
        errors.append(f"{name}: 新增模型尚未适配MCP；注册SOURCES，或在MODEL_EXCLUSIONS登记明确原因。")
    for name, reason in model_exclusions.items():
        if name not in mapped_models:
            errors.append(f"{name}: 排除的模型已不存在，请移除过期声明。")
        if name in registered:
            errors.append(f"{name}: 禁止同时注册查询和排除整个模型。")
        if not isinstance(reason, str) or not reason.strip():
            errors.append(f"{name}: 排除模型必须写明原因。")
    for name in set(field_exclusions) - set(registered):
        errors.append(f"{name}: 字段排除声明必须对应已注册的数据源。")
    return errors


def main():
    errors = coverage_errors()
    if errors:
        print("MCP覆盖检查失败：", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 1
    print(f"MCP覆盖检查通过：{len(SOURCES)}类数据库记录的全部字段已登记为开放或明确排除。")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    raise SystemExit(main())
