"""Проверки конфиденциальности LLM-модуля (задача участника 4).

1. Подключение к локальному Ollama разрешено.
2. Подключение к внешнему серверу блокируется.
3. Запуск через Docker поддерживается (имя сервиса из docker-compose).
4. Конфиденциальные данные не попадают в сообщения об ошибках.
"""

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from llm_module import (
    LLMError,
    LLMExternalHostError,
    LLMGenerator,
    LLMTimeoutError,
    LLMUnavailableError,
    check_local_base_url,
)

SECRET = "Иванов Иван Иванович, договор 77-123, паспорт 4500 123456"


# --- фейковый сервер модели, который в ответах на ошибки эхом возвращает промпт ---


class LeakyHandler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, data):
        raw = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/chat":
            # сервер упал и вернул в теле ошибки эхо промпта пользователя
            self._send(500, {"error": "failed on input: " + body["messages"][-1]["content"]})
        elif self.path == "/v1/chat/completions":
            # сервер вернул ответ в странном формате, внутри — текст пользователя
            self._send(200, {"unexpected": body["messages"][-1]["content"]})


@pytest.fixture(scope="module")
def leaky_server():
    srv = HTTPServer(("127.0.0.1", 0), LeakyHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def fake_dns(ips):
    """Подмена DNS: hostname резолвится в заданные адреса."""

    def _getaddrinfo(host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port or 0)) for ip in ips]

    return _getaddrinfo


# --- 1. Подключение к локальному Ollama разрешено ---


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:11434",
        "http://127.0.0.1:11434",
        "http://[::1]:11434",
        "http://127.0.0.5:11434",  # весь 127.0.0.0/8 — loopback
    ],
)
def test_local_urls_allowed(url):
    check_local_base_url(url)  # не должно кидать исключение
    LLMGenerator(base_url=url)  # и конструктор тоже


def test_local_generate_works(leaky_server):
    # конструктор не мешает обычной работе с локальным сервером
    llm = LLMGenerator(model="any", base_url=leaky_server, retries=0)
    with pytest.raises(LLMError):  # 500 от leaky-сервера, но не LLMExternalHostError
        llm.generate("привет")


# --- 2. Подключение к внешнему серверу блокируется ---


@pytest.mark.parametrize(
    "url",
    [
        "http://8.8.8.8:11434",  # внешний IP напрямую
        "http://1.2.3.4:8080",
        "https://93.184.216.34/v1",
    ],
)
def test_external_ip_blocked(url):
    with pytest.raises(LLMExternalHostError):
        LLMGenerator(base_url=url)


def test_external_domain_blocked(monkeypatch):
    # домен резолвится в публичный адрес — блокируем
    monkeypatch.setattr(socket, "getaddrinfo", fake_dns(["93.184.216.34"]))
    with pytest.raises(LLMExternalHostError):
        LLMGenerator(base_url="http://api.external-llm.example.com/v1")


def test_unresolvable_host_blocked(monkeypatch):
    # имя не резолвится — локальность проверить нельзя, блокируем
    def _fail(host, port, *args, **kwargs):
        raise socket.gaierror("name or service not known")

    monkeypatch.setattr(socket, "getaddrinfo", _fail)
    with pytest.raises(LLMExternalHostError):
        LLMGenerator(base_url="http://some-unknown-host:11434")


def test_broken_url_blocked():
    with pytest.raises(LLMExternalHostError):
        LLMGenerator(base_url="not-a-url")


# --- 3. Запуск через Docker поддерживается ---


def test_docker_compose_service_name_allowed():
    # в docker-compose.yml бэкенд ходит на http://ollama:11434
    check_local_base_url("http://ollama:11434")
    LLMGenerator(base_url="http://ollama:11434")


def test_docker_custom_host_via_env(monkeypatch):
    # свой внутренний хост можно разрешить переменной окружения
    monkeypatch.setenv("LLM_ALLOWED_HOSTS", "llm-server,ollama")
    check_local_base_url("http://llm-server:11434")


def test_docker_network_hostname_allowed(monkeypatch):
    # имя из внутренней docker-сети резолвится в частный адрес — разрешаем
    monkeypatch.setattr(socket, "getaddrinfo", fake_dns(["172.18.0.2"]))
    check_local_base_url("http://custom-llm:11434")


def test_private_ip_allowed():
    check_local_base_url("http://192.168.1.50:11434")
    check_local_base_url("http://10.0.0.7:11434")
    check_local_base_url("http://172.20.0.3:11434")


# --- 4. Конфиденциальные данные не попадают в сообщения об ошибках ---


def test_http_error_has_no_user_data(leaky_server):
    llm = LLMGenerator(model="any", base_url=leaky_server, retries=0)
    with pytest.raises(LLMError) as exc_info:
        llm.generate(SECRET)
    assert SECRET not in str(exc_info.value)
    assert "паспорт" not in str(exc_info.value)
    assert "500" in str(exc_info.value)  # код ошибки остался для отладки


def test_malformed_response_has_no_user_data(leaky_server):
    llm = LLMGenerator(model="any", backend="openai", base_url=leaky_server, retries=0)
    with pytest.raises(LLMError) as exc_info:
        llm.generate(SECRET)
    assert SECRET not in str(exc_info.value)
    assert "паспорт" not in str(exc_info.value)


def test_connection_error_has_no_user_data():
    llm = LLMGenerator(model="any", base_url="http://127.0.0.1:1", retries=0)
    with pytest.raises(LLMUnavailableError) as exc_info:
        llm.generate(SECRET)
    assert SECRET not in str(exc_info.value)


def test_timeout_error_has_no_user_data(leaky_server, monkeypatch):
    # таймаут: в сообщении только таймаут, без данных запроса
    def _hang(*args, **kwargs):
        import requests

        raise requests.exceptions.Timeout()

    monkeypatch.setattr("requests.post", _hang)
    llm = LLMGenerator(model="any", base_url=leaky_server, retries=0)
    with pytest.raises(LLMTimeoutError) as exc_info:
        llm.generate(SECRET)
    assert SECRET not in str(exc_info.value)
