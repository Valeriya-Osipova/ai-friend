"""Ручная проверка запущенного локального backend. Один ход в основном чате."""
from uuid import uuid4

import httpx


def main():
    with httpx.Client(base_url="http://127.0.0.1:8000/api/", timeout=None, trust_env=False) as api:
        status = api.get("provider").raise_for_status().json()
        if status["mode"] != "openai" or status["state"] == "configuration_error":
            raise SystemExit(status["detail"])
        print("Платный запрос отправит профиль и до 11 предыдущих реплик в OpenAI.")
        if input("Введите SEND для отправки тестовой реплики: ") != "SEND":
            return
        response = api.post("messages", json={
            "text": "Привет! Назови одним словом цвет неба в ясный день.",
            "client_message_id": str(uuid4()),
        })
        state = api.get("provider").raise_for_status().json()
        if not response.is_success or state["state"] != "connected":
            raise SystemExit("Проверка не прошла. " + state["detail"])
        print("Ответ получен. Проверьте чат и http://127.0.0.1:8000/api/usage")


if __name__ == "__main__":
    try:
        main()
    except httpx.HTTPError:
        raise SystemExit("Проверьте запуск backend и соединение с ним.") from None
