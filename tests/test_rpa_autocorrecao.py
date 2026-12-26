from unittest.mock import Mock

from rpa_autocorrecao.main import ler_titulo


def test_ler_titulo() -> None:
    page = Mock()
    page.title.return_value = "Exemplo"
    assert ler_titulo(page, "https://example.com") == "Exemplo"
    page.goto.assert_called_once_with("https://example.com")
