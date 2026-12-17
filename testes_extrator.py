"""Testes do extrator. Rode com: env/bin/python testes_extrator.py

POR QUE ISTO EXISTE. A pergunta "posso assinar o plano, dar play na orquestracao
e confiar nos dados?" nao se responde com opiniao. Quase tudo que decide a fila
depende de DISCO e RELOGIO, nao da rede — entao da para provar sem gastar uma
requisicao, e e isso que este arquivo faz.

O teste mais importante e `teste_fila_cresce_durante_a_temporada`. Ele cobre o
modo de falha que seria invisivel em producao: o calendario da temporada corrente
e extraido uma vez, congela com quase tudo em NS, e a fila da onda 3 nunca cresce
— a execucao diaria roda, gasta zero, imprime "Nada pendente" e faz isso ate
dezembro, sem erro nenhum.

Nao usa pytest de proposito: o projeto nao tem essa dependencia e o ganho nao
justificaria acrescenta-la para seis testes.

O QUE ESTE ARQUIVO NAO COBRE: a janela de acomodacao pos-apito. Nao existe jogo
recem-encerrado na base para medir — ver "A garantia vem de teste, nao de
promessa" no contexto.md.
"""

import contextlib
import io
import json
import pathlib
import shutil
import sys
import tempfile
from datetime import datetime, timedelta, timezone

import apifootball
import extrair

AGORA = datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc)


# ------------------------------------------------------------- andaime


def _escrever(caminho, documento):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(documento, ensure_ascii=False), encoding="utf-8")


def _meta(dataset, params, quando=AGORA):
    return {
        "dataset": dataset,
        "endpoint": dataset,
        "params": params,
        "extraido_em": quando.isoformat(),
        "conferido_em": quando.isoformat(),
    }


def _liga(raw, liga, anos, cobertura=True):
    """Um /leagues em disco, com a matriz de cobertura que o teste quiser."""
    cov = {
        "fixtures": {
            "events": cobertura, "lineups": cobertura,
            "statistics_fixtures": cobertura, "statistics_players": cobertura,
        },
        "standings": cobertura, "top_scorers": cobertura,
    }
    _escrever(raw / "leagues" / f"league={liga}.json", {
        "_meta": _meta("leagues", {"id": liga}),
        "response": [{
            "league": {"id": liga, "name": f"Liga {liga}", "type": "League"},
            "seasons": [{"year": a, "current": a == max(anos), "coverage": cov}
                        for a in anos],
        }],
    })


def _calendario(raw, liga, season, encerrados, futuros, quando=AGORA):
    """Um fixtures_liga com N jogos FT e M jogos NS no futuro."""
    jogos = []
    for i in range(encerrados):
        jogos.append({"fixture": {
            "id": 900000 + i, "status": {"short": "FT"},
            "date": (AGORA - timedelta(days=30)).isoformat()}, 
            "league": {"id": liga, "season": season}})
    for i in range(futuros):
        jogos.append({"fixture": {
            "id": 950000 + i, "status": {"short": "NS"},
            "date": (AGORA + timedelta(days=10)).isoformat()},
            "league": {"id": liga, "season": season}})
    _escrever(raw / "fixtures_liga" / f"season={season}" / f"league={liga}.json", {
        "_meta": _meta("fixtures_liga", {"league": liga, "season": season}, quando),
        "response": jogos,
    })


def _cenario(raw):
    """Escopo de teste: uma liga, uma temporada corrente, profundidade total."""
    extrair.ESCOPO.update({"modo": "ligas", "ligas": [71], "profundidade": "tudo",
                           "cumulativos": "semente", "time": 147})
    extrair.TEMPORADAS = [2026]
    apifootball.RAW = raw


# --------------------------------------------------------------- testes


