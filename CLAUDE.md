# football-dbt-duckdb

Pipeline de dados do futebol brasileiro, com foco no Coritiba. Extrai da
API-Football, transforma com dbt sobre DuckDB, serve por FastAPI e exibe num
front React. O objetivo final inclui análises gerenciais e, depois, modelos de
previsão de resultado.

O **porquê** de cada decisão está em [docs/contexto.md](docs/contexto.md). Este
arquivo é só o operacional e as regras.

## Estrutura

```
apifootball.py     cliente da API-Football: HTTP, rate limit, gravação do raw
extrair.py         o que extrair (ligas, temporadas, escopo). É o arquivo editado
data/raw/          JSON cru, um arquivo por resposta da API. Dataset cumulativo
                   (transfers, coachs) guarda uma versão por dia em que o
                   conteúdo mudou, em <dataset>/<chave>/extraido=<data>.json
data/warehouse.duckdb   banco de trabalho do dbt
testes_extrator.py  suíte do extrator: fila, validade, versionamento. Sem rede
transform/         projeto dbt (48 models, 13 testes singulares)
api/               nossa API (FastAPI) — não confundir com apifootball.py
web/               front (Vite + React + TypeScript, 9 páginas)
sincronizar.py     copia o gold do DuckDB para o Postgres, que serve a API
verificar_bancos.py  compara as respostas da API nos dois bancos, rota a rota
orquestracao/      definições do Dagster (assets, agendamento)
docker/            Dockerfiles e nginx
docker-compose.yml postgres · pipeline · api · web · dagster
requirements-*.txt api e pipeline, separados — ver o topo de cada um
ml/treinar.py      experimento de previsão — PAUSADO, sem consumidor
docs/contexto.md   por que cada decisão foi tomada
.claude/skills/    fluxos repetíveis (novo-dataset, fechar-dia)
```

**Dois ambientes, e eles usam bancos diferentes.** Na máquina, a API lê o
arquivo DuckDB direto (`BANCO=duckdb`, o padrão). No compose, ela lê o Postgres
(`BANCO=postgres`), alimentado pelo `sincronizar.py`. O SQL é o mesmo nos dois —
ver *Arquitetura de dois bancos* no `contexto.md`.

## Comandos

```bash
# o que a próxima execução pediria, e quanto custa. NENHUMA requisição
env/bin/python extrair.py --simular

# extração — uma vez por dia
env/bin/python extrair.py

# testes do extrator (fila, validade, versionamento). Não tocam na rede
env/bin/python testes_extrator.py

# confere a cobertura declarada pela API contra os arquivos que temos
# (era o jeito de MONTAR o SEM_DADO; hoje a flag do /leagues já responde isso —
#  ver "A cobertura é declarada" no contexto.md. Serve para achar o vazio
#  PARCIAL, que a flag não prevê: a Copa do Brasil declara cobrir e falha em 3
#  de 8 jogos.)
env/bin/python extrair.py --diagnostico

# transformação (models + testes, na ordem do DAG)
cd transform && ../env/bin/dbt build

# API
env/bin/uvicorn api.main:app --reload        # http://127.0.0.1:8000/docs

# front
cd web && npm run dev                        # http://localhost:5173

# verificação de tipos do front — use ESTE, não `tsc --noEmit`
cd web && npm run build

# ---------------------------------------------------------- docker
# a stack inteira: postgres, pipeline (dbt + sync), api e front
docker compose up -d --build     # front :8080 · api :8000 · postgres :5432

# reprocessa depois de uma extração nova, sem subir o resto de novo
docker compose run --rm pipeline

# orquestração, atrás de profile porque o site não depende dela
docker compose --profile orquestracao up -d dagster   # http://localhost:3000

# ---------------------------------------------------------- verificações
# copia o gold para o Postgres (o compose já faz isso; use solto ao depurar)
env/bin/python sincronizar.py

# a API responde igual nos dois bancos? roda com os dois de pé
env/bin/uvicorn api.main:app --port 8011 &
env/bin/python verificar_bancos.py
```

