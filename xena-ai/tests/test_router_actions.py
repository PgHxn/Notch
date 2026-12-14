import json

import httpx
import pytest

from app.actions.runner import ActionCall, ActionOutcome
from app.brain.router import MAX_AGENT_STEPS
from tests.conftest import add_cloud

pytestmark = pytest.mark.anyio

HOST = "api.example.com"


def block(name, args=None):
    return f"<aksi>{json.dumps({'name': name, 'args': args or {}})}</aksi>"


def scripted(net, *replies):
    """Cloud palsu yang membalas berurutan. Exception = koneksi gagal pada giliran itu."""
    queue = list(replies)

    def handler(request):
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return httpx.Response(200, json={"choices": [{"message": {"content": item}}]})

    net.add("POST", f"{HOST}/v1/chat/completions", handler)
    return queue


class FakeActions:
    """Penjalan aksi palsu: mencatat panggilan, hasil bisa diatur per aksi."""

    def __init__(self):
        self.calls: list[ActionCall] = []
        self.tainted: list[bool] = []
        self.said: list[str] = []
        self.handlers = {}

    def prompt_lines(self):
        return ["- volume.set (level: 0-100): atur volume laptop", "- todo.list: baca daftar tugas"]

    async def run(self, call, *, tainted=False, said=""):
        self.calls.append(call)
        self.tainted.append(tainted)
        self.said.append(said)
        handler = self.handlers.get(call.id)
        if handler:
            return handler(call)
        return ActionOutcome(call, "done", f"{call.id} selesai.")


@pytest.fixture
def actions(router):
    fake = FakeActions()
    router.actions = fake
    return fake


@pytest.fixture
def cloud(settings, secrets):
    return add_cloud(settings, secrets)


def bodies(net):
    return [c.body for c in net.calls_to("chat/completions")]


async def test_tanpa_penjalan_aksi_jawaban_apa_adanya(router, cloud, net):
    scripted(net, f"Oke.\n{block('volume.set', {'level': 30})}")
    reply = await router.reply("kecilkan volume")
    assert "<aksi>" in reply.text and reply.actions == []  # Xena memang belum bisa mengontrol PC
    assert "belum bisa menjalankan" in bodies(net)[0]["messages"][0]["content"]


async def test_prompt_memuat_daftar_aksi(router, cloud, net, actions):
    scripted(net, "Halo.")
    await router.reply("halo")
    system = bodies(net)[0]["messages"][0]["content"]
    assert "- volume.set (level: 0-100)" in system and "<aksi>" in system
    assert "belum bisa menjalankan" not in system


async def test_jawaban_biasa_tidak_menjalankan_aksi(router, cloud, net, actions):
    scripted(net, "Aku baik-baik saja.")
    reply = await router.reply("apa kabar?")
    assert reply.kind == "llm" and reply.text == "Aku baik-baik saja." and actions.calls == []
    assert len(bodies(net)) == 1


async def test_aksi_dijalankan_lalu_hasilnya_dikirim_ke_model(router, cloud, net, actions):
    scripted(net, f"Baik.\n{block('volume.set', {'level': 30})}", "Volume sudah 30%.")
    reply = await router.reply("kecilkan volume ke 30%")
    assert reply.kind == "llm" and reply.text == "Volume sudah 30%."
    assert actions.calls == [ActionCall("volume.set", {"level": 30})]
    assert [o.status for o in reply.actions] == ["done"]

    second = bodies(net)[1]["messages"]
    assert second[-2]["role"] == "assistant" and "<aksi>" in second[-2]["content"]
    assert second[-1]["role"] == "user" and second[-1]["content"].startswith("[HASIL AKSI]")
    assert "1. volume.set -> selesai. volume.set selesai." in second[-1]["content"]


