"""用户数据模型定义"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass
class User:
    """用户数据模型"""
    id: UUID
    username: str
    password_hash: str
    neo4j_label: str
    created_at: datetime
    is_active: bool


@dataclass
class MemoryIntegrationResult:
    """记忆整合结果"""
    forgotten: int
    updated: int
    added: int
    final_count: int
