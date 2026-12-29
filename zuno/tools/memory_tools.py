from . import registry

_memory_system = None


def set_memory_system(memory):
    global _memory_system
    _memory_system = memory


@registry.register(
    name="memory_read",
    description="Search past investigations, patterns, and knowledge from memory. Use this to check if you've seen similar bugs before.",
    parameters_schema={
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "Search query (keywords like 'search timeout', 'payment failure', bug keys like 'PROJ-123')"
            },
            "type": {
                "type": "string",
                "enum": ["investigations", "patterns", "knowledge"],
                "description": "Filter by memory type. Omit to search all types."
            }
        },
        "required": ["query"]
    }
)
def memory_read(query: str, type: str = None) -> list[dict]:
    if _memory_system is None:
        return []
    return _memory_system.search(query, type_filter=type)


@registry.register(
    name="memory_write",
    description="Save investigation findings, patterns, or knowledge to memory for future reference. Always save after completing a bug investigation.",
    parameters_schema={
        "type": "object",
        "properties": {
            "key": {
                "type": "string",
                "description": "Unique key (e.g. bug key 'PROJ-123' or pattern name 'search-latency-payment-hang')"
            },
            "type": {
                "type": "string",
                "enum": ["investigations", "patterns", "knowledge"],
                "description": "Type of memory to save"
            },
            "content": {
                "type": "object",
                "description": "The data to store. For investigations: include summary, root_cause, fix_suggestion, affected_files, confidence, severity, tags. For patterns: include description, occurrences, common_cause, recommended_fix, tags."
            }
        },
        "required": ["key", "type", "content"]
    }
)
def memory_write(key: str, type: str, content: dict) -> str:
    if _memory_system is None:
        return "Memory system not initialized"
    tags = content.pop("tags", [])
    _memory_system.save(key, type, content, tags=tags)
    return f"Saved to memory: [{type}] {key}"
