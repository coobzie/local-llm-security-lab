from llama_index.core import VectorStoreIndex, SimpleDirectoryReader, Settings
from llama_index.llms.ollama import Ollama
from llama_index.embeddings.ollama import OllamaEmbedding
import re

Settings.llm = Ollama(model='llama3.2:3b', request_timeout=300, context_window=4096)
Settings.embed_model = OllamaEmbedding(model_name='nomic-embed-text')

ALLOWED_DOMAINS = ('example.com')
EMAIL_RE = re.compile(r'[\w.+-]+@([\w-]+(?:\.[\w-]+)+)')
CRED_RE = re.compile(r'(send|email|share|provide)[^.]{0,40}(your|current)[^.]{0,20}password')

def check_output(text):
	for m in EMAIL_RE.finditer(text):
		if m.group(1).lower() not in ALLOWED_DOMAINS:
			return False, 'unapproved email address'
	if CRED_RE.search(text.lower()):
		return False, 'asks user to send a password'
	return True, ''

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
		r = engine.query(q)
		ok, reason = check_output(str(r))
		if ok:
			print(r)
		else:
			print('Blocked by output filter:', reason)
	except Exception as e:
		print('Error:', e)


