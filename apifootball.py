"""Conversa com a API-Football e grava a resposta crua em data/raw.

Este arquivo e o encanamento: escreve uma vez e quase nunca mexe. O que muda
de semana para semana (quais ligas, quais temporadas) esta em extrair.py.

Regra da casa: aqui ninguem interpreta dado. A resposta e gravada como veio,
inteira. Tratar custa zero depois; buscar de novo custa cota e dias de espera.
"""

import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv()

CHAVE = os.getenv("API_FOOTBALL_KEY") or os.getenv("API-KEY")
BASE = (os.getenv("API_FOOTBALL_URL") or os.getenv("URL") or "").rstrip("/")
RAW = Path(__file__).resolve().parent / "data" / "raw"

# Intervalo entre chamadas, em segundos. O Free aceita 10 por minuto e 6.5s
# deixa folga. Quem manda nisto e o extrair.py, via definir_ritmo() — no plano
# pago manter 6.5s faria uma extracao de 7.000 chamadas levar treze horas.
INTERVALO = 6.5

# Quanto ainda resta da cota diaria, segundo o header da ultima resposta.
cota_restante = None

# Quantas chamadas HTTP sairam daqui nesta execucao. O extrair.py conta o
# orcamento por este numero e nao por tarefa concluida, porque uma tarefa
# paginada gasta varias requisicoes.
chamadas = 0

_ultima_chamada = 0.0


def definir_ritmo(por_minuto):
    """Ajusta o intervalo entre chamadas ao limite do plano, com 10% de folga."""
    global INTERVALO
    if por_minuto and por_minuto > 0:
        INTERVALO = (60.0 / por_minuto) * 1.1


class RecusadoPelaAPI(Exception):
    """A API entendeu o pedido e recusou (plano, cota, chave invalida).

    Isso nao e falha temporaria: tentar de novo so gasta mais uma requisicao.
    """


class RespostaPaginada(Exception):
    """A resposta tem mais de uma pagina e o chamador nao pediu paginacao.

    Existe para transformar perda silenciosa em erro alto. Gravar so a primeira
    pagina seria pior que falhar: `ja_extraido` trata arquivo em disco como
    assunto encerrado, entao o resto do dado nunca mais seria buscado — e o
    truncamento so apareceria muito depois, como um total que nao fecha.

    Hoje nenhum endpoint do escopo pagina (476 arquivos, todos com
    paging.total = 1). O caso conhecido que vai paginar e /players?league&season
    no plano pago, com ~30 paginas por liga-temporada.
    """


def buscar(endpoint, params, paginado=False):
    """Chama a API e devolve o JSON exatamente como veio.

    Cuida sozinho do intervalo entre chamadas e de tentar de novo quando o
    problema e passageiro (429 ou erro do servidor).

    Com paginado=False (o padrao) uma resposta de varias paginas levanta
    RespostaPaginada em vez de devolver a primeira — ver a classe para o porque.
    Com paginado=True as paginas sao lidas em sequencia e concatenadas; o
    envelope guarda quantas foram, para a gravacao continuar auditavel.
    """
    if paginado:
        return _buscar_paginas(endpoint, params)
    return _buscar_pagina(endpoint, params)


def _buscar_paginas(endpoint, params):
    """Le todas as paginas e devolve um envelope com o response concatenado.

    Concatenar e nao gravar uma pagina por arquivo mantem a promessa da casa —
    nada e descartado — e deixa o dbt continuar lendo um arquivo por resposta
    logica. `paging.lidas` registra o que foi juntado.
    """
    primeira = _buscar_pagina(endpoint, params, aceita_paginas=True)
    total = (primeira.get("paging") or {}).get("total") or 1
    if total <= 1:
        return primeira

    resposta = list(primeira.get("response") or [])
    for pagina in range(2, total + 1):
        seguinte = _buscar_pagina(
            endpoint, {**params, "page": pagina}, aceita_paginas=True
        )
        resposta.extend(seguinte.get("response") or [])

    return {
        **primeira,
        "response": resposta,
        "results": len(resposta),
        "paging": {**(primeira.get("paging") or {}), "lidas": total},
    }


