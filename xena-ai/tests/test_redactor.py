import pytest

from app.brain.redactor import PLACEHOLDER, redact, redact_text


@pytest.mark.parametrize(
    "text, hidden",
    [
        ("pin saya 123456", "123456"),
        ("PIN ATM: 4321", "4321"),
        ("pin:9876", "9876"),
        ("kata sandi wifi adalah rumah123", "rumah123"),
        ("password: hunter", "hunter"),
        ("password saya Rahasia#1", "Rahasia#1"),
        ("OTP 482913 jangan dibagi", "482913"),
        ("tolong ingat token: abcdefghij", "abcdefghij"),
        ("api key saya adalah ZzYyXx9988", "ZzYyXx9988"),
        ('sandi "hunter2"', "hunter2"),
        ("kunci openai sk-abcdefghijklmnop12345", "sk-abcdefghijklmnop12345"),
        ("AIzaSyA-1234567890abcdefghijklmnopqrstuv", "AIzaSyA-1234567890abcdefghijklmnopqrstuv"),
        ("gsk_abcdefghijklmnopqrstuvwx", "gsk_abcdefghijklmnopqrstuvwx"),
        ("Authorization: Bearer abcdefghijklmnopqrstuv", "abcdefghijklmnopqrstuv"),
        ("kartu 4111 1111 1111 1111", "4111 1111 1111 1111"),
        ("kartu 4111-1111-1111-1111", "4111-1111-1111-1111"),
        ("NIK 3171234567890001", "3171234567890001"),
    ],
)
def test_data_sensitif_disembunyikan(text, hidden):
    result = redact_text(text)
    assert hidden not in result.text
    assert PLACEHOLDER in result.text
    assert result.count >= 1


@pytest.mark.parametrize(
    "text",
    [
        "Bagaimana cara membuat password yang kuat?",
        "aku lupa pin 3 kali",
        "kunci jawaban ujian besok",
        "lagu favoritku nomor 7",
        "telepon 081234567890",
        "token itu apa sih",
        "pinjam uang 500000",
        "halo, apa kabar?",
    ],
)
def test_teks_biasa_tidak_diubah(text):
    assert redact(text) == text


def test_beberapa_data_sekaligus():
    out = redact("pin 1234 dan password: abc123 serta kartu 4111 1111 1111 1111")
    assert "1234" not in out and "abc123" not in out and "4111" not in out
    assert out.count(PLACEHOLDER) == 3


def test_hasil_penyaringan_tidak_disaring_dua_kali():
    once = redact("password: hunter2")
    assert redact(once) == once


@pytest.mark.parametrize(
    ("text", "secret"),
    [
        ("PIN ATM-ku 482913", "482913"),
        ("pin atm-ku 482913", "482913"),
        ("PIN kartu ATM-ku adalah 482913", "482913"),
        ("PIN-nya 482913", "482913"),
        ("pin hp-ku 4829", "4829"),
        ("password wifi-ku kopi123", "kopi123"),
        ("sandi wi-fi-ku rahasia99", "rahasia99"),
        ("password email-mu: abc123", "abc123"),
        ("password nya kopi123", "kopi123"),
        ("kode pin 482913", "482913"),
    ],
)
def test_kata_penjelas_bertanda_hubung_tidak_melindungi_nilai_rahasia(text, secret):
    assert secret not in redact_text(text).text, text
