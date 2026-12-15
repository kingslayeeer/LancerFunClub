import os

API_URL = os.getenv('FRONTEND_API_URL', 'http://127.0.0.1:8000').rstrip('/')
TIMEOUT = 300
