import ipaddress
import os
import socket
import time
from dataclasses import dataclass, field
from urllib.parse import urlparse

import requests

from . import config


class LLMError(Exception):
    pass


class LLMTimeoutError(LLMError):
    pass


class LLMUnavailableError(LLMError):
    pass


class LLMExternalHostError(LLMError):
    """Попытка подключиться к не-local серверу модели.

    Конфиденциальность: пользовательские тексты не должны уходить во внешние
    сервисы, поэтому разрешены только loopback/private-адреса и хосты из
    явного белого списка (переменная LLM_ALLOWED_HOSTS).
    """


# Хосты, которым доверяем без DNS-проверки: имена сервисов из docker-compose
# и имя хоста Docker Desktop. Список расширяется через LLM_ALLOWED_HOSTS.
_DEFAULT_ALLOWED_HOSTS = "ollama,host.docker.internal"


def _allowed_host_names():
    raw = os.getenv("LLM_ALLOWED_HOSTS", _DEFAULT_ALLOWED_HOSTS)
    return {h.strip().lower() for h in raw.split(",") if h.strip()}


# Локальные сети: loopback, RFC1918, link-local, docker/внутренние сети.
# Не полагаемся на ip.is_private: в новых версиях Python он включает
# нероутящиеся, но внешние диапазоны (TEST-NET и т.п.).
_LOCAL_NETWORKS = tuple(
    ipaddress.ip_network(n)
    for n in (
        "127.0.0.0/8",      # loopback IPv4
        "10.0.0.0/8",       # RFC1918
        "172.16.0.0/12",    # RFC1918, сюда попадают сети docker-compose
        "192.168.0.0/16",   # RFC1918
        "169.254.0.0/16",   # link-local
        "::1/128",          # loopback IPv6
        "fc00::/7",         # unique local IPv6
        "fe80::/10",        # link-local IPv6
    )
)


def _ip_is_local(ip_str):
    ip = ipaddress.ip_address(ip_str)
    return any(ip in net for net in _LOCAL_NETWORKS)


def check_local_base_url(base_url):
    """Проверяет, что base_url указывает на локальный сервер модели.

    Разрешено: localhost, loopback (127.x, ::1), частные сети (10.x, 172.16-31.x,
    192.168.x, docker-сети), хосты из LLM_ALLOWED_HOSTS, а также имена,
    которые резолвятся только в локальные адреса (docker-compose сеть).
    Всё остальное блокируется с LLMExternalHostError.
    """
    parsed = urlparse(base_url if "://" in base_url else "http://" + base_url)
    host = (parsed.hostname or "").strip("[]").lower()
    if not host:
        raise LLMExternalHostError(
            f"не могу определить хост в LLM_BASE_URL={base_url!r}; "
            "укажите адрес вида http://localhost:11434"
        )
    if host == "localhost" or host.endswith(".localhost"):
        return
    if host in _allowed_host_names():
        return
    try:
        if _ip_is_local(host):
            return
        raise LLMExternalHostError(
            f"LLM_BASE_URL={base_url!r} указывает на внешний адрес {host}. "
            "Отправка пользовательских текстов во внешние сервисы запрещена. "
            "Используйте локальный сервер модели (Ollama / llama.cpp)."
        )
    except ValueError:
        pass  # это не IP, а доменное имя — проверяем через DNS
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        raise LLMExternalHostError(
            f"хост {host!r} из LLM_BASE_URL не резолвится — нельзя проверить, "
            "что он локальный. Добавьте его в LLM_ALLOWED_HOSTS, если это "
            "доверенный локальный сервис (например, из docker-compose)."
        )
    ips = {info[4][0] for info in infos}
    if ips and all(_ip_is_local(ip) for ip in ips):
        return
    raise LLMExternalHostError(
        f"LLM_BASE_URL={base_url!r} указывает на внешний сервер {host} "
        f"({', '.join(sorted(ips)) or 'нет адресов'}). Отправка пользовательских "
        "текстов во внешние сервисы запрещена."
    )


@dataclass
class GenerationResult:
    text: str
    model: str
    seconds: float
    prompt_tokens: int = 0
    output_tokens: int = 0
    raw: dict = field(default_factory=dict, repr=False)

    @property
    def tokens_per_second(self):
        if self.seconds <= 0 or self.output_tokens == 0:
            return 0.0
        return self.output_tokens / self.seconds


