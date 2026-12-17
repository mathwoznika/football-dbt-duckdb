"""O que extrair da API-Football. Este e o arquivo que voce edita.

    python extrair.py

Rodar varias vezes e seguro: o que ja esta em data/raw e pulado sem gastar
requisicao. Como a cota do Free e de 100 por dia e o escopo passa de 700
chamadas, a rotina normal e rodar todo dia ate as pendencias zerarem.

O escopo se monta em ondas porque um dado depende do outro: so da para pedir a
escalacao de um jogo depois de saber que o jogo existe. As ondas 2 e 3 saem da
leitura de data/raw, entao descobrir o que falta nao custa nenhuma requisicao.

Sao extraidos dois calendarios diferentes, e a distincao importa:

  fixtures       jogos do clube semente. E daqui que sai a onda 3, cara.
  fixtures_liga  jogos de todas as competicoes que ele disputou. Sai barato
                 (um request por liga/temporada) e serve para calcular forma e
                 sequencia dos adversarios entre si.

O ESCOPO E DECLARATIVO, e essa e a unica coisa que muda quando o plano mudar.
Hoje a semente e um clube porque a cota Free nao comporta mais que isso; no
plano pago a semente passa a ser uma lista de competicoes e o resto do arquivo
continua igual. Ver o bloco ESCOPO logo abaixo.
"""

import collections
import json
from datetime import datetime, timedelta, timezone
from typing import NamedTuple

import apifootball


class Tarefa(NamedTuple):
    """Uma requisicao a fazer, e onde a resposta dela mora em data/raw.

    E NamedTuple e nao dataclass de proposito: o codigo antigo desempacotava
    isto como tupla de 4 e varios diagnosticos indexam por posicao. Assim os
    campos ganham nome sem quebrar nada que ja existia.
    """

    dataset: str
    endpoint: str
    params: dict
    caminho: str
    paginado: bool = False
    # (liga, temporada) da tarefa, quando ela pertence a um par. A politica de
    # validade "temporada_aberta" precisa disso, e extrair do `caminho` por regex
    # seria fragil — o formato do caminho existe para o disco, nao para ser lido.
    liga: int = None
    season: int = None


# ------------------------------------------------------------------- plano

# Trocar para "pago" quando a assinatura subir. Muda tres coisas de uma vez: a
# janela de temporadas, o teto por execucao e o ritmo das chamadas.
PLANO = "free"

PLANOS = {
    "free": {
        "temporadas": [2022, 2023, 2024],  # o que o Free libera; 2025 da erro
        "orcamento": 95,                   # teto por execucao, com folga sobre 100
        "por_minuto": 10,
    },
    "pago": {
        # O Pro libera de 2015 em diante, que e quando a API passa a ter
        # estatistica completa. VAI ATE O ANO CORRENTE de proposito: a versao
        # anterior parava em 2024 e nao alcancava a temporada em andamento, que
        # e justamente o que se quer atualizar todo dia.
        #
        # Nem toda liga tem todas estas temporadas, e pedir o que nao existe
        # gasta cota para receber vazio: estadual so comeca em 2020 e a
        # Libertadores em 2019. Quem cruza isto e `temporadas_da_liga()`, que le
        # o que a API declara em data/raw/leagues.
        "temporadas": list(range(2015, 2027)),
        "orcamento": 7000,
        # CONFIRA ESTE NUMERO no painel da API antes de subir o plano: se ficar
        # alto demais o 429 por minuto vira regra, e se ficar baixo demais uma
        # extracao de 7.000 chamadas leva o dia inteiro em vez de meia hora.
        "por_minuto": 300,
    },
}

TEMPORADAS = PLANOS[PLANO]["temporadas"]
ORCAMENTO = PLANOS[PLANO]["orcamento"]


# ------------------------------------------------------------------ escopo

# COMO O ESCOPO CRESCE. Hoje partimos de um clube porque 100 requisicoes por dia
# nao comportam outra coisa: o calendario do Coritiba custa 3 chamadas e revela
# sozinho as 4 competicoes e 9 pares liga-temporada que ele disputou.
#
# No plano pago a pergunta deixa de ser "o que este time jogou" e passa a ser
# "quais competicoes o futebol brasileiro disputa" — Serie A, B e C, Copa do
# Brasil, estaduais, Libertadores e Sul-Americana. Ai o modo vira "ligas", a
# lista de ids entra em ESCOPO["ligas"] e a profundidade vira "tudo".
#
# O resto do arquivo nao muda. As ondas 2 e 3 ja trabalham em cima do conjunto
# de pares (liga, temporada), independentemente de como esse conjunto apareceu.