O venv é `env/`. Chame sempre pelo caminho (`env/bin/python`), sem depender de
`activate`.

## Regras do projeto

**Nomenclatura das camadas.** `raw` é JSON cru e não tabular. `bronze` só quando
vira tabular. Nunca chame o JSON da API de bronze.

**A extração não interpreta.** `apifootball.py` grava a resposta inteira, com o
envelope da API e um bloco `_meta` com os parâmetros da requisição. Nada de
`json_normalize`, nada de filtrar campo. Reprocessar depois é grátis; rebuscar
custa cota e dias.

**Bronze é fiel à fonte.** Um model por endpoint, só desaninhando. Sem regra de
negócio, sem escolher entre fontes redundantes.

**Silver é universal.** Todos os times, nenhum filtro de clube. Nada de `147`
hardcoded em silver — o recorte do Coritiba pertence ao gold.

**A API não calcula, e o front também não.** Endpoints só selecionam, filtram e
ordenam. Lógica nova vira model de gold, onde fica versionada e testada. Vale
para a tela pelo mesmo motivo: dividir o tamanho da tabela por 4 para achar o
tamanho do quartil funciona em liga de 20 times e mente numa de 18 — o número
tem que sair do mart, que sabe a resposta, e não de uma conta na renderização.

**Um filtro por página, não por seção.** A competição escolhida vive na URL
(`?comp=`) e todas as seções a respeitam. Nasceu de um problema real: três
seções tinham `<select>` próprio — dois controlando a mesma variável — e as
outras onze empilhavam as nove competições, deixando tabelas de 24 linhas.
Seção que não consegue honrar o filtro (arbitragem agrega tudo por natureza,
gráficos de faixa precisam de uma competição só) **diz isso na tela** em vez de
ganhar controle próprio.

**Rótulo de métrica nasce no glossário.** Nome de coluna e definição moram em
`web/src/glossario.ts`, e a tela usa `<Termo k="...">` no cabeçalho e
`<Glossario termos={[...]}>` na legenda. Escrever o rótulo direto no JSX volta
ao problema que isso resolveu: o mesmo conceito com quatro nomes em quatro
tabelas, cada um explicado por uma nota de rodapé diferente. Chave inexistente
quebra na compilação.

**Features de ML não podem vazar.** Toda janela em `gold_features_partida`
termina em `1 preceding`, nunca `current row`. As colunas de alvo têm prefixo
`alvo_`. O teste `assert_features_sem_vazamento` guarda isso.

**Endpoint sem dado devolve lista vazia, não 404.** Série A não tem chaveamento
e copa não tem tabela; as duas são respostas válidas.

**Todo `ORDER BY` precisa de desempate.** Ordenação que não define uma ordem
total deixa as linhas empatadas em posição arbitrária — e o motor escolhe
diferente entre execuções e entre bancos. Com `LIMIT`, muda **quais** linhas
aparecem, não só a ordem: em `/transferencias` o empate caía no corte do
`limit 60`. Termine sempre com uma coluna que identifique a linha
(`player_id`, `league_id`, `arbitro`). O `verificar_bancos.py` pega o que
escapar.

**O SQL da API roda nos dois bancos.** Nada de função exclusiva do DuckDB nas
rotas — `year()` não existe no Postgres, use `extract(year from ...)`. Isso é
barato de manter só porque a API não calcula: o que sobra é `select … where …
order by`, que é ANSI. Se uma consulta precisar de algo específico do motor, o
lugar dela é num model.

## Armadilhas conhecidas

**DuckDB é single-writer.** Ou um processo escreve, ou vários leem. Pare o
`uvicorn` e feche a UI do DuckDB antes de rodar `dbt build`, senão dá erro de
lock. A API abre em `read_only` justamente por isso.

**`apifootball.py` vs `api/`.** O pacote `api/` sombreia qualquer módulo chamado
`api.py` — foi por isso que o cliente da API-Football tem outro nome. Não crie
um `api.py` na raiz.

