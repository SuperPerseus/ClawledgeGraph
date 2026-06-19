"""raw_triples 表操作"""

import logging
from .base_repo import BaseRepo

logger = logging.getLogger(__name__)


class RawTripleRepo(BaseRepo):
    """原始三元组表操作"""

    TABLE = "raw_triples"
    CONFLICT_COLUMNS = (
        "head", "head_type", "relation", "tail", "tail_type",
        "confidence", "source_id", "pipeline_id"
    )