# Escopo decidido para o plano pago, com os ids conferidos contra
# /leagues?country=Brazil em 17/08/2026. Sempre a DIVISAO 1 do estadual: A2, U20
# e Recopa tem id proprio e sao outra competicao.
#
# A janela de temporadas de cada uma NAO e a mesma — estadual so existe de 2020,
# Libertadores de 2019, Copa do Brasil de 2016 — e quem resolve isso e
# `temporadas_da_liga()`, lendo o que a API declara. Nao repita a janela aqui.
LIGAS_BRASIL = {
    71: "Serie A",        72: "Serie B",         73: "Copa do Brasil",
    13: "Libertadores",   11: "Sul-Americana",
    475: "Paulista A1",   624: "Carioca 1",      629: "Mineiro 1",
    477: "Gaucho 1",      606: "Paranaense 1",   602: "Baiano 1",
    622: "Pernambucano 1", 604: "Catarinense 1",
}

ESCOPO = {
    # "time"  — a semente e o calendario de um clube. As competicoes sao
    #           descobertas a partir dele, sem precisar listar nada na mao.
    # "ligas" — a semente e a lista explicita em "ligas". Exige plano pago,
    #           porque o custo deixa de ser proporcional a um time.
    "modo": "time",

    "time": 147,  # Coritiba

    # So usado no modo "ligas". Para o escopo decidido: list(LIGAS_BRASIL).
    "ligas": [],

    # De quem buscar tecnico e transferencia, que sao os datasets por CLUBE:
    #   "semente" — so o clube semente. E o que cabe no Free.
    #   "todos"   — todo clube que aparecer em data/raw/teams. Sao 2 requisicoes
    #               por clube por execucao, entao ~400 no escopo decidido.
    #
    # Isto existe porque a versao anterior gerava coachs/transfers apenas dentro
    # do modo "time". Virar a chave para "ligas" apagava os dois datasets — e com
    # eles a pagina de transferencias do front — sem nada acusar.
    "cumulativos": "semente",

    # Alcance da onda 3, que e a parte cara (4 requisicoes por jogo):
    #   "semente" — so os jogos do clube semente. ~670 chamadas.
    #   "tudo"    — todos os jogos de todas as ligas do escopo. Multiplica por
    #               dez: as 9 ligas-temporada atuais dariam ~7.000 chamadas.
    "profundidade": "semente",
}


# Um request por jogo, cada um. Sao estes quatro que dominam o custo total.
POR_JOGO = {
    "fixture_statistics": "fixtures/statistics",
    "fixture_events": "fixtures/events",
    "fixture_lineups": "fixtures/lineups",
    "fixture_players": "fixtures/players",
}

# Jogo que nao rolou nao tem estatistica, escalacao nem evento para buscar.
ENCERRADO = {"FT", "AET", "PEN"}


# ------------------------------------------------- o que a fonte nao tem

# (dataset, liga) que a API simplesmente nao cobre. Pedir isso gasta cota e
# devolve response vazio, entao a fila pula.
#
# NAO SUPONHA — MEDA. Cada par aqui saiu de `python extrair.py --diagnostico`,
# que le data/raw e mostra onde tudo que ja foi extraido voltou vazio. O caso
# do Paranaense: 23 arquivos de estatistica e 23 de jogadores, todos sem uma
# linha, enquanto evento e escalacao vieram normalmente nos mesmos jogos.
#
# Custo de nao ter isso: 43 das 243 requisicoes que restavam eram para esses
# dois pares — 18% da fila, e a Serie B 2024 inteira esperando atras deles.
#
# Se a API preencher esses dados um dia, apague a linha e rode de novo.
SEM_DADO = {
    ("fixture_statistics", 606),
    ("fixture_players", 606),
}

# Ordem de valor na onda 3. A fila e cara e longa, entao competicao mais
# informativa vem primeiro — o que nao esta na lista vai para o fim.
#
# Por que isto importa na pratica: sem ordenacao a fila segue o id da liga, e a
# Serie B 2024 (uma temporada inteira ainda intocada) ficava atras de 86
# requisicoes do estadual.
PRIORIDADE_LIGA = [71, 72, 73, 606]


def _ordem_da_liga(liga):
    return PRIORIDADE_LIGA.index(liga) if liga in PRIORIDADE_LIGA else len(PRIORIDADE_LIGA)


