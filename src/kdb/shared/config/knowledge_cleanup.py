"""Review scope shared by the retrieval endpoint and the offline cleanup task."""
import re
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

QualityLevel = Literal['high', 'mid', 'low']
CleanupRelation = Literal['duplicate', 'overlap', 'conflict']


class CleanupScope(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)

    client: str = Field(min_length=1, max_length=255)
    user: Optional[str] = None
    index: Optional[str] = None
    data_type: Literal['qa', 'segment'] = 'qa'
    quality_level: Optional[QualityLevel] = 'high'
    relations: list[CleanupRelation] = Field(
        default_factory=lambda: ['duplicate', 'overlap', 'conflict'], min_length=1, max_length=3)
    keep_rule: Literal['approved_then_newest'] = 'approved_then_newest'
    dry_run: bool = False
    batch_size: int = Field(default=200, ge=1, le=500)

    @model_validator(mode='after')
    def validate_scope(self):
        if self.index is None:
            self.index = self.client
        for key in ('client', 'index'):
            if not re.fullmatch(r'[a-z0-9][a-z0-9_.-]*', getattr(self, key)):
                raise ValueError(key + ' must identify one index; wildcards and lists are forbidden')
        if len(set(self.relations)) != len(self.relations):
            raise ValueError('relations must not contain duplicate values')
        return self