**Cota de 100 requisições/dia** no plano Free, e só as temporadas **2022 a 2024**.
O plano fica em `PLANOS` no `extrair.py` e governa temporadas, orçamento e ritmo
de uma vez.

### Virar para o plano pago

Cinco linhas em `extrair.py`, e **rode o `--simular` antes e depois de cada uma**:

```python
PLANO = "pago"                    # temporadas 2015-2026, 7000/execucao, 300/min

ESCOPO = {
    "modo": "ligas",              # a semente deixa de ser um clube
    "ligas": list(LIGAS_BRASIL),  # as 13 competicoes decididas
    "profundidade": "tudo",       # onda 3 em todos os jogos, nao so os do Coxa
    "cumulativos": "todos",       # tecnico/transferencia de todo clube da base
    ...
}
```

Ordem de execução no primeiro dia:

1. `--simular` — a primeira execução pede ~6.800 tarefas e cabe num orçamento.
2. `extrair.py` — sai em ~23 min. Ela busca `/leagues` das 9 competições novas,
   e é isso que revela as temporadas reais e a matriz de cobertura.
3. `--simular` de novo. **A conta vai ter crescido muito**, e isso é o esperado:
   agora o extrator conhece os calendários e a onda 3 apareceu. O backfill total
   é da ordem de 61.000 requisições, ~8 dias.
4. Rode diariamente. Só a partir daí a orquestração faz sentido ligada.

**Confira `por_minuto` no painel da API antes.** O `300` é estimativa; se o
limite real for menor, o 429 por minuto vira regra.

**Meça a janela pós-apito no dia 1.** Extraia um jogo recém-encerrado, extraia de
novo 24h depois e compare. É a única coisa do desenho que não dá para testar sem
partida fresca — enquanto não medida, a suposição segura é que a API preenche
nota e estatística depois do apito.

Trocar `PLANO = "free"` por `"pago"` **não** é a única edição necessária — isto
esteve escrito aqui e está errado. Faltam duas, e as duas quebram calado:

- `PLANOS["pago"]["temporadas"]` é `range(2015, 2025)`, que **para em 2024** e não
  alcança a temporada corrente (o `leagues` já lista 2026 como `current`).
- `ESCOPO["modo"] = "ligas"` não gera `coachs` nem `transfers`, porque os dois
  nascem dentro do `if modo == "time"`. Virar a chave **apaga a página de
  transferências do front**. O conserto é uma onda por time (2 × 153 = 306
  requisições), não tirar o recorte.

**O que precisa ser reconferido, e por que hoje nada é.** O `ja_extraido` é
`arquivo.exists() and st_size > 0` — arquivo em disco encerra o assunto para
sempre. Isso está certo para 10 dos 12 datasets e errado para dois, porque a
pergunta que importa é *o que precisa acontecer no mundo para essa resposta parar
de mudar*:

| chave de `params` | o que fecha | re-extrair |
|---|---|---|
| `fixture` | o apito final | nunca |
| `league,season` / `team,season` | fim da temporada | enquanto ela corre |
| `id` (`leagues`) | o ano virar | anual |
| `team` (`transfers`, `coachs`) | **nada** | toda execução |

Para saber se uma temporada ainda corre, **não use `seasons[].end` do `leagues`**:
em copa esse campo só alcança até onde o chaveamento foi sorteado, e a Copa do
Brasil 2026 se declara terminada em 05/08 estando nas quartas. Pergunte ao fato —
há jogo fora de `ENCERRADO` nesse par, no `fixtures_liga`?

**Era `fixtures_liga` que travava tudo, e está resolvido.** A onda 3 lê o
calendário do disco e filtra `status ∈ {FT, AET, PEN}`; como o arquivo nunca era
rebuscado, um calendário extraído no começo da temporada congelava com quase tudo
em `NS` e a fila nunca crescia — a execução diária gastaria perto de zero e
imprimiria "Nada pendente" até dezembro, sem erro nenhum.