# ------------------------------------------------------ o que envelhece

# ATE ONDE UMA RESPOSTA CONTINUA VALENDO.
#
# O `ja_extraido` responde "ja gastamos cota nisto", que nao e "esta atualizado".
# A pergunta util nao e "esse dataset muda?" e sim O QUE PRECISA ACONTECER NO
# MUNDO PARA ESSA RESPOSTA PARAR DE MUDAR — e a chave de params ja responde:
#
#   fixture            o apito final          -> nunca mais muda
#   league,season      o fim da temporada     -> muda enquanto ela corre
#   id (leagues)       o ano virar            -> ganha temporada nova
#   team               nada                   -> cresce e ate reescreve
#
# Dataset ausente daqui e IMUTAVEL. E o caso dos quatro por jogo, que sao 97% do
# custo — e o motivo de a re-extracao caber folgada na cota.
#
# Medido contra a API, nao deduzido: em sete dias transfers ganhou linha e
# coachs reescreveu passagens ja encerradas, enquanto fixture_events de 2022 e
# standings de 2022 vieram identicos. Ver "Extraido nao e o mesmo que
# definitivo" no contexto.md.
VALIDADE = {
    "transfers": "diaria",
    "coachs": "diaria",
    "leagues": "anual",
    "standings": "temporada_aberta",
    "topscorers": "temporada_aberta",
    "teams": "temporada_aberta",
    "fixtures": "temporada_aberta",
    "fixtures_liga": "temporada_aberta",
}

# Datasets cumulativos guardam uma versao por dia em que o conteudo mudou, em
# vez de um arquivo sobrescrito. Nao e capricho: o coachs REMOVE passagens que ja
# tivemos, e sobrescrever levaria o dado embora sem registro.
VERSIONADO = {"transfers", "coachs"}

# Status em que a partida nao vai mais mudar. Alem dos tres encerramentos
# normais entram os desfechos administrativos: sem eles um jogo cancelado
# deixaria a temporada "aberta" para sempre e a fila pediria o calendario dela
# todo dia, de graca nenhuma.
TERMINAL = ENCERRADO | {"CANC", "AWD", "WO", "ABD"}

# Onde cada dataset aparece no bloco `coverage` que a API devolve no /leagues.
# Caminho dentro do dicionario, do topo para dentro.
COBERTURA_DE = {
    "fixture_events": ("fixtures", "events"),
    "fixture_lineups": ("fixtures", "lineups"),
    "fixture_statistics": ("fixtures", "statistics_fixtures"),
    "fixture_players": ("fixtures", "statistics_players"),
    "standings": ("standings",),
    "topscorers": ("top_scorers",),
}


def _leagues_em_disco(liga):
    """O payload de /leagues?id=<liga> que ja gravamos, ou None."""
    arquivo = apifootball.RAW / "leagues" / f"league={liga}.json"
    if not arquivo.exists() or not arquivo.stat().st_size:
        return None
    resposta = json.loads(arquivo.read_text(encoding="utf-8")).get("response") or []
    return resposta[0] if resposta else None


def cobre(dataset, liga, season):
    """A API declara que cobre este dataset neste par?

    Responde True quando nao sabemos — nunca deixar de buscar por falta de
    informacao, so por informacao contraria.

    ISTO SUBSTITUI O TRABALHO QUE MONTOU O SEM_DADO. Aquela lista custou 43
    requisicoes gastas para ler arquivo vazio, e a resposta estava no payload do
    /leagues o tempo todo: o Paranaense declara statistics_fixtures=false e
    statistics_players=false, que sao exatamente os dois pares da lista.

    Cuidado com a direcao da garantia: `false` significa "nao existe" e e seguro
    pular; `true` NAO promete completude — a Copa do Brasil declara cobrir
    estatistica e entrega 3 de 8 jogos vazios.
    """
    onde = COBERTURA_DE.get(dataset)
    if onde is None:
        return True
    liga_doc = _leagues_em_disco(liga)
    if not liga_doc:
        return True
    for temporada in liga_doc.get("seasons") or []:
        if temporada.get("year") != season:
            continue
        no = temporada.get("coverage") or {}
        for chave in onde:
            if not isinstance(no, dict):
                return True
            no = no.get(chave)
        return bool(no)
    return True


