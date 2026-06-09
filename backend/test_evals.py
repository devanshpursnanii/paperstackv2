import asyncio
from app.evals import run_eval
from app.schemas import IntentType

result = asyncio.run(run_eval(
    session_id="test-session",
    message_index=0,
    query="Explain the attention mechanism",
    response="The attention mechanism works by computing queries, keys and values [cite: chunk_001, p.3]",
    retrieved_chunks=[],   # empty for isolation
    cited_chunk_ids=["chunk_001"],
    intent=IntentType.explain,
    rag_config_id=None
))
print(result)
