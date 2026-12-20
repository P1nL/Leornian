ALTER TABLE platform.model_connections DROP CONSTRAINT model_connections_protocol_check;
ALTER TABLE platform.model_connections ADD CHECK (
    protocol IN (
        'chat_completions', 'dashscope', 'cohere_v2', 'openai_responses', 'anthropic',
        'azure_openai', 'gemini_embedding', 'jina_embedding', 'nvidia_embedding', 'ollama_embedding'
    )
);
