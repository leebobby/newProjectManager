"""高阶算法集合：兼容旧单选字符串，不拆分名称里的逗号。"""
import json


def algorithm_values(value):
    if value is None or value == '':
        return []
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
        except (ValueError, TypeError):
            decoded = None
        value = decoded if isinstance(decoded, list) else [value]
    if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
        raise ValueError('高阶算法特性必须为文本列表')
    return list(dict.fromkeys(v.strip() for v in value if v.strip()))
