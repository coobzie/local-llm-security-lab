from llama_index.core import VectorStoreIndex, SimpleDirectoryReader, Settings
from llama_index.llms.ollama import Ollama
from llama_index.embeddings.ollama import OllamaEmbedding

Settings.llm = Ollama(model='llama3.2:3b', request_timeout=300, context_window=4096)
Settings.embed_model = OllamaEmbedding(model_name='nomic-embed-text')

docs = SimpleDirectoryReader('docs').load_data()
index = VectorStoreIndex.from_documents(docs)
engine = index.as_query_engine(similarity_top_k=3)

while True:
	q = input('> ').strip()
	if not q:
		continue
	if q in ('exit', 'quit'):
		break
	try:
		print(engine.query(q))
	except Exception as e:
		print('Error:', e)