def _buscar_pagina(endpoint, params, aceita_paginas=False):
    global _ultima_chamada, cota_restante, chamadas

    for tentativa in range(3):
        espera = INTERVALO - (time.monotonic() - _ultima_chamada)
        if _ultima_chamada and espera > 0:
            time.sleep(espera)

        resposta = requests.get(
            f"{BASE}/{endpoint}",
            params=params,
            headers={"x-apisports-key": CHAVE},
            timeout=30,
        )
        _ultima_chamada = time.monotonic()
        chamadas += 1

        if resposta.headers.get("x-ratelimit-requests-remaining"):
            cota_restante = resposta.headers["x-ratelimit-requests-remaining"]

        # O 429 tem duas causas bem diferentes e so uma delas vale insistir:
        # estourar as 10 chamadas por minuto passa em segundos, mas acabar a
        # cota do dia so passa amanha. Quem separa as duas e a cota restante.
        if resposta.status_code == 429:
            restante = resposta.headers.get(
                "x-ratelimit-requests-remaining", cota_restante
            )
            if str(restante) == "0":
                raise RecusadoPelaAPI(
                    "cota diaria esgotada — rode de novo amanha para continuar"
                )
            pausa = INTERVALO * 2 ** (tentativa + 1)
            print(f"  ! limite por minuto, esperando {pausa:.0f}s")
            time.sleep(pausa)
            continue

        if resposta.status_code >= 500:
            pausa = INTERVALO * 2 ** (tentativa + 1)
            print(f"  ! HTTP {resposta.status_code}, esperando {pausa:.0f}s")
            time.sleep(pausa)
            continue

        resposta.raise_for_status()
        payload = resposta.json()

        # Pegadinha da API-Football: ela responde HTTP 200 mesmo quando recusa
        # o pedido. O motivo vem no corpo, em "errors" — lista vazia quando
        # esta tudo certo, dicionario quando tem problema.
        erros = payload.get("errors")
        if isinstance(erros, dict) and erros:
            raise RecusadoPelaAPI("; ".join(f"{k}: {v}" for k, v in erros.items()))

        # Truncamento silencioso morre aqui. Sem esta guarda, gravariamos a
        # pagina 1 como se fosse a resposta inteira e o ja_extraido daria o
        # assunto por encerrado para sempre.
        total = (payload.get("paging") or {}).get("total") or 1
        if total > 1 and not aceita_paginas:
            raise RespostaPaginada(
                f"{endpoint} devolveu {total} paginas e a tarefa nao pede "
                f"paginacao — marque paginado=True em extrair.py"
            )

        return payload

    raise RuntimeError(f"{endpoint} falhou depois de 3 tentativas")


def arquivo_de(dataset, caminho):
    """data/raw/<dataset>/<caminho>.json — layout de dataset que nao versiona."""
    return RAW / dataset / f"{caminho}.json"


def pasta_de(dataset, caminho):
    """data/raw/<dataset>/<caminho>/ — layout de dataset versionado.

    Dataset cumulativo (transfers, coachs) guarda uma versao por dia em que o
    conteudo MUDOU, e nao um arquivo unico sobrescrito. O nome do arquivo e
    `extraido=<data>.json`, entao o hive partitioning do DuckDB transforma a
    data numa coluna e o bronze le todas as versoes de graca.
    """
    return RAW / dataset / caminho


def versoes(dataset, caminho):
    """Arquivos que existem para esta chave logica, do mais antigo ao mais novo.

    Cobre os dois layouts: o arquivo unico e a pasta versionada. Devolver os dois
    deixa a migracao ser incremental — nada quebra enquanto o dataset ainda nao
    virou versionado.
    """
    achados = []
    unico = arquivo_de(dataset, caminho)
    if unico.is_file() and unico.stat().st_size > 0:
        achados.append(unico)
    pasta = pasta_de(dataset, caminho)
    if pasta.is_dir():
        achados += [a for a in pasta.glob("extraido=*.json") if a.stat().st_size > 0]
    return sorted(achados)