async def test_hanya_jawaban_akhir_masuk_riwayat(router, cloud, net, actions):
    scripted(net, block("volume.set", {"level": 30}), "Sudah 30%.", "Sama-sama.")
    await router.reply("volume 30")
    assert [(m.role, m.content) for m in router.history] == [("user", "volume 30"), ("assistant", "Sudah 30%.")]
    await router.reply("makasih")
    third = bodies(net)[2]["messages"]  # hasil aksi dan blok aksi tidak ikut ke percakapan berikutnya
    assert [(m["role"], m["content"]) for m in third[1:]] == [
        ("user", "volume 30"),
        ("assistant", "Sudah 30%."),
        ("user", "makasih"),
    ]


async def test_hasil_aksi_disaring_sebelum_ke_model(router, cloud, net, actions):
    actions.handlers["todo.list"] = lambda call: ActionOutcome(
        call, "done", "Ada 1 tugas aktif:\n1. catat PIN kartu 987654 dan sandi: rahasia123", untrusted=True
    )
    scripted(net, block("todo.list"), "Ada satu tugas.")
    await router.reply("apa tugasku?")
    sent = str(bodies(net)[1])
    assert "987654" not in sent and "rahasia123" not in sent and "[disembunyikan]" in sent


async def test_setelah_membaca_data_luar_aksi_berikutnya_ditandai(router, cloud, net, actions):
    actions.handlers["todo.list"] = lambda call: ActionOutcome(call, "done", "Ada 1 tugas.", untrusted=True)
    scripted(net, block("todo.list"), block("volume.set", {"level": 100}), "Selesai.")
    await router.reply("baca tugas lalu atur volume")
    assert [c.id for c in actions.calls] == ["todo.list", "volume.set"]
    assert actions.tainted == [False, True]


async def test_aksi_biasa_tidak_menandai_giliran_berikutnya(router, cloud, net, actions):
    scripted(net, block("volume.set", {"level": 10}), block("volume.set", {"level": 20}), "Beres.")
    await router.reply("atur volume")
    assert actions.tainted == [False, False]


async def test_batas_langkah_menghentikan_pengulangan_aksi(router, cloud, net, actions):
    scripted(net, *[block("volume.set", {"level": i}) for i in range(1, MAX_AGENT_STEPS + 1)])
    reply = await router.reply("terus atur volume")
    assert len(bodies(net)) == MAX_AGENT_STEPS and len(actions.calls) == MAX_AGENT_STEPS - 1  # aksi terakhir tidak dijalankan
    assert reply.text == "\n".join(["volume.set selesai."] * (MAX_AGENT_STEPS - 1))


async def test_blok_rusak_diberitahukan_ke_model_dan_tidak_dijalankan(router, cloud, net, actions):
    scripted(net, "<aksi>{ini rusak}</aksi>", "Maaf, ini jawabanku.")
    reply = await router.reply("atur volume")
    assert actions.calls == [] and reply.text == "Maaf, ini jawabanku."
    assert "Isi blok aksi bukan JSON yang valid." in bodies(net)[1]["messages"][-1]["content"]


async def test_model_terus_menghasilkan_blok_rusak(router, cloud, net, actions):
    scripted(net, *["<aksi>rusak</aksi>"] * MAX_AGENT_STEPS)
    reply = await router.reply("atur volume")
    assert actions.calls == [] and "belum berhasil menjalankan aksinya" in reply.text and reply.kind == "llm"


async def test_otak_gagal_setelah_aksi_jalan_menampilkan_hasil_aksi(router, cloud, net, actions):
    scripted(net, block("volume.set", {"level": 30}), httpx.ConnectError("putus"))
    settings_off = router._settings
    settings_off.update({"fallback_to_ollama": False})
    reply = await router.reply("volume 30")
    assert reply.kind == "llm" and reply.text == "volume.set selesai."
    assert [m.content for m in router.history][-1] == "volume.set selesai."


async def test_aksi_ditolak_dilaporkan_ke_model(router, cloud, net, actions):
    actions.handlers["volume.set"] = lambda call: ActionOutcome(call, "denied", "Pengguna menolak aksi ini.")
    scripted(net, block("volume.set", {"level": 30}), "Baik, tidak jadi.")
    reply = await router.reply("volume 30")
    assert reply.text == "Baik, tidak jadi."
    assert "ditolak. Pengguna menolak aksi ini." in bodies(net)[1]["messages"][-1]["content"]