Hoje `fixtures_liga` tem validade `temporada_aberta` e é rebuscado enquanto
houver jogo por vir. O `teste_fila_cresce_durante_a_temporada` tranca isso: ele
simula 100 de 380 jogos encerrados, confere 400 tarefas na onda 3, vira mais 100
para `FT` e exige que a fila cresça. **Se alguém quebrar isso, o teste falha
antes de a cota ser gasta.**

**Antes de abrir competição nova, leia a cobertura em vez de medir.** O
`/leagues` declara por liga E temporada o que a fonte cobre, e o `bronze_leagues`
já expõe (`cobre_eventos`, `cobre_stats_jogo`, …). `false` é seguro pular; `true`
não promete completude. Foi assim que descobrimos que **estadual é raso em geral**
— só evento e escalação em Mineiro, Gaúcho, Baiano, Catarinense e Paranaense —,
com Paulista A1 e Carioca (de 2025) como exceções.

Medido contra a API, não deduzido: em sete dias `transfers` ganhou uma linha e
`coachs` **reescreveu passagens encerradas**, enquanto `fixture_events` de 2022 e
`standings` de 2022 vieram idênticos. Cuidado especial com o `coachs`: ele muda
datas de passagens antigas e chega a **remover** passagens, então número tirado
dele não reproduz entre extrações. Ver *Extraído não é o mesmo que definitivo* no
`contexto.md` para o mapa completo, a medição e o esboço da solução.

**Como a re-extração funciona.** `VALIDADE`, no `extrair.py`, declara até quando
cada dataset vale. A comparação é contra a **âncora da execução** e não contra o
relógio: o `main()` recalcula a fila em laço, e uma política literal de "sempre"
reenfileiraria a tarefa recém-salva até torrar o orçamento. Granularidade de dia
inteiro, então rodar cinco vezes no mesmo dia não custa cinco vezes.

Dataset cumulativo é gravado com `versionado=True`: a resposta é comparada com a
última versão em disco e **só vira arquivo novo se o conteúdo mudou**. Igual só
atualiza `conferido_em`. É isso que mantém o disco parado num dataset rebuscado
todo dia, e é isso que preserva o que a fonte apagar — o `coachs` já removeu uma
passagem que tínhamos.

**Nunca grave uma resposta paginada pela metade.** Arquivo em disco significa
"assunto encerrado" para o `ja_extraido`, então uma primeira página gravada faz
o resto do dado nunca mais ser buscado, e o truncamento só aparece muito depois
como um total que não fecha. O `apifootball.buscar` levanta `RespostaPaginada`
em vez de devolver a página 1; quem precisa de várias páginas declara
`paginado=True` na `Tarefa`. Hoje nenhum endpoint do escopo pagina — o caso
conhecido é `/players?league&season` no plano pago, com ~30 páginas por
liga-temporada.

**A fonte usa datas sentinela.** Transferência sem data conhecida vem com
`1926-01-01` — o segundo registro mais antigo da base é de 2005, um vão de 79
anos que denuncia o padrão. Isso é venenoso quando combinado com regra de
desempate por data: o `gold_transferencia` guarda a data MAIS ANTIGA (porque a
API regrava a mesma transferência em dias consecutivos), e a sentinela ganhava
de qualquer data real. O registro ia para 1926, o endpoint filtrava por ano e o
jogador sumia da tela apesar de estar no raw. Datas anteriores a 1950 viram
nulo antes da deduplicação.

**Palavras reservadas no payload.** `end`, `group`, `all`, `for`, `in`, `on` e
`time` são nomes de campo na API e precisam de aspas no SQL.

**`_meta.params` é essencial.** Os endpoints por jogo não devolvem o
`fixture_id` no corpo — ele só existe nos parâmetros que gravamos.

