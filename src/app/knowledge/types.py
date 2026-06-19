"""知识图谱核心数据类型定义"""

from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field
from enum import Enum


class EntityType(Enum):
    """实体类型枚举"""
    DISEASE = "Disease"                     # 疾病
    SYMPTOM = "Symptom"                     # 症状
    RISK_FACTOR = "RiskFactor"              # 风险因素
    PROTECTIVE_FACTOR = "ProtectiveFactor"  # 保护因素
    TREATMENT = "Treatment"                 # 治疗/干预方法
    OUTCOME = "Outcome"                     # 结局
    CONCEPT = "Concept"                     # 相关概念


@dataclass
class Triple:
    """三元组数据结构"""
    head: str                     # 头实体
    head_type: EntityType         # 头实体类型
    relation: str                 # 关系
    tail: str                     # 尾实体
    tail_type: EntityType         # 尾实体类型
    confidence: float = 1.0       # 置信度
    source: Optional[str] = None  # 来源文本

    def __post_init__(self):
        """规范化实体类型：允许以字符串传入，统一转为 EntityType 枚举。"""
        if not isinstance(self.head_type, EntityType):
            self.head_type = EntityType(self.head_type)
        if not isinstance(self.tail_type, EntityType):
            self.tail_type = EntityType(self.tail_type)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "head": self.head,
            "head_type": self.head_type.value,
            "relation": self.relation,
            "tail": self.tail,
            "tail_type": self.tail_type.value,
            "confidence": self.confidence,
            "source": self.source
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Triple":
        """从字典创建"""
        return cls(
            head=data["head"],
            head_type=EntityType(data["head_type"]),
            relation=data["relation"],
            tail=data["tail"],
            tail_type=EntityType(data["tail_type"]),
            confidence=data.get("confidence", 1.0),
            source=data.get("source")
        )


@dataclass
class TripleExtractionResult:
    """三元组提取结果"""
    triples: List[Triple]
    total_count: int
    by_confidence: Dict[str, List[Triple]] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "triples": [t.to_dict() for t in self.triples],
            "total_count": self.total_count,
            "by_confidence": {
                key: [t.to_dict() for t in triples]
                for key, triples in self.by_confidence.items()
            }
        }


@dataclass
class RelationDiscoveryResult:
    """关系发现结果"""
    relations: List[str]
    unique_relations: List[str]
    total_count: int

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "relations": self.relations,
            "unique_relations": self.unique_relations,
            "total_count": self.total_count
        }