async def test_penjalan_aksi_yang_error_tidak_menjatuhkan_chat(router, cloud, net, actions):
    async def boom(call, *, tainted=False):
        raise RuntimeError("bug")

    actions.run = boom
    scripted(net, block("volume.set", {"level": 30}), "Maaf, gagal.")
    reply = await router.reply("volume 30")
    assert reply.text == "Maaf, gagal."
    assert "kesalahan internal" in bodies(net)[1]["messages"][-1]["content"]


async def test_dua_aksi_dalam_satu_giliran(router, cloud, net, actions):
    scripted(net, block("volume.set", {"level": 30}) + block("todo.list"), "Dua-duanya beres.")
    reply = await router.reply("atur volume dan baca tugas")
    assert [c.id for c in actions.calls] == ["volume.set", "todo.list"] and reply.text == "Dua-duanya beres."
    assert "2. todo.list -> selesai." in bodies(net)[1]["messages"][-1]["content"]


# ── Mode Perintah Tanpa AI ──────────────────────────────────
async def test_perintah_tanpa_ai_dijalankan_lewat_penjalan_aksi(router, actions):
    reply = await router.reply("atur volume ke 30%")
    assert reply.kind == "offline_cmd" and reply.text == "volume.set selesai."
    assert actions.calls == [ActionCall("volume.set", {"level": 30})] and actions.tainted == [False]


async def test_perintah_tanpa_ai_saat_cloud_gagal(router, settings, cloud, net, actions):
    settings.update({"fallback_to_ollama": False})
    net.add("POST", HOST, httpx.ConnectError("offline"))
    reply = await router.reply("bisukan")
    assert reply.kind == "offline_cmd"
    assert actions.calls == [ActionCall("volume.mute", {"muted": True})]


async def test_perintah_tanpa_ai_ditolak_dilaporkan(router, actions):
    actions.handlers["dnd.set"] = lambda call: ActionOutcome(call, "denied", "Pengguna menolak aksi ini.")
    reply = await router.reply("nyalakan dnd")
    assert reply.kind == "offline_cmd" and reply.text == "Pengguna menolak aksi ini."


async def test_bukan_perintah_tanpa_otak_tetap_minta_setup(router, actions):
    reply = await router.reply("ceritakan lelucon")
    assert reply.kind == "setup" and actions.calls == []


async def test_perintah_baca_tanpa_ai(router, actions):
    reply = await router.reply("baterai berapa?")
    assert reply.kind == "offline_cmd" and actions.calls == [ActionCall("system.status", {})]


async def test_perintah_tanpa_ai_tanpa_penjalan_tetap_pesan_lama(router):
    reply = await router.reply("atur volume ke 30%")
    assert reply.kind == "offline_cmd" and "Kontrol komputer belum aktif" in reply.text


async def test_pesan_asli_pengguna_diteruskan_ke_penjalan_aksi(router, cloud, net, actions):
    scripted(net, block("volume.set", {"level": 10}), block("volume.set", {"level": 20}), "Beres.")
    await router.reply("atur volume di D:/mobil")
    assert actions.said == ["atur volume di D:/mobil"] * 2  # teks mentah, bukan hasil bacaan apa pun


async def test_rahasia_dari_hasil_aksi_tidak_masuk_riwayat_saat_model_gagal(router, actions, cloud, net):
    """Isi file mentah dulu tersimpan di riwayat, lalu ikut terkirim di pesan berikutnya."""
    actions.handlers["fs.read"] = lambda call: ActionOutcome(call, "done", "Isi: DB_PASSWORD=palsu9xk", untrusted=True)
    scripted(net, block("fs.read"), httpx.ConnectError("putus"), "ok")
    first = await router.reply("baca file itu")
    assert "palsu9xk" in first.text  # di panel pemiliknya tetap terlihat
    await router.reply("lanjut")
    assert not any("palsu9xk" in json.dumps(b) for b in bodies(net))
