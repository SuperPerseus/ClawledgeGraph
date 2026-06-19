"""SQL 表定义加载器"""

import logging
from pathlib import Path
from typing import Dict, List

logger = logging.getLogger(__name__)


class SchemaLoader:
    """SQL 表定义加载器：从 .sql 文件加载建表语句"""

    def __init__(self, schemas_dir: str = None):
        """
        :param schemas_dir: SQL 文件目录路径
        """
        if schemas_dir:
            self._schemas_dir = Path(schemas_dir)
        else:
            self._schemas_dir = Path(__file__).parent

        self._cache: Dict[str, str] = {}

    def load(self, schema_name: str, use_cache: bool = True) -> str:
        """
        加载单个 SQL 文件内容
        :param schema_name: 文件名（不含扩展名）
        :param use_cache: 是否使用缓存
        :return: SQL 语句字符串
        """
        if use_cache and schema_name in self._cache:
            return self._cache[schema_name]

        file_path = self._schemas_dir / f"{schema_name}.sql"
        if not file_path.exists():
            logger.error("SQL 文件不存在: %s", file_path)
            raise FileNotFoundError(f"SQL 文件不存在: {file_path}")

        try:
            sql = file_path.read_text(encoding="utf-8")
            if use_cache:
                self._cache[schema_name] = sql
            logger.debug("成功加载 SQL: %s", schema_name)
            return sql
        except Exception as e:
            logger.error("加载 SQL 文件失败: %s, 错误: %s", file_path, str(e), exc_info=True)
            raise

    def load_all_ordered(self) -> List[str]:
        """
        按文件名序号顺序加载全部 SQL 文件
        :return: SQL 语句列表（按文件名排序）
        """
        sql_files = sorted(self._schemas_dir.glob("*.sql"))
        results = []
        for f in sql_files:
            sql = self.load(f.stem)
            results.append(sql)
        logger.info("按顺序加载了 %d 个 SQL 文件", len(results))
        return results

    def list_available(self) -> List[str]:
        """列出所有可用的 SQL 文件名"""
        sql_files = sorted(self._schemas_dir.glob("*.sql"))
        return [f.stem for f in sql_files]

    def clear_cache(self):
        """清空缓存"""
        self._cache.clear()