class LLMGenerator:
    def __init__(self, model=None, backend=None, base_url=None, timeout=None, retries=None):
        self.model = model or config.MODEL
        self.backend = backend or config.BACKEND
        self.base_url = (base_url or config.BASE_URL).rstrip("/")
        self.timeout = timeout if timeout is not None else config.TIMEOUT_SECONDS
        self.retries = retries if retries is not None else config.RETRIES

        if self.backend not in ("ollama", "openai"):
            raise ValueError("backend: ollama или openai")

        # конфиденциальность: разрешаем только локальный сервер модели
        check_local_base_url(self.base_url)

    def generate(self, prompt, system=None, preset="document", examples=None, **overrides):
        if not prompt or not prompt.strip():
            raise LLMError("пустой prompt")
        if preset not in config.PRESETS:
            raise LLMError(f"нет такого пресета: {preset}")

        params = dict(config.PRESETS[preset])
        params.update(overrides)

        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        # few-shot: список пар (вопрос, ответ)
        for user_msg, answer in examples or []:
            messages.append({"role": "user", "content": user_msg})
            messages.append({"role": "assistant", "content": answer})
        messages.append({"role": "user", "content": prompt})

        err = None
        for i in range(self.retries + 1):
            try:
                if self.backend == "ollama":
                    return self._ollama(messages, params)
                return self._openai(messages, params)
            except LLMUnavailableError:
                raise
            except LLMError as e:
                err = e
                if i < self.retries:
                    time.sleep(1.5 * (i + 1))
        raise err

    def is_available(self):
        try:
            if self.backend == "ollama":
                r = requests.get(self.base_url + "/api/tags", timeout=5)
                r.raise_for_status()
                for m in r.json().get("models", []):
                    if m["name"] == self.model or m["name"].split(":")[0] == self.model:
                        return True
                return False
            return requests.get(self.base_url + "/v1/models", timeout=5).ok
        except requests.RequestException:
            return False

    def _ollama(self, messages, params):
        body = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "think": False,  # qwen3 иначе долго думает
            "keep_alive": config.KEEP_ALIVE,
            "options": {
                "temperature": params["temperature"],
                "top_p": params["top_p"],
                "repeat_penalty": params["repeat_penalty"],
                "num_predict": params["max_tokens"],
                "num_ctx": params["num_ctx"],
                "stop": params["stop"],
            },
        }
        data, sec = self._post("/api/chat", body)
        text = (data.get("message") or {}).get("content", "")
        return GenerationResult(
            text=clean(text),
            model=data.get("model", self.model),
            seconds=sec,
            prompt_tokens=data.get("prompt_eval_count", 0),
            output_tokens=data.get("eval_count", 0),
            raw=data,
        )

    # llama.cpp server / vllm
    def _openai(self, messages, params):
        body = {
            "model": self.model,
            "messages": messages,
            "temperature": params["temperature"],
            "top_p": params["top_p"],
            "max_tokens": params["max_tokens"],
            "stop": params["stop"] or None,
        }
        data, sec = self._post("/v1/chat/completions", body)
        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            # тело ответа не включаем: оно может содержать текст пользователя
            raise LLMError("сервер модели вернул ответ в неожиданном формате")
        usage = data.get("usage") or {}
        return GenerationResult(
            text=clean(text),
            model=data.get("model", self.model),
            seconds=sec,
            prompt_tokens=usage.get("prompt_tokens", 0),
            output_tokens=usage.get("completion_tokens", 0),
            raw=data,
        )

    def _post(self, path, body):
        t = time.perf_counter()
        try:
            r = requests.post(self.base_url + path, json=body, timeout=(5, self.timeout))
        except requests.exceptions.ConnectionError:
            raise LLMUnavailableError(f"не подключиться к {self.base_url}, сервер запущен?")
        except requests.exceptions.Timeout:
            raise LLMTimeoutError(f"таймаут {self.timeout} с")
        sec = time.perf_counter() - t

        if r.status_code == 404:
            raise LLMUnavailableError(f"модели {self.model} нет (ollama pull {self.model})")
        if r.status_code >= 400:
            # тело ответа сервера не включаем: оно может содержать эхо промпта
            raise LLMError(f"сервер модели ответил ошибкой {r.status_code}")
        try:
            return r.json(), sec
        except ValueError:
            raise LLMError("сервер модели вернул не-JSON ответ")


def clean(text):
    text = text or ""
    if "</think>" in text:
        text = text.split("</think>", 1)[1]
    return text.strip()
