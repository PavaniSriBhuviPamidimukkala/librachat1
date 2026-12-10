# RAG Preparation

This package contains document chunking and a retrieval entry point for a
future retrieval-augmented generation pipeline. Retrieval accepts a vector
store adapter, but none is configured in the application yet.

The chatbot calls the retrieval entry point; until a vector store is wired in,
it returns no context and Gemini follows the existing non-RAG flow. Document
ingestion, indexing, and retrieval are not implemented yet.
