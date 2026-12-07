"""L'adaptateur OpenRouter et le plafond, avec des reponses simulees.

Aucune cle reelle n'est necessaire. Le transport HTTP simule verifie le chemin de lecture du corps
et la projection du contrat OpenRouter en `Completion`.
"""

from __future__ import annotations

import asyncio

import httpx
import pytest

from app.openrouter_http import MAX_RESPONSE_BYTES
from app.provider import Budget, Completion, OpenRouterProvider, ScriptedProvider, parse_json
from app.settings import Settings


def provider_of(response):
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json=response))
    return OpenRouterProvider(Settings(api_key="test"), transport=transport)


# --- L'adaptateur ---------------------------------------------------------------------------------


def test_l_adaptateur_rend_le_contrat_attendu():
    provider = provider_of({
        "choices": [{"message": {"content": '{"status":"constraint"}'}}],
        "model": "deepseek/deepseek-v4.1-flash",
        "provider": "Fournisseur simule",
        "usage": {"prompt_tokens": 890, "completion_tokens": 64, "cost": 0.0012},
    })
    completion = provider.complete("systeme", "joueur")

    assert isinstance(completion, Completion)
    assert completion.text == '{"status":"constraint"}'
    assert completion.model == "deepseek/deepseek-v4.1-flash"
    assert completion.provider == "Fournisseur simule"
    assert completion.prompt_tokens == 890
    assert completion.completion_tokens == 64
    assert completion.cost_usd == pytest.approx(0.0012)
    assert completion.latency_ms >= 0


def test_l_adaptateur_survit_a_des_metadonnees_absentes():
    """Un cout absent vaut zero, jamais une estimation.

    Estimer a partir d'une table de tarifs serait faux le lendemain, et un chiffre faux dans un
    tableau d'evaluation est pire qu'une case vide.
    """
    provider = provider_of({"choices": [{"message": {"content": "{}"}}]})
    completion = provider.complete("systeme", "joueur")

    assert completion.cost_usd == 0.0
    assert completion.cost_known is False
    assert completion.prompt_tokens == 0


def test_l_adaptateur_lit_un_contenu_en_morceaux():
    """Certains modeles rendent une liste de blocs plutot qu'une chaine."""
    content = [{"type": "text", "text": '{"a":'}, {"type": "text", "text": "1}"}]
    provider = provider_of({"choices": [{"message": {"content": content}}]})

    assert provider.complete("s", "u").text == '{"a":1}'


def test_sans_cle_l_adaptateur_refuse_de_se_construire():
    with pytest.raises(RuntimeError, match="OPENROUTER_API_KEY"):
        OpenRouterProvider(Settings(api_key=""))


@pytest.mark.parametrize("cost", [-1, True, "0", "NaN", None])
def test_un_cout_fournisseur_invalide_ouvre_le_coupe_circuit(cost):
    provider = provider_of({"usage": {"cost": cost}})
    budget = Budget(ceiling=1)

    completion = budget.complete(provider, "s", "u")

    assert completion.cost_usd == 0
    assert completion.cost_known is False
    assert budget.exhausted


class FragmentedResponse(httpx.AsyncByteStream):
    def __init__(self, fragment: bytes, pause: float = 0):
        self.fragment = fragment
        self.pause = pause
        self.read = 0
        self.closed = False

    async def __aiter__(self):
        for _ in range(100):
            self.read += 1
            yield self.fragment
            if self.pause:
                await asyncio.sleep(self.pause)

    async def aclose(self):
        self.closed = True


def test_le_transport_coupe_une_reponse_trop_volumineuse():
    stream = FragmentedResponse(b"x" * (MAX_RESPONSE_BYTES // 4))
    transport = httpx.MockTransport(lambda _: httpx.Response(200, stream=stream))
    provider = OpenRouterProvider(Settings(api_key="test"), transport=transport)

    with pytest.raises(ValueError, match="trop volumineuse"):
        provider.complete("s", "u")

    assert stream.read == 5
    assert stream.closed


def test_le_transport_coupe_une_reponse_au_compte_gouttes_a_l_echeance():
    stream = FragmentedResponse(b" ", pause=0.01)
    transport = httpx.MockTransport(lambda _: httpx.Response(200, stream=stream))
    provider = OpenRouterProvider(Settings(api_key="test"), transport=transport)

    with pytest.raises(TimeoutError):
        provider.complete("s", "u", timeout_s=0.05)

    assert 0 < stream.read < 100
    assert stream.closed


# --- Le JSON --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        '{"status":"rejected"}',
        '```json\n{"status":"rejected"}\n```',
        'Voici : {"status":"rejected"} — voila.',
    ],
)
def test_le_json_se_lit_meme_enrobe(text):
    assert parse_json(text) == {"status": "rejected"}


@pytest.mark.parametrize("appel", ["traduction", "plafond_de_cle"])
def test_un_resolveur_lent_ne_retient_pas_l_appel_au_dela_de_son_echeance(monkeypatch, appel):
    """Revue du livrable 18, P1 : `asyncio.run()` attendait la resolution DNS apres l'annulation.

    Le resolveur simule dort 400 ms puis echoue : aucune connexion ne part. Borne a 100 ms, l'appel
    rendait la main apres plus de 300 ms ; il doit la rendre a l'echeance, a la marge d'ordonnancement
    pres.
    """
    import socket
    import time

    from app import keylimit

    def slow(*args, **kwargs):
        time.sleep(0.4)
        raise socket.gaierror("resolveur simule")

    monkeypatch.setattr(socket, "getaddrinfo", slow)
    settings = Settings(api_key="cle-factice")
    attempt = {
        "traduction": lambda: OpenRouterProvider(settings).complete("systeme", "joueur", timeout_s=0.1),
        "plafond_de_cle": lambda: keylimit.fetch_key(settings, 0.1),
    }[appel]

    started = time.perf_counter()
    with pytest.raises((TimeoutError, httpx.TimeoutException)):
        attempt()

    assert time.perf_counter() - started < 0.25


@pytest.mark.parametrize("text", ["", "aucun json ici", "[1, 2, 3]"])
def test_ce_qui_n_est_pas_un_objet_json_ne_l_est_pas(text):
    assert parse_json(text) is None


# --- Le plafond -----------------------------------------------------------------------------------


def test_le_plafond_compte_les_appels_et_pas_les_requetes():
    budget = Budget(ceiling=0.01)

    budget.charge(0.004)
    budget.charge(0.004)

    assert not budget.exhausted
    assert budget.calls == 2

    budget.charge(0.004)

    assert budget.exhausted


def test_un_cout_negatif_ne_rembourse_personne():
    budget = Budget(ceiling=0.01)
    budget.charge(-5.0)

    assert budget.spent == 0.0


def test_le_fournisseur_de_test_rend_ses_reponses_dans_l_ordre():
    provider = ScriptedProvider(replies=["un", "deux"])

    assert provider.complete("s", "u").text == "un"
    assert provider.complete("s", "u").text == "deux"
    assert provider.complete("s", "u").text == "{}"