**Campo JSON de tipo misto perde o cast com `::varchar`.** Quando um campo do
payload mistura número e texto, o DuckDB o infere como `JSON` — e ali
`::varchar` **preserva as aspas**. O valor `"52%"` vira `'"52%"'`, tirar o `%`
deixa `'"52"'`, e o `try_cast` para inteiro devolve nulo sem erro nenhum. Foi
assim que `posse_pct` e `precisao_passe_pct` ficaram nulas em 130 de 130 linhas
desde que o pipeline nasceu, com a tela mostrando campo vazio. Use
`campo ->> '$'`, que extrai o texto já desempacotado. Campo sempre-string vira
VARCHAR e não sofre disso — é por isso que o `grid` do lineup escapou.

Nenhum teste pega isso, porque a coluna existe e é só nula. O detector é varrer
colunas 100% vazias:

```bash
env/bin/python -c "
import duckdb
con = duckdb.connect('data/warehouse.duckdb', read_only=True)
for (t,) in con.execute(\"select table_name from duckdb_tables()\").fetchall():
    cols = [r[0] for r in con.execute(f'describe {t}').fetchall()]
    n = con.execute(f'select count(*) from {t}').fetchone()[0]
    if not n: continue
    v = con.execute('select ' + ','.join(f'count(\"{c}\")' for c in cols) + f' from {t}').fetchone()
    vazias = [c for c, k in zip(cols, v) if k == 0]
    if vazias: print(t, vazias)
"
```

**Hook depois de `return` passa no build e quebra na tela.** O React exige que
todo hook rode em toda renderização, na mesma ordem. Colocar um `useState` ou
`useDados` abaixo de um early return — ou dentro de um `if` — faz o hook rodar
em umas renderizações e não em outras, e o React perde a conta de qual estado
pertence a qual hook. **O TypeScript não pega isso**: `npm run build` passa
limpo e o erro só aparece em execução, no caminho raro (o jogador sem dado, o
time não encontrado). Ao inserir hook em componente que já existe, confira que
ele está acima de qualquer `return`:

O verificador olha **componente a componente**, e isso não é refinamento: a
versão anterior varria o arquivo inteiro e acusava qualquer `if (...) {` com dois
espaços de indentação, inclusive dentro de função auxiliar de módulo. Um arquivo
com os hooks todos no lugar certo disparava alarme falso só por ter um helper com
early return — e verificador que grita lobo passa a ser ignorado, o que é pior
que não ter verificador.

```bash
env/bin/python -c "
import pathlib, re
HOOK = r'\b(useState|useEffect|useDados|useMemo|useRef|useSearchParams|useLimiteDeLinhas)\('
for arq in sorted(pathlib.Path('web/src').rglob('*.tsx')):
    linhas = arq.read_text().splitlines()
    # componente = funcao com nome em maiuscula; o corpo vai ate a proxima
    comps = [(i+1, l) for i, l in enumerate(linhas) if re.match(r'(export default )?function [A-Z]', l)]
    for idx, (inicio, cab) in enumerate(comps):
        fim = comps[idx+1][0] if idx+1 < len(comps) else len(linhas)+1
        corpo = list(enumerate(linhas[inicio-1:fim-1], start=inicio))
        hooks = [n for n, l in corpo if re.search(HOOK, l)]
        rets  = [n for n, l in corpo if re.match(r'\s{2}return\b', l)]
        if hooks and rets and max(hooks) > min(rets):
            nome = cab.split('(')[0].split()[-1]
            print(f'VERIFICAR {arq}: {nome} tem hook na {max(hooks)} e return na {min(rets)}')
print('ok')
"
```

**Parâmetro e `%` mudam de forma no Postgres.** Duas diferenças que o DuckDB
perdoa e o Postgres não, ambas tratadas em `api/db.py`:

- Parâmetro usado só em `? is null` não tem tipo inferível — o Postgres responde
  `could not determine data type of parameter $2`. Escreva
  `cast(? as integer) is null`, que funciona nos dois.
- O psycopg trata `%` como início de marcador, então `like '%' || ? || '%'`
  explode. O `%` vira `%%` **antes** de `?` virar `%s` — na ordem inversa o `%s`
  recém-criado viraria `%%s`.

