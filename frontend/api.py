import requests
from config import API_URL, TIMEOUT


def request(method, path, payload=None):
    try:
        with requests.Session() as session:
            session.trust_env = False
            response = session.request(method, API_URL + path, json=payload, timeout=(5, TIMEOUT), allow_redirects=False)
        if not 200 <= response.status_code < 300:
            raise RuntimeError(f'Ошибка backend: HTTP {response.status_code}')
        return response.json()
    except requests.RequestException:
        raise RuntimeError('Backend недоступен или превышено время ожидания.') from None
    except ValueError:
        raise RuntimeError('Backend вернул некорректный ответ.') from None


def taxonomy():
    return request('GET', '/taxonomy')


def generate(payload):
    return request('POST', '/generate', payload)


def edit(text, style, length):
    return request('POST', '/edit', {'text': text, 'style': style, 'length': length})