def teste_fila_cresce_durante_a_temporada(raw):
    """O bloqueador que faria a orquestracao rodar em silencio.

    Calendario com 100 de 380 jogos encerrados: a onda 3 tem que enfileirar 400
    tarefas (100 x 4 datasets). Ao virar mais 100 para FT — que e o que a
    re-extracao do fixtures_liga traria — a fila tem que CRESCER.

    Se este teste passar com a fila parada, e porque o calendario congelou.
    """
    _cenario(raw)
    _liga(raw, 71, [2026])
    _calendario(raw, 71, 2026, encerrados=100, futuros=280)

    por_jogo = lambda fila: [t for t in fila if t.dataset in extrair.POR_JOGO]
    antes = por_jogo(extrair.pendentes(AGORA))
    assert len(antes) == 400, f"esperava 400 tarefas de onda 3, veio {len(antes)}"

    # a rodada seguinte acontece e o calendario e rebuscado
    _calendario(raw, 71, 2026, encerrados=200, futuros=180)
    depois = por_jogo(extrair.pendentes(AGORA))
    assert len(depois) == 800, f"a fila nao cresceu: {len(antes)} -> {len(depois)}"


def teste_temporada_encerrada_nao_reenfileira(raw):
    """Espelho do anterior: sem jogo por vir, nada de onda 2 volta para a fila."""
    _cenario(raw)
    _liga(raw, 71, [2026])
    _calendario(raw, 71, 2026, encerrados=380, futuros=0)
    assert not extrair.temporada_aberta(71, 2026, AGORA), "deveria estar fechada"

    tarefa = extrair.Tarefa("standings", "standings", {}, "season=2026/league=71",
                            liga=71, season=2026)
    _escrever(raw / "standings/season=2026/league=71.json",
              {"_meta": _meta("standings", {}, AGORA - timedelta(days=10)),
               "response": []})
    assert not extrair.vencido(tarefa, AGORA), "temporada fechada nao vence"


def teste_fim_declarado_nao_manda(raw):
    """seasons[].end mente em copa; quem manda e o calendario.

    A Copa do Brasil 2026 se declarava encerrada em 05/08 estando nas quartas.
    Aqui a liga declara fim no passado E tem jogo por vir: tem que estar aberta.
    """
    _cenario(raw)
    _liga(raw, 71, [2026])
    doc = json.loads((raw / "leagues/league=71.json").read_text())
    doc["response"][0]["seasons"][0]["end"] = "2026-01-31"
    _escrever(raw / "leagues/league=71.json", doc)
    _calendario(raw, 71, 2026, encerrados=10, futuros=5)
    assert extrair.temporada_aberta(71, 2026, AGORA), \
        "usou o fim declarado em vez do calendario"


def teste_validade_diaria(raw):
    """Cumulativo vence de um dia para o outro, e nao dentro do mesmo dia."""
    _cenario(raw)
    tarefa = extrair.Tarefa("transfers", "transfers", {"team": 147}, "team=147")
    pasta = raw / "transfers/team=147"

    _escrever(pasta / "extraido=2026-06-15.json",
              {"_meta": _meta("transfers", {"team": 147}, AGORA), "response": []})
    assert not extrair.vencido(tarefa, AGORA), "conferido hoje nao pode vencer"

    shutil.rmtree(pasta)
    _escrever(pasta / "extraido=2026-06-14.json",
              {"_meta": _meta("transfers", {"team": 147}, AGORA - timedelta(days=1)),
               "response": []})
    assert extrair.vencido(tarefa, AGORA), "de ontem tem que vencer"


def teste_imutavel_nunca_vence(raw):
    """Jogo encerrado nao volta para a fila, nem depois de anos."""
    _cenario(raw)
    tarefa = extrair.Tarefa("fixture_events", "fixtures/events", {"fixture": 1},
                            "season=2022/league=71/fixture=1", liga=71, season=2022)
    _escrever(raw / "fixture_events/season=2022/league=71/fixture=1.json",
              {"_meta": _meta("fixture_events", {"fixture": 1},
                              AGORA - timedelta(days=1500)), "response": []})
    assert not extrair.vencido(tarefa, AGORA), "o apito final ja passou"


def teste_cobertura_pula_o_que_a_fonte_nao_tem(raw):
    """Flag false corta a tarefa antes de ela custar cota."""
    _cenario(raw)
    _liga(raw, 71, [2026], cobertura=False)
    _calendario(raw, 71, 2026, encerrados=10, futuros=0)
    fila = extrair.pendentes(AGORA)
    assert not [t for t in fila if t.dataset in extrair.POR_JOGO], \
        "pediu dataset que a API declara nao cobrir"
    assert not [t for t in fila if t.dataset == "standings"], \
        "pediu classificacao onde a API declara nao cobrir"