def temporadas_da_liga(liga):
    """Temporadas que a API tem para esta liga, cruzadas com as do plano.

    Sem isto o modo "ligas" pediria Libertadores 2015 e estadual 2016, que nao
    existem: cota gasta para receber vazio. Enquanto o /leagues daquela liga nao
    estiver em disco devolvemos a janela do plano inteira, porque a primeira
    execucao precisa poder buscar o proprio /leagues.
    """
    liga_doc = _leagues_em_disco(liga)
    if not liga_doc:
        return list(TEMPORADAS)
    anos = {t.get("year") for t in liga_doc.get("seasons") or []}
    return sorted(anos & set(TEMPORADAS))


def times_do_escopo():
    """Ids de clube que ja apareceram em data/raw/teams.

    E daqui que sai a onda de tecnico e transferencia quando o escopo deixa de
    ser um clube so. Nao custa requisicao: o `teams` ja foi buscado na onda 2.
    """
    ids = set()
    for arquivo in apifootball.RAW.glob("teams/season=*/league=*.json"):
        documento = json.loads(arquivo.read_text(encoding="utf-8"))
        for item in documento.get("response") or []:
            time = (item.get("team") or {}).get("id")
            if time:
                ids.add(time)
    return sorted(ids)


def clubes_dos_cumulativos():
    """De quem buscar tecnico e transferencia.

    "semente" e o clube do ESCOPO; "todos" e quem ja apareceu em data/raw/teams.
    A segunda so tem resposta depois da onda 2, e isso e por construcao: a
    primeira execucao busca as competicoes, a seguinte ja conhece os clubes.
    """
    if ESCOPO.get("cumulativos") == "todos":
        clubes = times_do_escopo()
        if clubes:
            return clubes
    if ESCOPO["modo"] == "time":
        return [ESCOPO["time"]]
    return []


def temporada_aberta(liga, season, agora=None):
    """Ainda ha jogo por acontecer neste par?

    PERGUNTA AO FATO, NAO AO CADASTRO. O caminho obvio seria comparar com
    `seasons[].end` do /leagues, e ele MENTE em copa: o campo so alcanca ate onde
    o chaveamento ja foi sorteado, e a Copa do Brasil 2026 se declarava
    encerrada em 05/08 estando nas quartas de final.

    O calendario, que a gente ja tem em disco, nao mente: se existe jogo em
    status nao terminal, a temporada corre.

    A guarda dos 30 dias cobre o jogo que ficou adiado e nunca mais foi
    remarcado — sem ela um unico PST de marco deixaria a temporada aberta para
    sempre.
    """
    agora = agora or datetime.now(timezone.utc)
    pasta = apifootball.RAW / "fixtures_liga" / f"season={season}"

    # `liga=None` e o caso do dataset "fixtures", que e chaveado por (time,
    # temporada) e nao por competicao — o calendario de um clube atravessa varias.
    # A temporada dele corre se QUALQUER competicao daquele ano ainda corre.
    if liga is None:
        arquivos = sorted(pasta.glob("league=*.json"))
    else:
        arquivos = [pasta / f"league={liga}.json"]

    arquivos = [a for a in arquivos if a.exists() and a.stat().st_size]
    if not arquivos:
        return True  # sem calendario em disco, assumimos que corre

    limite = agora - timedelta(days=30)
    for arquivo in arquivos:
        for jogo in json.loads(arquivo.read_text(encoding="utf-8")).get("response") or []:
            fixture = jogo.get("fixture") or {}
            if (fixture.get("status") or {}).get("short") in TERMINAL:
                continue
            quando = fixture.get("date")
            if not quando:
                return True
            if datetime.fromisoformat(quando) >= limite:
                return True
    return False


def vencido(tarefa, ancora):
    """Esta tarefa ja tem resposta em disco, mas ela envelheceu?

    A comparacao e contra a ANCORA DA EXECUCAO, e nao contra "sempre". O main()
    recalcula a fila em laco; com uma politica literal de "sempre re-extrair" a
    tarefa voltaria para a fila logo depois de salva e a execucao gastaria o
    orcamento inteiro no mesmo endpoint.

    Granularidade de dia inteiro tambem e proposital: rodar o extrator cinco
    vezes no mesmo dia nao pode custar cinco vezes.
    """
    politica = VALIDADE.get(tarefa.dataset)
    if politica is None:
        return False  # imutavel: o apito final ja passou
    quando = apifootball.conferido_em(tarefa.dataset, tarefa.caminho)
    if quando is None:
        return True
    if quando.date() >= ancora.date():
        return False  # ja conferimos hoje
    if politica == "diaria":
        return True
    if politica == "anual":
        return quando.year < ancora.year
    if politica == "temporada_aberta":
        return temporada_aberta(tarefa.liga, tarefa.season, ancora)
    return False


