"""路由处理器公共基类"""

import json
from datetime import datetime, date
from decimal import Decimal
from typing import Any
from uuid import UUID

from aiohttp import web


def _serialize(obj: Any) -> Any:
    """JSON 序列化辅助：正确处理 datetime / Decimal / UUID / asyncpg.Record 等非标准类型。"""
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, UUID):
        return str(obj)
    # asyncpg.Record 及其他 Mapping 类型（支持 keys()）直接转 dict
    if hasattr(obj, "keys"):
        return dict(obj)
    return str(obj)


class BaseRouteHandler:
    """所有路由处理器的公共基类，提供通用工具方法。"""

    def _json_response(self, data: Any, status: int = 200) -> web.Response:
        """构建 JSON 响应，正确序列化 datetime / Decimal / UUID / asyncpg.Record 等类型。"""
        return web.Response(
            text=json.dumps(data, ensure_ascii=False, default=_serialize),
            content_type="application/json",
            status=status,
        )