Nada disso aparece na compilação: só como 500 numa rota específica, no ambiente
onde ninguém desenvolve. Rode o `verificar_bancos.py` depois de mexer em
qualquer consulta.

**No Dagster, efeito de nível de módulo não chega ao step.** O executor
multiprocesso roda cada step num processo filho que **não reimporta** o módulo
de definições — ele reconstrói o job a partir do que foi serializado. Um
`sys.path.insert` no topo do arquivo executa ao carregar a interface e some na
hora de executar, com `ModuleNotFoundError` apesar de o caminho estar certo. O
que o step precisa tem que rodar **dentro da função do asset**.

**Nomes sobrecarregados em português.** `cartao` já é o painel da interface no
CSS — usar a mesma classe para cartão de arbitragem colapsou todos os painéis
do app para 6px. Antes de criar uma classe, verifique se o nome já existe:

```bash
env/bin/python -c "
import pathlib, re, collections
s = pathlib.Path('web/src/index.css').read_text()
sel = re.findall(r'^([.#a-zA-Z][^{\n]*?)\s*\{', s, re.M)
print([k for k,v in collections.Counter(x.strip() for x in sel).items() if v > 1] or 'nenhum')
"
```

O mesmo cuidado vale para `time` (equipe vs. tempo) e `partida` (jogo vs. início).

## Onde o projeto está

**A extração acabou.** Zero tarefas pendentes — a onda 3 fechou. Série A 2022,
Série A 2023 e Série B 2024 estão 100% nos quatro datasets. Copa do Brasil e
Paranaense fecharam evento e escalação; estatística e nota de jogador não
existem na fonte para essas competições, e os pares estão em `SEM_DADO`.

Só volta a haver **fila** quando o escopo crescer — plano pago, mais temporadas
ou mais competições. Mas fila zerada não é o mesmo que base atualizada:
`transfers` e `coachs` mudam na fonte toda semana e nada os reconfere, então a
partir daqui "rodar a extração" deixou de ser o mesmo que "atualizar a base".
Ver *O que precisa ser reconferido* nas armadilhas.

Última re-extração manual: `transfers` em 17/08/2026 (+1 linha, Iury Castilho).
`coachs` está desatualizado desde 10/08 e sabidamente divergente.

**Pronto e no ar:** 48 models, 35 endpoints, 9 páginas, tudo em container. Home
com recordes e campeões, competições, clubes, jogadores, jogo com campinho
posicionado, elenco em duas leituras, transferências em chegadas/partidas, e
análises com 14 seções em 5 abas sob um filtro único de competição.

**Infraestrutura fechada:** Postgres serve a API, DuckDB transforma, Dagster
orquestra com agendamento diário. As 39 rotas respondem idênticas nos dois
bancos — conferido pelo `verificar_bancos.py`.

**ML pausado**, e não por falta de esforço: ver a seção correspondente no
`docs/contexto.md` antes de retomar. Atenção a um detalhe que já esteve errado
no roteiro — fechar a onda 3 **não** destravou features de estatística, porque
ela sempre cobriu só os jogos do Coritiba. São 6,8% das linhas do
`gold_features_partida`. O bloqueio continua sendo volume, e só o plano pago
resolve.

**Próximo bloco:** política de re-extração. É o único item pendente que não
depende de assinatura, e é pré-requisito da tela de status atual e da virada de
plano. O mapa de mutabilidade está medido e documentado; falta o mecanismo — o
`ja_extraido` comparar `_meta.extraido_em` contra uma política por dataset, em
vez de só checar existência. Depois dele o que sobra é produto (comparar clubes
lado a lado) ou escopo, e o ML segue dependendo de dinheiro.

## Skills

- **`novo-dataset`** — incluir um endpoint da API-Football que ainda não existe
  em `data/raw`, da extração até a tela
- **`fechar-dia`** — verificar que tudo compila, decidir o que virou
  documentação, atualizar os documentos e preparar o commit