# ------------------------------------------------------------------ ondas


def _fixtures_de(padrao):
    """Le arquivos de calendario ja gravados e devolve (season, liga, jogo).

    Nao chama a API: tudo sai de data/raw. So partida encerrada entra, porque
    jogo que nao rolou nao tem estatistica, escalacao nem evento para buscar.
    """
    jogos = set()
    for arquivo in sorted(apifootball.RAW.glob(padrao)):
        documento = json.loads(arquivo.read_text(encoding="utf-8"))
        for jogo in documento.get("response", []):
            if jogo["fixture"]["status"]["short"] in ENCERRADO:
                jogos.add(
                    (jogo["league"]["season"], jogo["league"]["id"], jogo["fixture"]["id"])
                )
    return jogos


def jogos_da_semente():
    """Jogos que definem o escopo — deles saem as ligas da onda 2."""
    if ESCOPO["modo"] == "time":
        # Apenas o dataset "fixtures" (jogos do clube), nunca "fixtures_liga":
        # a onda 3 custa 4 requests por jogo, e incluir aqui os jogos das ligas
        # inteiras levaria o escopo de 672 para mais de 7.000 requisicoes.
        return sorted(_fixtures_de("fixtures/season=*/*.json"))
    # No modo "ligas" a semente e o proprio calendario das competicoes.
    return sorted(_fixtures_de("fixtures_liga/season=*/league=*.json"))


def jogos_da_onda_3():
    """Quais jogos recebem os quatro endpoints caros."""
    if ESCOPO["profundidade"] == "tudo":
        return sorted(_fixtures_de("fixtures_liga/season=*/league=*.json"))
    return jogos_da_semente()


def pares_liga_temporada(jogos):
    """(temporada, liga) de tudo que entrou no escopo.

    No modo "ligas" a janela sai de `temporadas_da_liga()` e nao do produto
    cartesiano com TEMPORADAS: estadual so existe de 2020 e a Libertadores de
    2019, entao o produto pediria dezenas de pares que a fonte nao tem.
    """
    if ESCOPO["modo"] == "ligas":
        return sorted(
            {(season, liga)
             for liga in ESCOPO["ligas"]
             for season in temporadas_da_liga(liga)}
        )
    return sorted({(season, liga) for season, liga, _ in jogos})


