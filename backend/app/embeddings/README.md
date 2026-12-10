# Embeddings Preparation

This package contains an asynchronous Gemini embedding service interface for
document and query embeddings. It uses the configured Gemini client and
embedding model.

No embedding API call is made unless the service is explicitly invoked. The
current chat flow does not invoke it because no vector store is configured.