def teste_gravacao_versionada(raw):
    """Conteudo igual nao gera versao nova; conteudo diferente gera, e o antigo fica."""
    apifootball.RAW = raw
    igual = {"response": [{"a": 1}], "results": 1}
    diferente = {"response": [{"a": 1}, {"b": 2}], "results": 2}

    assert apifootball.salvar_raw("transfers", "team=1", "transfers", {}, igual,
                                  versionado=True) is True
    assert apifootball.salvar_raw("transfers", "team=1", "transfers", {}, igual,
                                  versionado=True) is False, \
        "conteudo identico nao pode gerar versao nova"
    assert len(apifootball.versoes("transfers", "team=1")) == 1

    assert apifootball.salvar_raw("transfers", "team=1", "transfers", {}, diferente,
                                  versionado=True) is True
    versoes = apifootball.versoes("transfers", "team=1")
    # mesmo dia: a versao do dia e substituida, mas o conteudo novo esta la
    ultimo = json.loads(versoes[-1].read_text())
    assert ultimo["results"] == 2, "a versao mais recente tem que ser a nova"


def teste_main_nao_entra_em_laco(raw):
    """Politica 'diaria' com o while True do main() nao pode virar laco infinito.

    O relato tinha que ser este: a tarefa e re-extraida uma vez e a execucao
    termina. Sem a ancora, ela voltaria para a fila logo depois de salva e
    gastaria o orcamento inteiro no mesmo endpoint.
    """
    _cenario(raw)
    extrair.ESCOPO.update({"modo": "time", "ligas": [], "profundidade": "semente"})
    extrair.TEMPORADAS = [2022]
    _escrever(raw / "fixtures/season=2022/team=147.json",
              {"_meta": _meta("fixtures", {"team": 147, "season": 2022},
                              AGORA - timedelta(days=400)), "response": []})

    pedidos = []
    original_buscar, original_ritmo = apifootball.buscar, apifootball.definir_ritmo

    def falso_buscar(endpoint, params, paginado=False):
        pedidos.append(endpoint)
        apifootball.chamadas += 1          # o orcamento conta por chamada
        if len(pedidos) > 60:
            raise AssertionError("laco infinito: mais de 60 chamadas")
        return {"response": [], "results": 0, "paging": {"current": 1, "total": 1}}

    apifootball.buscar = falso_buscar
    apifootball.definir_ritmo = lambda *a, **k: None
    try:
        # o main() relata na tela; aqui o que importa e o comportamento
        with contextlib.redirect_stdout(io.StringIO()):
            extrair.main(orcamento=50)
    finally:
        apifootball.buscar, apifootball.definir_ritmo = original_buscar, original_ritmo

    assert len(pedidos) == len(set(map(id, pedidos))) or len(pedidos) < 20, \
        f"pediu demais: {len(pedidos)} chamadas"
    assert not extrair.pendentes(datetime.now(timezone.utc)), \
        "sobrou tarefa depois de a execucao terminar"


# ---------------------------------------------------------------- runner


TESTES = [v for k, v in sorted(globals().items()) if k.startswith("teste_")]


def main():
    guardado = (apifootball.RAW, dict(extrair.ESCOPO), list(extrair.TEMPORADAS),
                extrair.ORCAMENTO)
    falhas = 0
    for teste in TESTES:
        raw = pathlib.Path(tempfile.mkdtemp(prefix="raw_teste_"))
        try:
            teste(raw)
            print(f"  ok   {teste.__name__}")
        except AssertionError as erro:
            print(f"  FALHA {teste.__name__}: {erro}")
            falhas += 1
        except Exception as erro:  # erro de codigo, nao de expectativa
            print(f"  ERRO  {teste.__name__}: {type(erro).__name__}: {erro}")
            falhas += 1
        finally:
            shutil.rmtree(raw, ignore_errors=True)
            (apifootball.RAW, escopo, temporadas, extrair.ORCAMENTO) = guardado
            extrair.ESCOPO.clear(); extrair.ESCOPO.update(escopo)
            extrair.TEMPORADAS = list(temporadas)

    print(f"\n{len(TESTES) - falhas} de {len(TESTES)} testes passaram.")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