def montar_tarefas():
    """Lista de Tarefa, na ordem em que devem ser buscadas."""
    tarefas = []
    time_semente = ESCOPO["time"]

    # Onda 1 — a semente. No modo "time" e o calendario do clube, que vem inteiro
    # num request por temporada e revela sozinho as competicoes disputadas.
    if ESCOPO["modo"] == "time":
        for season in TEMPORADAS:
            tarefas.append(
                Tarefa("fixtures", "fixtures", {"team": time_semente, "season": season},
                       f"season={season}/team={time_semente}",
                       season=season)
            )

    # No modo "ligas" o /leagues vem ANTES de tudo, e nao junto da onda 2 como
    # antes: e dele que saem a janela de temporadas e a matriz de cobertura, e as
    # duas decidem o que a fila vai pedir depois. Buscar por ultimo seria decidir
    # sem a informacao que ja poderia estar em disco.
    if ESCOPO["modo"] == "ligas":
        for liga in ESCOPO["ligas"]:
            tarefas.append(
                Tarefa("leagues", "leagues", {"id": liga}, f"league={liga}", liga=liga)
            )

    jogos = jogos_da_semente()
    pares = pares_liga_temporada(jogos)

    # Tecnico e transferencia sao por CLUBE, nao por competicao — e antes ficavam
    # presos dentro do modo "time". Virar a chave para "ligas" apagava os dois, e
    # com eles a pagina de transferencias, sem nada acusar.
    for clube in clubes_dos_cumulativos():
        tarefas.append(Tarefa("coachs", "coachs", {"team": clube}, f"team={clube}"))
        tarefas.append(Tarefa("transfers", "transfers", {"team": clube}, f"team={clube}"))

    # Onda 2 — no modo "time" as ligas saem dos proprios fixtures, entao nao
    # precisamos descobrir na mao em quais competicoes o clube entrou em cada ano.
    if ESCOPO["modo"] == "time":
        for liga in sorted({liga for _, liga in pares}):
            tarefas.append(
                Tarefa("leagues", "leagues", {"id": liga}, f"league={liga}", liga=liga)
            )
    for season, liga in sorted(pares, key=lambda p: (_ordem_da_liga(p[1]), p[0])):
        tarefas.append(
            Tarefa("teams", "teams", {"league": liga, "season": season},
                   f"season={season}/league={liga}", liga=liga, season=season)
        )
        # Copa nao tem tabela de classificacao, e agora a API nos diz isso antes
        # de gastarmos: `cobre()` le o coverage.standings do /leagues.
        if cobre("standings", liga, season):
            tarefas.append(
                Tarefa("standings", "standings", {"league": liga, "season": season},
                       f"season={season}/league={liga}", liga=liga, season=season)
            )
        # Calendario da competicao inteira. O dataset e "fixtures_liga" mas o
        # endpoint continua "fixtures": ver o comentario em _fixtures_de()
        # para entender por que os dois nao podem se misturar.
        tarefas.append(
            Tarefa("fixtures_liga", "fixtures", {"league": liga, "season": season},
                   f"season={season}/league={liga}", liga=liga, season=season)
        )
        # Artilheiros oficiais da competicao. Um request devolve a lista inteira.
        #
        # Vale explicar por que este endpoint existe no catalogo: gol de jogador
        # tambem esta em fixture_events, mas a onda 3 cobre so os jogos da
        # semente — gols marcados em Palmeiras x Flamengo nao entram na nossa
        # base. Artilharia da competicao exigiria os 1.746 jogos detalhados
        # (~7.000 requests). Aqui sao 9.
        if cobre("topscorers", liga, season):
            tarefas.append(
                Tarefa("topscorers", "players/topscorers",
                       {"league": liga, "season": season},
                       f"season={season}/league={liga}", liga=liga, season=season)
            )

    # Onda 3 — o grosso do custo: quatro requests por jogo encerrado.
    #
    # A ordem e (prioridade da liga, temporada, jogo) e os quatro endpoints do
    # mesmo jogo saem juntos. Isso e proposital: um jogo completo vale mais que
    # quatro jogos pela metade, porque as telas so acendem quando o jogo fecha.
    ordenados = sorted(
        jogos_da_onda_3(), key=lambda j: (_ordem_da_liga(j[1]), j[0], j[2])
    )
    for season, liga, jogo in ordenados:
        for dataset, endpoint in POR_JOGO.items():
            # Duas guardas, e elas nao sao redundantes. `cobre()` e a declaracao
            # da propria API, por liga E temporada, e vale para competicao que a
            # gente nunca viu. `SEM_DADO` continua como veto manual para o caso
            # de a flag dizer que cobre e a realidade nao confirmar.
            if not cobre(dataset, liga, season):
                continue
            if (dataset, liga) in SEM_DADO:
                continue
            tarefas.append(
                Tarefa(dataset, endpoint, {"fixture": jogo},
                       f"season={season}/league={liga}/fixture={jogo}",
                       liga=liga, season=season)
            )

    return tarefas


def pendentes(ancora=None):
    """O que falta buscar: o que nunca foi extraido MAIS o que envelheceu.

    A ancora e o instante que define "hoje" para toda a execucao. Passar a mesma
    para todas as comparacoes e o que impede o laco do main() de reenfileirar
    para sempre uma tarefa que acabou de ser salva.
    """
    ancora = ancora or datetime.now(timezone.utc)
    fila = []
    for tarefa in montar_tarefas():
        if not apifootball.ja_extraido(tarefa.dataset, tarefa.caminho):
            fila.append(tarefa)
        elif vencido(tarefa, ancora):
            fila.append(tarefa)
    return fila


def motivo(tarefa, ancora):
    """Por que esta tarefa esta na fila. So para relatorio."""
    if not apifootball.ja_extraido(tarefa.dataset, tarefa.caminho):
        return "novo"
    return VALIDADE.get(tarefa.dataset, "imutavel")


# ------------------------------------------------------------ diagnostico


