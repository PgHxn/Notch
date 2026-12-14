import httpx
import pytest

from app.brain.providers.base import ChatMessage, ErrorKind, ProviderError
from app.brain.providers.gemini import GeminiProvider
from app.brain.providers.ollama import OllamaClient
from app.brain.providers.openai_compat import OpenAICompatProvider

pytestmark = pytest.mark.anyio

MSGS = [
    ChatMessage("system", "Kamu Xena."),
    ChatMessage("user", "Halo"),
    ChatMessage("assistant", "Hai!"),
    ChatMessage("user", "Siapa kamu?"),
]


def openai(client, key="kunci-1"):
    return OpenAICompatProvider(
        client=client, name="Contoh", base_url="https://api.example.com/v1/", model="m-a", api_key=key
    )


async def test_openai_chat_dan_header(net, client):
    net.add("POST", "/chat/completions", {"choices": [{"message": {"content": "Aku Xena."}}]})
    assert await openai(client).chat(MSGS) == "Aku Xena."
    call = net.calls[0]
    assert call.url == "https://api.example.com/v1/chat/completions"
    assert call.headers["authorization"] == "Bearer kunci-1"
    assert call.body["model"] == "m-a"
    assert call.body["messages"][0] == {"role": "system", "content": "Kamu Xena."}
    assert "temperature" not in call.body


async def test_openai_tanpa_kunci_tidak_kirim_authorization(net, client):
    net.add("POST", "/chat/completions", {"choices": [{"message": {"content": "ok"}}]})
    await openai(client, key=None).chat(MSGS)
    assert "authorization" not in net.calls[0].headers


async def test_openai_list_models_terurut(net, client):
    net.add("GET", "/models", {"data": [{"id": "b"}, {"id": "a"}, {"id": "a"}]})
    assert await openai(client).list_models() == ["a", "b"]


@pytest.mark.parametrize(
    "status, kind",
    [(401, ErrorKind.AUTH), (403, ErrorKind.AUTH), (429, ErrorKind.RATE), (404, ErrorKind.MODEL),
     (400, ErrorKind.BAD_REQUEST), (503, ErrorKind.SERVER)],
)
async def test_openai_status_error(net, client, status, kind):
    net.add("POST", "/chat/completions", (status, {"error": {"message": "x"}}))
    with pytest.raises(ProviderError) as e:
        await openai(client).chat(MSGS)
    assert e.value.kind is kind


async def test_pesan_error_tidak_membocorkan_kunci(net, client):
    net.add("POST", "/chat/completions", (401, {"error": {"message": "bad key kunci-1"}}))
    with pytest.raises(ProviderError) as e:
        await openai(client).chat(MSGS)
    assert "kunci-1" not in e.value.message


async def test_openai_timeout_dan_koneksi_putus(net, client):
    net.add("POST", "/chat/completions", httpx.ReadTimeout("lambat"))
    with pytest.raises(ProviderError) as e:
        await openai(client).chat(MSGS)
    assert e.value.kind is ErrorKind.NETWORK
    net.routes.clear()
    with pytest.raises(ProviderError) as e:
        await openai(client).chat(MSGS)
    assert e.value.kind is ErrorKind.NETWORK


async def test_openai_balasan_aneh_dan_kosong(net, client):
    net.add("POST", "/chat/completions", {"nope": 1})
    with pytest.raises(ProviderError) as e:
        await openai(client).chat(MSGS)
    assert e.value.kind is ErrorKind.UNKNOWN
    net.routes.clear()
    net.add("POST", "/chat/completions", {"choices": [{"message": {"content": "  "}}]})
    with pytest.raises(ProviderError):
        await openai(client).chat(MSGS)


def gemini(client):
    return GeminiProvider(
        client=client, name="Gemini", base_url="https://generativelanguage.googleapis.com/v1beta",
        model="models/gemini-x", api_key="kunci-g",
    )