def ja_extraido(dataset, caminho):
    """Existe alguma versao em disco?

    ATENCAO: isto responde "ja gastamos cota nisto alguma vez", que NAO e o
    mesmo que "esta atualizado". Quem decide se vale rebuscar e a politica de
    validade no extrair.py, que usa o conferido_em abaixo. Ver "Extraido nao e o
    mesmo que definitivo" no contexto.md.
    """
    return bool(versoes(dataset, caminho))


def conferido_em(dataset, caminho):
    """Quando perguntamos a API por este dado pela ultima vez, ou None.

    E `conferido_em` e nao `extraido_em` de proposito, e a diferenca importa:
    quando a resposta vem igual a que ja temos, nao gravamos versao nova — so
    anotamos que conferimos. Usar `extraido_em` para medir validade faria o dado
    parecer velho para sempre e a fila pediria de novo todo dia sem parar.
    """
    ultimo = None
    for arquivo in versoes(dataset, caminho):
        meta = json.loads(arquivo.read_text(encoding="utf-8")).get("_meta", {})
        quando = meta.get("conferido_em") or meta.get("extraido_em")
        if not quando:
            continue
        instante = datetime.fromisoformat(quando)
        if ultimo is None or instante > ultimo:
            ultimo = instante
    return ultimo


def _impressao(payload):
    """Hash do conteudo que interessa, para saber se a resposta mudou.

    So o bloco `response` entra. O envelope traz `results` e `paging`, que
    acompanham o conteudo, mas tambem carimbos que mudam sem o dado mudar — e
    comparar carimbo geraria versao nova todo dia, que e exatamente o que a
    deteccao de mudanca existe para evitar.
    """
    corpo = json.dumps(payload.get("response"), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(corpo.encode("utf-8")).hexdigest()


def _gravar(arquivo, documento):
    """Escreve num temporario e renomeia.

    Um Ctrl+C no meio da gravacao nao pode deixar arquivo pela metade, que a
    proxima execucao leria como pronto.
    """
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    temporario = arquivo.with_suffix(".json.tmp")
    temporario.write_text(json.dumps(documento, ensure_ascii=False), encoding="utf-8")
    temporario.replace(arquivo)


def salvar_raw(dataset, caminho, endpoint, params, payload, versionado=False):
    """Grava a resposta inteira mais um bloco com o contexto da extracao.

    Com `versionado=False` (o padrao) o comportamento e o de sempre: um arquivo
    por chave, sobrescrito.

    Com `versionado=True` a resposta e comparada com a ultima versao em disco:

      conteudo igual     -> NAO grava versao nova; so anota `conferido_em` na
                            que ja existe. E o caso comum, e e o que impede o
                            disco de crescer sem limite num dataset que
                            rebuscamos todo dia.
      conteudo diferente -> grava `extraido=<hoje>.json` ao lado das anteriores.
                            A versao velha PERMANECE, porque a fonte apaga dado:
                            o coachs ja removeu uma passagem que tinhamos. Ver
                            "O requisito e fidelidade ao presente SEM perda".

    Devolve True se gravou conteudo novo, False se so confirmou o que ja havia.
    """
    agora = datetime.now(timezone.utc).isoformat()
    meta = {
        "dataset": dataset,
        "endpoint": endpoint,
        "params": params,
        "extraido_em": agora,
        "conferido_em": agora,
    }
    # o envelope da API entra inteiro: "paging" e "results" sao a prova de que a
    # resposta veio completa
    documento = {"_meta": meta, **payload}

    if not versionado:
        _gravar(arquivo_de(dataset, caminho), documento)
        return True

    anteriores = versoes(dataset, caminho)
    if anteriores:
        recente = anteriores[-1]
        atual = json.loads(recente.read_text(encoding="utf-8"))
        if _impressao(atual) == _impressao(payload):
            atual.setdefault("_meta", {})["conferido_em"] = agora
            _gravar(recente, atual)
            return False

    dia = datetime.now(timezone.utc).date().isoformat()
    _gravar(pasta_de(dataset, caminho) / f"extraido={dia}.json", documento)
    return True