def diagnostico():
    """Onde a cota foi gasta para nao trazer nada.

    Le data/raw e cruza (dataset, liga) com quantos arquivos vieram sem uma
    linha. Um par 100% vazio com varios arquivos e candidato a entrar em
    SEM_DADO — e este e o unico jeito honesto de montar aquela lista, ja que a
    API nao documenta que competicao ela cobre.

    Vai ser o primeiro comando a rodar quando o plano pago abrir Libertadores e
    Sul-Americana, que sao competicoes de cobertura desconhecida para nos.
    """
    contagem = collections.defaultdict(lambda: [0, 0])  # [arquivos, vazios]
    for arquivo in apifootball.RAW.glob("*/**/*.json"):
        partes = arquivo.relative_to(apifootball.RAW).parts
        dataset = partes[0]
        # O `league=` pode estar num diretorio ou no nome do arquivo, e neste
        # segundo caso vem com o .json colado.
        liga = next(
            (p.split("=")[1].removesuffix(".json") for p in partes if p.startswith("league=")),
            "—",
        )
        documento = json.loads(arquivo.read_text(encoding="utf-8"))
        chave = (dataset, liga)
        contagem[chave][0] += 1
        if not documento.get("response"):
            contagem[chave][1] += 1

    print("cobertura do que ja foi extraido (vazio = requisicao gasta a toa)\n")
    print(f"  {'dataset':22} {'liga':>6} {'arquivos':>9} {'vazios':>7}  ")
    for (dataset, liga), (total, vazios) in sorted(contagem.items()):
        if not vazios:
            continue
        # VAZIO NEM SEMPRE E DESPERDICIO. Copa nao tem tabela de classificacao,
        # entao standings vazio ali e a resposta certa — e custou 1 requisicao
        # por liga-temporada, nao por jogo. So os quatro datasets por jogo
        # acumulam desperdicio de verdade, entao so eles recebem a sugestao.
        candidato = dataset in POR_JOGO and vazios == total and total >= 3
        marca = "  <- candidato a SEM_DADO" if candidato else ""
        print(f"  {dataset:22} {liga:>6} {total:>9} {vazios:>7}{marca}")

    ja_pulados = sum(
        1
        for _, liga, _ in jogos_da_onda_3()
        for dataset in POR_JOGO
        if (dataset, liga) in SEM_DADO
    )
    print(f"\n  SEM_DADO ja evita {ja_pulados} requisicao(oes) nesta fila.")


def resumo(tarefas):
    contagem = collections.Counter(t.dataset for t in tarefas)
    for dataset, quantidade in sorted(contagem.items()):
        print(f"  {dataset:20} {quantidade:5}")