async def test_gemini_chat(net, client):
    net.add("POST", ":generateContent", {"candidates": [{"content": {"parts": [{"text": "Hai, "}, {"text": "aku Xena."}]}}]})
    assert await gemini(client).chat(MSGS) == "Hai, aku Xena."
    call = net.calls[0]
    assert call.url == "https://generativelanguage.googleapis.com/v1beta/models/gemini-x:generateContent"
    assert call.headers["x-goog-api-key"] == "kunci-g"
    assert "kunci-g" not in call.url
    assert call.body["systemInstruction"]["parts"][0]["text"] == "Kamu Xena."
    assert [c["role"] for c in call.body["contents"]] == ["user", "model", "user"]


async def test_gemini_diblokir_dan_kosong(net, client):
    net.add("POST", ":generateContent", {"promptFeedback": {"blockReason": "SAFETY"}})
    with pytest.raises(ProviderError) as e:
        await gemini(client).chat(MSGS)
    assert e.value.kind is ErrorKind.BAD_REQUEST and "SAFETY" in e.value.message


async def test_gemini_list_models_hanya_generate_content(net, client):
    net.add("GET", "/models", {"models": [
        {"name": "models/gemini-b", "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/embed-1", "supportedGenerationMethods": ["embedContent"]},
        {"name": "models/gemini-a", "supportedGenerationMethods": ["generateContent", "countTokens"]},
    ]})
    assert await gemini(client).list_models() == ["gemini-a", "gemini-b"]


def ollama(client):
    return OllamaClient(client, "http://127.0.0.1:11434")


async def test_saldo_habis_402_dijelaskan_dan_tidak_mengulang(net, client):
    net.add("POST", "chat/completions", (402, {"error": {"code": "insufficient_balance", "message": "insufficient balance: available Rp 3"}}))
    p = OpenAICompatProvider(client=client, name="Kenari", base_url="https://kenari.id/v1", model="m", api_key="k")
    with pytest.raises(ProviderError) as e:
        await p.chat(MSGS)
    assert e.value.kind is ErrorKind.RATE and "Saldo Kenari tidak cukup" in e.value.message and "Rp 3" not in e.value.message
    assert len(net.calls_to("chat/completions")) == 1


async def test_ollama_models_dan_loaded(net, client):
    net.add("GET", "/api/tags", {"models": [{"name": "qwen2.5:3b", "size": 1900000000}]})
    net.add("GET", "/api/ps", {"models": [{"name": "qwen2.5:3b"}]})
    models = await ollama(client).list_models()
    assert models[0].name == "qwen2.5:3b" and models[0].size == 1900000000
    assert await ollama(client).loaded() == ["qwen2.5:3b"]


async def test_ollama_chat_keep_alive_pendek(net, client):
    net.add("POST", "/api/chat", {"message": {"content": "Halo"}})
    assert await ollama(client).chat(MSGS, "qwen2.5:3b") == "Halo"
    body = net.calls[0].body
    assert body["stream"] is False and body["keep_alive"] == "1m" and body["model"] == "qwen2.5:3b"


async def test_ollama_model_belum_terpasang(net, client):
    net.add("POST", "/api/chat", (404, {"error": "model 'x' not found"}))
    with pytest.raises(ProviderError) as e:
        await ollama(client).chat(MSGS, "x")
    assert e.value.kind is ErrorKind.MODEL and "ollama pull x" in e.value.message


async def test_ollama_ram_tidak_cukup(net, client):
    net.add("POST", "/api/chat", (500, {"error": "model requires more system memory (4.5 GiB) than is available (2.0 GiB)"}))
    with pytest.raises(ProviderError) as e:
        await ollama(client).chat(MSGS, "x")
    assert e.value.kind is ErrorKind.MEMORY


async def test_ollama_unload(net, client):
    net.add("POST", "/api/generate", {"done": True})
    await ollama(client).unload("qwen2.5:3b")
    assert net.calls[0].body == {"model": "qwen2.5:3b", "keep_alive": 0}


async def test_ollama_mati(net, client):
    with pytest.raises(ProviderError) as e:
        await ollama(client).list_models()
    assert e.value.kind is ErrorKind.NETWORK
