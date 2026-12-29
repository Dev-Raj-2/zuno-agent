from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class JiraBug:
    key: str
    summary: str
    description: str = ""
    priority: str = "Medium"
    status: str = "Unknown"
    reporter: str = "Unknown"
    assignee: Optional[str] = None
    labels: list[str] = field(default_factory=list)
    components: list[str] = field(default_factory=list)
    created: Optional[datetime] = None
    updated: Optional[datetime] = None
    url: str = ""
    stack_trace: Optional[str] = None
    error_message: Optional[str] = None
    affected_files: list[str] = field(default_factory=list)


@dataclass
class MemoryEntry:
    key: str
    type: str
    content: dict
    created_at: str = ""
    updated_at: str = ""
    tags: list[str] = field(default_factory=list)

    def __post_init__(self):
        if not self.created_at:
            self.created_at = datetime.now().isoformat()
        if not self.updated_at:
            self.updated_at = self.created_at