def previsao(tarefas):
    """Quantos dias de cota a fila ainda custa, no plano atual."""
    if not tarefas:
        return
    dias = -(-len(tarefas) // ORCAMENTO)  # divisao para cima
    print(f"  ~{dias} execucao(oes) de {ORCAMENTO} requisicoes")


# ------------------------------------------------------------------ rodar


def main(orcamento=None):
    """Roda a fila ate o orcamento acabar.

    O `orcamento` sobrepoe o do plano e serve para dois casos reais: gastar o
    resto da cota do dia quando sobram poucas requisicoes, e fechar a ponta
    final de uma fila sem precisar de mais um dia inteiro. O teto padrao e 95 e
    nao 100 de proposito — a folga cobre o retry de um 429 ou 5xx, que tambem
    consome requisicao.
    """
    global ORCAMENTO
    if orcamento:
        ORCAMENTO = orcamento
    apifootball.definir_ritmo(PLANOS[PLANO]["por_minuto"])
    gastos = 0
    mudaram = 0

    # A ANCORA E CALCULADA UMA VEZ, e isso e o que impede o laco abaixo de virar
    # infinito. Com politica "diaria" avaliada contra o relogio a cada volta, a
    # tarefa recem-salva voltaria para a fila e a execucao gastaria o orcamento
    # inteiro no mesmo endpoint.
    ancora = datetime.now(timezone.utc)

    # A lista e remontada a cada volta porque as ondas 2 e 3 so aparecem
    # depois que os fixtures da onda 1 estao em disco.
    while True:
        fila = pendentes(ancora)
        if not fila:
            print("Nada pendente — data/raw completo para o escopo atual.")
            break
        if gastos >= ORCAMENTO:
            print(f"\nOrcamento de {ORCAMENTO} requisicoes atingido nesta execucao.")
            print(f"Faltam {len(fila)} tarefa(s). Rode de novo amanha.")
            break

        print(f"\n{len(fila)} tarefa(s) pendente(s) [plano {PLANO}]:")
        resumo(fila)
        previsao(fila)
        print()

        for tarefa in fila:
            if gastos >= ORCAMENTO:
                break
            # O orcamento conta CHAMADAS, nao tarefas: uma tarefa paginada
            # gasta uma requisicao por pagina.
            antes = apifootball.chamadas
            try:
                payload = apifootball.buscar(
                    tarefa.endpoint, tarefa.params, paginado=tarefa.paginado
                )
            except apifootball.RecusadoPelaAPI as erro:
                # Nao da para insistir: ou a cota acabou, ou o plano nao cobre
                # o que pedimos. Sai limpo, dizendo o que ficou faltando.
                gastos += apifootball.chamadas - antes
                print(f"\nA API recusou: {erro}")
                print(f"{gastos} requisicao(oes) gastas. Restam {len(pendentes())} tarefa(s).")
                return
            except apifootball.RespostaPaginada as erro:
                # A requisicao ja foi gasta, mas NADA e gravado: um arquivo com
                # a primeira pagina viraria "assunto encerrado" para o
                # ja_extraido e o resto do dado nunca mais seria buscado.
                gastos += apifootball.chamadas - antes
                print(f"  ! {tarefa.dataset} {tarefa.caminho}: {erro}")
                continue
            gastos += apifootball.chamadas - antes
            novidade = apifootball.salvar_raw(
                tarefa.dataset, tarefa.caminho, tarefa.endpoint, tarefa.params, payload,
                versionado=tarefa.dataset in VERSIONADO,
            )
            mudaram += bool(novidade)
            # "=" marca a resposta que veio igual a que ja tinhamos. Num dataset
            # cumulativo isso e o caso comum, e e por isso que o disco nao cresce
            # todo dia: so gravamos versao nova quando o conteudo muda.
            marca = " " if novidade else "="
            print(
                f"[{gastos:4}/{ORCAMENTO}]{marca}{tarefa.dataset:20} {tarefa.caminho:36} "
                f"results={payload.get('results')} cota={apifootball.cota_restante}"
            )

    print(f"\n{gastos} requisicao(oes) gastas, {mudaram} com conteudo novo. "
          f"Restam {len(pendentes(ancora))} tarefa(s).")


# --------------------------------------------------------------- simulacao


def simular():
    """O que a proxima execucao pediria, e quanto custaria. Zero requisicoes.

    Existe para responder "posso dar play?" antes de dar play. Conta que nao faz
    sentido na tela nao vai fazer sentido na cota — e no plano pago um engano de
    escopo custa dias, nao minutos.
    """
    ancora = datetime.now(timezone.utc)
    fila = pendentes(ancora)
    todas = montar_tarefas()

    print(f"plano {PLANO} · modo {ESCOPO['modo']} · cumulativos "
          f"{ESCOPO.get('cumulativos', 'semente')} · profundidade "
          f"{ESCOPO['profundidade']}")
    print(f"temporadas do plano: {min(TEMPORADAS)}..{max(TEMPORADAS)}")
    print(f"orcamento por execucao: {ORCAMENTO}\n")

    if not fila:
        print("Nada a pedir: tudo em disco e dentro da validade.")
        return

    porque = collections.Counter()
    por_dataset = collections.defaultdict(collections.Counter)
    for tarefa in fila:
        razao = motivo(tarefa, ancora)
        porque[razao] += 1
        por_dataset[tarefa.dataset][razao] += 1

    print(f"{len(fila)} tarefa(s) de um escopo de {len(todas)}\n")
    print(f"  {'dataset':22} {'total':>7}  por que")
    for dataset in sorted(por_dataset):
        contas = por_dataset[dataset]
        detalhe = ", ".join(f"{n} {r}" for r, n in sorted(contas.items()))
        print(f"  {dataset:22} {sum(contas.values()):>7}  {detalhe}")

    print(f"\n  {'motivo':22} {'total':>7}")
    for razao, n in sorted(porque.items(), key=lambda x: -x[1]):
        print(f"  {razao:22} {n:>7}")

    dias = -(-len(fila) // ORCAMENTO)
    minutos = len(fila) * (60.0 / PLANOS[PLANO]["por_minuto"]) / 60
    print(f"\n  {len(fila)} requisicoes = {dias} execucao(oes) de {ORCAMENTO}")
    print(f"  a {PLANOS[PLANO]['por_minuto']}/min, ~{minutos:.0f} min de relogio "
          f"por execucao cheia")
    print("\nNenhuma requisicao foi feita.")


if __name__ == "__main__":
    import sys

    if "--simular" in sys.argv:
        simular()
    elif "--diagnostico" in sys.argv:
        diagnostico()
    else:
        teto = None
        if "--orcamento" in sys.argv:
            teto = int(sys.argv[sys.argv.index("--orcamento") + 1])
        main(teto)
